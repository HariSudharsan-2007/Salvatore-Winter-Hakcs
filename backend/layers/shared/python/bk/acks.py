"""Shared acknowledgement engine for api-acks, api-watches, and api-rescue (Blueprint 12.4, 12.9)."""
from __future__ import annotations

import base64
import hashlib
import json
import os
import time
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from typing import Any

import boto3
from boto3.dynamodb.conditions import Key
from botocore.exceptions import ClientError

TERMINAL_CYCLES = {"RESOLVED_OK", "CLOSED"}
OPEN_INCIDENT_CYCLES = {"INCIDENT_OPEN", "NO_RESPONSE"}


class AckError(Exception):
    def __init__(self, status: int, code: str, message: str = ""):
        super().__init__(message or code)
        self.status = status
        self.code = code


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _iso(dt: datetime) -> str:
    return dt.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _epoch(dt: datetime) -> int:
    return int(dt.timestamp())


def _ttl_for(now: datetime, demo: bool, days: int = 31) -> int:
    return _epoch(now + timedelta(hours=24)) if demo else _epoch(now + timedelta(days=days))


def _to_native(obj: Any) -> Any:
    if isinstance(obj, Decimal):
        return int(obj) if obj % 1 == 0 else float(obj)
    if isinstance(obj, dict):
        return {k: _to_native(v) for k, v in obj.items()}
    if isinstance(obj, list):
        return [_to_native(v) for v in obj]
    return obj


def _table():
    return boto3.resource("dynamodb").Table(os.environ["TABLE_NAME"])


def _ddb_client():
    return boto3.client("dynamodb")


def _sfn_client():
    return boto3.client("stepfunctions")


def compute_ack_id(watch_id: str, actor_sub: str, idem_key: str) -> str:
    digest = hashlib.sha256(f"{watch_id}|{actor_sub}|{idem_key}".encode("utf-8")).digest()
    b32 = base64.b32encode(digest).decode("ascii").rstrip("=")
    return f"ack_{b32[:26]}"


def _get_watch(table, watch_id: str) -> dict[str, Any]:
    item = table.get_item(Key={"PK": f"WATCH#{watch_id}", "SK": "META"}).get("Item")
    if not item:
        raise AckError(404, "NOT_FOUND")
    return _to_native(item)


def _get_latest_cycle(table, watch_id: str) -> dict[str, Any] | None:
    items = table.query(
        KeyConditionExpression=Key("PK").eq(f"WATCH#{watch_id}") & Key("SK").begins_with("CYCLE#"),
        ScanIndexForward=False,
        Limit=1,
    ).get("Items", [])
    return _to_native(items[0]) if items else None


def _get_current(table, watch_id: str) -> dict[str, Any] | None:
    item = table.get_item(Key={"PK": f"WATCH#{watch_id}", "SK": "CURRENT"}).get("Item")
    return _to_native(item) if item else None


def _send_callback(table, watch_id: str, expected_seq: int | None, is_help: bool, signal: dict[str, Any]) -> bool:
    sfn = _sfn_client()
    cur = _get_current(table, watch_id)
    for attempt in range(2):
        if not cur or not cur.get("taskToken"):
            return False
        stage = cur.get("stage", "NONE")
        cur_seq = cur.get("cycleSeq")
        matches = (stage == "IDLE" and is_help) or (
            stage not in ("IDLE", "NONE") and (expected_seq is None or cur_seq == expected_seq)
        )
        if not matches:
            return False
        prev_ver = cur.get("tokenVersion", 0)
        try:
            sfn.send_task_success(taskToken=cur["taskToken"], output=json.dumps(signal))
            return True
        except ClientError as exc:
            code = exc.response["Error"]["Code"]
            if code in ("TaskTimedOut", "TaskDoesNotExist", "InvalidToken") and attempt == 0:
                time.sleep(0.2)
                fresh = _get_current(table, watch_id)
                if fresh and fresh.get("tokenVersion", 0) != prev_ver:
                    cur = fresh
                    continue
                return False
            return False
    return False


def _validate_matrix(actor_role: str, outcome: str, attestation: str | None, method: str) -> None:
    if outcome not in ("ACK_OK", "ACK_HELP"):
        raise AckError(400, "VALIDATION_FAILED")
    if method not in ("TAP", "NOTIFICATION_ACTION", "SPOKEN_CODE"):
        raise AckError(400, "VALIDATION_FAILED")
    if method == "SPOKEN_CODE" and outcome != "ACK_OK":
        raise AckError(400, "VALIDATION_FAILED")
    if outcome == "ACK_OK":
        if actor_role == "SLEEPER" and attestation != "SELF":
            raise AckError(409, "ACK_NOT_APPLICABLE")
        if actor_role in ("FAMILY", "BUDDY") and attestation not in ("SPOKE_DIRECTLY", "CHECKED_IN_PERSON"):
            raise AckError(409, "ACK_NOT_APPLICABLE")
    else:
        if attestation is not None:
            raise AckError(400, "VALIDATION_FAILED")


def _record_no_effect(
    table,
    watch_id: str,
    ack_id: str,
    ping_id: str | None,
    cycle_seq: int,
    cycle_status: str,
    actor_sub: str,
    actor_role: str,
    outcome: str,
    attestation: str | None,
    channel: str,
    method: str,
    effect: str,
    req_hash: str,
    demo: bool,
) -> tuple[int, dict[str, Any]]:
    now = _now()
    resp = {
        "ackId": ack_id,
        "effect": effect,
        "outcome": outcome,
        "cycleSeq": cycle_seq,
        "cycleStatus": cycle_status,
        "replayed": False,
    }
    item: dict[str, Any] = {
        "PK": f"WATCH#{watch_id}",
        "SK": f"ACK#{ack_id}",
        "pingId": ping_id,
        "cycleSeq": cycle_seq,
        "actorSub": actor_sub,
        "actorRole": actor_role,
        "outcome": outcome,
        "attestation": attestation,
        "channel": channel,
        "method": method,
        "effect": effect,
        "requestHash": req_hash,
        "response": resp,
        "receivedAt": _iso(now),
        "ttl": _ttl_for(now, demo),
    }
    if demo:
        item["demo"] = True
    try:
        table.put_item(Item=item, ConditionExpression="attribute_not_exists(PK)")
    except ClientError:
        pass
    return 200, resp


def process_ack(
    *,
    watch_id: str,
    cycle_seq: int | None,
    ping_id: str | None,
    actor_sub: str,
    actor_role: str,
    outcome: str,
    attestation: str | None,
    channel: str,
    idem_key: str,
    method: str = "TAP",
) -> tuple[int, dict[str, Any]]:
    """Apply an ACK_OK or ACK_HELP per Blueprint 12.4 and 12.9. Returns (http_status, AckResult)."""
    _validate_matrix(actor_role, outcome, attestation, method)

    table = _table()
    watch = _get_watch(table, watch_id)
    demo = bool(watch.get("demo"))

    ack_id = compute_ack_id(watch_id, actor_sub, idem_key)
    req_hash = hashlib.sha256(
        json.dumps({"p": ping_id, "o": outcome, "a": attestation, "m": method}, sort_keys=True).encode("utf-8")
    ).hexdigest()

    # Idempotency check
    existing = table.get_item(Key={"PK": f"WATCH#{watch_id}", "SK": f"ACK#{ack_id}"}).get("Item")
    if existing:
        existing = _to_native(existing)
        if existing.get("requestHash") and existing["requestHash"] != req_hash:
            raise AckError(422, "IDEMPOTENCY_KEY_REUSED")
        stored = dict(existing["response"])
        stored["replayed"] = True
        return 200, stored

    if watch["status"] != "ACTIVE":
        raise AckError(409, "WATCH_NOT_ACTIVE")

    latest_cycle = _get_latest_cycle(table, watch_id)
    last_seq = int(watch.get("lastCycleSeq", 0))

    # Special case: SLEEPER ACK_HELP with no open cycle (during IDLE)
    if outcome == "ACK_HELP" and actor_role == "SLEEPER" and (not latest_cycle or latest_cycle["status"] in TERMINAL_CYCLES):
        now = _now()
        now_iso = _iso(now)
        upd = table.update_item(
            Key={"PK": f"WATCH#{watch_id}", "SK": "META"},
            UpdateExpression="SET lastCycleSeq = if_not_exists(lastCycleSeq, :z) + :o, pendingHelp = :t, updatedAt = :now",
            ConditionExpression="#st = :active",
            ExpressionAttributeNames={"#st": "status"},
            ExpressionAttributeValues={":z": 0, ":o": 1, ":t": True, ":now": now_iso, ":active": "ACTIVE"},
            ReturnValues="UPDATED_NEW",
        )
        new_seq = int(upd["Attributes"]["lastCycleSeq"])
        cycle_item: dict[str, Any] = {
            "PK": f"WATCH#{watch_id}",
            "SK": f"CYCLE#{new_seq:06d}",
            "cycleSeq": new_seq,
            "kind": "HELP",
            "status": "HELP_REQUESTED",
            "startedAt": now_iso,
            "incidentOpenedAt": now_iso,
            "stageReached": "CLOSURE",
            "realertRound": 0,
            "helpRequestedBy": {"actorRole": actor_role, "at": now_iso},
            "version": 1,
            "ttl": _ttl_for(now, demo),
        }
        if demo:
            cycle_item["demo"] = True
        table.put_item(Item=cycle_item)

        signal = {
            "outcome": "ACK_HELP",
            "ackId": ack_id,
            "cycleSeq": new_seq,
            "actorRole": actor_role,
            "channel": channel,
            "targetSimTime": None,
            "attestation": None,
            "closeOutcome": None,
        }
        sent = _send_callback(table, watch_id, None, True, signal)
        effect = "APPLIED" if sent else "APPLIED_PENDING_WORKFLOW"
        resp = {
            "ackId": ack_id,
            "effect": effect,
            "outcome": "ACK_HELP",
            "cycleSeq": new_seq,
            "cycleStatus": "HELP_REQUESTED",
            "replayed": False,
        }
        ack_item: dict[str, Any] = {
            "PK": f"WATCH#{watch_id}",
            "SK": f"ACK#{ack_id}",
            "pingId": ping_id,
            "cycleSeq": new_seq,
            "actorSub": actor_sub,
            "actorRole": actor_role,
            "outcome": "ACK_HELP",
            "attestation": None,
            "channel": channel,
            "method": method,
            "effect": effect,
            "requestHash": req_hash,
            "response": resp,
            "receivedAt": now_iso,
            "ttl": _ttl_for(now, demo),
        }
        if demo:
            ack_item["demo"] = True
        table.put_item(Item=ack_item)
        return (200 if sent else 202), resp

    # Staleness check
    target_seq = cycle_seq if cycle_seq is not None else last_seq
    if not latest_cycle or target_seq != last_seq or latest_cycle["status"] in TERMINAL_CYCLES:
        cur_status = latest_cycle["status"] if latest_cycle else "CLOSED"
        return _record_no_effect(
            table, watch_id, ack_id, ping_id, target_seq, cur_status,
            actor_sub, actor_role, outcome, attestation, channel, method,
            "NO_EFFECT_STALE", req_hash, demo,
        )

    cur_status = latest_cycle["status"]

    # Determine allowed transitions per 12.4
    if outcome == "ACK_OK":
        if cur_status == "HELP_REQUESTED":
            raise AckError(409, "ACK_NOT_APPLICABLE")
        if actor_role in ("FAMILY", "BUDDY") and cur_status == "AWAITING_CHECKIN":
            raise AckError(409, "ACK_NOT_APPLICABLE")
        if cur_status in ("AWAITING_CHECKIN", "INCIDENT_OPEN"):
            new_status = "RESOLVED_OK"
            allowed = ["AWAITING_CHECKIN", "INCIDENT_OPEN"] if actor_role == "SLEEPER" else ["INCIDENT_OPEN"]
            close_outcome = None
        elif cur_status == "NO_RESPONSE":
            new_status = "CLOSED"
            allowed = ["NO_RESPONSE"]
            close_outcome = "CONFIRMED_OK"
        else:
            raise AckError(409, "ACK_NOT_APPLICABLE")
    else:  # ACK_HELP
        if actor_role in ("FAMILY", "BUDDY") and cur_status not in OPEN_INCIDENT_CYCLES:
            raise AckError(409, "ACK_NOT_APPLICABLE")
        new_status = "HELP_REQUESTED"
        allowed = ["AWAITING_CHECKIN", "INCIDENT_OPEN", "NO_RESPONSE"] if actor_role == "SLEEPER" else ["INCIDENT_OPEN", "NO_RESPONSE"]
        close_outcome = None

    now = _now()
    now_iso = _iso(now)
    table_name = os.environ["TABLE_NAME"]

    resp_obj = {
        "ackId": ack_id,
        "effect": "APPLIED",
        "outcome": outcome,
        "cycleSeq": target_seq,
        "cycleStatus": new_status,
        "replayed": False,
    }

    ack_ddb: dict[str, Any] = {
        "PK": {"S": f"WATCH#{watch_id}"},
        "SK": {"S": f"ACK#{ack_id}"},
        "cycleSeq": {"N": str(target_seq)},
        "actorSub": {"S": actor_sub},
        "actorRole": {"S": actor_role},
        "outcome": {"S": outcome},
        "channel": {"S": channel},
        "method": {"S": method},
        "effect": {"S": "APPLIED"},
        "requestHash": {"S": req_hash},
        "response": {"S": json.dumps(resp_obj)},
        "receivedAt": {"S": now_iso},
        "ttl": {"N": str(_ttl_for(now, demo))},
    }
    if ping_id:
        ack_ddb["pingId"] = {"S": ping_id}
    if attestation:
        ack_ddb["attestation"] = {"S": attestation}
    if demo:
        ack_ddb["demo"] = {"BOOL": True}

    allowed_cond = " OR ".join(f"#st = :a{i}" for i in range(len(allowed)))
    cycle_vals: dict[str, Any] = {
        ":new": {"S": new_status},
        ":one": {"N": "1"},
    }
    for i, st in enumerate(allowed):
        cycle_vals[f":a{i}"] = {"S": st}

    cycle_sets = ["#st = :new", "#v = #v + :one"]
    if outcome == "ACK_OK":
        cycle_sets.append("resolvedBy = :rb")
        cycle_vals[":rb"] = {"M": {
            "actorRole": {"S": actor_role},
            "attestation": {"S": attestation or ""},
            "at": {"S": now_iso},
            "via": {"S": "ACK"},
        }}
        if close_outcome:
            cycle_sets.append("closeOutcome = :co")
            cycle_sets.append("closedAt = :now")
            cycle_vals[":co"] = {"S": close_outcome}
            cycle_vals[":now"] = {"S": now_iso}
    else:
        cycle_sets.append("helpRequestedBy = :hb")
        cycle_vals[":hb"] = {"M": {"actorRole": {"S": actor_role}, "at": {"S": now_iso}}}

    tx_items: list[dict[str, Any]] = [
        {
            "Put": {
                "TableName": table_name,
                "Item": ack_ddb,
                "ConditionExpression": "attribute_not_exists(PK)",
            }
        },
        {
            "Update": {
                "TableName": table_name,
                "Key": {"PK": {"S": f"WATCH#{watch_id}"}, "SK": {"S": f"CYCLE#{target_seq:06d}"}},
                "UpdateExpression": "SET " + ", ".join(cycle_sets),
                "ConditionExpression": f"({allowed_cond})",
                "ExpressionAttributeNames": {"#st": "status", "#v": "version"},
                "ExpressionAttributeValues": cycle_vals,
            }
        },
        {
            "ConditionCheck": {
                "TableName": table_name,
                "Key": {"PK": {"S": f"WATCH#{watch_id}"}, "SK": {"S": "META"}},
                "ConditionExpression": "#st = :active",
                "ExpressionAttributeNames": {"#st": "status"},
                "ExpressionAttributeValues": {":active": {"S": "ACTIVE"}},
            }
        },
    ]

    if channel == "SECRET" and ping_id and outcome == "ACK_OK":
        tx_items.append({
            "Update": {
                "TableName": table_name,
                "Key": {"PK": {"S": f"PING#{ping_id}"}, "SK": {"S": "META"}},
                "UpdateExpression": "SET secretUsedAt = :now",
                "ConditionExpression": "attribute_not_exists(secretUsedAt)",
                "ExpressionAttributeValues": {":now": {"S": now_iso}},
            }
        })

    try:
        _ddb_client().transact_write_items(TransactItems=tx_items)
    except ClientError as exc:
        if exc.response["Error"]["Code"] == "TransactionCanceledException":
            fresh = _get_latest_cycle(table, watch_id)
            fresh_status = fresh["status"] if fresh else "CLOSED"
            eff = "NO_EFFECT_ALREADY_RESOLVED" if fresh_status == "RESOLVED_OK" else "NO_EFFECT_STALE"
            return _record_no_effect(
                table, watch_id, ack_id, ping_id, target_seq, fresh_status,
                actor_sub, actor_role, outcome, attestation, channel, method,
                eff, req_hash, demo,
            )
        raise

    # Store native response dict on ACK for clean replay
    table.update_item(
        Key={"PK": f"WATCH#{watch_id}", "SK": f"ACK#{ack_id}"},
        UpdateExpression="SET #r = :r",
        ExpressionAttributeNames={"#r": "response"},
        ExpressionAttributeValues={":r": resp_obj},
    )

    signal = {
        "outcome": outcome,
        "ackId": ack_id,
        "cycleSeq": target_seq,
        "actorRole": actor_role,
        "channel": channel,
        "targetSimTime": None,
        "attestation": attestation,
        "closeOutcome": close_outcome,
    }
    sent = _send_callback(table, watch_id, target_seq, outcome == "ACK_HELP", signal)
    if not sent:
        resp_obj["effect"] = "APPLIED_PENDING_WORKFLOW"
        table.update_item(
            Key={"PK": f"WATCH#{watch_id}", "SK": f"ACK#{ack_id}"},
            UpdateExpression="SET effect = :e, #r = :r",
            ExpressionAttributeNames={"#r": "response"},
            ExpressionAttributeValues={":e": "APPLIED_PENDING_WORKFLOW", ":r": resp_obj},
        )
        return 202, resp_obj

    return 200, resp_obj