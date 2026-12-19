"""Neighbour rescue card endpoints: GET /v1/rescue and POST /v1/rescue/acks (Blueprint 12.13, 14.8, 16.7)."""
from __future__ import annotations

import base64
import hashlib
import json
import os
import re
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from typing import Any

import boto3
from aws_lambda_powertools import Logger
from boto3.dynamodb.conditions import Key

from bk.acks import AckError, process_ack

logger = Logger(service="api-rescue")

IDEM_RE = re.compile(r"^[A-Za-z0-9:_-]{8,64}$")
OPEN_INCIDENT = {"INCIDENT_OPEN", "HELP_REQUESTED", "NO_RESPONSE"}
RESCUE_INSTRUCTIONS = [
    "TXT_RESCUE_1",
    "TXT_RESCUE_DO_NOT_ENTER",
    "TXT_RESCUE_3",
    "TXT_RESCUE_4",
    "TXT_RESCUE_5",
]


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _iso(dt: datetime) -> str:
    return dt.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _parse_iso(val: str) -> datetime:
    return datetime.fromisoformat(val.replace("Z", "+00:00")).astimezone(timezone.utc)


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


def _kms():
    return boto3.client("kms")


def _header(event: dict[str, Any], name: str) -> str | None:
    for k, v in (event.get("headers") or {}).items():
        if k.lower() == name.lower():
            return v
    return None


def _resp(status: int, body: dict[str, Any] | None, extra_headers: dict[str, str] | None = None) -> dict[str, Any]:
    hdrs = {
        "Content-Type": "application/json; charset=utf-8",
        "Cache-Control": "no-store",
        "X-Robots-Tag": "noindex",
    }
    if extra_headers:
        hdrs.update(extra_headers)
    return {"statusCode": status, "headers": hdrs, "body": "" if body is None else json.dumps(body)}


def _err(status: int, code: str, req_id: str) -> dict[str, Any]:
    return _resp(status, {"error": {"code": code, "messageId": f"TXT_ERR_{code}", "requestId": req_id}})


def _decrypt_json_or_str(cipher_b64: str | None, user_sub: str) -> Any:
    if not cipher_b64:
        return None
    try:
        pt = _kms().decrypt(
            CiphertextBlob=base64.b64decode(cipher_b64),
            EncryptionContext={"userSub": user_sub},
        )["Plaintext"].decode("utf-8")
        try:
            return json.loads(pt)
        except json.JSONDecodeError:
            return pt
    except Exception:
        return None


def _load_rescue(table, event: dict[str, Any]) -> tuple[str, dict[str, Any]]:
    auth = _header(event, "Authorization") or ""
    if not auth.startswith("Rescue "):
        raise AckError(401, "RESCUE_TOKEN_INVALID")
    raw_token = auth[7:].strip()
    if len(raw_token) < 20:
        raise AckError(401, "RESCUE_TOKEN_INVALID")

    tok_hash = hashlib.sha256(raw_token.encode("utf-8")).hexdigest()
    item = table.get_item(Key={"PK": f"RESCUE#{tok_hash}", "SK": "META"}).get("Item")
    if not item:
        raise AckError(401, "RESCUE_TOKEN_INVALID")
    item = _to_native(item)
    if item.get("revokedAt"):
        raise AckError(401, "RESCUE_TOKEN_INVALID")
    if _parse_iso(item["expiresAt"]) < _now():
        raise AckError(410, "RESCUE_EXPIRED")
    return tok_hash, item


def handle_get_rescue(event: dict[str, Any], req_id: str) -> dict[str, Any]:
    table = _table()
    tok_hash, rescue = _load_rescue(table, event)
    watch_id = rescue["watchId"]
    owner_sub = rescue["ownerSub"]
    cycle_seq = int(rescue["cycleSeq"])
    role = rescue["role"]

    watch = _to_native(table.get_item(Key={"PK": f"WATCH#{watch_id}", "SK": "META"}).get("Item") or {})
    cycle = _to_native(table.get_item(Key={"PK": f"WATCH#{watch_id}", "SK": f"CYCLE#{cycle_seq:06d}"}).get("Item") or {})
    current = _to_native(table.get_item(Key={"PK": f"WATCH#{watch_id}", "SK": "CURRENT"}).get("Item") or {})
    profile = _to_native(table.get_item(Key={"PK": f"USER#{owner_sub}", "SK": "PROFILE"}).get("Item") or {})

    cycle_status = cycle.get("status", "CLOSED")
    after_close_sec = int(os.environ.get("RESCUE_AFTER_CLOSE_SEC", "1800"))

    if cycle_status not in OPEN_INCIDENT:
        ended_at_str = cycle.get("closedAt") or (cycle.get("resolvedBy") or {}).get("at")
        if ended_at_str and (_parse_iso(ended_at_str) + timedelta(seconds=after_close_sec)) < _now():
            raise AckError(410, "RESCUE_EXPIRED")

    is_open = cycle_status in OPEN_INCIDENT
    alerted_roles = set(cycle.get("alertedRoles") or [])

    room = None
    address = None
    owner_call_number = None
    actions: list[str] = []

    if is_open:
        check_id = watch.get("checkId")
        if check_id:
            chk = _to_native(table.get_item(Key={"PK": f"USER#{owner_sub}", "SK": f"CHECK#{check_id}"}).get("Item") or {})
            rp = chk.get("roomProfile") or {}
            loc_note = _decrypt_json_or_str(rp.get("locationNoteCipher"), owner_sub) or rp.get("locationNote")
            room = {
                "roomName": rp.get("roomName") or "Room",
                "locationNote": loc_note,
                "roomUse": chk.get("roomUse") or rp.get("roomUse") or "SLEEPING",
                "heatingSources": chk.get("declaredSources") or rp.get("heatingSources") or [],
                "occupants": rp.get("occupants"),
            }
        if role in alerted_roles or not alerted_roles:
            address = _decrypt_json_or_str(profile.get("addressCipher"), owner_sub)
            if address:
                logger.info({"event": "ADDRESS_DISCLOSED", "watchId": watch_id, "cycleSeq": cycle_seq, "channel": "RESCUE_TOKEN", "role": role})
        if (profile.get("alertChannels") or {}).get("shareCallNumber"):
            owner_call_number = _decrypt_json_or_str(profile.get("phoneCipher"), owner_sub)

        actions = ["ACK_HELP"] if cycle_status == "HELP_REQUESTED" else ["ACK_OK", "ACK_HELP"]

    responded = []
    if cycle.get("resolvedBy"):
        responded.append(cycle["resolvedBy"]["actorRole"])
    if cycle.get("helpRequestedBy"):
        responded.append(cycle["helpRequestedBy"]["actorRole"])

    card = {
        "demo": bool(rescue.get("demo")),
        "ownerDisplayName": profile.get("displayName") or "Sleeper",
        "viewerRole": role,
        "cycleSeq": cycle_seq,
        "cycleStatus": cycle_status,
        "stage": current.get("stage", "NONE"),
        "incidentOpenedAt": cycle.get("incidentOpenedAt"),
        "lastCheckInOkAt": watch.get("lastCheckInOkAt"),
        "respondedRoles": sorted(set(responded)),
        "room": room,
        "address": address,
        "ownerCallNumber": owner_call_number,
        "instructionTextIds": RESCUE_INSTRUCTIONS,
        "actions": actions,
        "expiresAt": rescue["expiresAt"],
    }

    table.update_item(
        Key={"PK": f"RESCUE#{tok_hash}", "SK": "META"},
        UpdateExpression="SET lastViewedAt = :now",
        ExpressionAttributeValues={":now": _iso(_now())},
    )

    etag = '"' + hashlib.sha256(json.dumps(card, sort_keys=True).encode("utf-8")).hexdigest()[:16] + '"'
    if _header(event, "If-None-Match") == etag:
        return _resp(304, None, {"ETag": etag})
    return _resp(200, card, {"ETag": etag})


def handle_post_rescue_ack(event: dict[str, Any], req_id: str) -> dict[str, Any]:
    table = _table()
    _, rescue = _load_rescue(table, event)

    idem_key = _header(event, "Idempotency-Key")
    if not idem_key:
        return _err(400, "IDEMPOTENCY_KEY_REQUIRED", req_id)
    if not IDEM_RE.match(idem_key):
        return _err(400, "VALIDATION_FAILED", req_id)

    try:
        body = json.loads(event.get("body") or "{}")
    except json.JSONDecodeError:
        return _err(400, "VALIDATION_FAILED", req_id)

    if not isinstance(body, dict) or not set(body.keys()).issubset({"outcome", "attestation"}):
        return _err(400, "VALIDATION_FAILED", req_id)

    outcome = body.get("outcome")
    attestation = body.get("attestation")
    status, result = process_ack(
        watch_id=rescue["watchId"],
        cycle_seq=int(rescue["cycleSeq"]),
        ping_id=None,
        actor_sub=rescue["contactSub"],
        actor_role=rescue["role"],
        outcome=outcome,
        attestation=attestation,
        channel="RESCUE_TOKEN",
        idem_key=idem_key,
        method="TAP",
    )
    extra = {"Idempotent-Replay": "true"} if result.get("replayed") else None
    return _resp(status, result, extra)


def lambda_handler(event: dict[str, Any], context: Any) -> dict[str, Any]:
    req_id = (event.get("requestContext") or {}).get("requestId", "local")
    method = ((event.get("requestContext") or {}).get("http") or {}).get("method", "GET")
    path = event.get("rawPath") or ""
    try:
        if method == "GET" and path.endswith("/rescue"):
            return handle_get_rescue(event, req_id)
        if method == "POST" and path.endswith("/rescue/acks"):
            return handle_post_rescue_ack(event, req_id)
        return _err(404, "NOT_FOUND", req_id)
    except AckError as exc:
        return _err(exc.status, exc.code, req_id)