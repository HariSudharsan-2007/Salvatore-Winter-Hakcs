"""api-checks: room checks, saved rooms, analysis pipeline, answers, after-fix checks, what-if timeline
(blueprint 6, 7.4, 9, 10, 11.7, 14.4, 15, 17.2).

Plain Python orchestration, no agent framework (6.3). Only ids and enums are logged (17.3).
"""
import base64
import math
import os
import re
from datetime import datetime, timezone

import boto3
from botocore.config import Config
from botocore.exceptions import ClientError

from bk import config, db, gemini, metrics, quota, rooms, vision
from bk.auth import Request, request_from_event
from bk.engine import AnswerNotExpected, EngineInputError, assess, compare, load_rules
from bk.engine.core import PRESENT
from bk.errors import ApiError, handle, response, validate_body
from bk.ids import new_id, user_ref
from bk.log import emit, get_logger
from bk.timeline import TimelineInputError, compute as compute_timeline

MAX_PHOTO_BYTES = 3145728  # FR-01
MIN_PHOTO_BYTES = 1024
UPLOAD_TTL_SEC = 300
ANALYZING_GRACE_SEC = 30  # 7.4 step 1
CHECK_TTL_SEC = 30 * 86400
DEFAULT_RULES = "co-rules.2026-12-17.2"
DEFAULT_PROMPT = "vision-prompt.2026-12-17.1"
CHECK_ID_RE = re.compile(r"^chk_[0-9A-Za-z]{26}$")
ROOM_ID_RE = re.compile(r"^rm_[0-9A-Za-z]{26}$")
VIEW_STATUSES = ("NEEDS_CLARIFICATION", "COMPLETE", "FAILED")
ANSWER_VALUES = ["YES", "NO", "UNSURE"]
QUESTION_IDS = ["Q_SOURCE_PRESENT", "Q_SOURCE_USE_TONIGHT", "Q_SOURCE_LOCATION", "Q_WINDOW_OPEN_TONIGHT",
                "Q_SOURCE_REMOVED"]
RETAKE_PREFIX = "TXT_RETAKE_"
TIMELINE_QUERY = {"sizeClass", "lengthM", "widthM", "heightM", "startLocal"}

_log = None
_s3 = None
_bedrock = None
_gemini = None


def log():
    global _log
    if _log is None:
        _log = get_logger("api-checks")
    return _log


def s3_client():
    global _s3
    if _s3 is None:
        _s3 = boto3.client("s3", config=Config(signature_version="s3v4", s3={"addressing_style": "virtual"}))
    return _s3


def gemini_client():
    global _gemini
    if _gemini is None:
        _gemini = gemini.Client()
    return _gemini


def bedrock_client():
    """Client timeouts of 9.2: connect 2 s, read 12 s, no botocore retries (retries follow 9.6)."""
    global _bedrock
    if _bedrock is None:
        _bedrock = boto3.client("bedrock-runtime", config=Config(
            connect_timeout=2, read_timeout=12, retries={"max_attempts": 1, "mode": "standard"}))
    return _bedrock


def now_iso(epoch: int | None = None) -> str:
    moment = datetime.fromtimestamp(epoch if epoch is not None else db.now_epoch(), tz=timezone.utc)
    return moment.strftime("%Y-%m-%dT%H:%M:%SZ")


def parse_iso(text: str) -> int:
    return int(datetime.strptime(text, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc).timestamp())


def ok(body, status=200, headers=None):
    return response(status, body, headers)


def event(name: str, sub: str, **fields) -> None:
    emit(log(), name, userRef=user_ref(sub), **fields)


def _schema(properties: dict, required: list) -> dict:
    return {"type": "object", "properties": properties, "required": required, "additionalProperties": False}


def _declared_schema(min_items=0):
    return {"type": "array", "items": {"enum": rooms.DECLARED}, "minItems": min_items, "maxItems": 7, "uniqueItems": True}


def _check_declared(declared: list) -> None:
    if "NONE" in declared and len(declared) > 1:
        raise ApiError("VALIDATION_FAILED", [{"field": "declaredSources", "reason": "NONE_only_alone"}])


def engine_call(fn, *args, **kwargs):
    """Map engine and timeline input errors to the catalogue."""
    try:
        return fn(*args, **kwargs)
    except AnswerNotExpected:
        raise ApiError("ANSWER_NOT_EXPECTED")
    except (EngineInputError, TimelineInputError) as exc:
        raise ApiError("VALIDATION_FAILED", [{"field": str(exc), "reason": "invalid"}])


# --------------------------------------------------------------------------- CHECK items
def check_pk(sub: str) -> str:
    return db.user_pk(sub)


def check_sk(check_id: str) -> str:
    return f"CHECK#{check_id}"


def photo_key(sub: str, check_id: str) -> str:
    return f"u/{sub}/{check_id}.jpg"


def valid_check_id(value) -> str:
    if not value or not CHECK_ID_RE.match(value):
        raise ApiError("NOT_FOUND")
    return value


def load_check(sub: str, check_id: str) -> dict:
    item = db.get_item(check_pk(sub), check_sk(valid_check_id(check_id)))
    if not item:
        raise ApiError("NOT_FOUND")
    return db.to_json(item)


def check_view(sub: str, item: dict) -> dict:
    profile = item.get("roomProfile")
    return {
        "checkId": item["SK"].split("#", 1)[1],
        "status": item["status"],
        "source": item["source"],
        "purpose": item["purpose"],
        "parentCheckId": item.get("parentCheckId"),
        "demo": bool(item.get("demo", False)),
        "roomUse": item["roomUse"],
        "declaredSources": item.get("declaredSources", []),
        "roomId": item.get("roomId"),
        "roomProfile": rooms.unseal(sub, profile) if profile else None,
        "assessment": item.get("assessment"),
        "failureReason": item.get("failureReason"),
        "comparison": item.get("comparison"),
        "timeline": item.get("timeline"),
        "imageIssues": item.get("imageIssues", []),
        "createdAt": item["createdAt"],
        "completedAt": item.get("completedAt"),
        "photoDeletedAt": item.get("photoDeletedAt"),
    }


def new_check_item(sub: str, check_id: str, now: int, *, source: str, purpose: str, room_use: str, declared: list,
                   room_id, room_profile, rules_version: str) -> dict:
    return {
        "PK": check_pk(sub), "SK": check_sk(check_id), "status": "CREATED", "source": source, "purpose": purpose,
        "parentCheckId": None, "depth": 0, "carriedFacts": None, "demo": False, "roomId": room_id,
        "roomProfile": room_profile, "comparison": None, "timeline": None, "roomUse": room_use,
        "declaredSources": declared, "manualRoomFacts": None, "photoKey": None, "photoDeletedAt": None,
        "observation": None, "imageIssues": [], "answers": [], "assessment": None, "rulesVersion": rules_version,
        "modelInvocation": None, "failureReason": None, "revision": 0, "createdAt": now_iso(now),
        "completedAt": None, "ttl": now + CHECK_TTL_SEC,
    }


def put_check(item: dict) -> None:
    db.put_item(db.to_ddb(item), condition="attribute_not_exists(PK)")


def write_check(sub: str, check_id: str, sets: dict, remove=(), condition=None, values=None, names=None) -> dict:
    """UpdateItem with plain attribute values; returns the new item as plain Python."""
    exp_names, exp_values, parts = {}, {}, []
    for i, (key, value) in enumerate(sets.items()):
        exp_names[f"#s{i}"] = key
        exp_values[f":s{i}"] = db.to_ddb(value)
        parts.append(f"#s{i} = :s{i}")
    expression = "SET " + ", ".join(parts)
    if remove:
        for i, key in enumerate(remove):
            exp_names[f"#r{i}"] = key
        expression += " REMOVE " + ", ".join(f"#r{i}" for i in range(len(remove)))
    exp_names.update(names or {})
    exp_values.update(values or {})
    kwargs = {"UpdateExpression": expression, "ExpressionAttributeNames": exp_names,
              "ExpressionAttributeValues": exp_values, "ReturnValues": "ALL_NEW"}
    if condition:
        kwargs["ConditionExpression"] = condition
    try:
        return db.to_json(db.update_item(check_pk(sub), check_sk(check_id), **kwargs)["Attributes"])
    except ClientError as exc:
        if db.is_conditional_failure(exc):
            raise ApiError("CHECK_STATE_CONFLICT")
        raise


# --------------------------------------------------------------------------- photos
def presigned_upload(sub: str, check_id: str) -> dict:
    post = s3_client().generate_presigned_post(
        Bucket=os.environ["PHOTO_BUCKET"], Key=photo_key(sub, check_id),
        Fields={"Content-Type": "image/jpeg"},
        Conditions=[["content-length-range", MIN_PHOTO_BYTES, MAX_PHOTO_BYTES], {"Content-Type": "image/jpeg"}],
        ExpiresIn=UPLOAD_TTL_SEC)
    return {"url": post["url"], "fields": post["fields"], "maxBytes": MAX_PHOTO_BYTES, "contentType": "image/jpeg"}


def delete_photo(sub: str, check_id: str, path: str, since: int | None = None) -> bool:
    """Application deletion (17.2). A failure keeps the GSI3 entry so the sweeper retries."""
    try:
        s3_client().delete_object(Bucket=os.environ["PHOTO_BUCKET"], Key=photo_key(sub, check_id))
    except Exception:  # noqa: BLE001
        event("PHOTO_DELETE_FAILED", sub, checkId=check_id, path=path)
        metrics.emit("PhotoDeleteFailed", 1, path=path)
        return False
    event("PHOTO_DELETED", sub, checkId=check_id, path=path)
    if since is not None:
        metrics.emit("PhotoDeleteLagSec", max(0, db.now_epoch() - since), unit="Seconds", path=path)
    return True


# --------------------------------------------------------------------------- room snapshots
def snapshot_profile(sub: str, body: dict, room_use: str):
    """Return (roomId, sealed snapshot) from `roomId` (saved) or `roomProfile` (one-off); (None, None) if neither."""
    if body.get("roomId") is not None and body.get("roomProfile") is not None:
        raise ApiError("VALIDATION_FAILED", [{"field": "roomId", "reason": "only_one_of_roomId_or_roomProfile"}])
    if body.get("roomId") is not None:
        room_id = body["roomId"]
        if not ROOM_ID_RE.match(room_id):
            raise ApiError("NOT_FOUND")
        room = db.get_item(db.user_pk(sub), f"ROOM#{room_id}")
        if not room:
            raise ApiError("NOT_FOUND")
        room = db.to_json(room)
        if room["roomUse"] != room_use:
            raise ApiError("VALIDATION_FAILED", [{"field": "roomUse", "reason": "must_equal_check_roomUse"}])
        keep = ("roomName", "roomUse", "sizeClass", "dimensions", "occupants", "heatingSources", "plannedStartLocal",
                "primaryBuddySub", "locationNoteCipher", "derivedSizeClass", "volumeM3")
        return room_id, {k: room.get(k) for k in keep if k in room}
    if body.get("roomProfile") is not None:
        profile = rooms.validate_profile(body["roomProfile"], room_use)
        rooms.require_accepted_buddy(sub, profile["primaryBuddySub"])
        return None, rooms.seal(sub, profile)
    return None, None


# --------------------------------------------------------------------------- assessment
def run_assessment(sub: str, item: dict, answers: list | None = None):
    """Steps 8 to 11 of 7.4: engine, retake notes, comparison, timeline. Returns (assessment, comparison, timeline)."""
    rules = load_rules(item.get("rulesVersion") or DEFAULT_RULES)
    profile = rooms.engine_profile(item.get("roomProfile"))
    args = (item.get("observation"), item.get("declaredSources", []), answers or [], item["roomUse"],
            item.get("manualRoomFacts"), profile, item.get("carriedFacts"), rules)
    assessment = engine_call(assess, *args)
    if item["source"] == "MANUAL" and assessment["questions"]:
        # The manual form already holds the user's answers: that is the one answer round (10.7).
        unsure = [{"questionId": q["questionId"], "sourceRef": q["sourceRef"], "answer": "UNSURE"}
                  for q in assessment["questions"]]
        assessment = engine_call(assess, *(args[:2] + (unsure,) + args[3:]))
    for issue in item.get("imageIssues", []):
        assessment["noteIds"].append(RETAKE_PREFIX + issue)
    for q in assessment["questions"]:
        metrics.emit("ClarificationAsked", 1, questionId=q["questionId"])
    metrics.emit("AssessmentLevel", 1, coLevel=assessment["coLevel"], rulesVersion=assessment["rulesVersion"])
    comparison = None
    if item.get("parentCheckId"):
        parent = db.get_item(check_pk(sub), check_sk(item["parentCheckId"]))
        if parent and db.to_json(parent).get("assessment"):
            comparison = compare(db.to_json(parent)["assessment"], assessment, item["parentCheckId"], rules)
            event("COMPARISON_COMPUTED", sub, checkId=item["SK"].split("#", 1)[1], levelChange=comparison["levelChange"])
            metrics.emit("AfterFixComparison", 1, levelChange=comparison["levelChange"],
                         criticalRemaining=str(comparison["criticalRemaining"]).lower())
    timeline = engine_call(compute_timeline, assessment, item["roomUse"], rooms.timeline_profile(item.get("roomProfile")))
    if timeline:
        event("TIMELINE_COMPUTED", sub, checkId=item["SK"].split("#", 1)[1], volumeSource=timeline["inputs"]["volumeSource"])
        metrics.emit("TimelineComputed", 1, volumeSource=timeline["inputs"]["volumeSource"])
    return assessment, comparison, timeline


def invocation(prompt_version, attempts=None, final_model=None, total_ms=0):
    return {"residency": "IN", "promptVersion": prompt_version, "schemaVersion": "vision.v1", "finalModelId": final_model,
            "attempts": attempts or [], "totalLatencyMs": total_ms}


# --------------------------------------------------------------------------- POST /v1/checks
CREATE_SCHEMA = _schema({
    "roomUse": {"enum": ["SLEEPING", "BATHING", "OTHER"]},
    "declaredSources": {"type": "array", "items": {"enum": rooms.DECLARED}, "maxItems": 7, "uniqueItems": True},
    "roomId": {"type": "string", "maxLength": 64},
    "roomProfile": {"type": "object"},
}, ["roomUse", "declaredSources"])


def _check_quota(sub: str) -> None:
    quota.consume(sub, "CHECKS", config.get_int("limits/checksPerDay", 20), "CHECK_QUOTA_EXCEEDED")


def _created_response(sub: str, check_id: str, now: int, **extra) -> dict:
    return {"checkId": check_id, "upload": presigned_upload(sub, check_id), "uploadExpiresAt": now_iso(now + UPLOAD_TTL_SEC),
            **extra}


def _photo_check(sub, now, *, purpose, room_use, declared, room_id, profile, rules_version, parent=None, depth=0,
                 carried=None, check_id=None):
    check_id = check_id or new_id("check")
    item = new_check_item(sub, check_id, now, source="PHOTO", purpose=purpose, room_use=room_use, declared=declared,
                          room_id=room_id, room_profile=profile, rules_version=rules_version)
    item.update(photoKey=photo_key(sub, check_id), parentCheckId=parent, depth=depth, carriedFacts=carried,
                GSI3PK="MAINT#PHOTO", GSI3SK=now_iso(now + 3600))
    return check_id, item


def create_check(req: Request):
    body = req.json()
    validate_body(CREATE_SCHEMA, body)
    _check_declared(body["declaredSources"])
    key, sub = req.idempotency_key(), req.caller.sub

    def run():
        room_id, profile = snapshot_profile(sub, body, body["roomUse"])
        _check_quota(sub)
        now = db.now_epoch()
        check_id, item = _photo_check(sub, now, purpose="INITIAL", room_use=body["roomUse"],
                                      declared=body["declaredSources"], room_id=room_id, profile=profile,
                                      rules_version=config.get("engine/rulesVersion", DEFAULT_RULES))
        put_check(item)
        event("CHECK_CREATED", sub, checkId=check_id, purpose="INITIAL")
        return 201, _created_response(sub, check_id, now)

    return _idempotent(req, sub, key, body, run)


def _idempotent(req, sub, key, body, run):
    status, payload, replayed = db.idempotent(sub, req.route_key, key, body, run)
    return ok(payload, status, {"Idempotent-Replay": "true"} if replayed else None)


# --------------------------------------------------------------------------- POST /v1/checks/{id}/analyze
def _fail(sub, check_id, reason, inv, *, deleted, issues=None, status_cond="#st IN (:c, :a)"):
    sets = {"status": "FAILED", "failureReason": reason, "modelInvocation": inv, "completedAt": now_iso(),
            "imageIssues": issues or []}
    if deleted:
        sets["photoDeletedAt"] = now_iso()
    remove = ["GSI3PK", "GSI3SK"] if deleted else []
    return write_check(sub, check_id, sets, remove, condition=status_cond,
                       names={"#st": "status"}, values={":c": "CREATED", ":a": "ANALYZING"})


def analyze_check(req: Request):
    validate_body(_schema({}, []), req.json())
    sub, check_id = req.caller.sub, valid_check_id(req.path.get("checkId"))
    item = load_check(sub, check_id)
    if item["status"] in VIEW_STATUSES:
        return ok(check_view(sub, item))
    prompt_version = config.get("vision/promptVersion", DEFAULT_PROMPT)
    if item["status"] == "ANALYZING":
        started = parse_iso(item["analysisStartedAt"])
        if db.now_epoch() - started < ANALYZING_GRACE_SEC:
            raise ApiError("CHECK_STATE_CONFLICT")
        deleted = delete_photo(sub, check_id, "inline", started)
        failed = _fail(sub, check_id, "ANALYSIS_TIMEOUT", invocation(prompt_version), deleted=deleted)
        return ok(check_view(sub, failed))
    if item["status"] != "CREATED" or item["source"] != "PHOTO":
        raise ApiError("CHECK_STATE_CONFLICT")

    started_at = db.now_epoch()
    try:  # 7.4 step 2
        head = s3_client().head_object(Bucket=os.environ["PHOTO_BUCKET"], Key=photo_key(sub, check_id))
    except ClientError as exc:
        if exc.response.get("Error", {}).get("Code") in ("404", "NoSuchKey", "NotFound"):
            raise ApiError("PHOTO_NOT_UPLOADED")
        raise
    if head.get("ContentType") != "image/jpeg" or not MIN_PHOTO_BYTES <= head.get("ContentLength", 0) <= MAX_PHOTO_BYTES:
        deleted = delete_photo(sub, check_id, "inline", started_at)
        return ok(check_view(sub, _fail(sub, check_id, "PHOTO_INVALID", invocation(prompt_version), deleted=deleted)))
    write_check(sub, check_id, {"status": "ANALYZING", "analysisStartedAt": now_iso(started_at)},  # step 3
                condition="#st = :c", names={"#st": "status"}, values={":c": "CREATED"})
    event("ANALYSIS_STARTED", sub, checkId=check_id)

    observation, failure, inv, deleted = None, None, None, False
    try:  # steps 4 to 7: the photo is deleted whatever happens
        data = s3_client().get_object(Bucket=os.environ["PHOTO_BUCKET"], Key=photo_key(sub, check_id))["Body"].read()
        if not data.startswith(b"\xff\xd8\xff"):
            failure, inv = "PHOTO_INVALID", invocation(prompt_version)
        else:
            provider = config.get("vision/provider", "gemini")
            try:  # an unknown provider fails closed, and so does Bedrock residency (6.2 step 3)
                if provider not in ("gemini", "bedrock"):
                    raise config.ConfigInvalid("CONFIG_INVALID")
                models = config.model_ids() if provider == "bedrock" else None
                prompt = vision.load_prompt(prompt_version)
            except (config.ConfigInvalid, vision.PromptUnavailable):
                failure, inv = "MODEL_UNAVAILABLE", invocation(prompt_version)
            else:
                budget = config.get_int("vision/totalBudgetMs", 24000)
                if provider == "bedrock":
                    observation, inv, failure = vision.invoke_chain(bedrock_client(), data, *models, prompt, budget)
                    inv.pop("schemaVersion")
                else:
                    models = config.get_list("vision/geminiModels") or gemini.DEFAULT_MODELS
                    observation, inv, failure = gemini.analyze(gemini_client(), data, models, prompt, budget)
                inv = {**invocation(prompt_version), **inv}
                emit(log(), "VISION_RESULT", provider=provider, finalModelId=inv["finalModelId"], checkId=check_id)
                for attempt in inv["attempts"]:
                    event("MODEL_ATTEMPT", sub, checkId=check_id, n=attempt["n"], cls=attempt["class"])
                    metrics.emit("ModelAttempt", 1, modelId=attempt["modelId"], **{"class": attempt["class"]})
    finally:
        deleted = delete_photo(sub, check_id, "inline", started_at)

    if failure:
        if failure == "MODEL_UNAVAILABLE":
            metrics.emit("ModelUnavailable", 1)
        elif failure == "VISION_OUTPUT_INVALID":
            metrics.emit("VisionInvalid", 1)
        failed = _fail(sub, check_id, failure, inv, deleted=deleted)
        metrics.emit("AnalyzeLatencyMs", (db.now_epoch() - started_at) * 1000, unit="Milliseconds", outcome="FAILED")
        event("ANALYSIS_COMPLETED", sub, checkId=check_id, outcome="FAILED", reason=failure)
        return ok(check_view(sub, failed))

    issues = []
    if not observation["imageQuality"]["usable"]:  # 9.7: everything else in the observation is discarded
        issues, observation = list(observation["imageQuality"]["issues"]), None
    working = {**item, "observation": observation, "imageIssues": issues}
    assessment, comparison, timeline = run_assessment(sub, working)
    status = "NEEDS_CLARIFICATION" if assessment["questions"] else "COMPLETE"
    sets = {"status": status, "observation": observation, "imageIssues": issues, "assessment": assessment,
            "comparison": comparison, "timeline": timeline, "modelInvocation": inv,
            "completedAt": now_iso(), "revision": item["revision"] + 1}
    remove = []
    if deleted:
        sets["photoDeletedAt"] = now_iso()
        remove = ["GSI3PK", "GSI3SK"]
    final = write_check(sub, check_id, sets, remove, condition="#st = :a", names={"#st": "status"},
                        values={":a": "ANALYZING"})
    metrics.emit("AnalyzeLatencyMs", (db.now_epoch() - started_at) * 1000, unit="Milliseconds", outcome=status)
    event("ANALYSIS_COMPLETED", sub, checkId=check_id, outcome=status, coLevel=assessment["coLevel"])
    return ok(check_view(sub, final))


# --------------------------------------------------------------------------- POST /v1/checks/{id}/answers
ANSWERS_SCHEMA = _schema({"answers": {"type": "array", "minItems": 1, "maxItems": 3, "items": _schema({
    "questionId": {"enum": QUESTION_IDS}, "sourceRef": {"type": ["string", "null"], "maxLength": 8},
    "answer": {"enum": ANSWER_VALUES}}, ["questionId", "sourceRef", "answer"])}}, ["answers"])


def answer_check(req: Request):
    body = req.json()
    validate_body(ANSWERS_SCHEMA, body)
    key, sub, check_id = req.idempotency_key(), req.caller.sub, valid_check_id(req.path.get("checkId"))

    def run():
        item = load_check(sub, check_id)
        if item["status"] != "NEEDS_CLARIFICATION":
            raise ApiError("CHECK_STATE_CONFLICT")
        pending = [(q["questionId"], q["sourceRef"]) for q in item["assessment"]["questions"]]
        given = [(a["questionId"], a["sourceRef"]) for a in body["answers"]]
        if len(set(given)) != len(given):
            raise ApiError("VALIDATION_FAILED", [{"field": "answers", "reason": "duplicate"}])
        if any(g not in pending for g in given):
            raise ApiError("ANSWER_NOT_EXPECTED")
        answers = list(body["answers"]) + [{"questionId": q, "sourceRef": r, "answer": "UNSURE"}
                                           for q, r in pending if (q, r) not in given]  # unanswered means UNSURE
        assessment, comparison, timeline = run_assessment(sub, item, answers)
        final = write_check(sub, check_id, {"status": "COMPLETE", "answers": answers, "assessment": assessment,
                                            "comparison": comparison, "timeline": timeline, "completedAt": now_iso(),
                                            "revision": item["revision"] + 1},
                            condition="#st = :n AND revision = :r", names={"#st": "status"},
                            values={":n": "NEEDS_CLARIFICATION", ":r": item["revision"]})
        return 200, check_view(sub, final)

    return _idempotent(req, sub, key, body, run)


# --------------------------------------------------------------------------- POST /v1/checks/{id}/after-fix
AFTER_FIX_SCHEMA = _schema({"declaredSources": _declared_schema()}, ["declaredSources"])


def after_fix_check(req: Request):
    body = req.json()
    validate_body(AFTER_FIX_SCHEMA, body)
    _check_declared(body["declaredSources"])
    key, sub, parent_id = req.idempotency_key(), req.caller.sub, valid_check_id(req.path.get("checkId"))

    def run():
        parent = load_check(sub, parent_id)
        now = db.now_epoch()
        max_age = config.get_int("afterFix/maxParentAgeHours", 12) * 3600
        max_depth = config.get_int("afterFix/maxDepth", 5)
        assessment = parent.get("assessment") or {}
        if (parent["status"] != "COMPLETE" or assessment.get("coLevel") in (None, "INCONCLUSIVE")
                or now - parse_iso(parent["createdAt"]) > max_age or parent.get("depth", 0) + 1 > max_depth):
            raise ApiError("PARENT_CHECK_INVALID")
        _check_quota(sub)
        carried = [f for f in assessment["facts"] if f["domain"] == "CO" and f["evidenceStatus"] in PRESENT]
        check_id, item = _photo_check(sub, now, purpose="AFTER_FIX", room_use=parent["roomUse"],
                                      declared=body["declaredSources"], room_id=parent.get("roomId"),
                                      profile=parent.get("roomProfile"), rules_version=parent["rulesVersion"],
                                      parent=parent_id, depth=parent.get("depth", 0) + 1, carried=carried)
        put_check(item)
        event("AFTER_FIX_CREATED", sub, checkId=check_id, parentCheckId=parent_id)
        return 201, _created_response(sub, check_id, now, parentCheckId=parent_id)

    return _idempotent(req, sub, key, body, run)


# --------------------------------------------------------------------------- POST /v1/checks/manual
MANUAL_SCHEMA = _schema({
    "roomUse": {"enum": ["SLEEPING", "BATHING", "OTHER"]},
    "declaredSources": _declared_schema(1),
    "windowOpenTonight": {"enum": ANSWER_VALUES}, "sealing": {"enum": ANSWER_VALUES},
    "roomSize": {"enum": ["SMALL", "MEDIUM", "LARGE", "UNSURE"]},
    "roomId": {"type": "string", "maxLength": 64}, "roomProfile": {"type": "object"},
    "replacesCheckId": {"type": "string", "maxLength": 64},
}, ["roomUse", "declaredSources", "windowOpenTonight", "sealing"])


def manual_check(req: Request):
    body = req.json()
    validate_body(MANUAL_SCHEMA, body)
    _check_declared(body["declaredSources"])
    has_profile = body.get("roomId") is not None or body.get("roomProfile") is not None
    if has_profile == ("roomSize" in body):
        raise ApiError("VALIDATION_FAILED", [{"field": "roomSize", "reason": "required_without_profile_absent_with_one"}])
    key, sub = req.idempotency_key(), req.caller.sub

    def run():
        room_id, profile = snapshot_profile(sub, body, body["roomUse"])
        replaces = body.get("replacesCheckId")
        if replaces is not None:
            old = load_check(sub, replaces)
            if old["status"] != "FAILED":
                raise ApiError("VALIDATION_FAILED", [{"field": "replacesCheckId", "reason": "not_a_failed_check"}])
        _check_quota(sub)
        now = db.now_epoch()
        check_id = new_id("check")
        item = new_check_item(sub, check_id, now, source="MANUAL", purpose="INITIAL", room_use=body["roomUse"],
                              declared=body["declaredSources"], room_id=room_id, room_profile=profile,
                              rules_version=config.get("engine/rulesVersion", DEFAULT_RULES))
        facts = {"windowOpenTonight": body["windowOpenTonight"], "sealing": body["sealing"]}
        if "roomSize" in body:
            facts["roomSize"] = body["roomSize"]
        item.update(manualRoomFacts=facts, status="COMPLETE", completedAt=now_iso(now))
        if replaces:
            item["replacesCheckId"] = replaces
        assessment, comparison, timeline = run_assessment(sub, item)
        item.update(assessment=assessment, comparison=comparison, timeline=timeline)
        put_check(item)
        event("CHECK_CREATED", sub, checkId=check_id, purpose="INITIAL", source="MANUAL")
        return 201, check_view(sub, db.to_json(db.to_ddb(item)))

    return _idempotent(req, sub, key, body, run)


# --------------------------------------------------------------------------- GET, list, delete
def get_check(req: Request):
    sub = req.caller.sub
    return ok(check_view(sub, load_check(sub, req.path.get("checkId"))))


def list_checks(req: Request):
    sub = req.caller.sub
    unknown = set(req.query) - {"limit", "cursor"}
    try:
        limit = int(req.query.get("limit", 20))
    except ValueError:
        limit = 0
    if unknown or not 1 <= limit <= 20:
        raise ApiError("VALIDATION_FAILED", [{"field": "limit", "reason": "1_to_20"}])
    kwargs = {"KeyConditionExpression": "PK = :pk AND begins_with(SK, :p)",
              "ExpressionAttributeValues": {":pk": check_pk(sub), ":p": "CHECK#"}, "ScanIndexForward": False,
              "Limit": limit}
    cursor = req.query.get("cursor")
    if cursor:  # the cursor carries only a sort key; the partition always comes from the caller
        try:
            sort_key = base64.urlsafe_b64decode(cursor.encode()).decode()
        except Exception:  # noqa: BLE001
            sort_key = ""
        if not re.fullmatch(r"CHECK#chk_[0-9A-Za-z]{26}", sort_key):
            raise ApiError("VALIDATION_FAILED", [{"field": "cursor", "reason": "invalid"}])
        kwargs["ExclusiveStartKey"] = {"PK": check_pk(sub), "SK": sort_key}
    page = db.table().query(**kwargs)
    last = page.get("LastEvaluatedKey")
    return ok({"items": [check_view(sub, db.to_json(i)) for i in page["Items"]],
               "nextCursor": base64.urlsafe_b64encode(last["SK"].encode()).decode() if last else None})


def delete_check(req: Request):
    sub, check_id = req.caller.sub, valid_check_id(req.path.get("checkId"))
    load_check(sub, check_id)
    try:
        s3_client().delete_object(Bucket=os.environ["PHOTO_BUCKET"], Key=photo_key(sub, check_id))
    except ClientError:
        event("PHOTO_DELETE_FAILED", sub, checkId=check_id, path="user")
        metrics.emit("PhotoDeleteFailed", 1, path="user")
        raise ApiError("DEPENDENCY_UNAVAILABLE")
    db.delete_item(check_pk(sub), check_sk(check_id))
    return response(204)


# --------------------------------------------------------------------------- GET /v1/checks/{id}/timeline
def get_timeline(req: Request):
    sub, check_id = req.caller.sub, valid_check_id(req.path.get("checkId"))
    unknown = set(req.query) - TIMELINE_QUERY
    if unknown:
        raise ApiError("VALIDATION_FAILED", [{"field": sorted(unknown)[0], "reason": "unknown_parameter"}])
    overrides = {}
    for name in TIMELINE_QUERY:
        if name in req.query:
            value = req.query[name]
            if name in ("lengthM", "widthM", "heightM"):
                try:
                    value = float(value)
                except ValueError:
                    raise ApiError("VALIDATION_FAILED", [{"field": name, "reason": "number"}])
                if not math.isfinite(value):
                    raise ApiError("VALIDATION_FAILED", [{"field": name, "reason": "number"}])
            overrides[name] = value
    item = load_check(sub, check_id)
    if item["status"] not in ("NEEDS_CLARIFICATION", "COMPLETE") or not item.get("timeline"):
        raise ApiError("CHECK_STATE_CONFLICT")
    quota.consume(sub, "TIMELINE", 60, "RATE_LIMITED", window_sec=600)
    timeline = engine_call(compute_timeline, item["assessment"], item["roomUse"],
                           rooms.timeline_profile(item.get("roomProfile")), overrides)
    return ok(timeline)


# --------------------------------------------------------------------------- rooms
def room_view(sub: str, item: dict) -> dict:
    profile = rooms.unseal(sub, item)
    return {**profile, "roomId": item["SK"].split("#", 1)[1], "derivedSizeClass": item["derivedSizeClass"],
            "volumeM3": item.get("volumeM3"), "updatedAt": item["updatedAt"], "version": item["version"]}


def list_rooms(req: Request):
    sub = req.caller.sub
    items = db.query_prefix(db.user_pk(sub), "ROOM#")
    return ok({"items": [room_view(sub, db.to_json(i)) for i in items]})


def _rooms_counter_key(sub):
    return {"PK": db.user_pk(sub), "SK": "QUOTA#ROOMS"}


def put_room(req: Request):
    body = req.json()
    room_id = req.path.get("roomId", "")
    if not ROOM_ID_RE.match(room_id):
        raise ApiError("VALIDATION_FAILED", [{"field": "roomId", "reason": "format"}])
    validate_body(rooms.ROOM_PUT_SCHEMA, body)
    version = body.get("version")
    profile = rooms.validate_profile({k: v for k, v in body.items() if k != "version"})
    key, sub = req.idempotency_key(), req.caller.sub

    def run():
        rooms.require_accepted_buddy(sub, profile["primaryBuddySub"])
        sk, now = f"ROOM#{room_id}", db.now_epoch()
        existing = db.get_item(db.user_pk(sub), sk)
        item = {"PK": db.user_pk(sub), "SK": sk, **rooms.seal(sub, profile), "updatedAt": now_iso(now)}
        table = os.environ["TABLE_NAME"]
        if existing:
            if version is None or int(existing["version"]) != version:
                raise ApiError("CHECK_STATE_CONFLICT")
            item["version"] = version + 1
            try:
                db.put_item(db.to_ddb(item), condition="#v = :v", names={"#v": "version"}, values={":v": version})
            except ClientError as exc:
                if db.is_conditional_failure(exc):
                    raise ApiError("CHECK_STATE_CONFLICT")
                raise
        else:
            if version not in (None, 0):
                raise ApiError("CHECK_STATE_CONFLICT")
            item["version"] = 1
            limit = config.get_int("limits/roomsPerUser", 5)
            try:  # the counter and the room change together (15.5)
                db.transact_write([
                    {"Update": {"TableName": table, "Key": _rooms_counter_key(sub),
                                "UpdateExpression": "ADD #c :one",
                                "ConditionExpression": "attribute_not_exists(#c) OR #c < :limit",
                                "ExpressionAttributeNames": {"#c": "count"},
                                "ExpressionAttributeValues": {":one": 1, ":limit": limit}}},
                    {"Put": {"TableName": table, "Item": db.to_ddb(item), "ConditionExpression": "attribute_not_exists(PK)"}},
                ])
            except ClientError as exc:
                if db.is_conditional_failure(exc):
                    raise ApiError("ROOM_LIMIT_REACHED")
                raise
        event("ROOM_SAVED", sub, roomId=room_id)
        return 200, room_view(sub, db.to_json(db.to_ddb(item)))

    return _idempotent(req, sub, key, {k: v for k, v in body.items()} | {"roomId": room_id}, run)


def delete_room(req: Request):
    sub, room_id = req.caller.sub, req.path.get("roomId", "")
    if not ROOM_ID_RE.match(room_id) or not db.get_item(db.user_pk(sub), f"ROOM#{room_id}"):
        raise ApiError("NOT_FOUND")
    table = os.environ["TABLE_NAME"]
    try:
        db.transact_write([
            {"Delete": {"TableName": table, "Key": {"PK": db.user_pk(sub), "SK": f"ROOM#{room_id}"},
                        "ConditionExpression": "attribute_exists(PK)"}},
            {"Update": {"TableName": table, "Key": _rooms_counter_key(sub),
                        "UpdateExpression": "SET #c = if_not_exists(#c, :one) - :one",
                        "ExpressionAttributeNames": {"#c": "count"}, "ExpressionAttributeValues": {":one": 1}}},
        ])
    except ClientError as exc:
        if db.is_conditional_failure(exc):
            raise ApiError("NOT_FOUND")
        raise
    return response(204)


# --------------------------------------------------------------------------- routing
ROUTES = {
    "POST /v1/checks": create_check,
    "POST /v1/checks/manual": manual_check,
    "GET /v1/checks": list_checks,
    "GET /v1/checks/{checkId}": get_check,
    "DELETE /v1/checks/{checkId}": delete_check,
    "POST /v1/checks/{checkId}/analyze": analyze_check,
    "POST /v1/checks/{checkId}/answers": answer_check,
    "POST /v1/checks/{checkId}/after-fix": after_fix_check,
    "GET /v1/checks/{checkId}/timeline": get_timeline,
    "GET /v1/rooms": list_rooms,
    "PUT /v1/rooms/{roomId}": put_room,
    "DELETE /v1/rooms/{roomId}": delete_room,
}


@handle
def handler(event_, context):
    fn = ROUTES.get(event_.get("routeKey", ""))
    if fn is None:
        raise ApiError("NOT_FOUND")
    return fn(request_from_event(event_))
