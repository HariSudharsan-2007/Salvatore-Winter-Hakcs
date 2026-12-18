"""Step Functions notification dispatcher: Web Push, SES email, rescue tokens (Blueprint 12.7, 14.6, 16.6-16.8)."""
from __future__ import annotations

import base64
import concurrent.futures
import hashlib
import json
import os
import secrets
import time
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from typing import Any

import boto3
from aws_lambda_powertools import Logger, Metrics
from aws_lambda_powertools.metrics import MetricUnit
from boto3.dynamodb.conditions import Key
from botocore.exceptions import ClientError
from ulid import ULID

try:
    from pywebpush import WebPushException, webpush
except ImportError:  # Allows local unit tests without pywebpush installed
    webpush = None

    class WebPushException(Exception):
        response = None


logger = Logger(service="wf-notifier")
metrics = Metrics(namespace=os.environ.get("POWERTOOLS_METRICS_NAMESPACE", "BandKamra"))

STAGE_TO_KIND = {
    "SLEEPER_PING_1": "CHECKIN",
    "SLEEPER_PING_2": "CHECKIN",
    "FAMILY": "INCIDENT_FAMILY",
    "BUDDY": "INCIDENT_BUDDY",
    "REALERT": "INCIDENT_REALERT",
}

EMAIL_KINDS = {
    "INCIDENT_FAMILY",
    "INCIDENT_BUDDY",
    "INCIDENT_REALERT",
    "EMERGENCY_HELP",
    "EMERGENCY_NO_RESPONSE",
    "RESOLVED",
    "INCIDENT_CLOSED",
    "CANCELLED",
    "MONITORING_STOPPED",
}

RESCUE_KINDS = {
    "INCIDENT_FAMILY",
    "INCIDENT_BUDDY",
    "INCIDENT_REALERT",
    "EMERGENCY_HELP",
    "EMERGENCY_NO_RESPONSE",
}

EMAIL_SUBJECTS = {
    "INCIDENT_FAMILY": "Check needed for {name}",
    "INCIDENT_BUDDY": "Neighbour check requested for {name}",
    "INCIDENT_REALERT": "Urgent repeat alert: check needed for {name}",
    "EMERGENCY_HELP": "Emergency help requested by {name}",
    "EMERGENCY_NO_RESPONSE": "No response from {name} - emergency guidance",
    "RESOLVED": "Update: {name} is confirmed OK",
    "INCIDENT_CLOSED": "Update: incident closed for {name}",
    "CANCELLED": "Update: watch cancelled by {name}",
    "MONITORING_STOPPED": "Alert: NightWatch monitoring stopped for {name}",
}

EMAIL_BODIES = {
    "INCIDENT_FAMILY": "{name} missed a Band Kamra check-in. Open the rescue card to see status and next steps.",
    "INCIDENT_BUDDY": "{name} has not answered check-ins. Open the rescue card for room details and safe steps.",
    "INCIDENT_REALERT": "{name} still has not responded. Please open the rescue card immediately.",
    "EMERGENCY_HELP": "{name} requested emergency help on Band Kamra.",
    "EMERGENCY_NO_RESPONSE": "All check-in attempts for {name} went unanswered. Call 112 if you think someone is unwell.",
    "RESOLVED": "The active check-in incident for {name} has been resolved.",
    "INCIDENT_CLOSED": "The incident for {name} has been closed.",
    "CANCELLED": "{name} cancelled their active watch.",
    "MONITORING_STOPPED": "NightWatch monitoring stopped due to a system failure.",
}

TXT_DEMO_PREFIX = "DEMO, not a real alert: "
TXT_RESCUE_1 = "Call 112 now if you think someone inside is unwell or not answering."
TXT_RESCUE_DO_NOT_ENTER = "Do not enter the room. Fumes from a fire or heater can make you collapse too."
TXT_PUSH_LIMITS = (
    "Alerts are sent over the internet and can be delayed or missed. "
    "Band Kamra cannot guarantee delivery."
)

_VAPID_CACHE: dict[str, Any] = {"key": None, "fetchedAt": 0.0}


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _iso(dt: datetime) -> str:
    return dt.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _epoch(dt: datetime) -> int:
    return int(dt.timestamp())


def _ulid(prefix: str) -> str:
    return f"{prefix}_{ULID()}"


def _sha256_hex(raw: str) -> str:
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


def _rand_token(nbytes: int = 32) -> str:
    return base64.urlsafe_b64encode(secrets.token_bytes(nbytes)).decode("ascii").rstrip("=")


def _to_native(obj: Any) -> Any:
    if isinstance(obj, Decimal):
        return int(obj) if obj % 1 == 0 else float(obj)
    if isinstance(obj, dict):
        return {k: _to_native(v) for k, v in obj.items()}
    if isinstance(obj, list):
        return [_to_native(v) for v in obj]
    return obj


def _ttl_for(now: datetime, demo: bool, days: int = 31) -> int:
    return _epoch(now + timedelta(hours=24)) if demo else _epoch(now + timedelta(days=days))


def _table():
    return boto3.resource("dynamodb").Table(os.environ["TABLE_NAME"])


def _sfn_client():
    return boto3.client("stepfunctions")


def _ssm_client():
    return boto3.client("ssm")


def _kms_client():
    return boto3.client("kms")


def _ses_client():
    return boto3.client("sesv2")


def _cognito_client():
    return boto3.client("cognito-idp")


def _emit(name: str, value: float, demo: bool, **dims: str) -> None:
    metrics.add_dimension(name="env", value=os.environ.get("ENV", "dev"))
    metrics.add_dimension(name="demo", value="true" if demo else "false")
    for k, v in dims.items():
        metrics.add_dimension(name=k, value=v)
    metrics.add_metric(name=name, unit=MetricUnit.Count, value=value)


def _ssm_param(key: str, default: str = "", decrypt: bool = False) -> str:
    prefix = os.environ.get("CONFIG_PATH", f"/bk/{os.environ.get('ENV', 'dev')}/").rstrip("/")
    name = key if key.startswith("/") else f"{prefix}/{key}"
    try:
        return _ssm_client().get_parameter(Name=name, WithDecryption=decrypt)["Parameter"]["Value"]
    except Exception:
        return default


def _get_vapid_private_key() -> str:
    if _VAPID_CACHE["key"] and (time.time() - _VAPID_CACHE["fetchedAt"]) < 300:
        return _VAPID_CACHE["key"]
    param = os.environ.get("VAPID_PRIVATE_KEY_PARAM") or f"/bk/{os.environ.get('ENV', 'dev')}/push/vapidPrivateKey"
    val = _ssm_param(param, default="", decrypt=True)
    if val:
        _VAPID_CACHE["key"] = val
        _VAPID_CACHE["fetchedAt"] = time.time()
    return val


def _decrypt_field(cipher_b64: str | None, user_sub: str) -> str | None:
    if not cipher_b64:
        return None
    try:
        resp = _kms_client().decrypt(
            CiphertextBlob=base64.b64decode(cipher_b64),
            EncryptionContext={"userSub": user_sub},
        )
        return resp["Plaintext"].decode("utf-8")
    except Exception:
        logger.warning({"event": "KMS_DECRYPT_FAILED"})
        return None


def _get_watch(table, watch_id: str) -> dict[str, Any]:
    item = table.get_item(Key={"PK": f"WATCH#{watch_id}", "SK": "META"}).get("Item")
    if not item:
        raise KeyError(f"Watch not found: {watch_id}")
    return _to_native(item)


def _get_latest_cycle(table, watch_id: str) -> dict[str, Any] | None:
    items = table.query(
        KeyConditionExpression=Key("PK").eq(f"WATCH#{watch_id}") & Key("SK").begins_with("CYCLE#"),
        ScanIndexForward=False,
        Limit=1,
    ).get("Items", [])
    return _to_native(items[0]) if items else None


def _get_profile(table, sub: str) -> dict[str, Any]:
    item = table.get_item(Key={"PK": f"USER#{sub}", "SK": "PROFILE"}).get("Item")
    return _to_native(item) if item else {}


def _list_contacts(table, owner_sub: str) -> list[dict[str, Any]]:
    items = table.query(
        KeyConditionExpression=Key("PK").eq(f"USER#{owner_sub}") & Key("SK").begins_with("CONTACT#")
    ).get("Items", [])
    return [_to_native(i) for i in items]


def _list_push_subs(table, sub: str) -> list[dict[str, Any]]:
    items = table.query(
        KeyConditionExpression=Key("PK").eq(f"USER#{sub}") & Key("SK").begins_with("PUSHSUB#")
    ).get("Items", [])
    return [_to_native(i) for i in items]


def _is_in_demo_group(sub: str) -> bool:
    pool_id = os.environ.get("USER_POOL_ID", "")
    if not pool_id:
        return True
    try:
        resp = _cognito_client().list_users(UserPoolId=pool_id, Filter=f'sub = "{sub}"', Limit=1)
        users = resp.get("Users", [])
        if not users:
            return False
        groups = _cognito_client().admin_list_groups_for_user(
            UserPoolId=pool_id, Username=users[0]["Username"]
        ).get("Groups", [])
        return any(g.get("GroupName") == "demo" for g in groups)
    except Exception:
        return False


def _record_delivery(
    table,
    watch_id: str,
    dlv_id: str,
    channel: str,
    step_key: str,
    recipient_sub: str,
    result: str,
    demo: bool,
    extra: dict[str, Any] | None = None,
) -> None:
    now = _now()
    item: dict[str, Any] = {
        "PK": f"WATCH#{watch_id}",
        "SK": f"DELIVERY#{dlv_id}",
        "deliveryId": f"{watch_id}/{dlv_id}",
        "channel": channel,
        "stepKey": step_key,
        "recipientSub": recipient_sub,
        "result": result,
        "createdAt": _iso(now),
        "ttl": _ttl_for(now, demo),
    }
    if demo:
        item["demo"] = True
    if extra:
        item.update(extra)
    table.put_item(Item=item)


def _issue_rescue_token(
    table,
    watch: dict[str, Any],
    cycle_seq: int,
    contact_sub: str,
    role: str,
) -> str:
    now = _now()
    demo = bool(watch.get("demo"))
    max_ttl = int(_ssm_param("rescue/maxTtlSec", "43200") or "43200")
    expires_dt = now + timedelta(seconds=min(max_ttl, 43200))
    raw_token = _rand_token(32)
    token_hash = _sha256_hex(raw_token)
    watch_id = watch["watchId"]

    rescue_item: dict[str, Any] = {
        "PK": f"RESCUE#{token_hash}",
        "SK": "META",
        "watchId": watch_id,
        "ownerSub": watch["ownerSub"],
        "cycleSeq": cycle_seq,
        "contactSub": contact_sub,
        "role": role,
        "createdAt": _iso(now),
        "expiresAt": _iso(expires_dt),
        "ttl": _epoch(expires_dt + timedelta(days=1)) if not demo else _ttl_for(now, True),
    }
    ref_item: dict[str, Any] = {
        "PK": f"WATCH#{watch_id}",
        "SK": f"RESCUEREF#{cycle_seq:06d}#{contact_sub}",
        "tokenHash": token_hash,
        "contactSub": contact_sub,
        "expiresAt": _iso(expires_dt),
        "ttl": _ttl_for(now, demo),
    }
    if demo:
        rescue_item["demo"] = True
        ref_item["demo"] = True

    table.put_item(Item=rescue_item)
    table.put_item(Item=ref_item)
    _emit("RescueTokenIssued", 1, demo, role=role)
    logger.info({"event": "RESCUE_TOKEN_ISSUED", "watchId": watch_id, "cycleSeq": cycle_seq, "role": role})
    return raw_token


def _send_one_push(
    table,
    sub_item: dict[str, Any],
    payload: dict[str, Any],
    ttl_sec: int,
    urgency: str,
    topic: str,
    watch_id: str,
    dlv_id: str,
    step_key: str,
    recipient_sub: str,
    receipt_hash: str,
    stage: str,
    demo: bool,
) -> None:
    vapid_private = _get_vapid_private_key()
    vapid_subject = os.environ.get("VAPID_SUBJECT", "mailto:alerts@bandkamra.local")
    sub_id = sub_item["SK"].split("#", 1)[1]

    if not webpush or not vapid_private:
        _record_delivery(
            table, watch_id, dlv_id, "PUSH", step_key, recipient_sub, "REJECTED", demo,
            {"subId": sub_id, "receiptTokenHash": receipt_hash, "attempts": 0},
        )
        return

    subscription_info = {
        "endpoint": sub_item["endpoint"],
        "keys": {"p256dh": sub_item["p256dh"], "auth": sub_item["auth"]},
    }
    headers = {"TTL": str(ttl_sec), "Urgency": urgency, "Topic": topic[:32]}

    attempts = 0
    result = "RETRY_EXHAUSTED"
    http_status = 0
    accepted_at = None

    for delay in (0.0, 0.5, 1.0):
        if delay:
            time.sleep(delay)
        attempts += 1
        try:
            resp = webpush(
                subscription_info=subscription_info,
                data=json.dumps(payload),
                vapid_private_key=vapid_private,
                vapid_claims={"sub": vapid_subject},
                ttl=ttl_sec,
                headers=headers,
                timeout=5,
            )
            http_status = getattr(resp, "status_code", 201)
            result = "ACCEPTED"
            accepted_at = _iso(_now())
            _emit("PushAccepted", 1, demo, stage=stage)
            table.update_item(
                Key={"PK": f"USER#{recipient_sub}", "SK": sub_item["SK"]},
                UpdateExpression="SET lastAcceptedAt = :now, consecutiveFailures = :z, #ttl = :ttl",
                ExpressionAttributeNames={"#ttl": "ttl"},
                ExpressionAttributeValues={
                    ":now": accepted_at,
                    ":z": 0,
                    ":ttl": _epoch(_now() + timedelta(days=90)),
                },
            )
            break
        except WebPushException as exc:
            http_status = getattr(getattr(exc, "response", None), "status_code", 0) or 0
            if http_status in (404, 410):
                result = "GONE"
                _emit("PushGone", 1, demo, stage=stage)
                table.delete_item(Key={"PK": f"USER#{recipient_sub}", "SK": sub_item["SK"]})
                break
            if http_status in (400, 403, 413):
                result = "REJECTED"
                _emit("PushRejected", 1, demo, stage=stage)
                fails = int(sub_item.get("consecutiveFailures", 0)) + 1
                if fails >= 3:
                    table.delete_item(Key={"PK": f"USER#{recipient_sub}", "SK": sub_item["SK"]})
                else:
                    table.update_item(
                        Key={"PK": f"USER#{recipient_sub}", "SK": sub_item["SK"]},
                        UpdateExpression="SET consecutiveFailures = :f",
                        ExpressionAttributeValues={":f": fails},
                    )
                break
            if http_status == 429 or http_status >= 500:
                continue
            result = "REJECTED"
            break
        except Exception:
            result = "TIMEOUT"
            continue

    if result == "RETRY_EXHAUSTED":
        _emit("PushRetryExhausted", 1, demo, stage=stage)

    extra = {
        "subId": sub_id,
        "httpStatus": http_status,
        "attempts": attempts,
        "receiptTokenHash": receipt_hash,
    }
    if accepted_at:
        extra["acceptedAt"] = accepted_at
    _record_delivery(table, watch_id, dlv_id, "PUSH", step_key, recipient_sub, result, demo, extra)
    logger.info({
        "event": "PUSH_SENT",
        "watchId": watch_id,
        "stepKey": step_key,
        "deliveryId": f"{watch_id}/{dlv_id}",
        "result": result,
        "httpStatus": http_status,
    })


def _email_allowed_for_demo(email: str) -> bool:
    raw = _ssm_param("demo/emailAllowlist", "").strip()
    if not raw:
        return True
    entries = [e.strip().lower() for e in raw.split(",") if e.strip()]
    low = email.lower()
    return any(low == e or (e.startswith("@") and low.endswith(e)) for e in entries)


def _send_email_alert(
    table,
    watch: dict[str, Any],
    kind: str,
    step_key: str,
    recipient_sub: str,
    owner_name: str,
    rescue_url: str | None,
) -> None:
    demo = bool(watch.get("demo"))
    if kind not in EMAIL_KINDS:
        return
    if _ssm_param("alerts/email/enabled", "true").lower() != "true":
        return

    from_addr = (
        os.environ.get("SES_FROM_ADDRESS")
        or _ssm_param("alerts/email/fromAddress", "")
    ).strip()
    if not from_addr:
        return

    profile = _get_profile(table, recipient_sub)
    channels = profile.get("alertChannels") or {}
    if not channels.get("email"):
        return

    to_addr = _decrypt_field(profile.get("alertEmailCipher"), recipient_sub)
    if not to_addr:
        return
    if demo and not _email_allowed_for_demo(to_addr):
        return

    dlv_id = _ulid("dlv")
    prefix = TXT_DEMO_PREFIX if demo else ""
    subject = prefix + EMAIL_SUBJECTS.get(kind, "Band Kamra alert for {name}").format(name=owner_name)
    base_url = os.environ.get("APP_BASE_URL", "").rstrip("/")
    full_rescue = f"{base_url}{rescue_url}" if (rescue_url and base_url) else (rescue_url or "")

    lines = [
        prefix + EMAIL_BODIES.get(kind, "Check needed for {name}.").format(name=owner_name),
        "",
    ]
    if full_rescue:
        lines.append(f"Open Rescue Card: {full_rescue}")
        lines.append("")
    lines.extend([TXT_RESCUE_1, TXT_RESCUE_DO_NOT_ENTER, "", TXT_PUSH_LIMITS])
    body_text = "\n".join(lines)

    params: dict[str, Any] = {
        "FromEmailAddress": from_addr,
        "Destination": {"ToAddresses": [to_addr]},
        "Content": {
            "Simple": {
                "Subject": {"Data": subject, "Charset": "UTF-8"},
                "Body": {"Text": {"Data": body_text, "Charset": "UTF-8"}},
            }
        },
        "EmailTags": [
            {"Name": "kind", "Value": kind},
            {"Name": "env", "Value": os.environ.get("ENV", "dev")},
            {"Name": "demo", "Value": "true" if demo else "false"},
            {"Name": "deliveryRef", "Value": f"{watch['watchId']}/{dlv_id}"},
        ],
    }
    cfg_set = os.environ.get("SES_CONFIGURATION_SET", "").strip()
    if cfg_set:
        params["ConfigurationSetName"] = cfg_set

    result = "REJECTED"
    extra: dict[str, Any] = {}
    for attempt in (1, 2):
        try:
            resp = _ses_client().send_email(**params)
            result = "ACCEPTED"
            extra = {"sesMessageId": resp.get("MessageId", ""), "acceptedAt": _iso(_now()), "attempts": attempt}
            _emit("EmailAccepted", 1, demo, kind=kind)
            break
        except ClientError as exc:
            code = exc.response["Error"]["Code"]
            if code == "TooManyRequestsException" and attempt == 1:
                time.sleep(1)
                continue
            reason = "SANDBOX" if "not verified" in str(exc).lower() else code
            _emit("EmailRejected", 1, demo, kind=kind, reason=reason)
            extra = {"attempts": attempt}
            break
        except Exception:
            _emit("EmailRejected", 1, demo, kind=kind, reason="ERROR")
            extra = {"attempts": attempt}
            break

    _record_delivery(table, watch["watchId"], dlv_id, "EMAIL", step_key, recipient_sub, result, demo, extra)
    logger.info({"event": "EMAIL_SENT", "watchId": watch["watchId"], "kind": kind, "result": result})


def _resolve_recipients(
    table,
    watch: dict[str, Any],
    cycle: dict[str, Any] | None,
    stage: str | None,
    kind: str,
    step_key: str,
) -> list[dict[str, str]]:
    owner_sub = watch["ownerSub"]
    demo = bool(watch.get("demo"))
    watch_id = watch["watchId"]

    if stage in ("SLEEPER_PING_1", "SLEEPER_PING_2") or kind == "WATCH_COMPLETED":
        return [{"sub": owner_sub, "role": "SLEEPER"}]

    contacts = _list_contacts(table, owner_sub)
    primary_buddy = watch.get("primaryBuddySub")
    contacts.sort(key=lambda c: (0 if c["SK"].split("#", 1)[1] == primary_buddy else 1, c["SK"]))

    raw: list[dict[str, Any]] = []
    if stage == "FAMILY":
        raw = [c for c in contacts if c.get("role") == "FAMILY"]
    elif stage == "BUDDY":
        raw = [c for c in contacts if c.get("role") == "BUDDY"]
    elif stage == "REALERT":
        raw = [{"sub": owner_sub, "role": "SLEEPER", "_is_sleeper": True}] + contacts
    elif kind in ("EMERGENCY_HELP", "EMERGENCY_NO_RESPONSE"):
        raw = contacts
    elif kind in ("RESOLVED", "INCIDENT_CLOSED", "CANCELLED"):
        alerted = set((cycle or {}).get("alertedRoles") or [])
        raw = [c for c in contacts if not alerted or c.get("role") in alerted]
    elif kind == "MONITORING_STOPPED":
        raw = [{"sub": owner_sub, "role": "SLEEPER", "_is_sleeper": True}] + contacts

    resolved: list[dict[str, str]] = []
    for entry in raw:
        if entry.get("_is_sleeper"):
            resolved.append({"sub": entry["sub"], "role": "SLEEPER"})
            continue
        c_sub = entry["SK"].split("#", 1)[1]
        if demo:
            if not entry.get("testContact") or not _is_in_demo_group(c_sub):
                _record_delivery(
                    table, watch_id, _ulid("dlv"), "PUSH", step_key, c_sub, "SKIPPED_DEMO", True
                )
                _emit("ContactSkippedDemo", 1, True)
                continue
        resolved.append({"sub": c_sub, "role": entry.get("role", "FAMILY")})
    return resolved


def _dispatch_all(
    table,
    watch: dict[str, Any],
    cycle_seq: int | None,
    stage: str,
    kind: str,
    step_key: str,
    recipients: list[dict[str, str]],
    pings_by_sub: dict[str, dict[str, str]],
    ttl_sec: int,
) -> None:
    watch_id = watch["watchId"]
    demo = bool(watch.get("demo"))
    owner_profile = _get_profile(table, watch["ownerSub"])
    owner_name = owner_profile.get("displayName") or "Sleeper"
    urgency = "high" if (kind == "CHECKIN" or kind.startswith("INCIDENT_") or kind.startswith("EMERGENCY_")) else "normal"
    topic = f"{watch_id[:16]}-{kind[:12]}"
    is_shower = watch.get("mode") == "SHOWER"
    title_id = f"TXT_SHOWER_{kind}_TITLE" if is_shower else f"TXT_{kind}_TITLE"
    body_id = f"TXT_SHOWER_{kind}_BODY" if is_shower else f"TXT_{kind}_BODY"

    tasks = []
    with concurrent.futures.ThreadPoolExecutor(max_workers=10) as pool:
        for rec in recipients:
            r_sub = rec["sub"]
            r_role = rec["role"]
            ping_info = pings_by_sub.get(r_sub)
            rescue_url = None
            if r_role != "SLEEPER" and kind in RESCUE_KINDS and cycle_seq is not None:
                tok = _issue_rescue_token(table, watch, cycle_seq, r_sub, r_role)
                rescue_url = f"/r#t={tok}"

            subs = _list_push_subs(table, r_sub)
            if not subs:
                _emit("ContactUnreachable", 1, demo, role=r_role)

            for sub_item in subs:
                dlv_id = _ulid("dlv")
                receipt_tok = _rand_token(16)
                payload = {
                    "v": 1,
                    "kind": kind,
                    "watchId": watch_id,
                    "cycleSeq": cycle_seq,
                    "pingId": ping_info["pingId"] if ping_info else None,
                    "ackSecret": ping_info.get("ackSecret") if (ping_info and r_role == "SLEEPER") else None,
                    "titleId": title_id,
                    "bodyId": body_id,
                    "ownerDisplayName": owner_name if r_role != "SLEEPER" else None,
                    "url": f"/checkin/{ping_info['pingId']}" if (ping_info and r_role == "SLEEPER") else f"/incident/{watch_id}",
                    "deliveryId": f"{watch_id}/{dlv_id}",
                    "receiptToken": receipt_tok,
                    "sentAt": _iso(_now()),
                    "demo": demo,
                    "rescueUrl": rescue_url,
                }
                tasks.append(pool.submit(
                    _send_one_push,
                    table, sub_item, payload, ttl_sec, urgency, topic,
                    watch_id, dlv_id, step_key, r_sub, _sha256_hex(receipt_tok), stage, demo,
                ))

            if r_role != "SLEEPER":
                tasks.append(pool.submit(
                    _send_email_alert, table, watch, kind, step_key, r_sub, owner_name, rescue_url
                ))

        for fut in concurrent.futures.as_completed(tasks):
            try:
                fut.result()
            except Exception as exc:
                logger.warning({"event": "DISPATCH_TASK_ERROR", "error": str(exc)})


def handle_notify(event: dict[str, Any]) -> dict[str, Any]:
    watch_id = event["watchId"]
    stage = event["stage"]
    task_token = event["taskToken"]
    timeout_sec = int(event.get("timeoutSec") or 60)
    rnd = int(event.get("round") or 0)

    table = _table()
    watch = _get_watch(table, watch_id)
    cycle = _get_latest_cycle(table, watch_id)
    demo = bool(watch.get("demo"))

    # 1. Watch active check
    if watch["status"] in ("CANCELLING", "COMPLETED", "CANCELLED", "FAILED"):
        _sfn_client().send_task_failure(
            taskToken=task_token, error="BK.WatchInactive", cause=f"Watch status is {watch['status']}"
        )
        return {"aborted": True}

    # 2. Lost-callback race guard
    if cycle and cycle["status"] == "RESOLVED_OK":
        res_by = cycle.get("resolvedBy") or {}
        _sfn_client().send_task_success(
            taskToken=task_token,
            output=json.dumps({
                "outcome": "ACK_OK",
                "ackId": None,
                "cycleSeq": cycle["cycleSeq"],
                "actorRole": res_by.get("actorRole", "SLEEPER"),
                "channel": None,
                "targetSimTime": None,
                "attestation": res_by.get("attestation"),
                "closeOutcome": None,
            }),
        )
        return {"recovered": "RESOLVED_OK"}

    if cycle and cycle["status"] == "HELP_REQUESTED":
        _sfn_client().send_task_success(
            taskToken=task_token,
            output=json.dumps({
                "outcome": "ACK_HELP",
                "ackId": None,
                "cycleSeq": cycle["cycleSeq"],
                "actorRole": "SLEEPER",
                "channel": None,
                "targetSimTime": None,
                "attestation": None,
                "closeOutcome": None,
            }),
        )
        return {"recovered": "HELP_REQUESTED"}

    now = _now()
    cycle_seq = cycle["cycleSeq"] if cycle else int(watch.get("lastCycleSeq", 1))
    timeout_dt = now + timedelta(seconds=timeout_sec)

    # 3. Register CURRENT callback token
    cur_vals: dict[str, Any] = {
        ":stage": stage,
        ":seq": cycle_seq,
        ":tok": task_token,
        ":zero": 0,
        ":one": 1,
        ":reg": _iso(now),
        ":exp": _iso(timeout_dt),
        ":ttl": _ttl_for(now, demo),
    }
    set_expr = (
        "stage = :stage, cycleSeq = :seq, taskToken = :tok, "
        "tokenVersion = if_not_exists(tokenVersion, :zero) + :one, "
        "registeredAt = :reg, timeoutAt = :exp, #ttl = :ttl"
    )
    if demo:
        set_expr += ", demo = :demo"
        cur_vals[":demo"] = True
    table.update_item(
        Key={"PK": f"WATCH#{watch_id}", "SK": "CURRENT"},
        UpdateExpression="SET " + set_expr,
        ExpressionAttributeNames={"#ttl": "ttl"},
        ExpressionAttributeValues=cur_vals,
    )

    # 4. Resolve recipients (with demo isolation)
    step_key = f"c{cycle_seq}:{stage}:{rnd}"
    kind = STAGE_TO_KIND[stage]
    recipients = _resolve_recipients(table, watch, cycle, stage, kind, step_key)
    if not recipients:
        _sfn_client().send_task_failure(
            taskToken=task_token, error="BK.NoRecipients", cause=f"No recipients for stage {stage}"
        )
        return {"noRecipients": True}

    # 5. Dedupe marker
    try:
        sent_item: dict[str, Any] = {
            "PK": f"WATCH#{watch_id}",
            "SK": f"SENT#{step_key}",
            "createdAt": _iso(now),
            "ttl": _ttl_for(now, demo),
        }
        if demo:
            sent_item["demo"] = True
        table.put_item(Item=sent_item, ConditionExpression="attribute_not_exists(PK)")
    except ClientError as exc:
        if exc.response["Error"]["Code"] == "ConditionalCheckFailedException":
            _emit("PushDeduplicated", 1, demo, stage=stage)
            return {"deduplicated": True}
        raise

    # 6. Create PING items
    ping_exp = timeout_dt + timedelta(hours=6)
    pings_by_sub: dict[str, dict[str, str]] = {}
    for rec in recipients:
        ping_id = _ulid("png")
        ack_secret = _rand_token(32) if rec["role"] == "SLEEPER" else None
        ping_item: dict[str, Any] = {
            "PK": f"PING#{ping_id}",
            "SK": "META",
            "pingId": ping_id,
            "watchId": watch_id,
            "ownerSub": watch["ownerSub"],
            "cycleSeq": cycle_seq,
            "stage": stage,
            "stepKey": step_key,
            "recipientSub": rec["sub"],
            "recipientRole": rec["role"],
            "createdAt": _iso(now),
            "expiresAt": _iso(ping_exp),
            "ttl": _epoch(ping_exp + timedelta(days=7)) if not demo else _ttl_for(now, True),
        }
        if ack_secret:
            ping_item["ackSecretHash"] = _sha256_hex(ack_secret)
        if demo:
            ping_item["demo"] = True
        table.put_item(Item=ping_item)
        pings_by_sub[rec["sub"]] = {"pingId": ping_id, "ackSecret": ack_secret}

    # 7. Dispatch push + email
    _dispatch_all(table, watch, cycle_seq, stage, kind, step_key, recipients, pings_by_sub, timeout_sec)

    # 8. Update alertedRoles on CYCLE
    roles = {rec["role"] for rec in recipients}
    if roles and cycle:
        table.update_item(
            Key={"PK": f"WATCH#{watch_id}", "SK": f"CYCLE#{cycle_seq:06d}"},
            UpdateExpression="ADD alertedRoles :r SET stageReached = :st",
            ExpressionAttributeValues={":r": roles, ":st": stage},
        )
    return {"notified": len(recipients), "stage": stage}


def handle_broadcast(event: dict[str, Any]) -> dict[str, Any]:
    watch_id = event["watchId"]
    kind = event["kind"]
    table = _table()
    watch = _get_watch(table, watch_id)
    cycle = _get_latest_cycle(table, watch_id)
    cycle_seq = cycle["cycleSeq"] if cycle else None
    step_key = f"c{cycle_seq or 0}:BCAST:{kind}"
    recipients = _resolve_recipients(table, watch, cycle, None, kind, step_key)
    ttl_sec = 3600 if kind.startswith("EMERGENCY_") else 43200
    _dispatch_all(table, watch, cycle_seq, kind, kind, step_key, recipients, {}, ttl_sec)
    return {"broadcasted": len(recipients), "kind": kind}


@metrics.log_metrics
def lambda_handler(event: dict[str, Any], context: Any) -> dict[str, Any]:
    op = event.get("operation")
    if op == "notify":
        return handle_notify(event)
    if op == "broadcast":
        return handle_broadcast(event)
    raise ValueError(f"Unknown wf-notifier operation: {op}")