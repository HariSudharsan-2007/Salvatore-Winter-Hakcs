"""Text library files (blueprint 6.4, 11): every English key must exist in the Hindi file."""
import json
from pathlib import Path

TEXTLIB = Path(__file__).resolve().parents[3] / "frontend" / "textlib"


def load(name):
    return json.loads((TEXTLIB / f"{name}.json").read_text(encoding="utf-8"))


def test_every_english_key_exists_in_hindi():
    en, hi = load("en"), load("hi")
    missing = sorted(set(en) - set(hi))
    assert not missing, f"hi.json is missing keys: {missing}"
    assert not sorted(set(hi) - set(en)), "hi.json has keys that en.json does not"


def test_hindi_values_are_never_empty_and_placeholders_are_marked():
    en, hi = load("en"), load("hi")
    for key, value in hi.items():
        assert value.strip(), key
        # Until a native speaker reviews an entry it must carry the marker and the English text.
        if value.startswith("[HI-TODO] "):
            assert value == "[HI-TODO] " + en[key], key
