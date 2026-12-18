"""Counters kept as `QUOTA#{kind}#{bucket}` items with a conditional increment (blueprint 15.2, 15.4 AP-14)."""
from datetime import datetime, timedelta, timezone

from botocore.exceptions import ClientError

from bk import db
from bk.errors import ApiError

IST = timezone(timedelta(hours=5, minutes=30))  # India has no daylight saving


def _day_bucket(now: int):
    local = datetime.fromtimestamp(now, tz=IST)
    end = (local + timedelta(days=1)).replace(hour=0, minute=0, second=0, microsecond=0)
    return local.strftime("%Y-%m-%d"), int(end.timestamp())


def consume(sub: str, kind: str, limit: int, error_code: str = "RATE_LIMITED", window_sec: int | None = None) -> None:
    """Add one to the user's counter for the current window; raise error_code (429) when it is already at limit.

    window_sec None means the Asia/Kolkata calendar day; otherwise fixed windows of that many seconds.
    """
    now = db.now_epoch()
    if window_sec is None:
        bucket, window_end = _day_bucket(now)
    else:
        index = now // window_sec
        bucket, window_end = str(index), (index + 1) * window_sec
    try:
        db.update_item(
            db.user_pk(sub),
            f"QUOTA#{kind}#{bucket}",
            UpdateExpression="ADD #c :one SET #t = :ttl",
            ConditionExpression="attribute_not_exists(#c) OR #c < :limit",
            ExpressionAttributeNames={"#c": "count", "#t": "ttl"},
            ExpressionAttributeValues={":one": 1, ":limit": limit, ":ttl": window_end + 86400},
        )
    except ClientError as exc:
        if db.is_conditional_failure(exc):
            raise ApiError(error_code, headers={"Retry-After": str(max(1, window_end - now))})
        raise
