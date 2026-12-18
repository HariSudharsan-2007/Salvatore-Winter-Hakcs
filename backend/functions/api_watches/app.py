"""Watches and Demo Mode API handler (Blueprint 12.10, 12.12, 14.5, 14.9)."""
from __future__ import annotations

import base64
import hashlib
import json
import os
import re
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from pathlib import Path
from typing import Any

import boto3
from aws_lambda_powertools import Logger
from boto3.dynamodb.conditions import Key
from botocore.exceptions import ClientError
from ulid import ULID

from bk.acks import AckError, process_ack

logger = Logger(service="api-watches")

IST = timezone(timedelta(hours=5, minutes=30))
IDEM_RE = re.compile(r"^[A-Za-z0-9:_-]{8,64}$")
OPEN_INCIDENT = {"INCIDENT_OPEN", "HELP_REQUESTED", "NO_RESPONSE"}
EMERGENCY_TEXT_IDS = [f"TXT_EMERGENCY_{i}" for i in range(1, 6)]

PRESET_TITLES = {
    "PRE_ANGITHI_ROOM": "TXT_PRESET_ANGITHI_ROOM",
    "PRE_GEYSER_BATHROOM": "TXT_PRESET_GEYSER_BATHROOM",
    "PRE_ROOM_HEATER": "TXT_PRESET_ROOM_HEATER",
}


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _iso(dt: datetime) -> str:
    return dt.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _parse_iso(val: str) -> datetime:
    return datetime.fromisoformat(val.replace("Z", "+00:00")).astimezone(timezone.utc)


def _epoch(dt: datetime) -> int:
    return int(dt.timestamp())


def _ulid(prefix: str) -> str:
    return f"{prefix}_{ULID()}"


def _to_native(obj: Any) -> Any:
    if isinstance(obj, Decimal):
        return int(obj) if obj % 1 == 0 else float(obj)
    if isinstance(obj, set):
        return sorted(obj)
    if isinstance(obj, dict):
        return {k: _to_native(v) for k, v in obj.items()}
    if isinstance(obj, list):
        return [_to_native(v) for v in obj]
    return obj


def _table():
    return boto3.resource("dynamodb").Table(os.environ["TABLE_NAME"])


def _ddb():
    return boto3.client("dynamodb")


def _sfn():
    return boto3.client("stepfunctions")


def _s3():
    return boto3.client("s3")


def _kms():
    return boto3.client("kms")


def _resp(status: int, body: dict[str, Any], headers: dict[str, str] | None = None) -> dict[str, Any]:
    hdrs = {"Content-Type": "application/json; charset=utf-8"}
    if headers:
        hdrs.update(headers)
    return {"statusCode": status, "headers": hdrs, "body": json.dumps(body)}


def _err(status: int, code: str, req_id: str, details: list[dict[str, str]] | None = None) -> dict[str, Any]:
    err: dict[str, Any] = {"code": code, "messageId": f"TXT_ERR_{code}", "requestId": req_id}
    if details:
        err["details"] = details
    return _resp(status, {"error": err})


def _header(event: dict[str, Any], name: str) -> str | None:
    for k, v in (event.get("headers") or {}).items():
        if k.lower() == name.lower():
            return v
    return None


def _claims(event: dict[str, Any]) -> dict[str, Any]:
    return (((event.get("requestContext") or {}).get("authorizer") or {}).get("jwt") or {}).get("claims") or {}


def _groups(claims: dict[str, Any]) -> set[str]:
    raw = claims.get("cognito:groups")
    if isinstance(raw, list):
        return set(raw)
    if isinstance(raw, str):
        cleaned = raw.strip().lstrip("[").rstrip("]")
        return {g.strip() for g in cleaned.replace(",", " ").split() if g.strip()}
    return set()


def _require_idem(event: dict[str, Any]) -> str:
    key = _header(event, "Idempotency-Key")
    if not key:
        raise AckError(400, "IDEMPOTENCY_KEY_REQUIRED")
    if not IDEM_RE.match(key):
        raise AckError(400, "VALIDATION_FAILED")
    return key


def _parse_body(event: dict[str, Any]) -> dict[str, Any]:
    try:
        data = json.loads(event.get("body") or "{}")
    except json.JSONDecodeError:
        raise AckError(400, "VALIDATION_FAILED")
    if not isinstance(data, dict):
        raise AckError(400, "VALIDATION_FAILED")
    return data


def _load_presets() -> dict[str, Any]:
    try:
        from bk import presets as presets_mod
        return presets_mod.load()
    except Exception:
        p = Path(__file__).resolve().parents[2] / "layers/shared/python/bk/presets/demo-presets.2026-12-17.1.json"
        return json.loads(p.read_text(encoding="utf-8"))


def _list_contacts(table, owner_sub: str) -> list[dict[str, Any]]:
    items = table.query(
        KeyConditionExpression=Key("PK").eq(f"USER#{owner_sub}") & Key("SK").begins_with("CONTACT#")
    ).get("Items", [])
    return [_to_native(i) for i in items]


def _get_latest_cycle(table, watch_id: str) -> dict[str, Any] | None:
    items = table.query(
        KeyConditionExpression=Key("PK").eq(f"WATCH#{watch_id}") & Key("SK").begins_with("CYCLE#"),
        ScanIndexForward=False,
        Limit=1,
    ).get("Items", [])
    return _to_native(items[0]) if items else None


def _get_current(table, watch_id: str) -> dict[str, Any]:
    item = table.get_item(Key={"PK": f"WATCH#{watch_id}", "SK": "CURRENT"}).get("Item")
    return _to_native(item) if item else {}


def _sim_now(sim: dict[str, Any], real_now: datetime) -> datetime:
    sim_start = _parse_iso(sim["simStartAt"])
    real_start = _parse_iso(sim.get("realStartAt") or _iso(real_now))
    rate = int(sim.get("clockRate", 60))
    offset = int(sim.get("offsetSec", 0))
    elapsed = max(0.0, (real_now - real_start).total_seconds())
    return sim_start + timedelta(seconds=elapsed * rate + offset)


def _cycle_view(cycle: dict[str, Any] | None) -> dict[str, Any] | None:
    if not cycle:
        return None
    return {
        "cycleSeq": int(cycle["cycleSeq"]),
        "kind": cycle.get("kind", "CHECKIN"),
        "status": cycle["status"],
        "startedAt": cycle["startedAt"],
        "incidentOpenedAt": cycle.get("incidentOpenedAt"),
        "alertedRoles": sorted(cycle.get("alertedRoles") or []),
        "resolvedBy": cycle.get("resolvedBy"),
        "helpRequestedBy": cycle.get("helpRequestedBy"),
        "closeOutcome": cycle.get("closeOutcome"),
    }


def _watch_view(table, watch: dict[str, Any], include_contacts: bool) -> dict[str, Any]:
    watch_id = watch["watchId"]
    current = _get_current(table, watch_id)
    cycle = _get_latest_cycle(table, watch_id)
    sim_view = None
    if watch.get("demo") and watch.get("sim"):
        sim_view = {
            "simNow": _iso(_sim_now(watch["sim"], _now())),
            "clockRate": int(watch["sim"].get("clockRate", 60)),
        }
    contacts_out = []
    if include_contacts:
        primary = watch.get("primaryBuddySub")
        for c in _list_contacts(table, watch["ownerSub"]):
            c_sub = c["SK"].split("#", 1)[1]
            contacts_out.append({
                "contactSub": c_sub,
                "displayName": c.get("contactDisplayName") or "Contact",
                "role": c.get("role", "FAMILY"),
                "primary": c_sub == primary,
            })
    return {
        "watchId": watch_id,
        "mode": watch["mode"],
        "status": watch["status"],
        "demo": bool(watch.get("demo")),
        "sim": sim_view,
        "endReason": watch.get("endReason"),
        "checkId": watch.get("checkId"),
        "startAt": watch["startAt"],
        "endAt": watch.get("endAt"),
        "intervalMin": watch.get("intervalMin"),
        "showerMin": watch.get("showerMin"),
        "nextCheckAt": watch.get("nextCheckAt"),
        "stage": current.get("stage", "NONE"),
        "currentCycle": _cycle_view(cycle),
        "contacts": contacts_out,
        "createdAt": watch["createdAt"],
    }


def _start_watch_core(
    table,
    owner_sub: str,
    *,
    mode: str,
    check_id: str | None,
    end_at: str | None,
    interval_min: int | None,
    shower_min: int | None,
    primary_buddy: str | None,
    demo: bool,
    sim: dict[str, Any] | None = None,
    demo_session_id: str | None = None,
) -> dict[str, Any]:
    now = _now()
    now_iso = _iso(now)
    watch_id = _ulid("wch")
    table_name = os.environ["TABLE_NAME"]

    watch_item: dict[str, Any] = {
        "PK": f"WATCH#{watch_id}",
        "SK": "META",
        "watchId": watch_id,
        "ownerSub": owner_sub,
        "mode": mode,
        "status": "ACTIVE",
        "checkId": check_id,
        "startAt": sim["simStartAt"] if (demo and sim) else now_iso,
        "endAt": end_at,
        "intervalMin": interval_min,
        "showerMin": shower_min,
        "primaryBuddySub": primary_buddy,
        "lastCycleSeq": 0,
        "createdAt": now_iso,
        "updatedAt": now_iso,
        "version": 1,
        "GSI2PK": f"OWNER#{owner_sub}",
        "GSI2SK": f"WATCH#{now_iso}#{watch_id}",
    }
    if demo:
        watch_item["demo"] = True
        watch_item["sim"] = sim
        watch_item["demoSessionId"] = demo_session_id
        watch_item["ttl"] = _epoch(now + timedelta(hours=24))

    active_item: dict[str, Any] = {
        "PK": {"S": f"USER#{owner_sub}"},
        "SK": {"S": "ACTIVEWATCH"},
        "watchId": {"S": watch_id},
        "createdAt": {"S": now_iso},
    }
    if demo:
        active_item["demo"] = {"BOOL": True}

    try:
        _ddb().transact_write_items(
            TransactItems=[
                {
                    "Put": {
                        "TableName": table_name,
                        "Item": active_item,
                        "ConditionExpression": "attribute_not_exists(PK)",
                    }
                }
            ]
        )
    except ClientError as exc:
        if exc.response["Error"]["Code"] == "TransactionCanceledException":
            raise AckError(409, "WATCH_ALREADY_ACTIVE")
        raise

    table.put_item(Item=watch_item)

    sm_arn = os.environ.get("STATE_MACHINE_ARN", "")
    try:
        if sm_arn:
            _sfn().start_execution(
                stateMachineArn=sm_arn,
                name=watch_id,
                input=json.dumps({"watchId": watch_id}),
            )
    except Exception:
        table.delete_item(Key={"PK": f"USER#{owner_sub}", "SK": "ACTIVEWATCH"})
        table.update_item(
            Key={"PK": f"WATCH#{watch_id}", "SK": "META"},
            UpdateExpression="SET #st = :f, endReason = :r",
            ExpressionAttributeNames={"#st": "status"},
            ExpressionAttributeValues={":f": "FAILED", ":r": "SYSTEM_FAILURE"},
        )
        raise AckError(503, "DEPENDENCY_UNAVAILABLE")

    return watch_item


# ------------------------- Watch endpoints -------------------------

def create_watch(event: dict[str, Any], sub: str, req_id: str) -> dict[str, Any]:
    _require_idem(event)
    body = _parse_body(event)
    mode = body.get("mode")
    if mode not in ("NIGHT", "SHOWER"):
        return _err(400, "VALIDATION_FAILED", req_id)
    if body.get("startAt"):
        return _err(400, "VALIDATION_FAILED", req_id, [{"field": "startAt", "reason": "immediate start only"}])

    table = _table()
    contacts = _list_contacts(table, sub)
    if not contacts:
        return _err(409, "CONTACT_REQUIRED", req_id)

    check_id = body.get("checkId")
    primary_buddy = None
    if check_id:
        chk = table.get_item(Key={"PK": f"USER#{sub}", "SK": f"CHECK#{check_id}"}).get("Item")
        if not chk:
            return _err(404, "NOT_FOUND", req_id)
        if chk.get("demo"):
            return _err(400, "VALIDATION_FAILED", req_id)
        primary_buddy = (chk.get("roomProfile") or {}).get("primaryBuddySub")

    end_at = None
    interval_min = None
    shower_min = None
    if mode == "NIGHT":
        end_at = body.get("endAt")
        interval_min = body.get("intervalMin")
        if not end_at or interval_min not in (30, 45, 60, 90, 120):
            return _err(400, "VALIDATION_FAILED", req_id)
    else:
        shower_min = int(body.get("showerMin") or 15)
        if not (5 <= shower_min <= 30):
            return _err(400, "VALIDATION_FAILED", req_id)

    watch = _start_watch_core(
        table, sub, mode=mode, check_id=check_id, end_at=end_at,
        interval_min=interval_min, shower_min=shower_min, primary_buddy=primary_buddy, demo=False,
    )
    return _resp(201, _watch_view(table, watch, True))


def get_active_watch(sub: str) -> dict[str, Any]:
    table = _table()
    aw = table.get_item(Key={"PK": f"USER#{sub}", "SK": "ACTIVEWATCH"}).get("Item")
    if not aw:
        return _resp(200, {"watch": None})
    watch = table.get_item(Key={"PK": f"WATCH#{aw['watchId']}", "SK": "META"}).get("Item")
    if not watch:
        return _resp(200, {"watch": None})
    return _resp(200, {"watch": _watch_view(table, _to_native(watch), True)})


def get_watch(watch_id: str, sub: str, req_id: str) -> dict[str, Any]:
    table = _table()
    watch = table.get_item(Key={"PK": f"WATCH#{watch_id}", "SK": "META"}).get("Item")
    if not watch:
        return _err(404, "NOT_FOUND", req_id)
    watch = _to_native(watch)
    is_owner = watch["ownerSub"] == sub
    if not is_owner:
        c = table.get_item(Key={"PK": f"USER#{watch['ownerSub']}", "SK": f"CONTACT#{sub}"}).get("Item")
        if not c:
            return _err(404, "NOT_FOUND", req_id)
    return _resp(200, _watch_view(table, watch, is_owner))


def cancel_watch(watch_id: str, sub: str, req_id: str) -> dict[str, Any]:
    table = _table()
    watch = table.get_item(Key={"PK": f"WATCH#{watch_id}", "SK": "META"}).get("Item")
    if not watch or watch["ownerSub"] != sub:
        return _err(404, "NOT_FOUND", req_id)
    watch = _to_native(watch)

    if watch["status"] == "CANCELLING":
        return _resp(202, _watch_view(table, watch, True))
    if watch["status"] in ("COMPLETED", "CANCELLED", "FAILED"):
        return _err(409, "WATCH_NOT_ACTIVE", req_id)

    cycle = _get_latest_cycle(table, watch_id)
    if cycle and cycle["status"] in ("HELP_REQUESTED", "NO_RESPONSE"):
        return _err(409, "WATCH_CANCEL_BLOCKED", req_id)

    now_iso = _iso(_now())
    table.update_item(
        Key={"PK": f"WATCH#{watch_id}", "SK": "META"},
        UpdateExpression="SET #st = :c, endReason = :r, updatedAt = :now",
        ExpressionAttributeNames={"#st": "status"},
        ExpressionAttributeValues={":c": "CANCELLING", ":r": "USER_CANCELLED", ":now": now_iso},
    )
    if cycle and cycle["status"] in ("AWAITING_CHECKIN", "INCIDENT_OPEN"):
        table.update_item(
            Key={"PK": f"WATCH#{watch_id}", "SK": f"CYCLE#{cycle['cycleSeq']:06d}"},
            UpdateExpression="SET #st = :res, resolvedBy = :rb",
            ExpressionAttributeNames={"#st": "status"},
            ExpressionAttributeValues={
                ":res": "RESOLVED_OK",
                ":rb": {"actorRole": "SLEEPER", "attestation": "SELF", "at": now_iso, "via": "CANCEL"},
            },
        )
    if watch.get("executionArn"):
        try:
            _sfn().stop_execution(executionArn=watch["executionArn"], cause="USER_CANCELLED")
        except ClientError:
            pass
    watch["status"] = "CANCELLING"
    return _resp(202, _watch_view(table, watch, True))


def request_help(event: dict[str, Any], watch_id: str, sub: str, req_id: str) -> dict[str, Any]:
    idem = _require_idem(event)
    table = _table()
    watch = table.get_item(Key={"PK": f"WATCH#{watch_id}", "SK": "META"}).get("Item")
    if not watch:
        return _err(404, "NOT_FOUND", req_id)
    watch = _to_native(watch)
    if watch["ownerSub"] == sub:
        role = "SLEEPER"
    else:
        c = table.get_item(Key={"PK": f"USER#{watch['ownerSub']}", "SK": f"CONTACT#{sub}"}).get("Item")
        if not c:
            return _err(404, "NOT_FOUND", req_id)
        role = c["role"]

    status, res = process_ack(
        watch_id=watch_id, cycle_seq=None, ping_id=None, actor_sub=sub,
        actor_role=role, outcome="ACK_HELP", attestation=None, channel="JWT", idem_key=idem,
    )
    return _resp(status, res)


def get_incident(watch_id: str, sub: str, req_id: str) -> dict[str, Any]:
    table = _table()
    watch = table.get_item(Key={"PK": f"WATCH#{watch_id}", "SK": "META"}).get("Item")
    if not watch:
        return _err(404, "NOT_FOUND", req_id)
    watch = _to_native(watch)
    owner_sub = watch["ownerSub"]
    is_owner = owner_sub == sub
    viewer_role = "SLEEPER"
    if not is_owner:
        c = table.get_item(Key={"PK": f"USER#{owner_sub}", "SK": f"CONTACT#{sub}"}).get("Item")
        if not c:
            return _err(404, "NOT_FOUND", req_id)
        viewer_role = c["role"]

    cycle = _get_latest_cycle(table, watch_id)
    profile = _to_native(table.get_item(Key={"PK": f"USER#{owner_sub}", "SK": "PROFILE"}).get("Item") or {})
    incident = _cycle_view(cycle) if (cycle and cycle["status"] in OPEN_INCIDENT) else None

    address = None
    if not is_owner and incident and viewer_role in set(cycle.get("alertedRoles") or []):
        cipher = profile.get("addressCipher")
        if cipher:
            try:
                pt = _kms().decrypt(
                    CiphertextBlob=base64.b64decode(cipher),
                    EncryptionContext={"userSub": owner_sub},
                )["Plaintext"].decode("utf-8")
                address = json.loads(pt)
                logger.info({"event": "ADDRESS_DISCLOSED", "watchId": watch_id, "cycleSeq": cycle["cycleSeq"], "role": viewer_role})
            except Exception:
                pass

    return _resp(200, {
        "watchId": watch_id,
        "ownerDisplayName": profile.get("displayName") or "Sleeper",
        "incident": incident,
        "address": address,
        "emergencyTextIds": EMERGENCY_TEXT_IDS,
        "lastCheckInOkAt": watch.get("lastCheckInOkAt"),
    })


def close_incident(event: dict[str, Any], watch_id: str, sub: str, req_id: str) -> dict[str, Any]:
    _require_idem(event)
    body = _parse_body(event)
    close_outcome = body.get("closeOutcome")
    if close_outcome not in ("HANDLED", "FALSE_ALARM"):
        return _err(400, "VALIDATION_FAILED", req_id)

    table = _table()
    watch = table.get_item(Key={"PK": f"WATCH#{watch_id}", "SK": "META"}).get("Item")
    if not watch:
        return _err(404, "NOT_FOUND", req_id)
    watch = _to_native(watch)
    cycle = _get_latest_cycle(table, watch_id)
    if not cycle or cycle["status"] not in ("HELP_REQUESTED", "NO_RESPONSE"):
        return _err(409, "INCIDENT_NOT_OPEN", req_id)

    if watch["ownerSub"] == sub:
        role = "SLEEPER"
    else:
        c = table.get_item(Key={"PK": f"USER#{watch['ownerSub']}", "SK": f"CONTACT#{sub}"}).get("Item")
        if not c or c["role"] not in set(cycle.get("alertedRoles") or []):
            return _err(403, "FORBIDDEN", req_id)
        role = c["role"]

    seq = int(cycle["cycleSeq"])
    now_iso = _iso(_now())
    table.update_item(
        Key={"PK": f"WATCH#{watch_id}", "SK": f"CYCLE#{seq:06d}"},
        UpdateExpression="SET #st = :cl, closeOutcome = :co, closedAt = :now",
        ExpressionAttributeNames={"#st": "status"},
        ExpressionAttributeValues={":cl": "CLOSED", ":co": close_outcome, ":now": now_iso},
    )

    cur = _get_current(table, watch_id)
    effect = "APPLIED_PENDING_WORKFLOW"
    if cur.get("stage") == "CLOSURE" and cur.get("taskToken"):
        try:
            _sfn().send_task_success(
                taskToken=cur["taskToken"],
                output=json.dumps({
                    "outcome": "INCIDENT_CLOSED",
                    "ackId": None,
                    "cycleSeq": seq,
                    "actorRole": role,
                    "channel": "JWT",
                    "targetSimTime": None,
                    "attestation": None,
                    "closeOutcome": close_outcome,
                }),
            )
            effect = "APPLIED"
        except ClientError:
            pass
    return _resp(200 if effect == "APPLIED" else 202, {"cycleSeq": seq, "cycleStatus": "CLOSED", "effect": effect})


# ------------------------- Demo endpoints -------------------------

def list_demo_presets() -> dict[str, Any]:
    data = _load_presets()
    items = []
    for p in data.get("presets") or data.get("items") or []:
        pid = p["presetId"]
        item = dict(p)
        item.setdefault("titleTextId", PRESET_TITLES.get(pid, f"TXT_PRESET_{pid}"))
        item.setdefault("photoPath", f"/demo/{pid}.jpg")
        items.append(item)
    return _resp(200, {"version": data.get("version", "demo-presets.2026-12-17.1"), "items": items})


def create_demo_session(event: dict[str, Any], sub: str, req_id: str) -> dict[str, Any]:
    _require_idem(event)
    body = _parse_body(event)
    preset_id = body.get("presetId")
    data = _load_presets()
    presets_list = data.get("presets") or data.get("items") or []
    preset = next((p for p in presets_list if p["presetId"] == preset_id), None)
    if not preset:
        return _err(400, "VALIDATION_FAILED", req_id)

    table = _table()
    if table.get_item(Key={"PK": f"USER#{sub}", "SK": "ACTIVEWATCH"}).get("Item"):
        return _err(409, "WATCH_ALREADY_ACTIVE", req_id)

    now = _now()
    now_iso = _iso(now)
    ttl_24h = _epoch(now + timedelta(hours=24))
    session_id = _ulid("dms")
    check_id = _ulid("chk")
    photo_key = f"u/{sub}/{check_id}.jpg"
    bucket = os.environ.get("PHOTO_BUCKET", "")

    rp = dict(preset["roomProfile"])
    table.put_item(Item={
        "PK": f"USER#{sub}",
        "SK": f"CHECK#{check_id}",
        "checkId": check_id,
        "ownerSub": sub,
        "status": "CREATED",
        "source": "PHOTO",
        "purpose": "INITIAL",
        "demo": True,
        "roomUse": rp["roomUse"],
        "declaredSources": preset.get("declaredSources", []),
        "roomProfile": rp,
        "photoKey": photo_key,
        "revision": 1,
        "createdAt": now_iso,
        "ttl": ttl_24h,
        "GSI3PK": "MAINT#PHOTO",
        "GSI3SK": _iso(now + timedelta(hours=1)),
    })
    table.put_item(Item={
        "PK": f"USER#{sub}",
        "SK": f"DEMO#{session_id}",
        "sessionId": session_id,
        "presetId": preset_id,
        "presetVersion": data.get("version", "demo-presets.2026-12-17.1"),
        "checkId": check_id,
        "createdAt": now_iso,
        "demo": True,
        "ttl": ttl_24h,
    })

    upload = {"url": "", "fields": {}, "maxBytes": 3145728, "contentType": "image/jpeg"}
    if bucket:
        post = _s3().generate_presigned_post(
            Bucket=bucket,
            Key=photo_key,
            Fields={"Content-Type": "image/jpeg"},
            Conditions=[
                ["content-length-range", 1024, 3145728],
                {"Content-Type": "image/jpeg"},
                {"key": photo_key},
            ],
            ExpiresIn=300,
        )
        upload = {"url": post["url"], "fields": post["fields"], "maxBytes": 3145728, "contentType": "image/jpeg"}

    logger.info({"event": "DEMO_SESSION_CREATED", "sessionId": session_id, "presetId": preset_id})
    return _resp(201, {
        "sessionId": session_id,
        "checkId": check_id,
        "upload": upload,
        "uploadExpiresAt": _iso(now + timedelta(seconds=300)),
        "photoPath": f"/demo/{preset_id}.jpg",
    })


def start_demo_watch(event: dict[str, Any], session_id: str, sub: str, req_id: str) -> dict[str, Any]:
    _require_idem(event)
    table = _table()
    sess = table.get_item(Key={"PK": f"USER#{sub}", "SK": f"DEMO#{session_id}"}).get("Item")
    if not sess:
        return _err(404, "NOT_FOUND", req_id)
    sess = _to_native(sess)

    chk = table.get_item(Key={"PK": f"USER#{sub}", "SK": f"CHECK#{sess['checkId']}"}).get("Item")
    if not chk or chk.get("status") not in ("COMPLETE", "NEEDS_CLARIFICATION"):
        return _err(409, "CHECK_STATE_CONFLICT", req_id)

    contacts = _list_contacts(table, sub)
    test_contacts = [c for c in contacts if c.get("testContact")]
    if not test_contacts:
        return _err(409, "CONTACT_REQUIRED", req_id, [{"reason": "TEST_CONTACT_REQUIRED"}])

    data = _load_presets()
    presets_list = data.get("presets") or data.get("items") or []
    preset = next(p for p in presets_list if p["presetId"] == sess["presetId"])
    wcfg = preset["watch"]
    mode = wcfg["mode"]

    now = _now()
    today_ist = now.astimezone(IST).date()
    if mode == "NIGHT":
        sh, sm = map(int, wcfg.get("simStartLocal", "22:00").split(":"))
        eh, em = map(int, wcfg.get("simEndLocal", "06:00").split(":"))
        sim_start = datetime(today_ist.year, today_ist.month, today_ist.day, sh, sm, tzinfo=IST).astimezone(timezone.utc)
        sim_end = datetime(today_ist.year, today_ist.month, today_ist.day, eh, em, tzinfo=IST).astimezone(timezone.utc)
        if sim_end <= sim_start:
            sim_end += timedelta(days=1)
        end_at = _iso(sim_end)
        interval_min = int(wcfg.get("intervalMin", 60))
        shower_min = None
    else:
        sim_start = now
        end_at = None
        interval_min = None
        shower_min = int(wcfg.get("showerMin", 15))

    sim = {"simStartAt": _iso(sim_start), "realStartAt": _iso(now), "clockRate": 60, "offsetSec": 0}
    watch = _start_watch_core(
        table, sub, mode=mode, check_id=sess["checkId"], end_at=end_at,
        interval_min=interval_min, shower_min=shower_min, primary_buddy=None,
        demo=True, sim=sim, demo_session_id=session_id,
    )
    table.update_item(
        Key={"PK": f"USER#{sub}", "SK": f"DEMO#{session_id}"},
        UpdateExpression="SET watchId = :w",
        ExpressionAttributeValues={":w": watch["watchId"]},
    )
    return _resp(201, _watch_view(table, watch, True))


def fast_forward_demo(event: dict[str, Any], session_id: str, sub: str, req_id: str) -> dict[str, Any]:
    _require_idem(event)
    body = _parse_body(event)
    target = body.get("target")
    if not target:
        return _err(400, "VALIDATION_FAILED", req_id)

    table = _table()
    sess = table.get_item(Key={"PK": f"USER#{sub}", "SK": f"DEMO#{session_id}"}).get("Item")
    if not sess or not sess.get("watchId"):
        return _err(404, "NOT_FOUND", req_id)

    watch_id = sess["watchId"]
    watch = _to_native(table.get_item(Key={"PK": f"WATCH#{watch_id}", "SK": "META"}).get("Item") or {})
    if not watch or not watch.get("demo"):
        return _err(404, "NOT_FOUND", req_id)

    cur = _get_current(table, watch_id)
    if cur.get("stage") != "IDLE" or not cur.get("taskToken"):
        return _err(409, "DEMO_NOT_IDLE", req_id)

    now = _now()
    s_now = _sim_now(watch["sim"], now)
    if target in ("NEXT_CHECK", "END_OF_SHOWER"):
        target_dt = _parse_iso(watch["nextCheckSimAt"]) if watch.get("nextCheckSimAt") else (s_now + timedelta(minutes=15))
    else:
        try:
            hh, mm = map(int, str(target).split(":"))
        except Exception:
            return _err(400, "VALIDATION_FAILED", req_id)
        s_now_ist = s_now.astimezone(IST)
        cand = datetime(s_now_ist.year, s_now_ist.month, s_now_ist.day, hh, mm, tzinfo=IST)
        if cand < s_now_ist and hh < 12 <= s_now_ist.hour:
            cand += timedelta(days=1)
        target_dt = cand.astimezone(timezone.utc)
        if target_dt < s_now:
            return _err(422, "DEMO_TARGET_IN_PAST", req_id)

    signal = {
        "outcome": "FAST_FORWARD",
        "ackId": None,
        "cycleSeq": int(watch.get("lastCycleSeq", 0)),
        "actorRole": "SLEEPER",
        "channel": "JWT",
        "targetSimTime": _iso(target_dt),
        "attestation": None,
        "closeOutcome": None,
    }
    try:
        _sfn().send_task_success(taskToken=cur["taskToken"], output=json.dumps(signal))
    except ClientError:
        return _err(409, "DEMO_NOT_IDLE", req_id)

    return _resp(202, {"simNow": _iso(s_now), "targetSimTime": _iso(target_dt)})


def reset_demo(event: dict[str, Any], sub: str) -> dict[str, Any]:
    _require_idem(event)
    table = _table()
    deleted = 0

    aw = table.get_item(Key={"PK": f"USER#{sub}", "SK": "ACTIVEWATCH"}).get("Item")
    if aw and aw.get("demo"):
        w = table.get_item(Key={"PK": f"WATCH#{aw['watchId']}", "SK": "META"}).get("Item")
        if w:
            table.update_item(
                Key={"PK": f"WATCH#{aw['watchId']}", "SK": "META"},
                UpdateExpression="SET endReason = :r",
                ExpressionAttributeValues={":r": "DEMO_RESET"},
            )
            if w.get("executionArn"):
                try:
                    _sfn().stop_execution(executionArn=w["executionArn"], cause="DEMO_RESET")
                except ClientError:
                    pass
        table.delete_item(Key={"PK": f"USER#{sub}", "SK": "ACTIVEWATCH"})
        deleted += 1

    # Delete demo sessions, demo checks, and demo watch partitions
    user_items = table.query(KeyConditionExpression=Key("PK").eq(f"USER#{sub}")).get("Items", [])
    watch_ids: set[str] = set()
    for it in user_items:
        if it.get("demo") and (it["SK"].startswith("DEMO#") or it["SK"].startswith("CHECK#")):
            if it.get("watchId"):
                watch_ids.add(it["watchId"])
            table.delete_item(Key={"PK": it["PK"], "SK": it["SK"]})
            deleted += 1

    for wid in watch_ids:
        w_items = table.query(KeyConditionExpression=Key("PK").eq(f"WATCH#{wid}")).get("Items", [])
        for wi in w_items:
            table.delete_item(Key={"PK": wi["PK"], "SK": wi["SK"]})
            deleted += 1

    logger.info({"event": "DEMO_RESET", "deletedItems": deleted})
    return _resp(200, {"deletedItems": deleted})


def lambda_handler(event: dict[str, Any], context: Any) -> dict[str, Any]:
    req_id = (event.get("requestContext") or {}).get("requestId", "local")
    method = ((event.get("requestContext") or {}).get("http") or {}).get("method", "GET")
    path = event.get("rawPath") or ""
    path_params = event.get("pathParameters") or {}
    claims = _claims(event)
    sub = claims.get("sub")
    if not sub:
        return _err(401, "AUTH_REQUIRED", req_id)

    try:
        if path.startswith("/v1/demo/"):
            if "demo" not in _groups(claims):
                return _err(403, "DEMO_NOT_PERMITTED", req_id)
            if method == "GET" and path == "/v1/demo/presets":
                return list_demo_presets()
            if method == "POST" and path == "/v1/demo/sessions":
                return create_demo_session(event, sub, req_id)
            if method == "POST" and path.endswith("/watch"):
                return start_demo_watch(event, path_params["sessionId"], sub, req_id)
            if method == "POST" and path.endswith("/fast-forward"):
                return fast_forward_demo(event, path_params["sessionId"], sub, req_id)
            if method == "POST" and path == "/v1/demo/reset":
                return reset_demo(event, sub)
            return _err(404, "NOT_FOUND", req_id)

        if method == "POST" and path == "/v1/watches":
            return create_watch(event, sub, req_id)
        if method == "GET" and path == "/v1/watches/active":
            return get_active_watch(sub)
        if method == "GET" and path.endswith("/incident"):
            return get_incident(path_params["watchId"], sub, req_id)
        if method == "POST" and path.endswith("/incident/close"):
            return close_incident(event, path_params["watchId"], sub, req_id)
        if method == "POST" and path.endswith("/help"):
            return request_help(event, path_params["watchId"], sub, req_id)
        if method == "GET" and "watchId" in path_params:
            return get_watch(path_params["watchId"], sub, req_id)
        if method == "DELETE" and "watchId" in path_params:
            return cancel_watch(path_params["watchId"], sub, req_id)
        return _err(404, "NOT_FOUND", req_id)
    except AckError as exc:
        return _err(exc.status, exc.code, req_id)