"""Text-library identifiers that the backend returns (blueprint 11, 12.13, 14.2). The library files hold the text itself.

Identifier groups that depend on engine and timeline output are added with those packages.
"""
from bk.errors import CATALOGUE

LEVEL_IDS = {
    "CRITICAL": "TXT_LEVEL_CRITICAL",
    "HIGH": "TXT_LEVEL_HIGH",
    "MODERATE": "TXT_LEVEL_MODERATE",
    "LOWER_OBSERVED": "TXT_LEVEL_LOWER_OBSERVED",
    "INCONCLUSIVE": "TXT_LEVEL_INCONCLUSIVE",
}
FIRE_LEVEL_IDS = {"HIGH": "TXT_FIRE_HIGH", "ADVISORY": "TXT_FIRE_ADVISORY"}

ACTION_IDS = [
    "ACT_NO_FIRE_IN_SLEEPING_ROOM",
    "ACT_HEATER_OFF_BEFORE_SLEEP",
    "ACT_KEEP_WINDOW_OPEN",
    "ACT_REMOVE_SEALING",
    "ACT_BATHROOM_VENTILATION",
    "ACT_USE_SHOWER_MODE",
    "ACT_STOVE_OFF",
    "ACT_HEATER_CLEARANCE",
    "ACT_SYMPTOMS_LEAVE_CALL_112",
    "ACT_GET_CO_ALARM",
    "ACT_RETAKE_IF_MISIDENTIFIED",
]

DISCLAIMER_IDS = [
    "TXT_DISCLAIMER_PHOTO_NO_CO",
    "TXT_DISCLAIMER_CO_INVISIBLE",
    "TXT_DISCLAIMER_NO_GUARANTEE",
    "TXT_DISCLAIMER_FOLLOW_OFFICIAL",
]

EMERGENCY_IDS = [f"TXT_EMERGENCY_{n}" for n in range(1, 6)]

RESCUE_IDS = [
    "TXT_RESCUE_1",
    "TXT_RESCUE_DO_NOT_ENTER",
    "TXT_RESCUE_3",
    "TXT_RESCUE_4",
    "TXT_RESCUE_5",
]

IMAGE_ISSUES = ["TOO_DARK", "BLURRED", "PARTIAL_VIEW", "OBSTRUCTED", "NOT_A_ROOM", "SCREEN_OR_PRINT"]
RETAKE_IDS = [f"TXT_RETAKE_{issue}" for issue in IMAGE_ISSUES]

ERROR_IDS = [f"TXT_ERR_{code}" for code in CATALOGUE]

# Whole-word exceptions to the forbidden-word "safe" in 11.6: negated use only.
SAFE_WORD_ALLOWED_IDS = {
    "TXT_DISCLAIMER_NO_GUARANTEE",
    "TXT_WATCH_IS_NOT_A_FIX",
    "TXT_EMERGENCY_4",
}
