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
    return gemini.analyze(fake, image, gemini.DEFAULT_MODEL, PROMPT, 24000)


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


def test_errors_are_not_retried_and_real_photos_get_no_cache():
    fake = FakeGemini(throttled())
    seen, _, failure = run(fake)
    assert seen is None and failure == "MODEL_UNAVAILABLE" and len(fake.requests) == 1


@pytest.mark.parametrize("preset", PRESETS)
def test_each_preset_photo_falls_back_to_its_cache(preset):
    seen, inv, failure = run(FakeGemini(throttled()), photo(preset))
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
