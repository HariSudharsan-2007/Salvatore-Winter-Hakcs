"""Vision step (blueprint 9): fixed prompt, forced tool call, validation (9.5) and the retry chain (9.6).

The model only reports observable facts. Nothing in this module reads or logs model text: the only model output
used is the tool input after it has passed the vision.v1 schema.
"""
import json
import re
import time
from functools import lru_cache
from pathlib import Path

from botocore.exceptions import ClientError
from jsonschema import Draft202012Validator

ENGINE_DIR = Path(__file__).resolve().parent / "engine"
TOOL_NAME = "report_observations"
MIN_ATTEMPT_MS = 9000  # an attempt starts only if at least 9 s of the budget remain (9.6)
TRANSIENT_CODES = {"ThrottlingException", "ServiceUnavailableException", "InternalServerException",
                   "ModelTimeoutException", "ModelNotReadyException", "ServiceQuotaExceededException"}
CONFIGURATION_CODES = {"AccessDeniedException", "ResourceNotFoundException"}
TRANSIENT_CLIENT_ERRORS = ("ReadTimeoutError", "ConnectTimeoutError", "EndpointConnectionError", "ConnectionClosedError")
UNKNOWN_PROMPT = "UNKNOWN_PROMPT_VERSION"


class VisionInvalid(Exception):
    """The tool input failed the checks of 9.5."""


class PromptUnavailable(Exception):
    pass


@lru_cache(maxsize=None)
def schema() -> dict:
    return json.loads((ENGINE_DIR / "schemas" / "vision.v1.json").read_text(encoding="utf-8"))


@lru_cache(maxsize=None)
def _validator():
    return Draft202012Validator(schema())


@lru_cache(maxsize=None)
def load_prompt(version: str) -> dict:
    if not re.fullmatch(r"vision-prompt\.[0-9]{4}-[0-9]{2}-[0-9]{2}\.[0-9]+", version or ""):
        raise PromptUnavailable(UNKNOWN_PROMPT)
    path = ENGINE_DIR / "prompts" / f"{version}.txt"
    if not path.is_file():
        raise PromptUnavailable(UNKNOWN_PROMPT)
    sections, current = {}, None
    for line in path.read_text(encoding="utf-8").splitlines():
        marker = re.fullmatch(r"\[(SYSTEM|USER|TOOL_DESCRIPTION)\]", line.strip())
        if marker:
            current = marker.group(1)
            sections[current] = []
        elif current:
            sections[current].append(line)
    if set(sections) != {"SYSTEM", "USER", "TOOL_DESCRIPTION"}:
        raise PromptUnavailable(UNKNOWN_PROMPT)
    return {k: "\n".join(v).strip() for k, v in sections.items()}


def validate_observation(observation) -> dict:
    """9.5 checks 2 to 5 (check 1, one toolUse block, is made when the response is read)."""
    if not isinstance(observation, dict) or list(_validator().iter_errors(observation)):
        raise VisionInvalid("schema")
    for key in ("combustionSources", "electricHeatSources"):
        ids = [item["sourceId"] for item in observation[key]]
        if len(ids) != len(set(ids)):
            raise VisionInvalid("duplicate sourceId")
    known = {item["sourceId"] for key in ("combustionSources", "electricHeatSources") for item in observation[key]}
    if any(e["sourceRef"] not in known for e in observation["fireExposure"]):
        raise VisionInvalid("fireExposure sourceRef")
    quality = observation["imageQuality"]
    if not quality["usable"] and not quality["issues"]:
        raise VisionInvalid("usable false without issues")
    return observation


def extract_tool_input(response: dict) -> dict:
    blocks = [b["toolUse"] for b in (response.get("output", {}).get("message", {}).get("content") or []) if "toolUse" in b]
    if len(blocks) != 1 or blocks[0].get("name") != TOOL_NAME:
        raise VisionInvalid("toolUse")
    return blocks[0].get("input")


def build_request(model_id: str, image: bytes, prompt: dict) -> dict:
    """Converse parameters of 9.2. No user-supplied text is ever included."""
    return {
        "modelId": model_id,
        "system": [{"text": prompt["SYSTEM"]}],
        "messages": [{"role": "user", "content": [
            {"image": {"format": "jpeg", "source": {"bytes": image}}},
            {"text": prompt["USER"]},
        ]}],
        "toolConfig": {
            "tools": [{"toolSpec": {"name": TOOL_NAME, "description": prompt["TOOL_DESCRIPTION"],
                                    "inputSchema": {"json": schema()}}}],
            "toolChoice": {"tool": {"name": TOOL_NAME}},
        },
        "inferenceConfig": {"maxTokens": 1500, "temperature": 0},
    }


def classify_error(exc: Exception) -> str:
    if isinstance(exc, VisionInvalid):
        return "VALIDATION_ERROR"
    if isinstance(exc, ClientError):
        code = exc.response.get("Error", {}).get("Code", "")
        if code in TRANSIENT_CODES:
            return "TRANSIENT"
        if code in CONFIGURATION_CODES:
            return "CONFIGURATION"
        if code == "ValidationException":
            message = exc.response.get("Error", {}).get("Message", "").lower()
            return "CONFIGURATION" if ("model" in message or "profile" in message) else "INPUT_REJECTED"
        return "TRANSIENT"
    if type(exc).__name__ in TRANSIENT_CLIENT_ERRORS:
        return "TRANSIENT"
    return "TRANSIENT"


FAILURE_BY_CLASS = {"TRANSIENT": "MODEL_UNAVAILABLE", "CONFIGURATION": "MODEL_UNAVAILABLE",
                    "VALIDATION_ERROR": "VISION_OUTPUT_INVALID", "INPUT_REJECTED": "PHOTO_REJECTED_BY_MODEL"}


def _next_model(attempts, primary, secondary):
    """Attempt table of 9.6; returns the model id of the next attempt or None."""
    classes = [a["class"] for a in attempts]
    if not attempts:
        return primary
    if "OK" in classes or "INPUT_REJECTED" in classes:
        return None
    if len(attempts) == 1:
        return primary if classes[0] == "VALIDATION_ERROR" else secondary
    if len(attempts) == 2 and classes[0] == "VALIDATION_ERROR":
        return secondary
    return None


def invoke_chain(client, image: bytes, primary: str, secondary: str, prompt: dict, budget_ms: int, clock=time.monotonic):
    """Run the model chain. Returns (observation or None, modelInvocation dict, failureReason or None)."""
    started = clock()
    attempts, observation = [], None
    while True:
        model_id = _next_model(attempts, primary, secondary)
        remaining = budget_ms - (clock() - started) * 1000
        if model_id is None or remaining < MIN_ATTEMPT_MS:
            break
        t0 = clock()
        record = {"n": len(attempts) + 1, "modelId": model_id, "class": "OK", "latencyMs": 0, "awsRequestId": None,
                  "inputTokens": None, "outputTokens": None}
        try:
            response = client.converse(**build_request(model_id, image, prompt))
            meta = response.get("ResponseMetadata", {})
            record["awsRequestId"] = meta.get("RequestId")
            usage = response.get("usage") or {}
            record["inputTokens"], record["outputTokens"] = usage.get("inputTokens"), usage.get("outputTokens")
            observation = validate_observation(extract_tool_input(response))
        except Exception as exc:  # noqa: BLE001 - classified, the message is never kept or logged
            record["class"] = classify_error(exc)
            if isinstance(exc, ClientError):
                record["awsRequestId"] = exc.response.get("ResponseMetadata", {}).get("RequestId")
            observation = None
        record["latencyMs"] = int((clock() - t0) * 1000)
        attempts.append(record)
    invocation = {"residency": "IN", "schemaVersion": "vision.v1", "finalModelId": attempts[-1]["modelId"] if attempts else None,
                  "attempts": attempts, "totalLatencyMs": int((clock() - started) * 1000)}
    if observation is not None:
        return observation, invocation, None
    last = attempts[-1]["class"] if attempts else "TRANSIENT"
    return None, invocation, FAILURE_BY_CLASS[last]
