"""api-account: profile, alert channels, invites, contacts, push subscriptions, receipts,
public config and account deletion (blueprint 7.2, 14.7, 15, 16.2, 17.4).

Only ids and enums are logged (17.3).
"""
import base64
import os
import re
import secrets
from datetime import datetime, timedelta, timezone

import boto3
from botocore.exceptions import ClientError

from bk import config, db
from bk.auth import Request, request_from_event, require_demo_group
from bk.errors import ApiError, handle, response, validate_body
from bk.ids import sha256_hex

IST = timezone(timedelta(hours=5, minutes=30))  # India has no daylight saving
INVITE_TTL_SEC = 7 * 86400  # 16.3
MAX_PUSH_SUBS = 5  # 14.7
MAX_CONTACTS_PER_ROLE = 3  # 14.2 CONTACT_LIMIT_REACHED
DEFAULT_PUSH_ALLOWLIST = [
    "fcm.googleapis.com",
    "*.push.apple.com",
    "updates.push.services.mozilla.com",
    "*.notify.windows.com",
]
TEXTLIB_VERSION_MIN = "1"  # constant, see docs/handoff/deviations.md
SUB_RE = re.compile(r"^[A-Za-z0-9_.:-]{1,128}$")
SUBID_RE = re.compile(r"^[0-9a-f]{32}$")

_s3 = None
_cognito = None


def s3_client():
    global _s3
    if _s3 is None:
        _s3 = boto3.client("s3")
    return _s3


def cognito_client():
    global _cognito
    if _cognito is None:
        _cognito = boto3.client("cognito-idp")
    return _cognito


def now_iso(epoch: int | None = None) -> str:
    moment = datetime.fromtimestamp(epoch if epoch is not None else db.now_epoch(), tz=timezone.utc)
    return moment.strftime("%Y-%m-%dT%H:%M:%SZ")


def ok(body, status=200, headers=None):
    return response(status, body, headers)


def _schema(properties: dict, required: list) -> dict:
    return {"type": "object", "properties": properties, "required": required, "additionalProperties": False}


# --------------------------------------------------------------------------- profile
ADDRESS_SCHEMA = {
    "type": ["object", "null"],
    "properties": {
        "line": {"type": "string", "minLength": 1, "maxLength": 200},
        "landmark": {"type": "string", "minLength": 0, "maxLength": 100},
        "pinCode": {"type": "string", "pattern": "^[1-9][0-9]{5}$"},
    },
    "required": ["line", "landmark", "pinCode"],
    "additionalProperties": False,
}
PUT_ME_SCHEMA = _schema(
    {
        "displayName": {"type": "string", "minLength": 1, "maxLength": 40},
        "language": {"enum": ["hi", "en"]},
        "address": ADDRESS_SCHEMA,
        "version": {"type": "integer", "minimum": 0},
    },
    ["displayName", "language", "address", "version"],
)


def profile_view(req: Request, item) -> dict:
    sub = req.caller.sub
    item = item or {}
    cipher = item.get("addressCipher")
    return {
        "sub": sub,
        "displayName": item.get("displayName", ""),
        "language": item.get("language", "en"),
        "address": db.decrypt_field(sub, cipher) if cipher else None,
        "groups": list(req.caller.groups),
        "version": int(item.get("version", 0)),
    }


def get_me(req: Request):
    return ok(profile_view(req, db.get_item(db.user_pk(req.caller.sub), "PROFILE")))


def put_me(req: Request):
    body = req.json()
    validate_body(PUT_ME_SCHEMA, body)
    sub = req.caller.sub
    now = db.now_epoch()
    names = {"#v": "version", "#dn": "displayName", "#lang": "language", "#ua": "updatedAt", "#ca": "createdAt"}
    values = {
        ":dn": body["displayName"],
        ":lang": body["language"],
        ":ua": now_iso(now),
        ":nv": body["version"] + 1,
        ":ca": now_iso(now),
    }
    sets = ["#dn = :dn", "#lang = :lang", "#ua = :ua", "#v = :nv", "#ca = if_not_exists(#ca, :ca)"]
    removes = []
    if body["address"] is None:
        removes.append("addressCipher")
    else:
        sets.append("addressCipher = :ac")
        values[":ac"] = db.encrypt_field(sub, body["address"])
    if body["version"] == 0:
        condition = "attribute_not_exists(#v)"
    else:
        condition = "#v = :cv"
        values[":cv"] = body["version"]
    expression = "SET " + ", ".join(sets) + (" REMOVE " + ", ".join(removes) if removes else "")
    try:
        item = db.update_item(
            db.user_pk(sub),
            "PROFILE",
            UpdateExpression=expression,
            ConditionExpression=condition,
            ExpressionAttributeNames=names,
            ExpressionAttributeValues=values,
            ReturnValues="ALL_NEW",
        )["Attributes"]
    except ClientError as exc:
        if db.is_conditional_failure(exc):
            raise ApiError("CHECK_STATE_CONFLICT")
        raise
    return ok(profile_view(req, item))


# --------------------------------------------------------------------------- alert channels
ALERT_CHANNELS_SCHEMA = _schema(
    {"email": {"type": "boolean"}, "sms": {"type": "boolean"}, "shareCallNumber": {"type": "boolean"}},
    ["email", "sms", "shareCallNumber"],
)


def mask_email(address: str) -> str:
    """First character of the local part, then ***@ and the full domain."""
    local, _, domain = address.partition("@")
    return f"{local[:1]}***@{domain}"


def put_alert_channels(req: Request):
    body = req.json()
    validate_body(ALERT_CHANNELS_SCHEMA, body)
    caller = req.caller
    if body["email"] and not (caller.email and caller.email_verified):
        raise ApiError("EMAIL_NOT_VERIFIED")
    if body["sms"] and not config.get_bool("alerts/sms/enabled", False):
        raise ApiError("SMS_NOT_AVAILABLE")
    needs_phone = body["sms"] or body["shareCallNumber"]
    if needs_phone and not (caller.phone_number and caller.phone_verified):
        raise ApiError("VALIDATION_FAILED", [{"field": "phone_number", "reason": "not_verified"}])
    sets = ["alertChannels = :ch", "updatedAt = :ua"]
    removes = []
    values = {
        ":ch": {"email": body["email"], "sms": body["sms"], "shareCallNumber": body["shareCallNumber"]},
        ":ua": now_iso(),
    }
    if body["email"]:
        sets.append("alertEmailCipher = :ec")
        values[":ec"] = db.encrypt_field(caller.sub, caller.email)
    else:
        removes.append("alertEmailCipher")
    if needs_phone:
        sets.append("phoneCipher = :pc")
        values[":pc"] = db.encrypt_field(caller.sub, caller.phone_number)
    else:
        removes.append("phoneCipher")
    expression = "SET " + ", ".join(sets) + (" REMOVE " + ", ".join(removes) if removes else "")
    db.update_item(
        db.user_pk(caller.sub), "PROFILE", UpdateExpression=expression, ExpressionAttributeValues=values
    )
    return ok(
        {
            "email": body["email"],
            "emailMasked": mask_email(caller.email) if body["email"] else None,
            "sms": body["sms"],
            "shareCallNumber": body["shareCallNumber"],
        }
    )


# --------------------------------------------------------------------------- quota
def _ist_day(epoch: int) -> str:
    return datetime.fromtimestamp(epoch, tz=IST).strftime("%Y-%m-%d")


def consume_quota(sub: str, kind: str, limit: int) -> None:
    """Daily counter (Asia/Kolkata day) with a conditional increment (15.4 AP-14)."""
    now = db.now_epoch()
    local = datetime.fromtimestamp(now, tz=IST)
    next_midnight = (local + timedelta(days=1)).replace(hour=0, minute=0, second=0, microsecond=0)
    try:
        db.update_item(
            db.user_pk(sub),
            f"QUOTA#{kind}#{_ist_day(now)}",
            UpdateExpression="ADD #c :one SET #t = :ttl",
            ConditionExpression="attribute_not_exists(#c) OR #c < :limit",
            ExpressionAttributeNames={"#c": "count", "#t": "ttl"},
            ExpressionAttributeValues={":one": 1, ":limit": limit, ":ttl": int(next_midnight.timestamp()) + 86400},
        )
    except ClientError as exc:
        if db.is_conditional_failure(exc):
            raise ApiError("RATE_LIMITED", headers={"Retry-After": str(max(1, int(next_midnight.timestamp()) - now))})
        raise


# --------------------------------------------------------------------------- invites
CREATE_INVITE_SCHEMA = _schema(
    {
        "role": {"enum": ["FAMILY", "BUDDY"]},
        "contactDisplayName": {"type": "string", "minLength": 1, "maxLength": 40},
    },
    ["role", "contactDisplayName"],
)


def _contacts_of(owner_sub: str) -> list:
    return db.query_prefix(db.user_pk(owner_sub), "CONTACT#")


def _check_contact_room(owner_sub: str, role: str) -> None:
    if sum(1 for c in _contacts_of(owner_sub) if c.get("role") == role) >= MAX_CONTACTS_PER_ROLE:
        raise ApiError("CONTACT_LIMIT_REACHED")


def _invite_url(code: str) -> str:
    return os.environ.get("APP_BASE_URL", "").rstrip("/") + "/invite/" + code


def create_invite(req: Request):
    body = req.json()
    validate_body(CREATE_INVITE_SCHEMA, body)
    key = req.idempotency_key()
    sub = req.caller.sub

    def run():
        _check_contact_room(sub, body["role"])
        consume_quota(sub, "INVITES", config.get_int("limits/invitesPerDay", 10))
        code = base64.urlsafe_b64encode(secrets.token_bytes(16)).decode("ascii").rstrip("=")
        now = db.now_epoch()
        expires = now + INVITE_TTL_SEC
        db.put_item(
            {
                "PK": db.invite_pk(code),
                "SK": "META",
                "ownerSub": sub,
                "role": body["role"],
                "contactDisplayName": body["contactDisplayName"],
                "createdAt": now_iso(now),
                "expiresAt": expires,
                "ttl": expires + 86400,
            }
        )
        return 201, {"inviteCode": code, "inviteUrl": _invite_url(code), "expiresAt": now_iso(expires)}

    status, payload, replayed = db.idempotent(sub, req.route_key, key, body, run)
    return ok(payload, status, {"Idempotent-Replay": "true"} if replayed else None)


def _load_invite(code: str) -> dict:
    if not re.fullmatch(r"[A-Za-z0-9_-]{22}", code or ""):
        raise ApiError("NOT_FOUND")
    invite = db.get_item(db.invite_pk(code), "META")
    if not invite:
        raise ApiError("NOT_FOUND")
    if invite.get("usedAt"):
        raise ApiError("INVITE_ALREADY_USED")
    if int(invite["expiresAt"]) <= db.now_epoch():
        raise ApiError("INVITE_EXPIRED")
    return invite


def _display_name(sub: str) -> str:
    item = db.get_item(db.user_pk(sub), "PROFILE") or {}
    return item.get("displayName", "")


def get_invite(req: Request):
    invite = _load_invite(req.path.get("code"))
    return ok(
        {
            "ownerDisplayName": _display_name(invite["ownerSub"]),
            "role": invite["role"],
            "expiresAt": now_iso(int(invite["expiresAt"])),
        }
    )


def accept_invite(req: Request):
    body = req.json()
    validate_body(_schema({}, []), body)
    key = req.idempotency_key()
    sub = req.caller.sub
    code = req.path.get("code")

    def run():
        invite = _load_invite(code)
        owner = invite["ownerSub"]
        if owner == sub:
            raise ApiError("CANNOT_INVITE_SELF")
        _check_contact_room(owner, invite["role"])
        owner_name = _display_name(owner)
        now = db.now_epoch()
        try:
            db.transact_write(
                [
                    {
                        "Update": {
                            "TableName": os.environ["TABLE_NAME"],
                            "Key": {"PK": db.invite_pk(code), "SK": "META"},
                            "UpdateExpression": "SET usedAt = :now, usedBy = :by",
                            "ConditionExpression": "attribute_not_exists(usedAt) AND expiresAt > :epoch",
                            "ExpressionAttributeValues": {":now": now_iso(now), ":by": sub, ":epoch": now},
                        }
                    },
                    {
                        "Put": {
                            "TableName": os.environ["TABLE_NAME"],
                            "Item": {
                                "PK": db.user_pk(owner),
                                "SK": f"CONTACT#{sub}",
                                "role": invite["role"],
                                "contactDisplayName": invite["contactDisplayName"],
                                "ownerDisplayName": owner_name,
                                "acceptedAt": now_iso(now),
                                "inviteHash": sha256_hex(code),
                                "testContact": False,
                                "GSI1PK": f"WATCHER#{sub}",
                                "GSI1SK": f"OWNER#{owner}",
                            },
                            "ConditionExpression": "attribute_not_exists(PK)",
                        }
                    },
                ]
            )
        except ClientError as exc:
            if db.is_conditional_failure(exc):
                _load_invite(code)  # raises INVITE_EXPIRED or INVITE_ALREADY_USED if that was the cause
                raise ApiError("INVITE_ALREADY_USED")  # the caller is already a contact of this owner
            raise
        return 200, {"ownerSub": owner, "ownerDisplayName": owner_name, "role": invite["role"]}

    status, payload, replayed = db.idempotent(sub, req.route_key, key, body, run)
    return ok(payload, status, {"Idempotent-Replay": "true"} if replayed else None)


# --------------------------------------------------------------------------- contacts
def _count_push_subs(sub: str) -> int:
    page = db.table().query(
        KeyConditionExpression="PK = :pk AND begins_with(SK, :p)",
        ExpressionAttributeValues={":pk": db.user_pk(sub), ":p": "PUSHSUB#"},
        Select="COUNT",
        Limit=1,
    )
    return int(page["Count"])


def list_contacts(req: Request):
    items = []
    for contact in _contacts_of(req.caller.sub):
        contact_sub = contact["SK"].split("#", 1)[1]
        items.append(
            {
                "contactSub": contact_sub,
                "displayName": contact.get("contactDisplayName", ""),
                "role": contact["role"],
                "acceptedAt": contact["acceptedAt"],
                "hasPushSubscription": _count_push_subs(contact_sub) > 0,
                "testContact": bool(contact.get("testContact", False)),
            }
        )
    return ok({"items": items})


def _valid_sub(value) -> str:
    if not value or not SUB_RE.match(value):
        raise ApiError("NOT_FOUND")
    return value


def delete_contact(req: Request):
    owner = req.caller.sub
    contact_sub = _valid_sub(req.path.get("contactSub"))
    contacts = _contacts_of(owner)
    if not any(c["SK"] == f"CONTACT#{contact_sub}" for c in contacts):
        raise ApiError("NOT_FOUND")
    if len(contacts) == 1 and db.get_item(db.user_pk(owner), "ACTIVEWATCH"):
        raise ApiError("CONTACT_REQUIRED")
    db.delete_item(db.user_pk(owner), f"CONTACT#{contact_sub}")
    return response(204)


def put_contact_test(req: Request):
    require_demo_group(req.caller)
    body = req.json()
    validate_body(_schema({"testContact": {"type": "boolean"}}, ["testContact"]), body)
    owner = req.caller.sub
    contact_sub = _valid_sub(req.path.get("contactSub"))
    if not db.get_item(db.user_pk(owner), f"CONTACT#{contact_sub}"):
        raise ApiError("NOT_FOUND")
    if body["testContact"]:
        try:
            groups = cognito_client().admin_list_groups_for_user(
                UserPoolId=os.environ["USER_POOL_ID"], Username=contact_sub
            )["Groups"]
        except ClientError as exc:
            if exc.response.get("Error", {}).get("Code") != "UserNotFoundException":
                raise
            groups = []
        if "demo" not in {g["GroupName"] for g in groups}:
            raise ApiError("TEST_CONTACT_NOT_ELIGIBLE")
    db.update_item(
        db.user_pk(owner),
        f"CONTACT#{contact_sub}",
        UpdateExpression="SET testContact = :t",
        ExpressionAttributeValues={":t": body["testContact"]},
    )
    return ok({"contactSub": contact_sub, "testContact": body["testContact"]})


def _watching_state(owner_sub: str):
    active = db.get_item(db.user_pk(owner_sub), "ACTIVEWATCH")
    if not active:
        return None
    watch_id = active["watchId"]
    pk = db.watch_pk(watch_id)
    watch = db.get_item(pk, "META") or {}
    current = db.get_item(pk, "CURRENT") or {}
    cycles = db.table().query(
        KeyConditionExpression="PK = :pk AND begins_with(SK, :p)",
        ExpressionAttributeValues={":pk": pk, ":p": "CYCLE#"},
        ScanIndexForward=False,
        Limit=1,
    )["Items"]
    return {
        "watchId": watch_id,
        "status": watch.get("status"),
        "stage": current.get("stage"),
        "cycleStatus": cycles[0].get("status") if cycles else None,
    }


def list_watching(req: Request):
    links = db.query_all(
        IndexName="GSI1",
        KeyConditionExpression="GSI1PK = :pk",
        ExpressionAttributeValues={":pk": f"WATCHER#{req.caller.sub}"},
    )
    items = []
    for link in links:
        owner = link["PK"].split("#", 1)[1]
        items.append(
            {
                "ownerSub": owner,
                "ownerDisplayName": link.get("ownerDisplayName", ""),
                "role": link["role"],
                "activeWatch": _watching_state(owner),
            }
        )
    return ok({"items": items})


def delete_watching(req: Request):
    owner = _valid_sub(req.path.get("ownerSub"))
    try:
        db.delete_item_if_exists(db.user_pk(owner), f"CONTACT#{req.caller.sub}")
    except ClientError as exc:
        if db.is_conditional_failure(exc):
            raise ApiError("NOT_FOUND")
        raise
    return response(204)


# --------------------------------------------------------------------------- push subscriptions
PUSH_SCHEMA = _schema(
    {
        "endpoint": {"type": "string", "maxLength": 1024},
        "keys": _schema(
            {"p256dh": {"type": "string", "minLength": 1, "maxLength": 256},
             "auth": {"type": "string", "minLength": 1, "maxLength": 256}},
            ["p256dh", "auth"],
        ),
        "userAgent": {"type": "string", "maxLength": 200},
        "replacesSubId": {"type": "string", "pattern": "^[0-9a-f]{32}$"},
    },
    ["endpoint", "keys"],
)


def endpoint_allowed(endpoint: str, allowlist: list) -> bool:
    from urllib.parse import urlsplit

    try:
        parts = urlsplit(endpoint)
        host = (parts.hostname or "").lower()
        port = parts.port
    except ValueError:
        return False
    if parts.scheme != "https" or not host or parts.username or parts.password or port not in (None, 443):
        return False
    for pattern in allowlist:
        pattern = pattern.lower()
        if pattern.startswith("*."):
            if host.endswith(pattern[1:]) and len(host) > len(pattern) - 1:
                return True
        elif host == pattern:
            return True
    return False


def post_push_subscription(req: Request):
    body = req.json()
    validate_body(PUSH_SCHEMA, body)
    sub = req.caller.sub
    allowlist = config.get_list("push/endpointHostAllowlist") or DEFAULT_PUSH_ALLOWLIST
    if not endpoint_allowed(body["endpoint"], allowlist):
        raise ApiError("PUSH_ENDPOINT_NOT_ALLOWED")
    sub_id = sha256_hex(body["endpoint"])[:32]
    now = db.now_epoch()
    names = {"#e": "endpoint", "#p": "p256dh", "#a": "auth", "#la": "lastAcceptedAt", "#ca": "createdAt",
             "#cf": "consecutiveFailures", "#t": "ttl"}
    sets = ["#e = :e", "#p = :p", "#a = :a", "#la = :la", "#ca = if_not_exists(#ca, :la)", "#cf = :z", "#t = :ttl"]
    values = {
        ":e": body["endpoint"], ":p": body["keys"]["p256dh"], ":a": body["keys"]["auth"],
        ":la": now_iso(now), ":z": 0, ":ttl": now + 90 * 86400,
    }
    if body.get("userAgent"):
        names["#ua"] = "userAgent"
        sets.append("#ua = :ua")
        values[":ua"] = body["userAgent"]
    db.update_item(
        db.user_pk(sub), f"PUSHSUB#{sub_id}",
        UpdateExpression="SET " + ", ".join(sets),
        ExpressionAttributeNames=names,
        ExpressionAttributeValues=values,
    )
    replaces = body.get("replacesSubId")
    if replaces and replaces != sub_id:
        db.delete_item(db.user_pk(sub), f"PUSHSUB#{replaces}")
    subs = sorted(db.query_prefix(db.user_pk(sub), "PUSHSUB#"), key=lambda i: i.get("createdAt", ""))
    for old in [s for s in subs if s["SK"] != f"PUSHSUB#{sub_id}"][: max(0, len(subs) - MAX_PUSH_SUBS)]:
        db.delete_item(old["PK"], old["SK"])
    return ok({"subId": sub_id}, 201)


def delete_push_subscription(req: Request):
    sub_id = req.path.get("subId", "")
    if not SUBID_RE.match(sub_id):
        raise ApiError("NOT_FOUND")
    try:
        db.delete_item_if_exists(db.user_pk(req.caller.sub), f"PUSHSUB#{sub_id}")
    except ClientError as exc:
        if db.is_conditional_failure(exc):
            raise ApiError("NOT_FOUND")
        raise
    return response(204)


# --------------------------------------------------------------------------- push receipts
RECEIPT_SCHEMA = _schema(
    {
        "deliveryId": {"type": "string", "pattern": "^wch_[0-9A-Za-z]{26}/dlv_[0-9A-Za-z]{26}$"},
        "receiptToken": {"type": "string", "minLength": 1, "maxLength": 128},
    },
    ["deliveryId", "receiptToken"],
)


def post_push_receipt(req: Request):
    """deliveryId is `{watchId}/{dlv_...}` (Phase 2 contract, docs/handoff/deviations.md). Unknown ids still return 204."""
    body = req.json()
    validate_body(RECEIPT_SCHEMA, body)
    watch_id, delivery_id = body["deliveryId"].split("/", 1)
    try:
        db.update_item(
            db.watch_pk(watch_id),
            f"DELIVERY#{delivery_id}",
            UpdateExpression="SET deliveredObservedAt = :now",
            ConditionExpression="receiptTokenHash = :h AND attribute_not_exists(deliveredObservedAt)",
            ExpressionAttributeValues={":now": now_iso(), ":h": sha256_hex(body["receiptToken"])},
        )
    except ClientError as exc:
        if not db.is_conditional_failure(exc):
            raise
    return response(204)


# --------------------------------------------------------------------------- public config
def get_public_config(req: Request):
    return ok(
        {
            "vapidPublicKey": config.get("push/vapidPublicKey"),
            "residencyPolicy": "INDIA_ONLY",
            "rulesVersion": config.get("engine/rulesVersion", "co-rules.2026-12-17.2"),
            "timelineModelVersion": config.get("engine/timelineModelVersion", "vent-timeline.2026-12-17.1"),
            "textLibVersionMin": TEXTLIB_VERSION_MIN,
            "emergencyNumber": "112",
            "smsAvailable": config.get_bool("alerts/sms/enabled", False),
            "spokenListenSec": config.get_int("checkin/spokenListenSec", 20),
        }
    )


# --------------------------------------------------------------------------- account deletion (17.4)
def _delete_s3_prefix(sub: str) -> None:
    bucket = os.environ["PHOTO_BUCKET"]
    token = None
    while True:
        kwargs = {"Bucket": bucket, "Prefix": f"u/{sub}/"}
        if token:
            kwargs["ContinuationToken"] = token
        page = s3_client().list_objects_v2(**kwargs)
        keys = [{"Key": o["Key"]} for o in page.get("Contents", [])]
        if keys:
            s3_client().delete_objects(Bucket=bucket, Delete={"Objects": keys, "Quiet": True})
        if not page.get("IsTruncated"):
            return
        token = page["NextContinuationToken"]


def _revoke_rescue_tokens_of(contact_sub: str, owner_sub: str) -> None:
    """Revoke this contact's live rescue tokens on the owner's active watch (17.4 step 5)."""
    active = db.get_item(db.user_pk(owner_sub), "ACTIVEWATCH")
    if not active:
        return
    for ref in db.query_prefix(db.watch_pk(active["watchId"]), "RESCUEREF#"):
        if ref["SK"].endswith(f"#{contact_sub}"):
            db.update_item(
                f"RESCUE#{ref['tokenHash']}", "META",
                UpdateExpression="SET revokedAt = :now",
                ExpressionAttributeValues={":now": now_iso()},
            )
            db.delete_item(ref["PK"], ref["SK"])


def _delete_account(sub: str) -> None:
    pk = db.user_pk(sub)
    # 1. Active watch.
    active = db.get_item(pk, "ACTIVEWATCH")
    if active:
        # TODO(phase2): blueprint 17.4 step 1 and 12.10: StopExecution (cause ACCOUNT_DELETED) or DeleteSchedule,
        # then broadcast CANCELLED to the alerted contacts. The state machine and wf-notifier arrive in Phase 2.
        try:
            db.update_item(
                db.watch_pk(active["watchId"]), "META",
                UpdateExpression="SET #s = :c, endReason = :r, updatedAt = :u",
                ConditionExpression="attribute_exists(PK)",
                ExpressionAttributeNames={"#s": "status"},
                ExpressionAttributeValues={":c": "CANCELLED", ":r": "ACCOUNT_DELETED", ":u": now_iso()},
            )
        except ClientError as exc:
            if not db.is_conditional_failure(exc):
                raise
    # 2. Photos.
    _delete_s3_prefix(sub)
    # 3. Everything under USER#{sub}.
    user_items = db.query_all(KeyConditionExpression="PK = :pk", ExpressionAttributeValues={":pk": pk})
    db.delete_many([(i["PK"], i["SK"]) for i in user_items])
    # 4. Reverse contact links (rescue tokens are revoked first so a retry loses nothing).
    for link in db.query_all(
        IndexName="GSI1",
        KeyConditionExpression="GSI1PK = :pk",
        ExpressionAttributeValues={":pk": f"WATCHER#{sub}"},
    ):
        _revoke_rescue_tokens_of(sub, link["PK"].split("#", 1)[1])
        db.delete_item(link["PK"], link["SK"])
    # 5. Watch items and the PING and RESCUE items they reference.
    for watch in db.query_all(
        IndexName="GSI2",
        KeyConditionExpression="GSI2PK = :pk",
        ExpressionAttributeValues={":pk": f"OWNER#{sub}"},
    ):
        items = db.query_all(KeyConditionExpression="PK = :pk", ExpressionAttributeValues={":pk": watch["PK"]})
        extra = []
        for item in items:
            if item["SK"].startswith("RESCUEREF#") and item.get("tokenHash"):
                extra.append((f"RESCUE#{item['tokenHash']}", "META"))
            # TODO(phase2): blueprint 17.4 step 5: PING items are keyed PING#{pingId} and only ACK items
            # carry a pingId; the rest expire through their TTL (expiresAt + 7 days). Phase 2 owns the writers.
            if item["SK"].startswith("ACK#") and item.get("pingId"):
                extra.append((f"PING#{item['pingId']}", "META"))
        db.delete_many([(i["PK"], i["SK"]) for i in items] + extra)
    # 6. Cognito user.
    try:
        cognito_client().admin_delete_user(UserPoolId=os.environ["USER_POOL_ID"], Username=sub)
    except ClientError as exc:
        if exc.response.get("Error", {}).get("Code") != "UserNotFoundException":
            raise


def delete_me(req: Request):
    try:
        _delete_account(req.caller.sub)
    except Exception:  # noqa: BLE001 - every step is idempotent; the client retries (17.4 step 7)
        raise ApiError("DEPENDENCY_UNAVAILABLE")
    return ok({"deleted": True})


# --------------------------------------------------------------------------- routing
ROUTES = {
    "GET /v1/me": get_me,
    "PUT /v1/me": put_me,
    "DELETE /v1/me": delete_me,
    "PUT /v1/me/alert-channels": put_alert_channels,
    "POST /v1/invites": create_invite,
    "GET /v1/invites/{code}": get_invite,
    "POST /v1/invites/{code}/accept": accept_invite,
    "GET /v1/contacts": list_contacts,
    "DELETE /v1/contacts/{contactSub}": delete_contact,
    "PUT /v1/contacts/{contactSub}/test": put_contact_test,
    "GET /v1/watching": list_watching,
    "DELETE /v1/watching/{ownerSub}": delete_watching,
    "POST /v1/push/subscriptions": post_push_subscription,
    "DELETE /v1/push/subscriptions/{subId}": delete_push_subscription,
    "POST /v1/push/receipts": post_push_receipt,
    "GET /v1/config/public": get_public_config,
}
PUBLIC_ROUTES = {"GET /v1/config/public", "POST /v1/push/receipts"}


@handle
def handler(event, context):
    route = event.get("routeKey", "")
    fn = ROUTES.get(route)
    if fn is None:
        raise ApiError("NOT_FOUND")
    return fn(request_from_event(event, authenticated=route not in PUBLIC_ROUTES))
