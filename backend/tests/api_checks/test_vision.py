"""vision.v1 schema (9.3, 9.5), the fixed request (9.2), the retry chain (9.6) and residency (6.2)."""
import json
import re
from pathlib import Path

import pytest
import yaml

from bk import config, textlib_ids, vision
from bk.vision import VisionInvalid

from checks_helpers import FakeBedrock, angithi, client_error, observation, tool_response

PRIMARY, SECONDARY = "in.anthropic.claude-haiku-4-5-20251001-v1:0", "in.anthropic.claude-sonnet-5"
ROOT = Path(__file__).resolve().parents[3]
PROMPT = vision.load_prompt("vision-prompt.2026-12-17.1")


def chain(script, budget=24000, clock=None, primary=PRIMARY, secondary=SECONDARY):
    fake = FakeBedrock(script)
    kwargs = {"clock": clock} if clock else {}
    return fake, vision.invoke_chain(fake, b"jpeg", primary, secondary, PROMPT, budget, **kwargs)


def test_valid_samples_pass_and_unknown_properties_are_rejected():
    assert vision.validate_observation(observation([angithi()]))
    vision.validate_observation(observation(usable=False, issues=["TOO_DARK"]))
    bad = observation()
    bad["advice"] = "open a window"
    with pytest.raises(VisionInvalid):
        vision.validate_observation(bad)
    nested = observation([angithi()])
    nested["combustionSources"][0]["comment"] = "x"
    with pytest.raises(VisionInvalid):
        vision.validate_observation(nested)


@pytest.mark.parametrize("mutate", [
    lambda o: o.pop("textPresent"),
    lambda o: o.update(schemaVersion="vision.v2"),
    lambda o: o["roomSize"].update(confidence=1.5),
    lambda o: o["roomSize"].update(value="HUGE"),
    lambda o: o["combustionSources"].append(angithi(sid="S9")),
    lambda o: o["combustionSources"].append({**angithi(), "sourceType": "NUCLEAR"}),
    lambda o: o["combustionSources"].extend([angithi(sid=f"S{i}") for i in range(1, 7)]),
    lambda o: o["ventilation"]["window"].update(observation="OBSERVED_RUNNING"),
    lambda o: o["imageQuality"].update(issues=["TOO_DARK", "TOO_DARK"]),
    lambda o: o["imageQuality"].update(issues=["SMELLS_BAD"]),
    lambda o: o["fireExposure"].append({"sourceRef": "S2", "exposure": "BEDDING_NEAR_HEAT", "confidence": 0.5}),
    lambda o: o.update(combustionSources=[angithi(), angithi()]),
    lambda o: o["imageQuality"].update(usable=False),
    lambda o: o["combustionSources"].__setitem__(0, {**angithi(), "evidence": []}),
])
def test_invalid_observations_are_rejected(mutate):
    sample = observation([angithi()])
    mutate(sample)
    with pytest.raises(VisionInvalid):
        vision.validate_observation(sample)


def test_extra_checks_of_9_5():
    ok = observation([angithi()])
    ok["fireExposure"].append({"sourceRef": "S1", "exposure": "BEDDING_NEAR_HEAT", "confidence": 0.5})
    assert vision.validate_observation(ok)
    with pytest.raises(VisionInvalid):
        vision.validate_observation("not a dict")
    one = {"output": {"message": {"content": [{"text": "hello"}]}}}
    with pytest.raises(VisionInvalid):
        vision.extract_tool_input(one)
    two = tool_response(observation())
    two["output"]["message"]["content"] *= 2
    with pytest.raises(VisionInvalid):
        vision.extract_tool_input(two)
    wrong = tool_response(observation())
    wrong["output"]["message"]["content"][0]["toolUse"]["name"] = "other_tool"
    with pytest.raises(VisionInvalid):
        vision.extract_tool_input(wrong)


def test_request_follows_9_2_and_carries_no_user_text():
    request = vision.build_request(PRIMARY, b"IMG", PROMPT)
    assert request["modelId"] == PRIMARY
    assert request["inferenceConfig"] == {"maxTokens": 1500, "temperature": 0}
    tools = request["toolConfig"]["tools"]
    assert len(tools) == 1 and tools[0]["toolSpec"]["name"] == "report_observations"
    assert tools[0]["toolSpec"]["inputSchema"]["json"] == vision.schema()
    assert request["toolConfig"]["toolChoice"] == {"tool": {"name": "report_observations"}}
    content = request["messages"][0]["content"]
    assert len(request["messages"]) == 1 and content[0] == {"image": {"format": "jpeg", "source": {"bytes": b"IMG"}}}
    assert content[1] == {"text": PROMPT["USER"]} and len(content) == 2
    assert request["system"] == [{"text": PROMPT["SYSTEM"]}]


def test_prompt_file_is_observation_only_and_versioned():
    text = (ROOT / "backend/layers/shared/python/bk/engine/prompts/vision-prompt.2026-12-17.1.txt").read_text()
    assert set(PROMPT) == {"SYSTEM", "USER", "TOOL_DESCRIPTION"} and all(PROMPT.values())
    sent = " ".join(PROMPT.values()).lower()
    for word in ("safe", "unsafe", "dangerous", "hazard", "recommend", "should", "ppm", "risk level"):
        assert not re.search(rf"\b{word}\b", sent.replace("do not judge risk, danger or safety", "")), word
    assert "{" not in sent and "}" not in sent  # no placeholders: nothing is interpolated
    for version in ("vision-prompt.2099-01-01.1", "../etc/passwd", ""):
        with pytest.raises(vision.PromptUnavailable):
            vision.load_prompt(version)
    assert text.startswith("# vision-prompt.2026-12-17.1")


def test_a1_ok():
    fake, (obs, inv, failure) = chain([tool_response(observation([angithi()]))])
    assert failure is None and obs["combustionSources"][0]["sourceId"] == "S1"
    assert [c["modelId"] for c in fake.calls] == [PRIMARY]
    assert inv["residency"] == "IN" and inv["finalModelId"] == PRIMARY and inv["attempts"][0]["class"] == "OK"
    assert inv["attempts"][0]["awsRequestId"] == "req-1" and inv["attempts"][0]["inputTokens"] == 100


def test_validation_error_retries_primary_then_secondary():
    bad = tool_response({"nonsense": True})
    fake, (obs, inv, failure) = chain([bad, bad, tool_response(observation())])
    assert failure is None and [c["modelId"] for c in fake.calls] == [PRIMARY, PRIMARY, SECONDARY]
    assert [a["class"] for a in inv["attempts"]] == ["VALIDATION_ERROR", "VALIDATION_ERROR", "OK"]
    fake, (obs, inv, failure) = chain([bad, tool_response(observation())])  # repaired on the second try
    assert failure is None and [c["modelId"] for c in fake.calls] == [PRIMARY, PRIMARY]
    fake, (obs, inv, failure) = chain([bad, bad, bad])
    assert obs is None and failure == "VISION_OUTPUT_INVALID" and len(fake.calls) == 3


@pytest.mark.parametrize("code,klass", [
    ("ThrottlingException", "TRANSIENT"), ("ServiceUnavailableException", "TRANSIENT"),
    ("InternalServerException", "TRANSIENT"), ("ModelTimeoutException", "TRANSIENT"),
    ("ModelNotReadyException", "TRANSIENT"), ("ServiceQuotaExceededException", "TRANSIENT"),
    ("AccessDeniedException", "CONFIGURATION"), ("ResourceNotFoundException", "CONFIGURATION"),
])
def test_transient_and_configuration_go_to_the_secondary(code, klass):
    fake, (obs, inv, failure) = chain([client_error(code), tool_response(observation())])
    assert failure is None and [c["modelId"] for c in fake.calls] == [PRIMARY, SECONDARY]
    assert inv["attempts"][0]["class"] == klass and inv["finalModelId"] == SECONDARY
    fake, (obs, inv, failure) = chain([client_error(code), client_error(code)])
    assert obs is None and failure == "MODEL_UNAVAILABLE" and len(fake.calls) == 2


def test_validation_exception_is_configuration_or_input_rejected():
    fake, (_, inv, failure) = chain([client_error("ValidationException", "The provided model identifier is invalid"),
                                     tool_response(observation())])
    assert failure is None and inv["attempts"][0]["class"] == "CONFIGURATION"
    fake, (obs, inv, failure) = chain([client_error("ValidationException", "Could not process image")])
    assert obs is None and failure == "PHOTO_REJECTED_BY_MODEL" and len(fake.calls) == 1


def test_timeouts_are_transient():
    class ReadTimeoutError(Exception):
        pass
    fake, (_, inv, failure) = chain([ReadTimeoutError("x"), tool_response(observation())])
    assert failure is None and inv["attempts"][0]["class"] == "TRANSIENT"


def test_time_budget_stops_the_chain():
    ticks = iter([0.0, 0.0, 0.5, 20.0, 20.0, 20.0, 20.0, 20.0, 20.0])  # 20 s gone after attempt 1
    fake, (obs, inv, failure) = chain([client_error("ThrottlingException"), tool_response(observation())],
                                      clock=lambda: next(ticks))
    assert obs is None and failure == "MODEL_UNAVAILABLE" and len(fake.calls) == 1  # < 9 s of 24 s left
    fake, (obs, inv, failure) = chain([tool_response(observation())], budget=5000)
    assert fake.calls == [] and failure == "MODEL_UNAVAILABLE" and inv["attempts"] == []


def test_non_in_model_ids_are_refused_by_config(aws):
    for bad in ("anthropic.claude-haiku-4-5", "us.anthropic.claude-haiku-4-5-20251001-v1:0",
                "global.anthropic.claude-sonnet-5", "amazon.nova-pro-v1:0"):
        aws["ssm"]["/bk/dev/model/primary"] = bad
        with pytest.raises(config.ConfigInvalid):
            config.model_ids()
    aws["ssm"]["/bk/dev/model/primary"] = PRIMARY
    aws["ssm"]["/bk/dev/model/residencyPolicy"] = "GLOBAL"
    with pytest.raises(config.ConfigInvalid):
        config.model_ids()


class CfnLoader(yaml.SafeLoader):
    pass


CfnLoader.add_multi_constructor("!", lambda loader, suffix, node: (
    loader.construct_scalar(node) if isinstance(node, yaml.ScalarNode) else
    loader.construct_sequence(node) if isinstance(node, yaml.SequenceNode) else loader.construct_mapping(node)))


def test_template_grants_bedrock_only_on_in_profiles():
    """IAM fails closed (6.2 step 2): the policy names no other profile, and both parameters must be `in.` ids."""
    template = yaml.load((ROOT / "template.yaml").read_text(), Loader=CfnLoader)
    params = template["Parameters"]
    assert params["ModelPrimary"]["AllowedPattern"] == r"^in\..+" and params["ModelSecondary"]["AllowedPattern"] == r"^in\..+"
    statements = template["Resources"]["ApiChecksRole"]["Properties"]["Policies"][0]["PolicyDocument"]["Statement"]
    bedrock = [s for s in statements if any(a.startswith("bedrock:") for a in (s["Action"] if isinstance(s["Action"], list) else [s["Action"]]))]
    assert len(bedrock) == 2
    flat = json.dumps(bedrock)
    assert "inference-profile/${ModelPrimary}" in flat and "inference-profile/${ModelSecondary}" in flat
    assert "inference-profile/*" not in flat and '"*"' not in flat and "global" not in flat and "us." not in flat
    assert "arn:aws:bedrock:ap-south-1::foundation-model" in flat and "arn:aws:bedrock:ap-south-2::foundation-model" in flat
    assert "bedrock:InferenceProfileArn" in flat
    assert not any(a.startswith("bedrock:") for r, v in template["Resources"].items() if r != "ApiChecksRole"
                   for a in re.findall(r"bedrock:[A-Za-z*]+", json.dumps(v)))
    kms = next(s for s in statements if s.get("Sid") == "Key")
    assert sorted(kms["Action"]) == ["kms:Decrypt", "kms:Encrypt", "kms:GenerateDataKey"] and kms["Resource"] == "KmsKey.Arn"


def test_retake_texts_exist_and_are_marked_for_review():
    en = json.loads((ROOT / "frontend/textlib/en.json").read_text(encoding="utf-8"))
    hi = json.loads((ROOT / "frontend/textlib/hi.json").read_text(encoding="utf-8"))
    assert [i.replace("TXT_RETAKE_", "") for i in textlib_ids.RETAKE_IDS] == textlib_ids.IMAGE_ISSUES
    for text_id in textlib_ids.RETAKE_IDS:
        assert en[text_id].startswith("[NEEDS-REVIEW] ") and hi[text_id] == "[HI-TODO] " + en[text_id]
        assert not re.search(r"\b(safe|ppm|fixed|guaranteed)\b", en[text_id], re.I)
