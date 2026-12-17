"""Error envelope and catalogue (blueprint 14.2) plus request validation helpers."""
import json
from functools import wraps

from botocore.exceptions import ClientError
from jsonschema import Draft202012Validator

# code -> HTTP status, exactly the catalogue in 14.2
CATALOGUE = {
    "AUTH_REQUIRED": 401,
    "ACK_SECRET_INVALID": 401,
    "FORBIDDEN": 403,
    "DEMO_NOT_PERMITTED": 403,
    "RESCUE_TOKEN_INVALID": 401,
    "NOT_FOUND": 404,
    "VALIDATION_FAILED": 400,
    "IDEMPOTENCY_KEY_REQUIRED": 400,
    "CANNOT_INVITE_SELF": 400,
    "PUSH_ENDPOINT_NOT_ALLOWED": 400,
    "IDEMPOTENCY_KEY_REUSED": 422,
    "ANSWER_NOT_EXPECTED": 422,
    "CHECK_STATE_CONFLICT": 409,
    "PHOTO_NOT_UPLOADED": 409,
    "WATCH_ALREADY_ACTIVE": 409,
    "CONTACT_REQUIRED": 409,
    "WATCH_NOT_ACTIVE": 409,
    "WATCH_CANCEL_BLOCKED": 409,
    "INCIDENT_NOT_OPEN": 409,
    "ACK_NOT_APPLICABLE": 409,
    "INVITE_ALREADY_USED": 409,
    "PARENT_CHECK_INVALID": 409,
    "ROOM_LIMIT_REACHED": 409,
    "EMAIL_NOT_VERIFIED": 409,
    "SMS_NOT_AVAILABLE": 409,
    "TEST_CONTACT_NOT_ELIGIBLE": 409,
    "DEMO_NOT_IDLE": 409,
    "DEMO_TARGET_IN_PAST": 422,
    "RESCUE_EXPIRED": 410,
    "CONTACT_LIMIT_REACHED": 409,
    "ACK_EXPIRED": 410,
    "INVITE_EXPIRED": 410,
    "RATE_LIMITED": 429,
    "CHECK_QUOTA_EXCEEDED": 429,
    "INTERNAL_ERROR": 500,
    "DEPENDENCY_UNAVAILABLE": 503,
}

_DEPENDENCY_ERROR_CODES = {
    "ProvisionedThroughputExceededException",
    "ThrottlingException",
    "RequestLimitExceeded",
    "InternalServerError",
    "ServiceUnavailable",
    "TransactionInProgressException",
}


class ApiError(Exception):
    def __init__(self, code: str, details=None, headers=None):
        if code not in CATALOGUE:
            raise ValueError(f"unknown error code {code}")
        super().__init__(code)
        self.code = code
        self.details = details
        self.headers = headers or {}

    @property
    def status(self) -> int:
        return CATALOGUE[self.code]


def message_id(code: str) -> str:
    return f"TXT_ERR_{code}"


def envelope(code: str, request_id: str | None, details=None) -> dict:
    body = {"code": code, "messageId": message_id(code), "requestId": request_id}
    if details:
        body["details"] = details
    return {"error": body}


def response(status: int, body=None, headers=None) -> dict:
    out_headers = {"Content-Type": "application/json; charset=utf-8"}
    out_headers.update(headers or {})
    result = {"statusCode": status, "headers": out_headers}
    if body is not None and status != 204:
        result["body"] = json.dumps(body, separators=(",", ":"), ensure_ascii=False)
    return result


def error_response(err: ApiError, request_id: str | None) -> dict:
    return response(err.status, envelope(err.code, request_id, err.details), err.headers)


def to_api_error(exc: Exception) -> ApiError:
    """Map any exception to a catalogue error without leaking its message."""
    if isinstance(exc, ApiError):
        return exc
    if isinstance(exc, ClientError):
        if exc.response.get("Error", {}).get("Code") in _DEPENDENCY_ERROR_CODES:
            return ApiError("DEPENDENCY_UNAVAILABLE")
    if type(exc).__name__ == "ConfigUnavailable":  # SSM down and no cached value (F26)
        return ApiError("DEPENDENCY_UNAVAILABLE")
    return ApiError("INTERNAL_ERROR")


def validate_body(schema: dict, body) -> None:
    """Validate against a JSON Schema; every schema sets additionalProperties false (14.1)."""
    errors = sorted(Draft202012Validator(schema).iter_errors(body), key=lambda e: list(e.path))
    if errors:
        details = []
        for err in errors[:10]:
            field = ".".join(str(p) for p in err.path)
            details.append({"field": field, "reason": err.validator})
        raise ApiError("VALIDATION_FAILED", details)


def handle(fn):
    """Decorator for Lambda handlers: always returns an HTTP API v2 response."""

    @wraps(fn)
    def wrapper(event, context):
        request_id = (event.get("requestContext") or {}).get("requestId")
        try:
            return fn(event, context)
        except Exception as exc:  # noqa: BLE001 - mapped to the catalogue, message never exposed
            err = to_api_error(exc)
            if err.code in ("INTERNAL_ERROR", "DEPENDENCY_UNAVAILABLE"):
                from bk.log import get_logger

                get_logger("errors").error("UNHANDLED_ERROR", extra={"errorType": type(exc).__name__})
            return error_response(err, request_id)

    return wrapper
