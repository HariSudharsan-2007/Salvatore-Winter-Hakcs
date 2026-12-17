"""Forbidden wording (blueprint 11.6) over both text libraries: whole words, case-insensitive."""
import json
import re
from pathlib import Path

import pytest

TEXTLIB = Path(__file__).resolve().parents[3] / "frontend" / "textlib"
FORBIDDEN = ["safe", "surakshit", "no CO", "CO-free", "koi khatra nahin", "khatra nahin hai", "guaranteed", "fixed",
             "all clear", "ppm", "mg/m"]
# 11.6: "safe" is allowed only in these three texts, which use it in a negation. Every other term still applies to them.
SAFE_ALLOWED = {"TXT_DISCLAIMER_NO_GUARANTEE", "TXT_WATCH_IS_NOT_A_FIX", "TXT_EMERGENCY_4"}
ENTRY_TERMS = ["enter", "go in", "go inside", "andar jaa", "andar jaiye"]
ENTRY_PREFIXES = ("TXT_RESCUE_", "TXT_EMAIL_", "TXT_SMS_")
ENTRY_EXCEPTION = "TXT_RESCUE_DO_NOT_ENTER"
_LETTER = r"[^\W\d_]"  # a whole word is not touched by a letter on either side (digits may follow, as in "mg/m3")


def hits(text: str, terms: list) -> list:
    return [t for t in terms if re.search(rf"(?<!{_LETTER}){re.escape(t)}(?!{_LETTER})", text, re.IGNORECASE)]


def scan_forbidden(library: dict) -> list:
    found = []
    for text_id, text in library.items():
        terms = [t for t in FORBIDDEN if not (t == "safe" and text_id in SAFE_ALLOWED)]
        found += [(text_id, t) for t in hits(text, terms)]
    return found


def scan_entry_words(library: dict) -> list:
    return [(text_id, t) for text_id, text in library.items()
            if text_id.startswith(ENTRY_PREFIXES) and text_id != ENTRY_EXCEPTION for t in hits(text, ENTRY_TERMS)]


def load(name):
    return json.loads((TEXTLIB / f"{name}.json").read_text(encoding="utf-8"))


@pytest.mark.parametrize("name", ["en", "hi"])
def test_no_forbidden_wording_in_the_library(name):
    assert scan_forbidden(load(name)) == []


@pytest.mark.parametrize("name", ["en", "hi"])
def test_no_entry_instructions_in_rescue_email_and_sms_texts(name):
    assert scan_entry_words(load(name)) == []


def test_the_whitelist_is_exactly_the_three_ids_of_11_6():
    assert SAFE_ALLOWED == {"TXT_DISCLAIMER_NO_GUARANTEE", "TXT_WATCH_IS_NOT_A_FIX", "TXT_EMERGENCY_4"}


def test_scanner_flags_every_term_and_respects_the_whitelist():
    for term in FORBIDDEN:
        assert scan_forbidden({"TXT_X": f"Sentence with {term.upper()} inside."}) == [("TXT_X", term)], term
    assert scan_forbidden({"TXT_X": "The room is safe."}) == [("TXT_X", "safe")]
    for allowed in SAFE_ALLOWED:  # allowed only for "safe", and only in these ids
        assert scan_forbidden({allowed: "This does not mean the room is safe."}) == []
        assert scan_forbidden({allowed: "This is fixed."}) == [(allowed, "fixed")]
    assert scan_forbidden({"TXT_X": "Unsafe, safety, safely, prefixed and 5 mg/m3 reading"}) == [("TXT_X", "mg/m")]
    assert scan_forbidden({"TXT_X": "No cost and no coal"}) == []


def test_entry_scanner():
    assert scan_entry_words({"TXT_RESCUE_3": "Do not go inside."}) == [("TXT_RESCUE_3", "go inside")]
    assert scan_entry_words({"TXT_EMAIL_A": "Please enter."}) == [("TXT_EMAIL_A", "enter")]
    assert scan_entry_words({"TXT_SMS_B": "andar jaiye mat"}) == [("TXT_SMS_B", "andar jaiye")]
    assert scan_entry_words({ENTRY_EXCEPTION: "Do not enter."}) == []
    assert scan_entry_words({"TXT_OTHER": "enter"}) == []


# --- coverage: the scan above only means something if the ids the backend returns are in the library -------------
def _backend_ids():
    from bk import textlib_ids as t
    return (list(t.LEVEL_IDS.values()) + list(t.FIRE_LEVEL_IDS.values()) + t.ACTION_IDS + t.DISCLAIMER_IDS
            + t.EMERGENCY_IDS + t.RESCUE_IDS + t.COMPARISON_IDS + sorted(t.SAFE_WORD_ALLOWED_IDS))


@pytest.mark.parametrize("name", ["en", "hi"])
def test_library_holds_every_level_fire_action_disclaimer_emergency_rescue_and_comparison_text(name):
    library = load(name)
    assert [i for i in _backend_ids() if i not in library] == []
    assert SAFE_ALLOWED <= set(library)  # the three ids that 11.6 exempts are really scanned (and only they may say "safe")


def test_english_drafts_follow_the_blueprint_text_and_are_marked_for_review():
    from blueprint_texts import blueprint_texts
    expected, en, hi = blueprint_texts(), load("en"), load("hi")
    assert [i for i in _backend_ids() if i not in expected] == []
    for text_id in _backend_ids():
        assert en[text_id] == "[NEEDS-REVIEW] " + expected[text_id], text_id
        assert hi[text_id] == "[HI-TODO] " + en[text_id], text_id


def test_only_the_three_ids_use_the_word_safe():
    users = {i for i, text in load("en").items() if hits(text, ["safe"])}
    assert users == SAFE_ALLOWED
