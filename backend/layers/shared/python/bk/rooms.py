"""Room profile validation, derived size and snapshots (blueprint 10.10, 14.3)."""
from decimal import Decimal

from bk import db
from bk.errors import ApiError, validate_body

DECLARED = ["CHARCOAL_ANGITHI", "WOOD_FIRE", "KEROSENE_HEATER", "GAS_HEATER", "GAS_GEYSER", "GAS_STOVE",
            "ELECTRIC_ROOM_HEATER", "NONE"]
SIZE_CLASSES = ["SMALL", "MEDIUM", "LARGE"]
DEFAULT_HEIGHT_M = Decimal("2.7")
HHMM = "^([01][0-9]|2[0-3]):[0-5][0-9]$"

NUMBER = {"type": "number"}
PROFILE_PROPERTIES = {
    "roomName": {"type": "string", "minLength": 1, "maxLength": 40},
    "roomUse": {"enum": ["SLEEPING", "BATHING", "OTHER"]},
    "sizeClass": {"enum": SIZE_CLASSES + [None]},
    "dimensions": {"anyOf": [{"type": "null"}, {
        "type": "object", "additionalProperties": False, "required": ["lengthM", "widthM"],
        "properties": {"lengthM": {"type": "number", "minimum": 1.0, "maximum": 15.0},
                       "widthM": {"type": "number", "minimum": 1.0, "maximum": 15.0},
                       "heightM": {"type": "number", "minimum": 2.0, "maximum": 5.0}}}]},
    "occupants": {"anyOf": [{"type": "null"}, {"type": "integer", "minimum": 1, "maximum": 12}]},
    "heatingSources": {"type": "array", "items": {"enum": DECLARED}, "maxItems": 8, "uniqueItems": True},
    "plannedStartLocal": {"anyOf": [{"type": "null"}, {"type": "string", "pattern": HHMM}]},
    "primaryBuddySub": {"anyOf": [{"type": "null"}, {"type": "string", "minLength": 1, "maxLength": 128}]},
    "locationNote": {"anyOf": [{"type": "null"}, {"type": "string", "minLength": 0, "maxLength": 80}]},
}
PROFILE_SCHEMA = {"type": "object", "properties": PROFILE_PROPERTIES, "required": ["roomName", "roomUse"],
                  "additionalProperties": False}
ROOM_PUT_SCHEMA = {**PROFILE_SCHEMA, "properties": {**PROFILE_PROPERTIES, "version": {"type": "integer", "minimum": 0}}}


def volume_m3(dimensions) -> Decimal | None:
    if not dimensions:
        return None
    height = dimensions.get("heightM")
    height = DEFAULT_HEIGHT_M if height is None else Decimal(str(height))
    return Decimal(str(dimensions["lengthM"])) * Decimal(str(dimensions["widthM"])) * height


def derive_size_class(profile: dict) -> str:
    """Dimensions win over sizeClass when both are given; bathrooms use their own thresholds (10.10)."""
    volume = volume_m3(profile.get("dimensions"))
    if volume is None:
        return profile["sizeClass"]
    small, medium = (8, 12) if profile["roomUse"] == "BATHING" else (25, 45)
    return "SMALL" if volume < small else "MEDIUM" if volume < medium else "LARGE"


def validate_profile(profile, room_use: str | None = None, schema=PROFILE_SCHEMA) -> dict:
    """Return the profile with every nullable field present; reject anything the blueprint does not allow."""
    validate_body(schema, profile)
    out = {"roomName": profile["roomName"], "roomUse": profile["roomUse"], "sizeClass": profile.get("sizeClass"),
           "dimensions": profile.get("dimensions"), "occupants": profile.get("occupants"),
           "heatingSources": list(profile.get("heatingSources") or []),
           "plannedStartLocal": profile.get("plannedStartLocal"), "primaryBuddySub": profile.get("primaryBuddySub"),
           "locationNote": profile.get("locationNote")}
    if out["sizeClass"] is None and out["dimensions"] is None:
        raise ApiError("VALIDATION_FAILED", [{"field": "sizeClass", "reason": "sizeClass_or_dimensions_required"}])
    if "NONE" in out["heatingSources"] and len(out["heatingSources"]) > 1:
        raise ApiError("VALIDATION_FAILED", [{"field": "heatingSources", "reason": "NONE_only_alone"}])
    if room_use is not None and out["roomUse"] != room_use:
        raise ApiError("VALIDATION_FAILED", [{"field": "roomUse", "reason": "must_equal_check_roomUse"}])
    return out


def require_accepted_buddy(owner_sub: str, buddy_sub: str | None) -> None:
    if buddy_sub is None:
        return
    contact = db.get_item(db.user_pk(owner_sub), f"CONTACT#{buddy_sub}")
    if not contact or contact.get("role") != "BUDDY":
        raise ApiError("VALIDATION_FAILED", [{"field": "primaryBuddySub", "reason": "not_an_accepted_buddy"}])


def derived_fields(profile: dict) -> dict:
    volume = volume_m3(profile.get("dimensions"))
    return {"derivedSizeClass": derive_size_class(profile), "volumeM3": float(volume) if volume is not None else None}


def seal(sub: str, profile: dict) -> dict:
    """Storable form: the location note is KMS-encrypted (17.1); derived fields are added."""
    stored = {k: v for k, v in profile.items() if k != "locationNote"}
    note = profile.get("locationNote")
    if note:
        stored["locationNoteCipher"] = db.encrypt_field(sub, note)
    return {**stored, **derived_fields(profile)}


def unseal(sub: str, stored: dict) -> dict:
    """RoomProfile as the owner sees it, without internal fields."""
    out = {k: stored.get(k) for k in ("roomName", "roomUse", "sizeClass", "dimensions", "occupants", "heatingSources",
                                      "plannedStartLocal", "primaryBuddySub")}
    out["heatingSources"] = out["heatingSources"] or []
    cipher = stored.get("locationNoteCipher")
    out["locationNote"] = db.decrypt_field(sub, cipher) if cipher else None
    return out


def engine_profile(stored: dict | None):
    """The engine-relevant part of the snapshot (10.1): derived size and occupant count."""
    if not stored:
        return None
    return {"sizeClass": stored.get("derivedSizeClass"), "occupants": stored.get("occupants")}


def timeline_profile(stored: dict | None):
    """Profile inputs for the timeline (11.7.3)."""
    if not stored:
        return None
    return {"sizeClass": stored.get("sizeClass"), "dimensions": stored.get("dimensions"),
            "plannedStartLocal": stored.get("plannedStartLocal")}
