"""Rule file, answer handling, normalisation and safety properties beyond E1 to E24."""
import json

import pytest

from bk import textlib_ids
from bk.engine import AnswerNotExpected, EngineInputError, UnknownRulesVersion, compare, load_rules
from bk.engine.core import LEVEL_RANK
from bk.engine.ruleset import RULES_DIR

from factories import answer, asked, electric, obs, run, src


def test_rule_file_is_complete_and_matches_blueprint():
    rules = load_rules("co-rules.2026-12-17.2")
    assert rules["rulesStatus"] == "PROVISIONAL"
    assert {k: v["points"] for k, v in rules["scoredRules"].items()} == {
        "CO-R1": 50, "CO-R2": 45, "CO-R3": 45, "CO-R4": 35, "CO-R5": 15, "CO-R6": 15, "CO-R7": 10, "CO-R8": 5}
    assert {k: v["points"] for k, v in rules["mitigations"].items()} == {"CO-M1": -15, "CO-M2": -10}
    assert (rules["levels"]["highAt"], rules["levels"]["moderateAt"]) == (60, 30)
    assert rules["vision"]["detectThreshold"] == 0.70 and rules["vision"]["possibleThreshold"] == 0.40
    assert rules["disclaimerIds"] == textlib_ids.DISCLAIMER_IDS
    every_action = {a for r in list(rules["criticalRules"].values()) + list(rules["scoredRules"].values())
                    + list(rules["fireRules"].values()) for a in r["actions"]}
    every_action |= {rules["actionOrder"]["first"], rules["actionOrder"]["last"], rules["actionOrder"]["retakeIfMisidentified"]}
    assert every_action <= set(textlib_ids.ACTION_IDS)
    assert [p.name for p in RULES_DIR.glob("co-rules.*.json")] == ["co-rules.2026-12-17.2.json"]
    with pytest.raises(UnknownRulesVersion):
        load_rules("co-rules.2099-01-01.1")
    with pytest.raises(UnknownRulesVersion):
        load_rules("../ruleset")


def test_every_assessment_carries_the_four_disclaimers_and_provisional_status():
    for a in (run(obs()), run(None), run(obs([src("GAS_HEATER", 0.9)]))):
        assert a["disclaimerIds"] == textlib_ids.DISCLAIMER_IDS and a["rulesStatus"] == "PROVISIONAL"
        assert a["rulesVersion"] == "co-rules.2026-12-17.2"


def test_critical_cannot_be_lowered_by_mitigation_or_unsure_answers():
    base = obs([src("CHARCOAL_ANGITHI", 0.9)], window=("OBSERVED_OPEN", 0.99), fan=("OBSERVED_RUNNING", 0.99))
    a = run(base)
    assert a["coLevel"] == "CRITICAL" and "CO-M1" not in a["firedRules"] and "CO-M2" not in a["firedRules"]
    for value in ("UNSURE", "YES"):
        b = run(obs([src("CHARCOAL_ANGITHI", 0.55)]), answers=[answer("Q_SOURCE_PRESENT", value, "S1")])
        assert b["coLevel"] == "CRITICAL"


def test_detected_source_is_never_questioned_or_removable_by_answer():
    a = run(obs([src("CHARCOAL_ANGITHI", 0.9)]))
    assert ("Q_SOURCE_PRESENT", "S1") not in asked(a)
    with pytest.raises(AnswerNotExpected):
        run(obs([src("CHARCOAL_ANGITHI", 0.9)]), answers=[answer("Q_SOURCE_PRESENT", "NO", "S1")])


def test_answers_for_unasked_questions_are_rejected():
    with pytest.raises(AnswerNotExpected):
        run(obs(), answers=[answer("Q_WINDOW_OPEN_TONIGHT", "YES")])
    with pytest.raises(AnswerNotExpected):
        run(obs([src("CHARCOAL_ANGITHI", 0.55)]), answers=[answer("Q_SOURCE_PRESENT", "NO", "S9")])


def test_invalid_input_is_rejected():
    with pytest.raises(EngineInputError):
        run(obs(), declared=["NONE", "GAS_HEATER"])
    with pytest.raises(EngineInputError):
        run(obs(), declared=["MICROWAVE"])
    with pytest.raises(EngineInputError):
        run(obs(), room_use="KITCHEN")
    with pytest.raises(EngineInputError):
        run(obs([src("CHARCOAL_ANGITHI", 0.55)]), answers=[answer("Q_SOURCE_PRESENT", "MAYBE", "S1")])
    with pytest.raises(EngineInputError):
        run(obs([src("CHARCOAL_ANGITHI", 0.55)]), answers=[answer("Q_SOURCE_PRESENT", "YES", "S1"),
                                                           answer("Q_SOURCE_PRESENT", "NO", "S1")])


def test_declared_none_does_not_remove_vision_sources():
    a = run(obs([src("CHARCOAL_ANGITHI", 0.9)]), declared=["NONE"])
    assert a["coLevel"] == "CRITICAL"


def test_declaration_merges_into_vision_fact_and_confirms_it():
    a = run(obs([src("CHARCOAL_ANGITHI", 0.55)]), declared=["CHARCOAL_ANGITHI"])
    facts = [f for f in a["facts"] if f["domain"] == "CO"]
    assert len(facts) == 1 and facts[0]["evidenceStatus"] == "USER_CONFIRMED" and facts[0]["factId"] == "S1"
    assert ("Q_SOURCE_PRESENT", "S1") not in asked(a)


def test_unknown_location_and_activity_count_as_inside_and_active():
    a = run(obs([src("CHARCOAL_ANGITHI", 0.9, location="UNKNOWN", active="UNKNOWN")]))
    assert a["coLevel"] == "CRITICAL"
    assert ("Q_SOURCE_LOCATION", "S1") in asked(a) and ("Q_SOURCE_USE_TONIGHT", "S1") in asked(a)


def test_location_answer_outside_removes_the_hazard():
    a = run(obs([src("CHARCOAL_ANGITHI", 0.9, location="UNKNOWN")]), answers=[answer("Q_SOURCE_LOCATION", "NO", "S1")])
    assert a["coLevel"] == "LOWER_OBSERVED"


def test_window_question_and_answer():
    base = obs([src("GAS_HEATER", 0.9)])
    a = run(base, room_use="OTHER")
    assert ("Q_WINDOW_OPEN_TONIGHT", None) in asked(a)
    b = run(base, room_use="OTHER", answers=[answer("Q_WINDOW_OPEN_TONIGHT", "YES")])
    assert "CO-M1" in b["firedRules"] and "CO-R5" not in b["firedRules"]


def test_contradictions_make_window_and_ventilator_unknown():
    a = run(obs([src("GAS_HEATER", 0.9)], window=("OBSERVED_OPEN", 0.9), sealing=[("TAPED_WINDOW", 0.8)]))
    assert "CO-M1" not in a["firedRules"] and "CO-R5" in a["firedRules"] and "CO-R6" in a["firedRules"]
    b = run(obs([src("GAS_GEYSER", 0.9)], vent=("OBSERVED_OPEN", 0.9), sealing=[("BLOCKED_VENTILATOR", 0.8)]),
            room_use="BATHING")
    assert "CO-C3" in b["firedRules"]


def test_blocked_ventilator_counts_as_no_and_sealing_threshold():
    a = run(obs([src("GAS_HEATER", 0.9)], sealing=[("CLOTH_UNDER_DOOR", 0.45)], window=("OBSERVED_CLOSED", 0.5)))
    assert "CO-C2" in a["firedRules"] and "ACT_REMOVE_SEALING" in a["actionIds"]  # sealing >= 0.40
    b = run(obs([src("GAS_HEATER", 0.9)], sealing=[("CLOTH_UNDER_DOOR", 0.30)], window=("OBSERVED_CLOSED", 0.5)))
    assert "CO-C2" not in b["firedRules"]  # window confidence below 0.70 stays UNKNOWN


def test_manual_facts_are_mapped_with_unsure_as_unknown():
    a = run(None, declared=["GAS_HEATER"], manual={"windowOpenTonight": "NO", "sealing": "UNSURE", "roomSize": "UNSURE"})
    assert a["coLevel"] == "CRITICAL" and "CO-C2" in a["firedRules"]
    b = run(None, declared=["GAS_HEATER"], manual={"windowOpenTonight": "YES", "sealing": "NO", "roomSize": "LARGE"})
    assert b["coLevel"] == "MODERATE"
    only_manual = run(None, manual={"windowOpenTonight": "YES", "sealing": "NO", "roomSize": "LARGE"})
    assert only_manual["coLevel"] == "LOWER_OBSERVED"


def test_question_limit_and_order():
    sources = [src("GAS_STOVE", 0.5, source_id="S1"), src("CHARCOAL_ANGITHI", 0.5, source_id="S2"),
               src("GAS_HEATER", 0.5, source_id="S3"), src("WOOD_FIRE", 0.5, source_id="S4")]
    a = run(obs(sources))
    assert len(a["questions"]) == 3
    assert [q["sourceRef"] for q in a["questions"]] == ["S2", "S4", "S3"]  # solid fuel first, then heaters
    assert a["questions"][0]["textId"] == "TXT_Q_SOURCE_PRESENT_CHARCOAL_ANGITHI"
    assert all(q["options"] == ["YES", "NO", "UNSURE"] for q in a["questions"])


def test_after_fix_questions_come_first():
    parent = run(obs([src("CHARCOAL_ANGITHI", 0.9)]))
    child = run(obs([src("GAS_HEATER", 0.5, source_id="S1")]), carried=[f for f in parent["facts"] if f["domain"] == "CO"])
    assert child["questions"][0]["questionId"] == "Q_SOURCE_REMOVED"
    assert child["questions"][0]["textId"] == "TXT_Q_SOURCE_REMOVED_CHARCOAL_ANGITHI"


def test_carried_declared_type_is_merged_not_carried():
    parent = run(obs([src("CHARCOAL_ANGITHI", 0.9)]))
    child = run(obs(), declared=["CHARCOAL_ANGITHI"], carried=[f for f in parent["facts"] if f["domain"] == "CO"])
    assert not [f for f in child["facts"] if f["origin"] == "CARRIED"]
    assert child["coLevel"] == "CRITICAL"


def test_actions_order_and_dedupe():
    a = run(obs([src("CHARCOAL_ANGITHI", 0.9), src("GAS_HEATER", 0.9, source_id="S2")], window=("OBSERVED_CLOSED", 0.9)))
    ids = a["actionIds"]
    assert ids[0] == "ACT_SYMPTOMS_LEAVE_CALL_112" and ids[-1] == "ACT_GET_CO_ALARM"
    assert len(ids) == len(set(ids)) and "ACT_RETAKE_IF_MISIDENTIFIED" in ids
    assert ids.index("ACT_RETAKE_IF_MISIDENTIFIED") == len(ids) - 2
    declared = run(None, declared=["CHARCOAL_ANGITHI"])
    assert "ACT_RETAKE_IF_MISIDENTIFIED" not in declared["actionIds"]
    assert run(obs())["actionIds"] == ["ACT_GET_CO_ALARM"]


def test_remove_sealing_action_only_when_sealing_seen_in_c2():
    a = run(obs([src("GAS_HEATER", 0.9)], window=("OBSERVED_CLOSED", 0.9)))
    assert "CO-C2" in a["firedRules"] and "ACT_REMOVE_SEALING" not in a["actionIds"]


def test_fire_rules():
    a = run(obs(electrics=[electric(near="UNKNOWN")]))
    assert a["fireLevel"] == "ADVISORY" and a["firedRules"] == ["FI-R2"]
    b = run(obs(electrics=[electric("ELECTRIC_GEYSER", near="YES")]))
    assert b["fireLevel"] == "NONE_OBSERVED"  # an electric geyser is recorded only
    c = run(obs([src("CHARCOAL_ANGITHI", 0.9)], exposure=[{"sourceRef": "S1", "exposure": "BEDDING_NEAR_HEAT",
                                                           "confidence": 0.5}]))
    assert c["fireLevel"] == "HIGH"
    d = run(None, declared=["ELECTRIC_ROOM_HEATER"])
    assert d["fireLevel"] == "ADVISORY" and d["coLevel"] == "LOWER_OBSERVED"


def test_score_is_clamped_and_reported_for_critical():
    a = run(obs([src("CHARCOAL_ANGITHI", 0.9), src("GAS_HEATER", 0.9, source_id="S2"),
                 src("GAS_STOVE", 0.9, source_id="S3")], window=("OBSERVED_CLOSED", 0.9),
                sealing=[("CLOTH_UNDER_DOOR", 0.9)]), profile={"sizeClass": "SMALL", "occupants": 5})
    assert a["coScore"] == 100 and a["coLevel"] == "CRITICAL"


def test_inputs_are_not_mutated():
    import copy
    o = obs([src("CHARCOAL_ANGITHI", 0.55)])
    before = copy.deepcopy(o)
    answers = [answer("Q_SOURCE_PRESENT", "NO", "S1")]
    run(o, answers=answers)
    assert o == before and answers == [answer("Q_SOURCE_PRESENT", "NO", "S1")]


def test_assessment_is_json_serialisable_and_deterministic():
    a = run(obs([src("GAS_HEATER", 0.9)]))
    assert json.loads(json.dumps(a)) == a == run(obs([src("GAS_HEATER", 0.9)]))
    assert list(a)[:6] == ["rulesVersion", "rulesStatus", "coLevel", "fireLevel", "coScore", "provisional"]


def test_compare_not_comparable_and_higher_same():
    inc, crit = run(None), run(obs([src("CHARCOAL_ANGITHI", 0.9)]))
    assert compare(inc, crit)["headlineTextId"] == "TXT_CMP_NOT_COMPARABLE"
    assert compare(crit, inc)["levelChange"] == "NOT_COMPARABLE"
    low = run(obs())
    mod = run(obs([src("GAS_HEATER", 0.9)], window=("OBSERVED_OPEN", 0.9), size=("LARGE", 0.9)))
    assert compare(low, mod)["headlineTextId"] == "TXT_CMP_HIGHER" and compare(low, mod)["newRuleIds"]
    assert compare(mod, mod)["headlineTextId"] == "TXT_CMP_SAME" and compare(mod, mod)["remainingRuleIds"] == mod["firedRules"]
    assert LEVEL_RANK["CRITICAL"] > LEVEL_RANK["HIGH"] > LEVEL_RANK["MODERATE"] > LEVEL_RANK["LOWER_OBSERVED"]
