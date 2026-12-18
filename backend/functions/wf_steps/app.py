"""Step Functions task operations and execution reconciliation (Blueprint 12.7)."""
from __future__ import annotations

import hashlib
import json
import math
import os
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from typing import Any

import boto3
from aws_lambda_powertools import Logger, Metrics
from aws_lambda_powertools.metrics import MetricUnit
from boto3.dynamodb.conditions import Key
from botocore.exceptions import ClientError

logger = Logger(service="wf-steps")

metrics = Metrics(namespace=os.environ.get("POWERTOOLS_METRICS_NAMESPACE", "BandKamra"))

DEMO_TIMING_DEFAULTS = {
    "pingTimeoutSec": 10,
    "secondPingTimeoutSec": 8,
    "familyTimeoutSec": 8,
    "buddyTimeoutSec": 20,
    "realertEverySec": 10,
    "realertRounds": 1,
    "closureTimeoutSec": 300,
}

REAL_NIGHT_DEFAULTS = {
    "pingTimeoutSec": 180,
    "secondPingTimeoutSec": 120,
    "familyTimeoutSec": 180,
    "buddyTimeoutSec": 300,
    "realertEverySec": 120,
    "realertRounds": 1,  # Phase 2 cut line (Build Plan 6.4)
    "closureTimeoutSec": 7200,
}

REAL_SHOWER_OVERRIDES = {
    "pingTimeoutSec": 120,
    "secondPingTimeoutSec": 60,
}

NON_TERMINAL_WATCH = ("SCHEDULED", "ACTIVE", "CANCELLING")
TERMINAL_CYCLE = ("RESOLVED_OK", "CLOSED")


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _iso(dt: datetime) -> str:
    return dt.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _parse_iso(val: str) -> datetime:
    return datetime.fromisoformat(val.replace("Z", "+00:00")).astimezone(timezone.utc)


def _epoch(dt: datetime) -> int:
    return int(dt.timestamp())


def _user_ref(sub: str) -> str:
    return hashlib.sha256(sub.encode("utf-8")).hexdigest()[:12]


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


def _lambda_client():
    return boto3.client("lambda")


def _ssm_client():
    return boto3.client("ssm")


def _ttl_for(now: datetime, demo: bool, days: int = 31) -> int:
    if demo:
        return _epoch(now + timedelta(hours=24))
    return _epoch(now + timedelta(days=days))


def _load_ssm_int(prefix: str, key: str, default: int) -> int:
    try:
        resp = _ssm_client().get_parameter(Name=f"{prefix.rstrip('/')}/{key}")
        return int(resp["Parameter"]["Value"])
    except Exception:
        return default


def _build_cfg(watch: dict[str, Any]) -> dict[str, Any]:
    prefix = os.environ.get("CONFIG_PATH", f"/bk/{os.environ.get('ENV', 'dev')}/")
    demo = bool(watch.get("demo"))
    if demo:
        cfg = {
            k: _load_ssm_int(prefix, f"demo/timing/{k}", v)
            for k, v in DEMO_TIMING_DEFAULTS.items()
        }
        cfg["demo"] = True
        return cfg

    cfg = {
        k: _load_ssm_int(prefix, f"watch/{k}", v)
        for k, v in REAL_NIGHT_DEFAULTS.items()
    }
    cfg["realertRounds"] = 1  # Phase 2 cut line (Build Plan 6.4)
    if watch.get("mode") == "SHOWER":
        for k, v in REAL_SHOWER_OVERRIDES.items():
            cfg[k] = _load_ssm_int(prefix, f"shower/{k}", v)
    cfg["demo"] = False
    return cfg


def _get_watch(table, watch_id: str) -> dict[str, Any]:
    resp = table.get_item(Key={"PK": f"WATCH#{watch_id}", "SK": "META"})
    item = resp.get("Item")
    if not item:
        raise KeyError(f"Watch not found: {watch_id}")
    return _to_native(item)


def _get_latest_cycle(table, watch_id: str) -> dict[str, Any] | None:
    resp = table.query(
        KeyConditionExpression=Key("PK").eq(f"WATCH#{watch_id}") & Key("SK").begins_with("CYCLE#"),
        ScanIndexForward=False,
        Limit=1,
    )
    items = resp.get("Items", [])
    return _to_native(items[0]) if items else None


def _sim_now(sim: dict[str, Any], real_now: datetime) -> datetime:
    sim_start = _parse_iso(sim["simStartAt"])
    real_start = _parse_iso(sim["realStartAt"])
    rate = int(sim.get("clockRate", 60))
    offset = int(sim.get("offsetSec", 0))
    elapsed_real = max(0.0, (real_now - real_start).total_seconds())
    return sim_start + timedelta(seconds=elapsed_real * rate + offset)


def _invoke_broadcast_async(watch_id: str, kind: str) -> None:
    notifier_arn = os.environ.get("NOTIFIER_FUNCTION_ARN")
    if not notifier_arn:
        return
    _lambda_client().invoke(
        FunctionName=notifier_arn,
        InvocationType="Event",
        Payload=json.dumps({"operation": "broadcast", "kind": kind, "watchId": watch_id}).encode("utf-8"),
    )


def _emit_metric(name: str, value: float, demo: bool, **extra_dims: str) -> None:
    metrics.add_dimension(name="env", value=os.environ.get("ENV", "dev"))
    metrics.add_dimension(name="demo", value="true" if demo else "false")
    for k, v in extra_dims.items():
        metrics.add_dimension(name=k, value=v)
    metrics.add_metric(name=name, unit=MetricUnit.Count, value=value)


def init_watch(event: dict[str, Any]) -> dict[str, Any]:
    watch_id = event["watchId"]
    execution_arn = event.get("executionArn", "")
    table = _table()
    watch = _get_watch(table, watch_id)
    now = _now()
    now_iso = _iso(now)
    cfg = _build_cfg(watch)

    expr_names = {"#st": "status"}
    expr_vals: dict[str, Any] = {
        ":active": "ACTIVE",
        ":sched": "SCHEDULED",
        ":exec": execution_arn,
        ":cfg": cfg,
        ":now": now_iso,
    }
    set_parts = ["#st = :active", "executionArn = :exec", "cfg = :cfg", "updatedAt = :now"]

    if watch.get("demo"):
        sim = dict(watch.get("sim") or {})
        sim.setdefault("simStartAt", watch.get("startAt", now_iso))
        sim["realStartAt"] = now_iso
        sim.setdefault("clockRate", 60)
        sim.setdefault("offsetSec", 0)
        expr_vals[":sim"] = sim
        set_parts.append("sim = :sim")

    try:
        table.update_item(
            Key={"PK": f"WATCH#{watch_id}", "SK": "META"},
            UpdateExpression="SET " + ", ".join(set_parts) + " REMOVE GSI3PK, GSI3SK",
            ConditionExpression="(#st = :sched OR #st = :active) AND (attribute_not_exists(executionArn) OR executionArn = :exec)",
            ExpressionAttributeNames=expr_names,
            ExpressionAttributeValues=expr_vals,
        )
    except ClientError as exc:
        if exc.response["Error"]["Code"] == "ConditionalCheckFailedException":
            logger.info({"event": "WATCH_DUPLICATE_EXECUTION", "watchId": watch_id})
            return {"watchId": watch_id, "init": {"duplicate": True}, "cfg": cfg}
        raise

    logger.info({
        "event": "WATCH_STARTED",
        "watchId": watch_id,
        "userRef": _user_ref(watch["ownerSub"]),
        "demo": bool(watch.get("demo")),
    })
    return {"watchId": watch_id, "init": {"duplicate": False}, "cfg": cfg}


def next_check(event: dict[str, Any]) -> dict[str, Any]:
    watch_id = event["watchId"]
    table = _table()
    watch = _get_watch(table, watch_id)
    now = _now()
    mode = watch["mode"]
    demo = bool(watch.get("demo"))
    last_seq = int(watch.get("lastCycleSeq", 0))

    if mode == "SHOWER":
        if last_seq >= 1:
            return {"done": True, "secondsUntilCheck": 1}
        shower_min = int(watch.get("showerMin") or 15)
        if demo:
            sim = watch["sim"]
            s_now = _sim_now(sim, now)
            target_sim = _parse_iso(sim["simStartAt"]) + timedelta(minutes=shower_min)
            rate = max(1, int(sim.get("clockRate", 60)))
            secs = max(1, math.ceil(max(0.0, (target_sim - s_now).total_seconds()) / rate))
            table.update_item(
                Key={"PK": f"WATCH#{watch_id}", "SK": "META"},
                UpdateExpression="SET nextCheckAt = :r, nextCheckSimAt = :s, updatedAt = :u",
                ExpressionAttributeValues={
                    ":r": _iso(now + timedelta(seconds=secs)),
                    ":s": _iso(target_sim),
                    ":u": _iso(now),
                },
            )
            return {"done": False, "secondsUntilCheck": secs}

        target = _parse_iso(watch["startAt"]) + timedelta(minutes=shower_min)
        secs = max(1, math.ceil((target - now).total_seconds()))
        table.update_item(
            Key={"PK": f"WATCH#{watch_id}", "SK": "META"},
            UpdateExpression="SET nextCheckAt = :r, updatedAt = :u",
            ExpressionAttributeValues={":r": _iso(target), ":u": _iso(now)},
        )
        return {"done": False, "secondsUntilCheck": secs}

    # NIGHT mode
    interval_min = int(watch.get("intervalMin") or 60)
    end_dt = _parse_iso(watch["endAt"])

    if demo:
        sim = watch["sim"]
        s_now = _sim_now(sim, now)
        sim_start = _parse_iso(sim["simStartAt"])
        if last_seq == 0:
            target_sim = sim_start + timedelta(minutes=interval_min)
        else:
            target_sim = s_now + timedelta(minutes=interval_min)
        if target_sim > end_dt:
            return {"done": True, "secondsUntilCheck": 1}
        rate = max(1, int(sim.get("clockRate", 60)))
        secs = max(1, math.ceil(max(0.0, (target_sim - s_now).total_seconds()) / rate))
        table.update_item(
            Key={"PK": f"WATCH#{watch_id}", "SK": "META"},
            UpdateExpression="SET nextCheckAt = :r, nextCheckSimAt = :s, updatedAt = :u",
            ExpressionAttributeValues={
                ":r": _iso(now + timedelta(seconds=secs)),
                ":s": _iso(target_sim),
                ":u": _iso(now),
            },
        )
        return {"done": False, "secondsUntilCheck": secs}

    start_dt = _parse_iso(watch["startAt"])
    base = start_dt if last_seq == 0 else now
    target = base + timedelta(minutes=interval_min)
    if target > end_dt:
        return {"done": True, "secondsUntilCheck": 1}
    secs = max(1, math.ceil((target - now).total_seconds()))
    table.update_item(
        Key={"PK": f"WATCH#{watch_id}", "SK": "META"},
        UpdateExpression="SET nextCheckAt = :r, updatedAt = :u",
        ExpressionAttributeValues={":r": _iso(target), ":u": _iso(now)},
    )
    return {"done": False, "secondsUntilCheck": secs}


def register_idle_wait(event: dict[str, Any]) -> dict[str, Any]:
    watch_id = event["watchId"]
    task_token = event["taskToken"]
    seconds = int(event.get("secondsUntilCheck") or 60)
    table = _table()
    watch = _get_watch(table, watch_id)
    now = _now()
    demo = bool(watch.get("demo"))

    item_updates = {
        ":stage": "IDLE",
        ":seq": int(watch.get("lastCycleSeq", 0)),
        ":tok": task_token,
        ":one": 1,
        ":reg": _iso(now),
        ":exp": _iso(now + timedelta(seconds=seconds)),
        ":ttl": _ttl_for(now, demo),
    }
    set_expr = (
        "stage = :stage, cycleSeq = :seq, taskToken = :tok, "
        "tokenVersion = if_not_exists(tokenVersion, :zero) + :one, "
        "registeredAt = :reg, timeoutAt = :exp, #ttl = :ttl"
    )
    item_updates[":zero"] = 0
    if demo:
        set_expr += ", demo = :demo"
        item_updates[":demo"] = True

    table.update_item(
        Key={"PK": f"WATCH#{watch_id}", "SK": "CURRENT"},
        UpdateExpression="SET " + set_expr,
        ExpressionAttributeNames={"#ttl": "ttl"},
        ExpressionAttributeValues=item_updates,
    )

    if watch.get("pendingHelp"):
        _sfn_client().send_task_success(
            taskToken=task_token,
            output=json.dumps({
                "outcome": "ACK_HELP",
                "ackId": None,
                "cycleSeq": int(watch.get("lastCycleSeq", 0)),
                "actorRole": "SLEEPER",
                "channel": None,
                "targetSimTime": None,
                "attestation": None,
                "closeOutcome": None,
            }),
        )
    return {"registered": True}


def apply_fast_forward(event: dict[str, Any]) -> dict[str, Any]:
    watch_id = event["watchId"]
    signal = event.get("signal") or {}
    target_iso = signal.get("targetSimTime")
    table = _table()
    watch = _get_watch(table, watch_id)
    now = _now()
    sim = dict(watch["sim"])
    sim_start = _parse_iso(sim["simStartAt"])
    real_start = _parse_iso(sim["realStartAt"])
    rate = int(sim.get("clockRate", 60))
    target_dt = _parse_iso(target_iso) if target_iso else _sim_now(sim, now)
    elapsed_real = max(0.0, (now - real_start).total_seconds())
    new_offset = int(round((target_dt - sim_start).total_seconds() - elapsed_real * rate))
    sim["offsetSec"] = new_offset

    table.update_item(
        Key={"PK": f"WATCH#{watch_id}", "SK": "META"},
        UpdateExpression="SET sim = :sim, nextCheckSimAt = :t, updatedAt = :u",
        ConditionExpression="demo = :true AND #st = :active",
        ExpressionAttributeNames={"#st": "status"},
        ExpressionAttributeValues={
            ":sim": sim,
            ":t": _iso(target_dt),
            ":u": _iso(now),
            ":true": True,
            ":active": "ACTIVE",
        },
    )
    logger.info({"event": "DEMO_FAST_FORWARD", "watchId": watch_id, "simNow": _iso(target_dt)})
    return {"simNow": _iso(target_dt)}


def start_cycle(event: dict[str, Any], kind: str = "CHECKIN") -> dict[str, Any]:
    watch_id = event["watchId"]
    table = _table()
    watch = _get_watch(table, watch_id)
    if kind == "CHECKIN" and watch.get("pendingHelp"):
        return {"cycleSeq": int(watch.get("lastCycleSeq", 0)), "pendingHelp": True}

    now = _now()
    demo = bool(watch.get("demo"))
    upd = table.update_item(
        Key={"PK": f"WATCH#{watch_id}", "SK": "META"},
        UpdateExpression="SET lastCycleSeq = if_not_exists(lastCycleSeq, :zero) + :one, updatedAt = :u",
        ConditionExpression="#st = :active",
        ExpressionAttributeNames={"#st": "status"},
        ExpressionAttributeValues={":zero": 0, ":one": 1, ":u": _iso(now), ":active": "ACTIVE"},
        ReturnValues="UPDATED_NEW",
    )
    seq = int(upd["Attributes"]["lastCycleSeq"])
    status = "HELP_REQUESTED" if kind == "HELP" else "AWAITING_CHECKIN"
    cycle_item: dict[str, Any] = {
        "PK": f"WATCH#{watch_id}",
        "SK": f"CYCLE#{seq:06d}",
        "cycleSeq": seq,
        "kind": kind,
        "status": status,
        "startedAt": _iso(now),
        "incidentOpenedAt": _iso(now) if kind == "HELP" else None,
        "stageReached": "SLEEPER_PING_1" if kind == "CHECKIN" else "CLOSURE",
        "realertRound": 0,
        "resolvedBy": None,
        "helpRequestedBy": None,
        "closeOutcome": None,
        "closedAt": None,
        "version": 1,
        "ttl": _ttl_for(now, demo),
    }
    if demo:
        cycle_item["demo"] = True
    table.put_item(Item=cycle_item)
    logger.info({"event": "CYCLE_STARTED", "watchId": watch_id, "cycleSeq": seq, "kind": kind})
    return {"cycleSeq": seq, "pendingHelp": False}


def open_incident(event: dict[str, Any]) -> dict[str, Any]:
    watch_id = event["watchId"]
    table = _table()
    watch = _get_watch(table, watch_id)
    cycle = _get_latest_cycle(table, watch_id)
    if not cycle:
        return {"cycleStatus": "INCIDENT_OPEN"}
    seq = cycle["cycleSeq"]
    now_iso = _iso(_now())
    try:
        table.update_item(
            Key={"PK": f"WATCH#{watch_id}", "SK": f"CYCLE#{seq:06d}"},
            UpdateExpression="SET #st = :inc, incidentOpenedAt = :now, #v = #v + :one",
            ConditionExpression="#st = :await",
            ExpressionAttributeNames={"#st": "status", "#v": "version"},
            ExpressionAttributeValues={":inc": "INCIDENT_OPEN", ":await": "AWAITING_CHECKIN", ":now": now_iso, ":one": 1},
        )
        _emit_metric("IncidentOpened", 1, bool(watch.get("demo")))
        logger.info({"event": "INCIDENT_OPENED", "watchId": watch_id, "cycleSeq": seq})
        return {"cycleStatus": "INCIDENT_OPEN"}
    except ClientError as exc:
        if exc.response["Error"]["Code"] == "ConditionalCheckFailedException":
            fresh = _get_latest_cycle(table, watch_id)
            return {"cycleStatus": fresh["status"] if fresh else "INCIDENT_OPEN"}
        raise


def record_check_in_ok(event: dict[str, Any]) -> dict[str, Any]:
    watch_id = event["watchId"]
    now_iso = _iso(_now())
    _table().update_item(
        Key={"PK": f"WATCH#{watch_id}", "SK": "META"},
        UpdateExpression="SET lastCheckInOkAt = :now, updatedAt = :now",
        ExpressionAttributeValues={":now": now_iso},
    )
    return {"ok": True}


def resolve_cycle(event: dict[str, Any]) -> dict[str, Any]:
    watch_id = event["watchId"]
    table = _table()
    cycle = _get_latest_cycle(table, watch_id)
    if not cycle:
        return {"resolved": True}
    seq = cycle["cycleSeq"]
    try:
        table.update_item(
            Key={"PK": f"WATCH#{watch_id}", "SK": f"CYCLE#{seq:06d}"},
            UpdateExpression="SET #st = :res, #v = #v + :one",
            ConditionExpression="#st = :inc",
            ExpressionAttributeNames={"#st": "status", "#v": "version"},
            ExpressionAttributeValues={":res": "RESOLVED_OK", ":inc": "INCIDENT_OPEN", ":one": 1},
        )
    except ClientError as exc:
        if exc.response["Error"]["Code"] != "ConditionalCheckFailedException":
            raise
    return {"resolved": True}


def mark_help_requested(event: dict[str, Any]) -> dict[str, Any]:
    watch_id = event["watchId"]
    table = _table()
    watch = _get_watch(table, watch_id)
    cycle = _get_latest_cycle(table, watch_id)
    now_iso = _iso(_now())

    if not cycle or cycle["status"] in TERMINAL_CYCLE:
        created = start_cycle(event, kind="HELP")
        seq = created["cycleSeq"]
    else:
        seq = cycle["cycleSeq"]
        table.update_item(
            Key={"PK": f"WATCH#{watch_id}", "SK": f"CYCLE#{seq:06d}"},
            UpdateExpression="SET #st = :help, incidentOpenedAt = if_not_exists(incidentOpenedAt, :now), #v = #v + :one",
            ExpressionAttributeNames={"#st": "status", "#v": "version"},
            ExpressionAttributeValues={":help": "HELP_REQUESTED", ":now": now_iso, ":one": 1},
        )

    table.update_item(
        Key={"PK": f"WATCH#{watch_id}", "SK": "META"},
        UpdateExpression="REMOVE pendingHelp SET updatedAt = :now",
        ExpressionAttributeValues={":now": now_iso},
    )
    _emit_metric("HelpRequested", 1, bool(watch.get("demo")), actorRole="SLEEPER")
    logger.info({"event": "HELP_REQUESTED", "watchId": watch_id, "cycleSeq": seq})
    return {"cycleSeq": seq}


def prepare_realert(event: dict[str, Any]) -> dict[str, Any]:
    watch_id = event["watchId"]
    table = _table()
    watch = _get_watch(table, watch_id)
    cycle = _get_latest_cycle(table, watch_id)
    max_rounds = int((watch.get("cfg") or {}).get("realertRounds", 1))
    if not cycle:
        return {"round": 1, "exhausted": True}
    seq = cycle["cycleSeq"]
    upd = table.update_item(
        Key={"PK": f"WATCH#{watch_id}", "SK": f"CYCLE#{seq:06d}"},
        UpdateExpression="SET realertRound = if_not_exists(realertRound, :zero) + :one, #v = #v + :one",
        ExpressionAttributeNames={"#v": "version"},
        ExpressionAttributeValues={":zero": 0, ":one": 1},
        ReturnValues="UPDATED_NEW",
    )
    rnd = int(upd["Attributes"]["realertRound"])
    return {"round": rnd, "exhausted": rnd > max_rounds}


def escalation_exhausted(event: dict[str, Any]) -> dict[str, Any]:
    watch_id = event["watchId"]
    table = _table()
    cycle = _get_latest_cycle(table, watch_id)
    if not cycle:
        return {"ok": True}
    seq = cycle["cycleSeq"]
    try:
        table.update_item(
            Key={"PK": f"WATCH#{watch_id}", "SK": f"CYCLE#{seq:06d}"},
            UpdateExpression="SET #st = :nr, #v = #v + :one",
            ConditionExpression="#st = :inc",
            ExpressionAttributeNames={"#st": "status", "#v": "version"},
            ExpressionAttributeValues={":nr": "NO_RESPONSE", ":inc": "INCIDENT_OPEN", ":one": 1},
        )
    except ClientError as exc:
        if exc.response["Error"]["Code"] != "ConditionalCheckFailedException":
            raise
    return {"ok": True}


def register_closure_wait(event: dict[str, Any]) -> dict[str, Any]:
    watch_id = event["watchId"]
    task_token = event["taskToken"]
    timeout_sec = int(event.get("timeoutSec") or 300)
    table = _table()
    watch = _get_watch(table, watch_id)
    cycle = _get_latest_cycle(table, watch_id)
    now = _now()
    demo = bool(watch.get("demo"))
    seq = cycle["cycleSeq"] if cycle else int(watch.get("lastCycleSeq", 0))

    vals: dict[str, Any] = {
        ":stage": "CLOSURE",
        ":seq": seq,
        ":tok": task_token,
        ":zero": 0,
        ":one": 1,
        ":reg": _iso(now),
        ":exp": _iso(now + timedelta(seconds=timeout_sec)),
        ":ttl": _ttl_for(now, demo),
    }
    set_expr = (
        "stage = :stage, cycleSeq = :seq, taskToken = :tok, "
        "tokenVersion = if_not_exists(tokenVersion, :zero) + :one, "
        "registeredAt = :reg, timeoutAt = :exp, #ttl = :ttl"
    )
    if demo:
        set_expr += ", demo = :demo"
        vals[":demo"] = True

    table.update_item(
        Key={"PK": f"WATCH#{watch_id}", "SK": "CURRENT"},
        UpdateExpression="SET " + set_expr,
        ExpressionAttributeNames={"#ttl": "ttl"},
        ExpressionAttributeValues=vals,
    )

    if cycle and cycle["status"] == "CLOSED":
        _sfn_client().send_task_success(
            taskToken=task_token,
            output=json.dumps({
                "outcome": "INCIDENT_CLOSED",
                "ackId": None,
                "cycleSeq": seq,
                "actorRole": "SLEEPER",
                "channel": None,
                "targetSimTime": None,
                "attestation": None,
                "closeOutcome": cycle.get("closeOutcome") or "HANDLED",
            }),
        )
    return {"registered": True}


def close_cycle(event: dict[str, Any]) -> dict[str, Any]:
    watch_id = event["watchId"]
    signal = event.get("signal") or {}
    outcome = event.get("closeOutcome") or signal.get("closeOutcome")
    if not outcome:
        outcome = "CONFIRMED_OK" if signal.get("outcome") == "ACK_OK" else "HANDLED"
    table = _table()
    cycle = _get_latest_cycle(table, watch_id)
    if not cycle:
        return {"closed": True}
    seq = cycle["cycleSeq"]
    now_iso = _iso(_now())
    try:
        table.update_item(
            Key={"PK": f"WATCH#{watch_id}", "SK": f"CYCLE#{seq:06d}"},
            UpdateExpression="SET #st = :closed, closeOutcome = :out, closedAt = :now, #v = #v + :one",
            ConditionExpression="#st <> :closed AND #st <> :res",
            ExpressionAttributeNames={"#st": "status", "#v": "version"},
            ExpressionAttributeValues={":closed": "CLOSED", ":res": "RESOLVED_OK", ":out": outcome, ":now": now_iso, ":one": 1},
        )
    except ClientError as exc:
        if exc.response["Error"]["Code"] != "ConditionalCheckFailedException":
            raise
    logger.info({"event": "INCIDENT_CLOSED", "watchId": watch_id, "cycleSeq": seq, "closeOutcome": outcome})
    return {"closed": True}


def _end_watch_tx(watch: dict[str, Any], new_status: str, end_reason: str) -> None:
    watch_id = watch["watchId"]
    owner_sub = watch["ownerSub"]
    now = _now()
    demo = bool(watch.get("demo"))
    ttl_val = _ttl_for(now, demo, days=30)
    table_name = os.environ["TABLE_NAME"]

    _ddb_client().transact_write_items(
        TransactItems=[
            {
                "Update": {
                    "TableName": table_name,
                    "Key": {"PK": {"S": f"WATCH#{watch_id}"}, "SK": {"S": "META"}},
                    "UpdateExpression": "SET #st = :new, endReason = :reason, updatedAt = :now, #ttl = :ttl",
                    "ConditionExpression": "#st IN (:s1, :s2, :s3)",
                    "ExpressionAttributeNames": {"#st": "status", "#ttl": "ttl"},
                    "ExpressionAttributeValues": {
                        ":new": {"S": new_status},
                        ":reason": {"S": end_reason},
                        ":now": {"S": _iso(now)},
                        ":ttl": {"N": str(ttl_val)},
                        ":s1": {"S": "SCHEDULED"},
                        ":s2": {"S": "ACTIVE"},
                        ":s3": {"S": "CANCELLING"},
                    },
                }
            },
            {
                "Delete": {
                    "TableName": table_name,
                    "Key": {"PK": {"S": f"USER#{owner_sub}"}, "SK": {"S": "ACTIVEWATCH"}},
                }
            },
        ]
    )
    _table().update_item(
        Key={"PK": f"WATCH#{watch_id}", "SK": "CURRENT"},
        UpdateExpression="SET stage = :none",
        ExpressionAttributeValues={":none": "NONE"},
    )


def complete_watch(event: dict[str, Any]) -> dict[str, Any]:
    watch_id = event["watchId"]
    table = _table()
    watch = _get_watch(table, watch_id)
    cycle = _get_latest_cycle(table, watch_id)
    if cycle and cycle["status"] == "CLOSED":
        end_reason = "INCIDENT_CLOSED"
    elif watch["mode"] == "SHOWER":
        end_reason = "SHOWER_DONE"
    else:
        end_reason = "SCHEDULE_END"

    try:
        _end_watch_tx(watch, "COMPLETED", end_reason)
    except ClientError as exc:
        if exc.response["Error"]["Code"] != "TransactionCanceledException":
            raise
    logger.info({"event": "WATCH_ENDED", "watchId": watch_id, "status": "COMPLETED", "endReason": end_reason})
    return {"completed": True, "endReason": end_reason}


def handle_system_failure(event: dict[str, Any]) -> dict[str, Any]:
    watch_id = event["watchId"]
    table = _table()
    watch = _get_watch(table, watch_id)
    close_cycle({"watchId": watch_id, "closeOutcome": "SYSTEM_FAILURE"})
    try:
        _end_watch_tx(watch, "FAILED", "SYSTEM_FAILURE")
    except ClientError as exc:
        if exc.response["Error"]["Code"] != "TransactionCanceledException":
            raise
    _emit_metric("ExecutionFailed", 1, bool(watch.get("demo")))
    logger.error({"event": "WATCH_ENDED", "watchId": watch_id, "status": "FAILED", "endReason": "SYSTEM_FAILURE"})
    return {"failed": True}


def reconcile_execution(event: dict[str, Any]) -> dict[str, Any]:
    detail = event.get("detail") or {}
    watch_id = detail.get("name")
    exec_status = detail.get("status")
    if not watch_id:
        return {"ignored": True}

    table = _table()
    try:
        watch = _get_watch(table, watch_id)
    except KeyError:
        return {"ignored": True}  # Already deleted by DELETE /v1/me

    if watch["status"] not in NON_TERMINAL_WATCH:
        return {"ignored": True}

    if exec_status == "ABORTED":
        end_reason = watch.get("endReason") or "USER_CANCELLED"
        try:
            _end_watch_tx(watch, "CANCELLED", end_reason)
        except ClientError as exc:
            if exc.response["Error"]["Code"] != "TransactionCanceledException":
                raise
        if end_reason != "DEMO_RESET":
            _invoke_broadcast_async(watch_id, "CANCELLED")
        logger.info({"event": "WATCH_ENDED", "watchId": watch_id, "status": "CANCELLED", "endReason": end_reason})
        return {"reconciled": "CANCELLED"}

    if exec_status in ("FAILED", "TIMED_OUT"):
        handle_system_failure({"watchId": watch_id})
        _invoke_broadcast_async(watch_id, "MONITORING_STOPPED")
        return {"reconciled": "FAILED"}

    return {"ignored": True}


OPS = {
    "initWatch": init_watch,
    "nextCheck": next_check,
    "registerIdleWait": register_idle_wait,
    "applyFastForward": apply_fast_forward,
    "startCycle": start_cycle,
    "openIncident": open_incident,
    "recordCheckInOk": record_check_in_ok,
    "resolveCycle": resolve_cycle,
    "markHelpRequested": mark_help_requested,
    "prepareRealert": prepare_realert,
    "escalationExhausted": escalation_exhausted,
    "registerClosureWait": register_closure_wait,
    "closeCycle": close_cycle,
    "completeWatch": complete_watch,
    "handleSystemFailure": handle_system_failure,
}


@metrics.log_metrics
def lambda_handler(event: dict[str, Any], context: Any) -> dict[str, Any]:
    if event.get("source") == "aws.states":
        return reconcile_execution(event)
    op = event.get("operation")
    if op not in OPS:
        raise ValueError(f"Unknown wf-steps operation: {op}")
    return OPS[op](event)
