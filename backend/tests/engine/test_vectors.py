"""Acceptance vectors E1 to E24 (blueprint 10.9)."""
import pytest

from bk.engine import compare

from factories import answer, asked, electric, obs, present_co_facts, run, src

WIN_OPEN = ("OBSERVED_OPEN", 0.9)
WIN_CLOSED = ("OBSERVED_CLOSED", 0.9)


def check(a, level, fired=(), fire=None, provisional=None):
    assert a["coLevel"] == level
    for rule in fired:
        assert rule in a["firedRules"], (rule, a["firedRules"])
    if fire:
        assert a["fireLevel"] == fire
    if provisional is not None:
        assert a["provisional"] is provisional


def e2():
    return run(obs([src("CHARCOAL_ANGITHI", 0.9, active="INACTIVE_VISIBLE")]))


def e8_obs():
    return obs([src("GAS_HEATER", 0.9)], window=WIN_OPEN, size=("LARGE", 0.9))


def test_e1_open_window_cannot_downgrade():
    a = run(obs([src("CHARCOAL_ANGITHI", 0.9)], window=WIN_OPEN))
    check(a, "CRITICAL", ["CO-C1", "CO-R1"])
    assert a["actionIds"][0] == "ACT_SYMPTOMS_LEAVE_CALL_112"


def test_e2_inactive_angithi_is_high_and_asks():
    a = e2()
    check(a, "HIGH", ["CO-R1", "CO-R5", "CO-R7", "CO-F2"], provisional=True)
    assert a["coScore"] == 75
    assert ("Q_SOURCE_USE_TONIGHT", "S1") in asked(a)
    assert "CO-C1" not in a["firedRules"]


def test_e3_answer_yes_is_critical():
    a = run(obs([src("CHARCOAL_ANGITHI", 0.9, active="INACTIVE_VISIBLE")]),
            answers=[answer("Q_SOURCE_USE_TONIGHT", "YES", "S1")])
    check(a, "CRITICAL", ["CO-C1"], provisional=False)
    assert a["questions"] == []


def test_e4_unsure_counts_as_active():
    a = run(obs([src("CHARCOAL_ANGITHI", 0.9, active="INACTIVE_VISIBLE")]),
            answers=[answer("Q_SOURCE_USE_TONIGHT", "UNSURE", "S1")])
    check(a, "CRITICAL", ["CO-C1"])


def test_e5_possible_source_is_critical_at_once_and_asks():
    a = run(obs([src("CHARCOAL_ANGITHI", 0.55)]))
    check(a, "CRITICAL", ["CO-C1"], provisional=True)
    assert ("Q_SOURCE_PRESENT", "S1") in asked(a)


def test_e6_denied_source_drops_to_lower_observed():
    a = run(obs([src("CHARCOAL_ANGITHI", 0.55)]), answers=[answer("Q_SOURCE_PRESENT", "NO", "S1")])
    check(a, "LOWER_OBSERVED")
    assert a["firedRules"] == [] and "TXT_NOTE_NO_SOURCE_VISIBLE" in a["noteIds"]


def test_e7_gas_heater_closed_window_critical():
    check(run(obs([src("GAS_HEATER", 0.9)], window=WIN_CLOSED)), "CRITICAL", ["CO-C2"])


def test_e8_open_window_large_room_moderate():
    a = run(e8_obs())
    check(a, "MODERATE", ["CO-R2", "CO-M1", "CO-F1"])
    assert a["coScore"] == 30 and "CO-C2" not in a["firedRules"]


def test_e9_geyser_without_ventilation_critical():
    check(run(obs([src("GAS_GEYSER", 0.9)]), room_use="BATHING"), "CRITICAL", ["CO-C3"])


def test_e10_exhaust_running_is_high_not_critical():
    a = run(obs([src("GAS_GEYSER", 0.9)], fan=("OBSERVED_RUNNING", 0.9)), room_use="BATHING")
    check(a, "HIGH", ["CO-R3", "CO-R5", "CO-R7", "CO-M2"])
    assert a["coScore"] == 60 and "CO-C3" not in a["firedRules"]


def test_e11_electric_heater_near_bedding():
    a = run(obs(electrics=[electric(near="YES")]))
    check(a, "LOWER_OBSERVED", ["FI-R1"], fire="HIGH")
    assert "ACT_HEATER_CLEARANCE" in a["actionIds"]


def test_e12_unusable_image_no_declaration_inconclusive():
    a = run(obs(usable=False))
    check(a, "INCONCLUSIVE")
    assert a["noteIds"] == ["TXT_NOTE_INCONCLUSIVE"] and a["actionIds"] == [] and a["coScore"] == 0
    assert run(None)["coLevel"] == "INCONCLUSIVE"


def test_e13_declaration_alone_is_critical():
    a = run(obs(usable=False), declared=["CHARCOAL_ANGITHI"])
    check(a, "CRITICAL", ["CO-C1"])
    assert present_co_facts(a)[0]["evidenceStatus"] == "USER_DECLARED"


def test_e14_weak_source_asks_but_is_lower_observed():
    a = run(obs([src("CHARCOAL_ANGITHI", 0.30)]))
    check(a, "LOWER_OBSERVED", provisional=True)
    assert ("Q_SOURCE_PRESENT", "S1") in asked(a) and a["firedRules"] == []


def test_e15_profile_size_and_occupants():
    a = run(e8_obs(), profile={"sizeClass": "LARGE", "occupants": 4})
    check(a, "MODERATE", ["CO-R2", "CO-R8", "CO-M1", "CO-F1"])
    assert a["coScore"] == 35 and "TXT_NOTE_SEVERAL_SLEEPERS" in a["noteIds"]


def test_e16_profile_size_overrides_vision():
    a = run(obs([src("GAS_HEATER", 0.9)], window=WIN_OPEN, size=("SMALL", 0.9)), profile={"sizeClass": "LARGE"})
    check(a, "MODERATE", ["CO-R2", "CO-M1", "CO-F1"])
    assert "CO-R7" not in a["firedRules"] and a["coScore"] == 30


def test_e17_unknown_occupants_never_fire_r8():
    a = run(e8_obs(), profile={"sizeClass": "LARGE", "occupants": None})
    check(a, "MODERATE", ["CO-R2", "CO-M1", "CO-F1"])
    assert "CO-R8" not in a["firedRules"]


def test_e18_occupants_need_a_co_source():
    a = run(obs(electrics=[electric(near="NO")]), profile={"sizeClass": "SMALL", "occupants": 6})
    check(a, "LOWER_OBSERVED", ["FI-R2"], fire="ADVISORY")
    assert "CO-R8" not in a["firedRules"]


# ---- after-fix vectors (10.11)
def parent_e1():
    return run(obs([src("CHARCOAL_ANGITHI", 0.9)], window=WIN_OPEN))


def carried(parent):
    return present_co_facts(parent)


def e19():
    return run(obs(window=WIN_OPEN), carried=carried(parent_e1()))


def test_e19_carried_source_stays_critical():
    parent, child = parent_e1(), e19()
    check(child, "CRITICAL", ["CO-C1"])
    assert ("Q_SOURCE_REMOVED", "C1") in asked(child)
    assert [f for f in child["facts"] if f["factId"] == "C1"][0]["evidenceStatus"] == "CARRIED_FORWARD"
    cmp = compare(parent, child, "chk_parent")
    assert cmp["criticalRemaining"] is True and cmp["provisional"] is True
    assert cmp["headlineTextId"] == "TXT_CMP_PROVISIONAL" and cmp["parentCheckId"] == "chk_parent"


def test_e20_removed_answer_lowers():
    child = run(obs(window=WIN_OPEN), answers=[answer("Q_SOURCE_REMOVED", "YES", "C1")], carried=carried(parent_e1()))
    check(child, "LOWER_OBSERVED")
    assert child["firedRules"] == []
    cmp = compare(parent_e1(), child)
    assert cmp["levelChange"] == "LOWER" and cmp["headlineTextId"] == "TXT_CMP_LOWER_OBSERVED"
    assert cmp["resolvedRuleIds"][:2] == ["CO-C1", "CO-R1"] and cmp["remainingRuleIds"] == [] and cmp["newRuleIds"] == []


def test_e21_unsure_keeps_the_source():
    child = run(obs(window=WIN_OPEN), answers=[answer("Q_SOURCE_REMOVED", "UNSURE", "C1")], carried=carried(parent_e1()))
    check(child, "CRITICAL", ["CO-C1"])
    assert compare(parent_e1(), child)["headlineTextId"] == "TXT_CMP_HAZARD_REMAINS"


def test_e22_child_observation_replaces_carried_fact():
    child = run(obs([src("CHARCOAL_ANGITHI", 0.9, location="OUTSIDE_ROOM")], window=WIN_OPEN), carried=carried(parent_e1()))
    check(child, "LOWER_OBSERVED")
    assert child["questions"] == [] and not [f for f in child["facts"] if f["origin"] == "CARRIED"]


def parent_e7():
    return run(obs([src("GAS_HEATER", 0.9)], window=WIN_CLOSED))


def e23_obs():
    return obs([src("GAS_HEATER", 0.9, active="INACTIVE_VISIBLE")], window=WIN_OPEN)


def test_e23_inactive_heater_after_fix_is_provisional():
    parent, child = parent_e7(), run(e23_obs(), carried=carried(parent_e7()))
    check(parent, "CRITICAL", ["CO-C2"])
    check(child, "LOWER_OBSERVED", ["CO-R7", "CO-M1"], provisional=True)
    assert ("Q_SOURCE_USE_TONIGHT", "S1") in asked(child) and "CO-R2" not in child["firedRules"]
    assert compare(parent, child)["headlineTextId"] == "TXT_CMP_PROVISIONAL"


def test_e24_answer_yes_gives_moderate():
    parent = parent_e7()
    child = run(e23_obs(), answers=[answer("Q_SOURCE_USE_TONIGHT", "YES", "S1")], carried=carried(parent))
    check(child, "MODERATE", ["CO-R2", "CO-R7", "CO-M1", "CO-F1"])
    assert child["coScore"] == 40 and not any(r.startswith("CO-C") for r in child["firedRules"])
    cmp = compare(parent, child)
    assert cmp["levelChange"] == "LOWER" and cmp["headlineTextId"] == "TXT_CMP_LOWER_STILL_RISK"
