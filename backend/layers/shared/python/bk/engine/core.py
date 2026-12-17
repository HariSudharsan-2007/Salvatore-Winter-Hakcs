"""Deterministic hazard assessment (blueprint 10, 11.1 to 11.3). Pure Python, no I/O.

assess() takes plain dicts (vision.v1 observation, answers, profile facts) and a rule set loaded from
rules/co-rules.*.json, and returns an Assessment dict (14.3). Every threshold, point value and action mapping
comes from the rule set; this module holds only the conditions.
"""
from copy import deepcopy

PRESENT = {"VISUAL_DETECTED", "VISUAL_POSSIBLE", "USER_DECLARED", "USER_CONFIRMED", "CARRIED_FORWARD"}
DECLARABLE = {"CHARCOAL_ANGITHI", "WOOD_FIRE", "KEROSENE_HEATER", "GAS_HEATER", "GAS_GEYSER", "GAS_STOVE",
              "ELECTRIC_ROOM_HEATER", "NONE"}
ROOM_USES = {"SLEEPING", "BATHING", "OTHER"}
LEVEL_RANK = {"INCONCLUSIVE": -1, "LOWER_OBSERVED": 0, "MODERATE": 1, "HIGH": 2, "CRITICAL": 3}
TRI = {"YES": "YES", "NO": "NO", "UNSURE": "UNKNOWN"}
OPTIONS = ["YES", "NO", "UNSURE"]


class EngineInputError(ValueError):
    """Invalid input; the API maps it to VALIDATION_FAILED."""


class AnswerNotExpected(ValueError):
    """An answer for a question that was not asked; the API maps it to ANSWER_NOT_EXPECTED (10.3)."""


def _fact(fact_id, domain, source_type, status, location, activity, value, origin):
    return {"factId": fact_id, "domain": domain, "sourceType": source_type, "evidenceStatus": status,
            "location": location, "activity": activity, "value": value, "origin": origin}


def usable_observation(observation):
    """An unusable image is discarded entirely (9.7)."""
    if observation is None:
        return None
    if not (observation.get("imageQuality") or {}).get("usable", False):
        return None
    return observation


def _visual_status(conf, rules):
    if conf >= rules["vision"]["detectThreshold"]:
        return "VISUAL_DETECTED"
    if conf >= rules["vision"]["possibleThreshold"]:
        return "VISUAL_POSSIBLE"
    return "VISUAL_LOW"


# ------------------------------------------------------------------ normalisation (10.3)
def _declared_types(declared):
    declared = list(declared or [])
    for item in declared:
        if item not in DECLARABLE:
            raise EngineInputError("declaredSources")
    if "NONE" in declared and len(declared) > 1:
        raise EngineInputError("declaredSources")
    return [d for i, d in enumerate(declared) if d != "NONE" and d not in declared[:i]]


def _normalise(obs, declared, room_use, manual, profile, carried, rules):
    vis = rules["vision"]
    facts = []
    seen_vision_types = set()
    if obs:
        for item in obs.get("combustionSources", []):
            conf = item["presenceConfidence"]
            facts.append(_fact(
                item["sourceId"], "CO", item["sourceType"], _visual_status(conf, rules),
                {"INSIDE_ROOM": "INSIDE", "OUTSIDE_ROOM": "OUTSIDE", "UNKNOWN": "UNKNOWN"}[item["location"]],
                {"ACTIVE_VISIBLE": "ACTIVE", "INACTIVE_VISIBLE": "INACTIVE", "UNKNOWN": "UNKNOWN"}[item["activeState"]],
                None, "VISION"))
            if conf >= vis["possibleThreshold"]:
                seen_vision_types.add(item["sourceType"])
        for item in obs.get("electricHeatSources", []):
            facts.append(_fact(item["sourceId"], "FIRE", item["sourceType"], _visual_status(item["presenceConfidence"], rules),
                               None, None, item["nearCombustibles"], "VISION"))
    declared_types = _declared_types(declared)
    counter = 0
    for source_type in declared_types:
        merged = [f for f in facts if f["sourceType"] == source_type and f["origin"] == "VISION"]
        if merged:
            for f in merged:
                f["evidenceStatus"] = "USER_CONFIRMED"
            continue
        counter += 1
        domain = "CO" if source_type in rules["groups"] else "FIRE"
        facts.append(_fact(f"D{counter}", domain, source_type, "USER_DECLARED",
                           "INSIDE" if domain == "CO" else None, "ACTIVE" if domain == "CO" else None,
                           "UNKNOWN" if domain == "FIRE" else None, "DECLARED"))
    # carry-forward (10.11): one carried fact per parent source type not seen again
    by_type = {}
    for f in carried or []:
        if f.get("domain") == "CO" and f.get("evidenceStatus") in PRESENT and f.get("sourceType") in rules["groups"]:
            by_type.setdefault(f["sourceType"], []).append(f)
    loc_rank = {"INSIDE": 0, "UNKNOWN": 1, "OUTSIDE": 2}
    act_rank = {"ACTIVE": 0, "UNKNOWN": 1, "INACTIVE": 2}
    for index, source_type in enumerate(sorted(by_type), start=1):
        if source_type in seen_vision_types or source_type in declared_types:
            continue
        worst = min(by_type[source_type], key=lambda f: (loc_rank.get(f["location"], 1), act_rank.get(f["activity"], 1)))
        facts.append(_fact(f"C{index}", "CO", source_type, "CARRIED_FORWARD", worst["location"], worst["activity"],
                           None, "CARRIED"))
    return facts, _room_facts(obs, manual, profile, rules)


def _room_facts(obs, manual, profile, rules):
    vis = rules["vision"]
    room = {k: {"value": "UNKNOWN", "origin": "VISION"} for k in ("windowOpen", "exhaustRunning", "ventilatorOpen")}
    room["sealing"] = {"value": "NO_VISIBLE_EVIDENCE", "origin": "VISION"}
    room["roomSize"] = {"value": "UNKNOWN", "origin": "VISION"}
    room["occupants"] = {"value": "UNKNOWN", "origin": "PROFILE"}
    if obs:
        ventilation = obs["ventilation"]
        window, fan, vent = ventilation["window"], ventilation["exhaustFan"], ventilation["ventilator"]
        if window["observation"] == "OBSERVED_OPEN" and window["confidence"] >= vis["windowThreshold"]:
            room["windowOpen"]["value"] = "YES"
        elif window["observation"] == "OBSERVED_CLOSED" and window["confidence"] >= vis["windowThreshold"]:
            room["windowOpen"]["value"] = "NO"
        if fan["observation"] == "OBSERVED_RUNNING" and fan["confidence"] >= vis["exhaustThreshold"]:
            room["exhaustRunning"]["value"] = "YES"
        elif fan["observation"] == "OBSERVED_NOT_RUNNING" and fan["confidence"] >= vis["exhaustThreshold"]:
            room["exhaustRunning"]["value"] = "NO"
        if vent["observation"] == "OBSERVED_OPEN" and vent["confidence"] >= vis["ventilatorOpenThreshold"]:
            room["ventilatorOpen"]["value"] = "YES"
        elif vent["observation"] == "OBSERVED_BLOCKED" and vent["confidence"] >= vis["ventilatorBlockedThreshold"]:
            room["ventilatorOpen"]["value"] = "NO"
        indicators = {i["indicator"] for i in obs["sealingIndicators"] if i["confidence"] >= vis["sealingThreshold"]}
        if indicators:
            room["sealing"]["value"] = "YES"
        # contradiction rules
        if room["windowOpen"]["value"] == "YES" and "TAPED_WINDOW" in indicators:
            room["windowOpen"]["value"] = "UNKNOWN"
        if room["ventilatorOpen"]["value"] == "YES" and indicators & {"BLOCKED_VENTILATOR", "COVERED_VENT"}:
            room["ventilatorOpen"]["value"] = "UNKNOWN"
        if obs["roomSize"]["value"] != "UNKNOWN" and obs["roomSize"]["confidence"] >= vis["roomSizeThreshold"]:
            room["roomSize"]["value"] = obs["roomSize"]["value"]
    elif manual:
        for key, field in (("windowOpen", "windowOpenTonight"), ("sealing", "sealing")):
            raw = manual.get(field, "UNSURE")
            if raw not in TRI:
                raise EngineInputError("manualRoomFacts")
            room[key] = {"value": TRI[raw], "origin": "MANUAL"}
        size = manual.get("roomSize", "UNSURE")
        if size not in ("SMALL", "MEDIUM", "LARGE", "UNSURE"):
            raise EngineInputError("manualRoomFacts")
        room["roomSize"] = {"value": "UNKNOWN" if size == "UNSURE" else size, "origin": "MANUAL"}
    if profile:
        if profile.get("sizeClass"):
            room["roomSize"] = {"value": profile["sizeClass"], "origin": "PROFILE"}
        if profile.get("occupants") is not None:
            room["occupants"] = {"value": int(profile["occupants"]), "origin": "PROFILE"}
    return room


def _room_fact_list(room):
    ids = {"windowOpen": "W", "ventilatorOpen": "V", "exhaustRunning": "X", "sealing": "SEAL",
           "roomSize": "SIZE", "occupants": "OCC"}
    return [_fact(ids[k], "ROOM", None, "UNKNOWN" if room[k]["value"] == "UNKNOWN" else
                  ("USER_CONFIRMED" if room[k]["origin"] in ("PROFILE", "ANSWER", "MANUAL") else "VISUAL_DETECTED"),
                  None, None, str(room[k]["value"]), room[k]["origin"]) for k in ids]


# ------------------------------------------------------------------ predicates (10.4)
def _present(f):
    return f["evidenceStatus"] in PRESENT


def _in(f):
    return f["location"] in ("INSIDE", "UNKNOWN")


def _act(f):
    return f["activity"] in ("ACTIVE", "UNKNOWN")


def _group(f, rules):
    return rules["groups"].get(f["sourceType"])


# ------------------------------------------------------------------ answers (10.3)
def _apply_answers(facts, room, answers):
    by_id = {f["factId"]: f for f in facts}
    for ans in answers:
        qid, value, ref = ans["questionId"], ans["answer"], ans.get("sourceRef")
        fact = by_id.get(ref)
        if qid == "Q_WINDOW_OPEN_TONIGHT":
            room["windowOpen"] = {"value": TRI[value], "origin": "ANSWER"}
        elif qid == "Q_SOURCE_PRESENT":
            if value == "YES":
                fact["evidenceStatus"] = "USER_CONFIRMED"
            elif value == "NO":
                fact["evidenceStatus"] = "USER_DENIED"
        elif qid == "Q_SOURCE_LOCATION":
            fact["location"] = {"YES": "INSIDE", "NO": "OUTSIDE", "UNSURE": "UNKNOWN"}[value]
        elif qid == "Q_SOURCE_USE_TONIGHT":
            fact["activity"] = {"YES": "ACTIVE", "NO": "INACTIVE", "UNSURE": "UNKNOWN"}[value]
        elif qid == "Q_SOURCE_REMOVED":
            if value == "YES":
                fact["evidenceStatus"] = "USER_REMOVED"
            elif value == "NO":
                fact["evidenceStatus"] = "USER_CONFIRMED"


# ------------------------------------------------------------------ questions (10.7)
def _question(rules, qid, source_ref, source_type):
    text = rules["questionTextIds"][qid].replace("{sourceType}", source_type or "")
    return {"questionId": qid, "sourceRef": source_ref, "textId": text, "options": list(OPTIONS)}


def _select_questions(facts, room, room_use, rules):
    co = [f for f in facts if f["domain"] == "CO"]
    severity = {g: i for i, g in enumerate(rules["groupSeverityOrder"])}

    def order(f):
        return (severity[_group(f, rules)], f["factId"])

    removed = [_question(rules, "Q_SOURCE_REMOVED", f["factId"], f["sourceType"])
               for f in sorted((f for f in co if f["evidenceStatus"] == "CARRIED_FORWARD"), key=order)]
    ordered = []
    for qid in rules["questionOrder"]:
        if qid == "Q_SOURCE_PRESENT":
            hits = [f for f in co if f["evidenceStatus"] == "VISUAL_POSSIBLE" or
                    (f["evidenceStatus"] == "VISUAL_LOW" and _group(f, rules) in ("SOLID_FUEL", "HEATER_FUEL"))]
        elif qid == "Q_SOURCE_USE_TONIGHT":
            hits = [f for f in co if _present(f) and f["activity"] in ("INACTIVE", "UNKNOWN") and room_use == "SLEEPING"]
        elif qid == "Q_SOURCE_LOCATION":
            hits = [f for f in co if _present(f) and f["location"] == "UNKNOWN"]
        else:
            any_in = any(_present(f) and _in(f) for f in co)
            ordered += [_question(rules, qid, None, None)] if any_in and room["windowOpen"]["value"] == "UNKNOWN" else []
            continue
        ordered += [_question(rules, qid, f["factId"], f["sourceType"]) for f in sorted(hits, key=order)]
    return (removed + ordered)[: rules["maxQuestions"]]


# ------------------------------------------------------------------ rules (10.4, 10.5)
def _evaluate(obs, facts, room, room_use, rules):
    co = [f for f in facts if f["domain"] == "CO"]
    win, sealing = room["windowOpen"]["value"], room["sealing"]["value"]
    any_in = any(_present(f) and _in(f) for f in co)
    closed_room = win == "NO" or sealing == "YES"
    no_bath_vent = (win != "YES" and room["exhaustRunning"]["value"] != "YES"
                    and room["ventilatorOpen"]["value"] != "YES")

    def has(group, need_act):
        return any(_group(f, rules) == group and _present(f) and _in(f) and (_act(f) or not need_act) for f in co)

    sleeping, bathing = room_use == "SLEEPING", room_use == "BATHING"
    critical = {
        "CO-C1": has("SOLID_FUEL", True) and sleeping,
        "CO-C2": has("HEATER_FUEL", True) and sleeping and closed_room,
        "CO-C3": has("GEYSER_FUEL", False) and bathing and no_bath_vent,
        "CO-C4": has("COOKING_FUEL", True) and sleeping and closed_room,
    }
    occupants = room["occupants"]["value"]
    scored = {
        "CO-R1": has("SOLID_FUEL", False),
        "CO-R2": has("HEATER_FUEL", True),
        "CO-R3": has("GEYSER_FUEL", False),
        "CO-R4": has("COOKING_FUEL", True),
        "CO-R5": any_in and win in ("NO", "UNKNOWN"),
        "CO-R6": any_in and sealing == "YES",
        "CO-R7": any_in and room["roomSize"]["value"] in ("SMALL", "UNKNOWN"),
        "CO-R8": any_in and sleeping and isinstance(occupants, int)
                 and occupants >= rules["scoredRules"]["CO-R8"]["minOccupants"],
    }
    fired, actions, notes, total = [], [], [], 0
    for rule_id, hit in critical.items():
        if hit:
            fired.append(rule_id)
            spec = rules["criticalRules"][rule_id]
            actions += [a for a in spec["actions"] if a not in spec.get("onlyIfSealing", []) or sealing == "YES"]
    for rule_id, hit in scored.items():
        if hit:
            fired.append(rule_id)
            total += rules["scoredRules"][rule_id]["points"]
            actions += rules["scoredRules"][rule_id]["actions"]
            notes += rules["scoredRules"][rule_id].get("noteIds", [])
    if not any(critical.values()):
        for rule_id, hit in (("CO-M1", any_in and win == "YES"),
                             ("CO-M2", any_in and room["exhaustRunning"]["value"] == "YES")):
            if hit:
                fired.append(rule_id)
                total += rules["mitigations"][rule_id]["points"]
    lv = rules["levels"]
    score = max(lv["scoreMin"], min(lv["scoreMax"], total))
    if any(critical.values()):
        level = "CRITICAL"
    else:
        level = "HIGH" if score >= lv["highAt"] else "MODERATE" if score >= lv["moderateAt"] else "LOWER_OBSERVED"
        for floor_id, floor in rules["floors"].items():
            if any(r in fired for r in floor["requiresAnyOf"]):
                fired.append(floor_id)
                if LEVEL_RANK[floor["minLevel"]] > LEVEL_RANK[level]:
                    level = floor["minLevel"]
    # fire domain
    electric = [f for f in facts if f["domain"] == "FIRE" and rules["electricGroups"].get(f["sourceType"]) == "ELECTRIC_HEAT"
                and _present(f)]
    exposure = [e for e in (obs or {}).get("fireExposure", []) if e["confidence"] >= rules["vision"]["fireExposureThreshold"]]
    fire_level = "NONE_OBSERVED"
    if any(f["value"] == "YES" for f in electric) or exposure:
        fire_level, rule_id = "HIGH", "FI-R1"
    elif electric:
        fire_level, rule_id = "ADVISORY", "FI-R2"
    if fire_level != "NONE_OBSERVED":
        fired.append(rule_id)
        actions += rules["fireRules"][rule_id]["actions"]
    return level, score, fire_level, fired, actions, notes


def _assemble_actions(actions, level, facts, rules):
    order = rules["actionOrder"]
    out = []
    for a in actions:
        if a not in out:
            out.append(a)
    if order["first"] in out:
        out.remove(order["first"])
        out.insert(0, order["first"])
    if level in ("CRITICAL", "HIGH") and any(
            f["domain"] == "CO" and f["origin"] == "VISION" and f["evidenceStatus"] in ("VISUAL_DETECTED", "VISUAL_POSSIBLE")
            for f in facts):
        out.append(order["retakeIfMisidentified"])
    out.append(order["last"])
    return out


def _assessment(rules, level, fire, score, provisional, fired, facts, questions, actions, notes):
    return {"rulesVersion": rules["rulesVersion"], "rulesStatus": rules["rulesStatus"], "coLevel": level,
            "fireLevel": fire, "coScore": score, "provisional": provisional, "firedRules": fired, "facts": facts,
            "questions": questions, "actionIds": actions, "noteIds": notes,
            "disclaimerIds": list(rules["disclaimerIds"])}


def _run(obs, declared, answers, room_use, manual, profile, carried, rules, ask):
    facts, room = _normalise(obs, declared, room_use, manual, profile, carried, rules)
    questions = _select_questions(facts, room, room_use, rules) if ask else []
    if answers:
        _apply_answers(facts, room, answers)
    level, score, fire, fired, actions, notes = _evaluate(obs, facts, room, room_use, rules)
    if not any(f["domain"] == "CO" and _present(f) for f in facts):
        notes = notes + [rules["notes"]["noSourceVisible"]]
    result = _assessment(rules, level, fire, score, bool(questions), fired, facts + _room_fact_list(room), questions,
                         _assemble_actions(actions, level, facts, rules), notes)
    return result


def assess(observation, declared_sources, answers, room_use, manual_room_facts, room_profile, carried_facts, rules):
    """Return the Assessment for one check (10.1). Never mutates its inputs."""
    if room_use not in ROOM_USES:
        raise EngineInputError("roomUse")
    obs = usable_observation(deepcopy(observation))
    declared = list(declared_sources or [])
    declared_types = _declared_types(declared)
    answers = deepcopy(answers or [])
    carried = deepcopy(carried_facts)
    profile = deepcopy(room_profile)
    manual = deepcopy(manual_room_facts)
    if obs is None and not declared_types and not manual:
        return _assessment(rules, "INCONCLUSIVE", "NONE_OBSERVED", 0, False, [], [], [], [],
                           [rules["notes"]["inconclusive"]])
    first = _run(obs, declared, [], room_use, manual, profile, carried, rules, ask=True)
    if not answers:
        return first
    asked = {(q["questionId"], q["sourceRef"]) for q in first["questions"]}
    seen = set()
    for ans in answers:
        if ans.get("answer") not in OPTIONS:
            raise EngineInputError("answers")
        key = (ans.get("questionId"), ans.get("sourceRef"))
        if key in seen:
            raise EngineInputError("answers")
        seen.add(key)
        if key not in asked:
            raise AnswerNotExpected(key[0])
    # one answer round only; no new questions afterwards (10.7)
    return _run(obs, declared, answers, room_use, manual, profile, carried, rules, ask=False)
