import pytest

from bk.engine import assess, load_rules

RULES = load_rules("co-rules.2026-12-17.2")


def src(source_type, conf, location="INSIDE_ROOM", active="ACTIVE_VISIBLE", source_id="S1"):
    return {"sourceId": source_id, "sourceType": source_type, "presenceConfidence": conf, "location": location,
            "activeState": active, "evidence": ["APPLIANCE_VISIBLE"]}


def electric(source_type="ELECTRIC_ROOM_HEATER", conf=0.9, near="NO", source_id="E1"):
    return {"sourceId": source_id, "sourceType": source_type, "presenceConfidence": conf, "nearCombustibles": near}


def obs(sources=(), electrics=(), window=("NOT_OBSERVED", 0.0), fan=("NOT_OBSERVED", 0.0), vent=("NOT_OBSERVED", 0.0),
        sealing=(), size=("UNKNOWN", 0.0), exposure=(), usable=True):
    return {
        "schemaVersion": "vision.v1",
        "imageQuality": {"usable": usable, "issues": [] if usable else ["TOO_DARK"]},
        "roomType": {"value": "UNKNOWN", "confidence": 0.0},
        "roomSize": {"value": size[0], "confidence": size[1]},
        "combustionSources": list(sources), "electricHeatSources": list(electrics),
        "ventilation": {"window": {"observation": window[0], "confidence": window[1]},
                        "door": {"observation": "NOT_OBSERVED", "confidence": 0.0},
                        "ventilator": {"observation": vent[0], "confidence": vent[1]},
                        "exhaustFan": {"observation": fan[0], "confidence": fan[1]}},
        "sealingIndicators": [{"indicator": i, "confidence": c} for i, c in sealing],
        "fireExposure": list(exposure), "textPresent": False,
    }


def run(observation=None, declared=(), answers=(), room_use="SLEEPING", manual=None, profile=None, carried=None):
    return assess(observation, list(declared), list(answers), room_use, manual, profile, carried, RULES)


def answer(question_id, value, source_ref=None):
    return {"questionId": question_id, "sourceRef": source_ref, "answer": value}


def present_co_facts(assessment):
    return [f for f in assessment["facts"] if f["domain"] == "CO" and f["evidenceStatus"] in
            {"VISUAL_DETECTED", "VISUAL_POSSIBLE", "USER_DECLARED", "USER_CONFIRMED", "CARRIED_FORWARD"}]


def asked(assessment):
    return {(q["questionId"], q["sourceRef"]) for q in assessment["questions"]}


@pytest.fixture()
def rules():
    return RULES
