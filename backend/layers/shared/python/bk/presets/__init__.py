"""Bundled demo presets (blueprint 12.12.1). The file is immutable once released; a change is a new version."""
import json
from pathlib import Path

_DIR = Path(__file__).parent


def load(version: str = "demo-presets.2026-12-17.1") -> dict:
    if not version.replace(".", "").replace("-", "").isalnum():
        raise FileNotFoundError(version)
    return json.loads((_DIR / f"{version}.json").read_text(encoding="utf-8"))
