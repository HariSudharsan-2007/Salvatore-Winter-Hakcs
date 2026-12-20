"""Gemini vision provider: same observation contract as bk.vision (vision.v1), with a preset-photo cache fallback.

No model text, photo bytes or API key is ever logged or kept in an error.
"""
import base64
import hashlib
import json
import time
import urllib.error
import urllib.request
from functools import lru_cache
from pathlib import Path

from bk import config, vision

DEFAULT_MODEL = "gemini-3.8-flash"
URL = "https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"
CACHE_FILE = Path(__file__).resolve().parent / "presets" / "preset-vision-cache.json"
ATTEMPT_TIMEOUT_SEC = 12
MIN_ATTEMPT_SEC = 4


class Client:
    def generate(self, model: str, body: dict, timeout: float) -> dict:
        request = urllib.request.Request(
            URL.format(model=model), data=json.dumps(body).encode(), method="POST",
            headers={"Content-Type": "application/json", "x-goog-api-key": config.get_secret("gemini/apiKey")})
        with urllib.request.urlopen(request, timeout=timeout) as response:
            return json.load(response)


def build_request(image: bytes, prompt: dict) -> dict:
    system = (f"{prompt['SYSTEM']}\n\nThere is no tool in this request. Instead of calling report_observations, reply "
              f"with exactly one JSON object and nothing else, matching this JSON Schema:\n{json.dumps(vision.schema())}")
    return {
        "systemInstruction": {"parts": [{"text": system}]},
        "contents": [{"role": "user", "parts": [
            {"inlineData": {"mimeType": "image/jpeg", "data": base64.b64encode(image).decode()}},
            {"text": prompt["USER"]},
        ]}],
        # temperature is ignored by this model family; thought tokens count against maxOutputTokens
        "generationConfig": {"responseMimeType": "application/json", "maxOutputTokens": 8192,
                             "thinkingConfig": {"thinkingLevel": "LOW"}},
    }


def extract_observation(response: dict) -> dict:
    try:
        parts = response["candidates"][0]["content"]["parts"]
        return json.loads("".join(p.get("text", "") for p in parts if not p.get("thought")))
    except (KeyError, IndexError, TypeError, ValueError):
        raise vision.VisionInvalid("json") from None


def classify_error(exc: Exception) -> str:
    if isinstance(exc, vision.VisionInvalid):
        return "VALIDATION_ERROR"
    if isinstance(exc, config.ConfigUnavailable):
        return "CONFIGURATION"
    if isinstance(exc, urllib.error.HTTPError) and exc.code in (400, 401, 403, 404):
        return "CONFIGURATION"
    return "TRANSIENT"  # 429 throttling, 5xx, timeouts, network


@lru_cache(maxsize=None)
def preset_cache() -> dict:
    return json.loads(CACHE_FILE.read_text(encoding="utf-8"))["bySha256"]


def cached_preset(image: bytes):
    """A hit needs the exact bytes of a shipped preset photo, so a real room can never receive a cached result."""
    return preset_cache().get(hashlib.sha256(image).hexdigest())


def analyze(client, image: bytes, model: str, prompt: dict, budget_ms: int, clock=time.monotonic):
    """Return (observation or None, modelInvocation dict, failureReason or None), like vision.invoke_chain.

    One retry, only for bad JSON. Any error that is left falls back to the preset cache.
    """
    started = clock()
    attempts, observation = [], None
    while len(attempts) < 2:
        remaining = budget_ms / 1000 - (clock() - started)
        if remaining < MIN_ATTEMPT_SEC:
            break
        t0 = clock()
        record = {"n": len(attempts) + 1, "modelId": model, "class": "OK", "latencyMs": 0, "awsRequestId": None,
                  "inputTokens": None, "outputTokens": None}
        try:
            response = client.generate(model, build_request(image, prompt), min(ATTEMPT_TIMEOUT_SEC, remaining - 1))
            usage = response.get("usageMetadata") or {}
            record["inputTokens"] = usage.get("promptTokenCount")
            record["outputTokens"] = usage.get("candidatesTokenCount")
            observation = vision.validate_observation(extract_observation(response))
        except Exception as exc:  # noqa: BLE001 - classified, the message is never kept or logged
            record["class"] = classify_error(exc)
            observation = None
        record["latencyMs"] = int((clock() - t0) * 1000)
        attempts.append(record)
        if record["class"] != "VALIDATION_ERROR":
            break
    last = attempts[-1]["class"] if attempts else "TRANSIENT"
    failure = None if observation is not None else vision.FAILURE_BY_CLASS[last]
    invocation = {"residency": "GLOBAL", "finalModelId": model if attempts else None, "attempts": attempts}
    cached = cached_preset(image) if observation is None else None
    if cached:
        observation, failure = vision.validate_observation(cached["observation"]), None
        invocation["finalModelId"] = f"cache:{cached['presetId']}"
    invocation["totalLatencyMs"] = int((clock() - started) * 1000)
    return observation, invocation, failure
