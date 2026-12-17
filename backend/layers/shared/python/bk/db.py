"""DynamoDB access, key builders, idempotency records and KMS field encryption (blueprint 15, 14.1, 16)."""
import base64
import json
import os
import time
from decimal import Decimal

import boto3
from botocore.config import Config
from botocore.exceptions import ClientError

from bk.errors import ApiError
from bk.ids import sha256_hex

_BOTO = Config(retries={"mode": "standard", "max_attempts": 5})
_resource = None
_kms = None


def resource():
    global _resource
    if _resource is None:
        _resource = boto3.resource("dynamodb", config=_BOTO)
    return _resource


def set_resource(res) -> None:
    """Test seam."""
    global _resource
    _resource = res


def kms_client():
    global _kms
    if _kms is None:
        _kms = boto3.client("kms", config=_BOTO)
    return _kms


def set_kms_client(client) -> None:
    global _kms
    _kms = client


def table():
    return resource().Table(os.environ["TABLE_NAME"])


def now_epoch() -> int:
    return int(time.time())


# ---- key builders (15.2) ----
def user_pk(sub: str) -> str:
    return f"USER#{sub}"


def watch_pk(watch_id: str) -> str:
    return f"WATCH#{watch_id}"


def invite_pk(code: str) -> str:
    return f"INVITE#{sha256_hex(code)}"


# ---- item helpers ----
def get_item(pk: str, sk: str):
    return table().get_item(Key={"PK": pk, "SK": sk}).get("Item")


def put_item(item: dict, condition: str | None = None, names=None, values=None) -> None:
    kwargs = {"Item": item}
    if condition:
        kwargs["ConditionExpression"] = condition
        if names:
            kwargs["ExpressionAttributeNames"] = names
        if values:
            kwargs["ExpressionAttributeValues"] = values
    table().put_item(**kwargs)


def update_item(pk: str, sk: str, **kwargs):
    return table().update_item(Key={"PK": pk, "SK": sk}, **kwargs)


def delete_item(pk: str, sk: str) -> None:
    table().delete_item(Key={"PK": pk, "SK": sk})


def delete_item_if_exists(pk: str, sk: str) -> None:
    """Delete, raising a conditional failure when the item is absent (callers map it to NOT_FOUND)."""
    table().delete_item(
        Key={"PK": pk, "SK": sk},
        ConditionExpression="attribute_exists(PK)",
    )


def query_all(**kwargs) -> list:
    items = []
    while True:
        page = table().query(**kwargs)
        items.extend(page.get("Items", []))
        last = page.get("LastEvaluatedKey")
        if not last:
            return items
        kwargs["ExclusiveStartKey"] = last


def query_prefix(pk: str, sk_prefix: str, **extra) -> list:
    return query_all(
        KeyConditionExpression="PK = :pk AND begins_with(SK, :p)",
        ExpressionAttributeValues={":pk": pk, ":p": sk_prefix},
        **extra,
    )


def transact_write(items: list) -> None:
    resource().meta.client.transact_write_items(TransactItems=items)


def delete_many(keys: list) -> None:
    with table().batch_writer() as batch:
        for pk, sk in keys:
            batch.delete_item(Key={"PK": pk, "SK": sk})


def is_conditional_failure(exc: Exception) -> bool:
    if not isinstance(exc, ClientError):
        return False
    code = exc.response.get("Error", {}).get("Code")
    return code in ("ConditionalCheckFailedException", "TransactionCanceledException")


def to_ddb(value):
    """Python values to DynamoDB-safe ones: floats become Decimal, None is kept as NULL."""
    if isinstance(value, float):
        return Decimal(repr(value))
    if isinstance(value, dict):
        return {k: to_ddb(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [to_ddb(v) for v in value]
    return value


def to_json(value):
    """DynamoDB types to JSON-safe Python."""
    if isinstance(value, Decimal):
        return int(value) if value == value.to_integral_value() else float(value)
    if isinstance(value, dict):
        return {k: to_json(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [to_json(v) for v in value]
    if isinstance(value, (set, frozenset)):
        return sorted(to_json(v) for v in value)
    return value


# ---- idempotency (14.1): request hash and response kept 24 h ----
def idempotent(sub: str, route: str, key: str, body, fn):
    """Run fn() once per (sub, route, key). Returns (status, response, replayed)."""
    request_hash = sha256_hex(json.dumps(body, sort_keys=True, separators=(",", ":")))
    sk = f"IDEM#{route}#{key}"
    stored = get_item(user_pk(sub), sk)
    if stored:
        if stored["requestHash"] != request_hash:
            raise ApiError("IDEMPOTENCY_KEY_REUSED")
        return int(stored["statusCode"]), json.loads(stored["response"]), True
    status, response = fn()
    item = {
        "PK": user_pk(sub),
        "SK": sk,
        "requestHash": request_hash,
        "statusCode": status,
        "response": json.dumps(response, separators=(",", ":")),
        "ttl": now_epoch() + 86400,
    }
    try:
        put_item(item, condition="attribute_not_exists(PK)")
    except ClientError as exc:
        if not is_conditional_failure(exc):
            raise
    return status, response, False


# ---- KMS field encryption with encryption context {userSub} (16, 17.1) ----
def encrypt_field(sub: str, value) -> str:
    out = kms_client().encrypt(
        KeyId=os.environ["KMS_KEY_ARN"],
        Plaintext=json.dumps(value, separators=(",", ":")).encode("utf-8"),
        EncryptionContext={"userSub": sub},
    )
    return base64.b64encode(out["CiphertextBlob"]).decode("ascii")


def decrypt_field(sub: str, cipher: str):
    out = kms_client().decrypt(
        CiphertextBlob=base64.b64decode(cipher),
        EncryptionContext={"userSub": sub},
    )
    return json.loads(out["Plaintext"].decode("utf-8"))
