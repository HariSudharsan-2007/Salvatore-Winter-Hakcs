"""Rule sets are immutable JSON files named co-rules.{date}.{n}.json (blueprint 10.8)."""
import json
from functools import lru_cache
from pathlib import Path

RULES_DIR = Path(__file__).resolve().parent / "rules"


class UnknownRulesVersion(Exception):
    """An unknown version fails startup (10.8)."""


@lru_cache(maxsize=None)
def load_rules(version: str = "co-rules.2026-12-17.2") -> dict:
    path = RULES_DIR / f"{version}.json"
    if not path.is_file() or path.parent != RULES_DIR:
        raise UnknownRulesVersion(version)
    rules = json.loads(path.read_text(encoding="utf-8"))
    if rules["rulesVersion"] != version:
        raise UnknownRulesVersion(version)
    return rules
