"""Central configuration from SSM Parameter Store (blueprint 19.4), cached 300 s (7.1).

If SSM fails, the last good value is served for up to 15 minutes (failure F26).
"""
import os
import time

from aws_lambda_powertools.utilities import parameters

CACHE_SEC = 300
STALE_LIMIT_SEC = 900

_last_good: dict = {}


class ConfigInvalid(Exception):
    """Raised for invalid configuration such as a non-`in.` model id (6.2)."""


class ConfigUnavailable(Exception):
    pass


def _fetch(name: str) -> str:
    return parameters.get_parameter(name, max_age=CACHE_SEC)


def _name(key: str) -> str:
    return os.environ["CONFIG_PATH"].rstrip("/") + "/" + key


def get(key: str, default=None):
    name = _name(key)
    try:
        value = _fetch(name)
    except Exception as exc:  # noqa: BLE001
        if "ParameterNotFound" in f"{type(exc).__name__} {exc}":
            return default
        cached = _last_good.get(name)
        if cached and time.time() - cached[1] <= STALE_LIMIT_SEC:
            return cached[0]
        raise ConfigUnavailable(key) from exc
    _last_good[name] = (value, time.time())
    return value


def get_secret(key: str) -> str:
    """SecureString parameter (the Gemini API key). Never logged; fails as ConfigUnavailable."""
    try:
        return parameters.get_parameter(_name(key), max_age=CACHE_SEC, decrypt=True)
    except Exception:  # noqa: BLE001
        raise ConfigUnavailable(key) from None


def get_int(key: str, default=None):
    value = get(key)
    return default if value is None else int(value)


def get_bool(key: str, default=False) -> bool:
    value = get(key)
    return default if value is None else str(value).lower() == "true"


def get_list(key: str) -> list:
    value = get(key)
    return [item.strip() for item in value.split(",") if item.strip()] if value else []


def model_ids() -> tuple:
    """Return (primary, secondary), refusing anything that is not an `in.` profile (6.2 step 3)."""
    primary, secondary = get("model/primary"), get("model/secondary")
    policy = get("model/residencyPolicy", "INDIA_ONLY")
    if policy != "INDIA_ONLY":
        raise ConfigInvalid("CONFIG_INVALID")
    for model_id in (primary, secondary):
        if not model_id or not model_id.startswith("in."):
            raise ConfigInvalid("CONFIG_INVALID")
    return primary, secondary
