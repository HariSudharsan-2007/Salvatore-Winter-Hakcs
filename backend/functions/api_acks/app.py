"""POST /v1/acks handler (Blueprint 14.6, 16.4)."""
from __future__ import annotations

import hashlib
import hmac
import json
import os
import re
import time
import urllib.request
from datetime import datetime, timezone
from typing import Any

import boto3
from aws_lambda_powertools import Logger
from joserfc import jwk, jwt

from bk.acks import AckError, process_ack

logger = Logger(service="api-acks")

IDEM_RE = re.compile(r"^[A-Za-z0-9:_-]{8,64}$")
ALLOWED_KEYS = {"pingId", "outcome", "attestation", "method", "ackSecret"}
_JWKS_CACHE: dict[str, Any] = {"keys": None, "fetchedAt": 0.0}


def _json_resp(status: int, body: dict[str, Any], headers: dict[str, str] | None = None) -> dict[str, Any]:
    hdrs = {"Content-Type": "application/json; charset=utf-8"}
    if headers:
        hdrs.update(headers)
    return {"statusCode": status, "headers": hdrs, "body": json.dumps(body)}


def _err(status: int, code: str, req_id: str) -> dict[str, Any]:
    return _json_resp(
        status,
        {"error": {"code": code, "messageId": f"TXT_ERR_{code}", "requestId": req_id}},
    )


def _header(event: dict[str, Any], name: str) -> str | None:
    for k, v in (event.get("headers") or {}).items():
        if k.lower() == name.lower():
            return v
    return None


def _table():
    return boto3.resource("dynamodb").Table(os.environ["TABLE_NAME"])


def _verify_jwt(token: str) -> str:
    pool_id = os.environ.get("USER_POOL_ID", "")
    client_id = os.environ.get("USER_POOL_CLIENT_ID", "")
    region = os.environ.get("AWS_REGION", "ap-south-1")
    issuer = f"https://cognito-idp.{region}.amazonaws.com/{pool_id}"

    if not _JWKS_CACHE["keys"] or (time.time() - _JWKS_CACHE["fetchedAt"]) > 3600:
        url = f"{issuer}/.well-known/jwks.json"
        with urllib.request.urlopen(url, timeout=5) as resp:
            _JWKS_CACHE["keys"] = jwk.KeySet.import_key_set(json.loads(resp.read().decode("utf-8")))
            _JWKS_CACHE["fetchedAt"] = time.time()

    decoded = jwt.decode(token, _JWKS_CACHE["keys"])
    claims = decoded.claims
    if claims.get("iss") != issuer or claims.get("aud") != client_id:
        raise AckError(401, "AUTH_REQUIRED")
    if claims.get("token_use") != "id":
        raise AckError(401, "AUTH_REQUIRED")
    if int(claims.get("exp", 0)) < int(time.time()):
        raise AckError(401, "AUTH_REQUIRED")
    return str(claims["sub"])


def lambda_handler(event: dict[str, Any], context: Any) -> dict[str, Any]:
    req_id = (event.get("requestContext") or {}).get("requestId", "local")
    idem_key = _header(event, "Idempotency-Key")
    if not idem_key:
        return _err(400, "IDEMPOTENCY_KEY_REQUIRED", req_id)
    if not IDEM_RE.match(idem_key):
        return _err(400, "VALIDATION_FAILED", req_id)

    try:
        body = json.loads(event.get("body") or "{}")
    except json.JSONDecodeError:
        return _err(400, "VALIDATION_FAILED", req_id)

    if not isinstance(body, dict) or not set(body.keys()).issubset(ALLOWED_KEYS):
        return _err(400, "VALIDATION_FAILED", req_id)

    ping_id = body.get("pingId")
    outcome = body.get("outcome")
    attestation = body.get("attestation")
    method = body.get("method") or "TAP"
    ack_secret = body.get("ackSecret")
    if not ping_id or not outcome:
        return _err(400, "VALIDATION_FAILED", req_id)

    table = _table()
    ping = table.get_item(Key={"PK": f"PING#{ping_id}", "SK": "META"}).get("Item")
    if not ping:
        return _err(404, "NOT_FOUND", req_id)

    auth_hdr = _header(event, "Authorization") or ""
    try:
        if auth_hdr.startswith("Bearer "):
            actor_sub = _verify_jwt(auth_hdr[7:].strip())
            channel = "JWT"
            if actor_sub == ping["ownerSub"]:
                actor_role = "SLEEPER"
            else:
                contact = table.get_item(
                    Key={"PK": f"USER#{ping['ownerSub']}", "SK": f"CONTACT#{actor_sub}"}
                ).get("Item")
                if not contact:
                    return _err(403, "FORBIDDEN", req_id)
                actor_role = contact["role"]
        elif ack_secret:
            exp = datetime.fromisoformat(ping["expiresAt"].replace("Z", "+00:00")).astimezone(timezone.utc)
            if exp < datetime.now(timezone.utc):
                return _err(410, "ACK_EXPIRED", req_id)
            stored_hash = ping.get("ackSecretHash", "")
            cand_hash = hashlib.sha256(str(ack_secret).encode("utf-8")).hexdigest()
            if not stored_hash or not hmac.compare_digest(stored_hash, cand_hash):
                return _err(401, "ACK_SECRET_INVALID", req_id)
            actor_sub = ping["ownerSub"]
            actor_role = "SLEEPER"
            channel = "SECRET"
        else:
            return _err(401, "AUTH_REQUIRED", req_id)

        status, result = process_ack(
            watch_id=ping["watchId"],
            cycle_seq=int(ping["cycleSeq"]),
            ping_id=ping_id,
            actor_sub=actor_sub,
            actor_role=actor_role,
            outcome=outcome,
            attestation=attestation,
            channel=channel,
            idem_key=idem_key,
            method=method,
        )
        headers = {"Idempotent-Replay": "true"} if result.get("replayed") else None
        return _json_resp(status, result, headers)
    except AckError as exc:
        return _err(exc.status, exc.code, req_id)