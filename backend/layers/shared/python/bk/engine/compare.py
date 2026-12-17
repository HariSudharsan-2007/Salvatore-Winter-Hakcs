"""After-fix comparison (blueprint 10.11). Deterministic."""
from bk.engine.core import LEVEL_RANK
from bk.engine.ruleset import load_rules


def compare(parent: dict, child: dict, parent_check_id: str | None = None, rules: dict | None = None) -> dict:
    rules = rules or load_rules(child["rulesVersion"])
    headlines = rules["compare"]["headlines"]
    p_level, c_level = parent["coLevel"], child["coLevel"]
    p_fired, c_fired = parent["firedRules"], child["firedRules"]
    critical_remaining = any(r.startswith("CO-C") for r in c_fired)
    provisional = bool(child["provisional"])
    if "INCONCLUSIVE" in (p_level, c_level):
        change = "NOT_COMPARABLE"
    else:
        delta = LEVEL_RANK[c_level] - LEVEL_RANK[p_level]
        change = "LOWER" if delta < 0 else "HIGHER" if delta > 0 else "SAME"
    if change == "NOT_COMPARABLE":
        headline = headlines["notComparable"]
    elif provisional:
        headline = headlines["provisional"]
    elif critical_remaining:
        headline = headlines["hazardRemains"]
    elif change == "HIGHER":
        headline = headlines["higher"]
    elif change == "SAME":
        headline = headlines["same"]
    elif c_level == "LOWER_OBSERVED":
        headline = headlines["lowerObserved"]
    else:
        headline = headlines["lowerStillRisk"]
    return {
        "parentCheckId": parent_check_id,
        "parentLevel": p_level,
        "childLevel": c_level,
        "levelChange": change,
        "resolvedRuleIds": [r for r in p_fired if r not in c_fired],
        "remainingRuleIds": [r for r in p_fired if r in c_fired],
        "newRuleIds": [r for r in c_fired if r not in p_fired],
        "criticalRemaining": critical_remaining,
        "provisional": provisional,
        "headlineTextId": headline,
    }
