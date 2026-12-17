"""Prefixed ULID identifiers and hashing helpers (blueprint naming conventions, 17.3)."""
import hashlib

from ulid import ULID

PREFIXES = {
    "check": "chk",
    "watch": "wch",
    "ping": "png",
    "ack": "ack",
    "delivery": "dlv",
    "room": "rm",
}


def new_id(kind: str) -> str:
    return f"{PREFIXES[kind]}_{ULID()}"


def sha256_hex(value: str) -> str:
    return hashlib.sha256(value.encode("utf-8")).hexdigest()


def user_ref(sub: str) -> str:
    """Log-safe reference to a user: sha256(sub)[:12] (17.3)."""
    return sha256_hex(sub)[:12]
