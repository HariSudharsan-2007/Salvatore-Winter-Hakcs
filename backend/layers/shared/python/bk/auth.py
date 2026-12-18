"""Caller identity from the API Gateway JWT authorizer, and the request wrapper (blueprint 14.1, 16.2)."""
import json
import re
from dataclasses import dataclass, field

from bk.errors import ApiError

IDEMPOTENCY_KEY_RE = re.compile(r"^[A-Za-z0-9:_-]{8,64}$")


@dataclass(frozen=True)
class Caller:
    sub: str
    email: str | None = None
    email_verified: bool = False
    phone_number: str | None = None
    phone_verified: bool = False
    groups: tuple = ()

    @property
    def in_demo_group(self) -> bool:
        return "demo" in self.groups


def _truthy(value) -> bool:
    return str(value).lower() == "true"


def parse_groups(raw) -> tuple:
    """HTTP API JWT claims flatten cognito:groups to a string such as "[demo]" or "[a b]"."""
    if raw is None:
        return ()
    if isinstance(raw, (list, tuple)):
        return tuple(str(g) for g in raw)
    text = str(raw).strip().strip("[]")
    return tuple(g for g in re.split(r"[\s,]+", text) if g)


def caller_from_event(event: dict) -> Caller:
    claims = ((event.get("requestContext") or {}).get("authorizer") or {}).get("jwt", {}).get("claims") or {}
    sub = claims.get("sub")
    if not sub:
        raise ApiError("AUTH_REQUIRED")
    return Caller(
        sub=sub,
        email=claims.get("email"),
        email_verified=_truthy(claims.get("email_verified")),
        phone_number=claims.get("phone_number"),
        phone_verified=_truthy(claims.get("phone_number_verified")),
        groups=parse_groups(claims.get("cognito:groups")),
    )


def require_demo_group(caller: Caller) -> None:
    if not caller.in_demo_group:
        raise ApiError("DEMO_NOT_PERMITTED")


@dataclass
class Request:
    route_key: str
    request_id: str | None
    path: dict = field(default_factory=dict)
    query: dict = field(default_factory=dict)
    headers: dict = field(default_factory=dict)
    raw_body: str = ""
    caller: Caller | None = None

    def json(self):
        if not self.raw_body:
            return {}
        try:
            return json.loads(self.raw_body)
        except ValueError:
            raise ApiError("VALIDATION_FAILED", [{"field": "", "reason": "invalid_json"}])

    def idempotency_key(self) -> str:
        key = self.headers.get("idempotency-key")
        if not key:
            raise ApiError("IDEMPOTENCY_KEY_REQUIRED")
        if not IDEMPOTENCY_KEY_RE.match(key):
            raise ApiError("VALIDATION_FAILED", [{"field": "Idempotency-Key", "reason": "format"}])
        return key


def request_from_event(event: dict, authenticated: bool = True) -> Request:
    ctx = event.get("requestContext") or {}
    body = event.get("body") or ""
    if event.get("isBase64Encoded"):
        import base64

        body = base64.b64decode(body).decode("utf-8")
    return Request(
        route_key=event.get("routeKey", ""),
        request_id=ctx.get("requestId"),
        path=event.get("pathParameters") or {},
        query=event.get("queryStringParameters") or {},
        headers={k.lower(): v for k, v in (event.get("headers") or {}).items()},
        raw_body=body,
        caller=caller_from_event(event) if authenticated else None,
    )
