"""Illustrative ventilation timeline (blueprint 11.7). Pure Python, no I/O, deterministic.

It never changes coLevel, coScore, actions or questions: compute() reads an Assessment and returns a separate
Timeline (or None). Values are doubles rounded half-up to one decimal with `decimal` (11.7.4).
"""
import json
import math
import re
from decimal import ROUND_HALF_UP, Decimal
from functools import lru_cache
from pathlib import Path

from bk.engine.core import PRESENT

PARAMS_DIR = Path(__file__).resolve().parent
HHMM = re.compile(r"^([01][0-9]|2[0-3]):([0-5][0-9])$")
SIZE_CLASSES = ("SMALL", "MEDIUM", "LARGE")


class TimelineInputError(ValueError):
    """Invalid what-if or profile input; the API maps it to VALIDATION_FAILED (F38)."""


class UnknownTimelineVersion(Exception):
    pass


@lru_cache(maxsize=None)
def load_params(version: str = "vent-timeline.2026-12-17.1") -> dict:
    path = PARAMS_DIR / f"{version}.json"
    if not path.is_file() or path.parent != PARAMS_DIR:
        raise UnknownTimelineVersion(version)
    params = json.loads(path.read_text(encoding="utf-8"))
    if params["modelVersion"] != version:
        raise UnknownTimelineVersion(version)
    return params


def half_up(value: float, places: int) -> float:
    quantum = Decimal(1).scaleb(-places)
    return float(Decimal(value).quantize(quantum, rounding=ROUND_HALF_UP))


def _minutes(hhmm: str) -> int:
    match = HHMM.match(hhmm or "")
    if not match:
        raise TimelineInputError("startLocal")
    return int(match.group(1)) * 60 + int(match.group(2))


def _clock(total_min: int) -> str:
    total_min %= 1440
    return f"{total_min // 60:02d}:{total_min % 60:02d}"


def applies(assessment: dict) -> bool:
    """11.7.2: a present CO-domain fact located inside (or unknown), and coLevel is not INCONCLUSIVE."""
    if assessment["coLevel"] == "INCONCLUSIVE":
        return False
    return any(f["domain"] == "CO" and f["evidenceStatus"] in PRESENT and f["location"] in ("INSIDE", "UNKNOWN")
               for f in assessment["facts"])


def _dimension(value, low, high, name):
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not low <= value <= high:
        raise TimelineInputError(name)
    return Decimal(str(value))


def _volume(assessment, bathing, profile, overrides, params):
    limits = params["dimensionLimitsM"]
    table = params["volumesM3"]["BATHROOM" if bathing else "ROOM"]
    overrides = overrides or {}
    profile = profile or {}

    def from_dims(dims):
        length = _dimension(dims.get("lengthM"), limits["lengthMin"], limits["lengthMax"], "lengthM")
        width = _dimension(dims.get("widthM"), limits["widthMin"], limits["widthMax"], "widthM")
        height = dims.get("heightM")
        height = Decimal(str(params["defaultHeightM"])) if height is None else _dimension(
            height, limits["heightMin"], limits["heightMax"], "heightM")
        return float(length * width * height)

    def size_class(value):
        if value not in SIZE_CLASSES:
            raise TimelineInputError("sizeClass")
        return float(table[value])

    ov_dims = {k: overrides[k] for k in ("lengthM", "widthM", "heightM") if overrides.get(k) is not None}
    if overrides.get("sizeClass") is not None and not ov_dims:
        return size_class(overrides["sizeClass"]), "SIZE_CLASS"
    prof_dims = dict(profile.get("dimensions") or {})
    if ov_dims:  # omitted values come from the check
        return from_dims({**prof_dims, **ov_dims}), "DIMENSIONS"
    if prof_dims:
        return from_dims(prof_dims), "DIMENSIONS"
    if profile.get("sizeClass"):
        return size_class(profile["sizeClass"]), "SIZE_CLASS"
    fact = next((f for f in assessment["facts"] if f["factId"] == "SIZE"), None)
    if fact and fact["value"] in SIZE_CLASSES:
        return size_class(fact["value"]), "SIZE_CLASS"
    return size_class("LARGE"), "DEFAULT_LARGE"  # unknown size: smallest benefit from the opening (cautious)


def _indices(t_h, lam0, lam_v, horizon_h):
    norm = 1 - math.exp(-lam0 * horizon_h)
    closed = 100 * (1 - math.exp(-lam0 * t_h)) / norm
    opening = 100 * (lam0 / lam_v) * (1 - math.exp(-lam_v * t_h)) / norm
    return closed, opening


def compute(assessment, room_use, room_profile=None, overrides=None, shower_min=None, params=None):
    """Return the Timeline (11.7.5) or None when 11.7.2 says no timeline.

    room_profile: {sizeClass?, dimensions?, plannedStartLocal?}; overrides: what-if {sizeClass?, lengthM?,
    widthM?, heightM?, startLocal?}, which win over the profile and are never stored.
    """
    params = params or load_params()
    if not applies(assessment):
        return None
    bathing = room_use == "BATHING"
    volume, volume_source = _volume(assessment, bathing, room_profile, overrides, params)
    sealed = any(f["factId"] == "SEAL" and f["value"] == "YES" for f in assessment["facts"])
    lam0 = params["lambdaClosedSealed"] if sealed else params["lambdaClosed"]
    o = params["opening"]
    airflow = o["dischargeCoefficient"] * (o["heightM"] * o["sashWidthM"]) * o["airSpeedMs"] * 3600
    lam_v = lam0 + airflow / volume

    if bathing:
        cfg = params["bathing"]
        start, horizon, step = 0, cfg["horizonMin"], cfg["stepMin"]
        marker = cfg["defaultMarkerMin"] if shower_min is None else int(shower_min)
        marker = marker if 0 < marker <= horizon else None
    else:
        cfg = params["night"]
        start_local = (overrides or {}).get("startLocal") or (room_profile or {}).get("plannedStartLocal") \
            or cfg["defaultStartLocal"]
        start = _minutes(start_local)
        to_end = (_minutes(cfg["endLocal"]) - start) % 1440 or 1440
        horizon = max(cfg["minHorizonMin"], min(cfg["maxHorizonMin"], to_end))
        step = cfg["stepMin"]
        to_marker = (_minutes(cfg["markerLocal"]) - start) % 1440
        marker = to_marker if 0 < to_marker <= horizon else None

    horizon_h = horizon / 60
    minutes = list(range(0, horizon, step)) + [horizon]
    points = []
    for t in minutes:
        closed, opening = _indices(t / 60, lam0, lam_v, horizon_h)
        points.append({"tMin": t, "clockLocal": _clock(start + t), "closed": half_up(closed, 1),
                       "opening": half_up(opening, 1)})
    marker_out = None
    if marker is not None:
        closed, opening = _indices(marker / 60, lam0, lam_v, horizon_h)
        marker_out = {"tMin": marker, "clockLocal": _clock(start + marker),
                      "ratioPercent": int(half_up(100 * opening / closed, 0))}
    return {
        "modelVersion": params["modelVersion"], "illustrative": True, "provisional": True,
        "inputs": {"volumeM3": half_up(volume, 2), "volumeSource": volume_source, "lambdaClosed": lam0,
                   "lambdaOpening": half_up(lam_v, 4), "startLocal": _clock(start), "horizonMin": horizon},
        "points": points,
        "marker": marker_out,
        "captionTextId": params["captionTextIds"]["bathing" if bathing else "night"],
        "disclaimerTextIds": list(params["disclaimerTextIds"]),
    }
