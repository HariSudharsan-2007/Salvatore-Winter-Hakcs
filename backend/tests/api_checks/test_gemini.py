"""Gemini provider with a fake client: JSON validation, one retry, preset cache fallback."""
import io
import json
import urllib.error
from pathlib import Path

import pytest

from bk import gemini, vision

from checks_helpers import JPEG, angithi, observation, upload

ROOT = Path(__file__).resolve().parents[3]
PROMPT = vision.load_prompt("vision-prompt.2026-12-17.1")
PRESETS = ["PRE_ANGITHI_ROOM", "PRE_GEYSER_BATHROOM", "PRE_ROOM_HEATER"]


def reply(body) -> dict:
    text = body if isinstance(body, str) else json.dumps(body)
    return {"candidates": [{"content": {"parts": [{"text": text}]}}], "usageMetadata": {"promptTokenCount": 10}}


def throttled():
    return urllib.error.HTTPError("u", 429, "x", {}, io.BytesIO())


class FakeGemini:
    def __init__(self, *script):
        self.script, self.requests = list(script), []

    def generate(self, model, body, timeout):
        self.requests.append((model, body, timeout))
        step = self.script.pop(0)
        if isinstance(step, Exception):
            raise step
        return step


def run(fake, image=JPEG):
    return gemini.analyze(fake, image, gemini.DEFAULT_MODELS, PROMPT, 24000)


def photo(preset):
    return (ROOT / "frontend" / "public" / "demo" / f"{preset}.jpg").read_bytes()


def test_good_json_is_returned():
    fake = FakeGemini(reply(observation([angithi()])))
    seen, inv, failure = run(fake)
    assert failure is None and seen["combustionSources"] and inv["residency"] == "GLOBAL"
    part = fake.requests[0][1]["contents"][0]["parts"][0]["inlineData"]
    assert part["mimeType"] == "image/jpeg" and part["data"]


@pytest.mark.parametrize("bad", ["not json", {"advice": "x"}, ""])
def test_bad_json_is_retried_once(bad):
    fake = FakeGemini(reply(bad), reply(observation()))
    seen, inv, failure = run(fake)
    assert seen and failure is None and [a["class"] for a in inv["attempts"]] == ["VALIDATION_ERROR", "OK"]
    fake = FakeGemini(reply(bad), reply(bad))
    assert run(fake)[2] == "VISION_OUTPUT_INVALID" and len(fake.requests) == 2


def unavailable(code=503):
    return urllib.error.HTTPError("u", code, "x", {}, io.BytesIO())


@pytest.mark.parametrize("error", [unavailable(), TimeoutError(), unavailable(429), unavailable(404)])
def test_next_model_is_tried_in_order(error):
    fake = FakeGemini(error, reply(observation()))
    seen, inv, failure = run(fake)
    assert seen and failure is None and [r[0] for r in fake.requests] == list(gemini.DEFAULT_MODELS[:2])
    assert inv["finalModelId"] == gemini.DEFAULT_MODELS[1] and fake.requests[0][2] <= 8


def test_rejected_key_stops_at_once():
    fake = FakeGemini(unavailable(403))
    assert run(fake)[2] == "MODEL_UNAVAILABLE" and len(fake.requests) == 1


def test_all_models_failing_gives_a_real_photo_no_cache():
    fake = FakeGemini(throttled(), TimeoutError(), unavailable())
    seen, _, failure = run(fake)
    assert seen is None and failure == "MODEL_UNAVAILABLE" and len(fake.requests) == 3


def test_thought_signature_parts_are_read_for_their_text_only():
    response = reply(observation())
    parts = response["candidates"][0]["content"]["parts"]
    parts[0]["thoughtSignature"] = "abc"
    parts.insert(0, {"thought": True, "text": "thinking"})
    parts.append({"thoughtSignature": "def"})
    assert run(FakeGemini(response))[2] is None


def test_key_name_matches_the_parameter_and_the_template_grants_it():
    template = (ROOT / "template.yaml").read_text(encoding="utf-8")
    assert gemini.KEY_PARAMETER == "vision/geminiApiKey" and "parameter/bk/${Env}/*" in template


@pytest.mark.parametrize("preset", PRESETS)
def test_each_preset_photo_falls_back_to_its_cache(preset):
    seen, inv, failure = run(FakeGemini(throttled(), throttled(), throttled()), photo(preset))
    assert failure is None and seen and inv["finalModelId"] == f"cache:{preset}"


def test_analyze_uses_gemini_by_default(app, aws, make_client):
    del aws["ssm"]["/bk/dev/vision/provider"]
    app._gemini = FakeGemini(reply(observation([angithi()])))
    client = make_client()
    created = client.post("POST /v1/checks", {"roomUse": "SLEEPING", "declaredSources": ["CHARCOAL_ANGITHI"]}, "create-key-1")
    check_id = created["json"]["checkId"]
    upload("owner1", check_id)
    out = client.call("POST /v1/checks/{checkId}/analyze", {}, path={"checkId": check_id})
    assert out["statusCode"] == 200 and out["json"]["status"] in ("COMPLETE", "NEEDS_CLARIFICATION")
    assert len(app._gemini.requests) == 1
