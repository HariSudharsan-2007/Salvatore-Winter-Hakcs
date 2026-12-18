"""Timeline vectors TL1 to TL11 (blueprint 11.7.6) and model behaviour."""
import copy
import json
import re
from pathlib import Path

import pytest

from bk.timeline import TimelineInputError, applies, compute, load_params
from bk.timeline.model import PARAMS_DIR, UnknownTimelineVersion, half_up

from factories import electric, obs, run, src

TEXTLIB = Path(__file__).resolve().parents[3] / "frontend" / "textlib" / "en.json"


def angithi(profile=None, **kw):
    return run(obs([src("CHARCOAL_ANGITHI", 0.9)], **kw), profile=profile)


def geyser(profile=None):
    return run(obs([src("GAS_GEYSER", 0.9)]), room_use="BATHING", profile=profile)


def at_marker(t):
    point = next(p for p in t["points"] if p["tMin"] == t["marker"]["tMin"])
    return point["closed"], point["opening"], t["marker"]["ratioPercent"]


def test_tl1_small_room():
    t = compute(angithi({"sizeClass": "SMALL"}), "SLEEPING")
    assert t["inputs"]["lambdaOpening"] == 0.9584 and t["inputs"]["volumeM3"] == 20.0
    assert at_marker(t) == (76.9, 33.7, 44) and t["marker"]["clockLocal"] == "02:00"


def test_tl2_medium_room():
    t = compute(angithi({"sizeClass": "MEDIUM"}), "SLEEPING")
    assert t["inputs"]["lambdaOpening"] == 0.6762 and at_marker(t)[1:] == (45.5, 59)


def test_tl3_large_and_unknown_size():
    t = compute(angithi({"sizeClass": "LARGE"}), "SLEEPING")
    assert t["inputs"]["lambdaOpening"] == 0.5394 and at_marker(t)[1:] == (54.1, 70)
    assert t["inputs"]["volumeSource"] == "SIZE_CLASS"
    unknown = compute(angithi(), "SLEEPING")
    assert unknown["inputs"]["volumeSource"] == "DEFAULT_LARGE" and unknown["inputs"]["volumeM3"] == 55.0
    assert at_marker(unknown)[1:] == (54.1, 70)


def test_tl4_sealed_room_uses_lower_closed_rate():
    t = compute(run(obs([src("CHARCOAL_ANGITHI", 0.9)], sealing=[("CLOTH_UNDER_DOOR", 0.9)]),
                    profile={"sizeClass": "SMALL"}), "SLEEPING")
    assert t["inputs"]["lambdaClosed"] == 0.15 and at_marker(t) == (64.6, 25.5, 40)


def test_tl5_dimensions_win_over_size_class():
    profile = {"sizeClass": "SMALL", "dimensions": {"lengthM": 3, "widthM": 3, "heightM": 2.7}}
    t = compute(angithi(profile), "SLEEPING", profile)
    assert t["inputs"]["volumeSource"] == "DIMENSIONS" and t["inputs"]["volumeM3"] == 24.3
    assert at_marker(t)[1:] == (37.8, 49)
    default_height = compute(angithi(), "SLEEPING", {"dimensions": {"lengthM": 3, "widthM": 3}})
    assert default_height["inputs"]["volumeM3"] == 24.3


def test_tl6_and_tl7_bathing():
    small = compute(geyser({"sizeClass": "SMALL"}), "BATHING")
    assert at_marker(small) == (51.9, 40.1, 77) and small["inputs"]["volumeM3"] == 6.0
    assert small["captionTextId"] == "TXT_TL_CAPTION_BATH" and small["inputs"]["horizonMin"] == 30
    assert [p["tMin"] for p in small["points"]] == list(range(31)) and small["inputs"]["startLocal"] == "00:00"
    large = compute(geyser({"sizeClass": "LARGE"}), "BATHING")
    assert at_marker(large) == (51.9, 46.6, 90) and large["inputs"]["volumeM3"] == 15.0


@pytest.mark.parametrize("assessment,use,profile", [
    (angithi({"sizeClass": "SMALL"}), "SLEEPING", None),
    (angithi(), "SLEEPING", {"dimensions": {"lengthM": 4.5, "widthM": 3.5}}),
    (geyser({"sizeClass": "MEDIUM"}), "BATHING", None),
])
def test_tl8_opening_never_above_closed_and_ends_at_100(assessment, use, profile):
    t = compute(assessment, use, profile)
    assert all(p["opening"] <= p["closed"] for p in t["points"])
    assert t["points"][-1]["closed"] == 100.0 and t["points"][0] == {**t["points"][0], "closed": 0.0, "opening": 0.0}
    assert [p["closed"] for p in t["points"]] == sorted(p["closed"] for p in t["points"])


def test_tl9_timeline_never_touches_the_assessment():
    a = angithi()
    before = copy.deepcopy(a)
    compute(a, "SLEEPING")
    assert a == before and a == angithi()
    assert a["coLevel"] == "CRITICAL"


def test_tl10_timeline_texts_have_no_forbidden_wording():
    texts = json.loads(TEXTLIB.read_text(encoding="utf-8"))
    tl = {k: v for k, v in texts.items() if k.startswith("TXT_TL_")}
    params = load_params()
    needed = {"TXT_TL_TITLE", "TXT_TL_AXIS", *params["captionTextIds"].values(), *params["disclaimerTextIds"]}
    assert needed <= set(tl)
    forbidden = [r"\bsafe\b", r"\bppm\b", r"\bmg\b", r"mg/m", r"level of co", r"µg", r"\bug/m", r"concentration"]
    for text_id, text in tl.items():
        assert not any(re.search(p, text, re.I) for p in forbidden), text_id
    assert "green" not in json.dumps(params).lower()


def test_tl11_electric_heater_only_has_no_timeline():
    a = run(obs(electrics=[electric(near="YES")]))
    assert a["fireLevel"] == "HIGH" and compute(a, "SLEEPING") is None


def test_no_timeline_when_inconclusive_or_source_outside_or_not_present():
    assert compute(run(None), "SLEEPING") is None
    assert compute(run(obs([src("CHARCOAL_ANGITHI", 0.9, location="OUTSIDE_ROOM")])), "SLEEPING") is None
    assert compute(run(obs([src("CHARCOAL_ANGITHI", 0.30)])), "SLEEPING") is None
    unknown_location = run(obs([src("CHARCOAL_ANGITHI", 0.9, location="UNKNOWN")]))
    assert applies(unknown_location) and compute(unknown_location, "SLEEPING") is not None
    assert compute(run(None, declared=["GAS_HEATER"]), "SLEEPING") is not None


def test_output_shape_and_determinism():
    t = compute(angithi({"sizeClass": "SMALL"}), "SLEEPING")
    assert list(t) == ["modelVersion", "illustrative", "provisional", "inputs", "points", "marker", "captionTextId",
                       "disclaimerTextIds"]
    assert t["modelVersion"] == "vent-timeline.2026-12-17.1" and t["illustrative"] is True and t["provisional"] is True
    assert t["captionTextId"] == "TXT_TL_CAPTION_NIGHT"
    assert t["disclaimerTextIds"] == ["TXT_TL_ILLUSTRATIVE", "TXT_TL_NOT_A_FIX", "TXT_TL_PROVISIONAL"]
    assert list(t["inputs"]) == ["volumeM3", "volumeSource", "lambdaClosed", "lambdaOpening", "startLocal", "horizonMin"]
    assert json.dumps(t) == json.dumps(compute(angithi({"sizeClass": "SMALL"}), "SLEEPING"))  # byte-identical (NFR-11)
    assert len(t["points"]) == 33 and t["points"][1] == {"tMin": 15, "clockLocal": "22:15", **{
        k: t["points"][1][k] for k in ("closed", "opening")}}
    assert "ppm" not in json.dumps(t) and "mg" not in json.dumps(t)


@pytest.mark.parametrize("start,horizon,marker", [
    ("22:00", 480, 240), ("23:30", 390, 150), ("20:00", 480, 360), ("03:00", 180, None), ("05:00", 120, None),
    ("07:00", 480, None), ("06:00", 480, None), ("02:00", 240, None), ("01:00", 300, 60), ("22:10", 470, 230),
])
def test_start_time_sets_horizon_and_marker(start, horizon, marker):
    t = compute(angithi(), "SLEEPING", {"plannedStartLocal": start})
    assert t["inputs"]["horizonMin"] == horizon and t["inputs"]["startLocal"] == start
    assert (t["marker"]["tMin"] if t["marker"] else None) == marker
    assert t["points"][-1]["tMin"] == horizon and t["points"][-1]["closed"] == 100.0
    if marker:
        assert t["marker"]["clockLocal"] == "02:00"


def test_default_start_is_2200_and_bathing_marker_follows_shower_minutes():
    assert compute(angithi(), "SLEEPING")["inputs"]["startLocal"] == "22:00"
    t = compute(geyser({"sizeClass": "SMALL"}), "BATHING", shower_min=10)
    assert t["marker"]["tMin"] == 10 and t["marker"]["clockLocal"] == "00:10"
    assert compute(geyser(), "BATHING", shower_min=30)["marker"]["tMin"] == 30
    assert compute(geyser(), "BATHING", shower_min=31)["marker"] is None


def test_what_if_overrides_win_and_merge_with_the_profile():
    a = angithi({"sizeClass": "SMALL", "dimensions": {"lengthM": 3, "widthM": 3, "heightM": 2.7}})
    profile = {"sizeClass": "SMALL", "dimensions": {"lengthM": 3, "widthM": 3, "heightM": 2.7},
               "plannedStartLocal": "22:00"}
    assert compute(a, "SLEEPING", profile, {"sizeClass": "LARGE"})["inputs"]["volumeM3"] == 55.0
    assert compute(a, "SLEEPING", profile, {"heightM": 3.0})["inputs"]["volumeM3"] == 27.0
    assert compute(a, "SLEEPING", profile, {"lengthM": 5, "widthM": 4})["inputs"]["volumeM3"] == 54.0
    assert compute(a, "SLEEPING", profile, {"startLocal": "23:00"})["inputs"]["horizonMin"] == 420
    assert profile["plannedStartLocal"] == "22:00"  # inputs untouched


@pytest.mark.parametrize("overrides", [
    {"sizeClass": "HUGE"}, {"lengthM": 0.5, "widthM": 3}, {"lengthM": 16, "widthM": 3}, {"lengthM": 3},
    {"lengthM": 3, "widthM": 3, "heightM": 1.9}, {"lengthM": 3, "widthM": 3, "heightM": 5.1},
    {"lengthM": "3", "widthM": 3}, {"lengthM": True, "widthM": 3}, {"startLocal": "24:00"}, {"startLocal": "9:00"},
    {"startLocal": "22:60"},
])
def test_invalid_what_if_input_is_rejected(overrides):
    with pytest.raises(TimelineInputError):
        compute(angithi(), "SLEEPING", None, overrides)


def test_invalid_profile_dimensions_are_rejected():
    with pytest.raises(TimelineInputError):
        compute(angithi(), "SLEEPING", {"dimensions": {"lengthM": 20, "widthM": 3}})


def test_parameter_file_and_version_loading():
    params = load_params()
    assert params["modelVersion"] == "vent-timeline.2026-12-17.1" and params["status"] == "PROVISIONAL"
    assert params["lambdaClosed"] == 0.30 and params["lambdaClosedSealed"] == 0.15
    assert params["opening"]["dischargeCoefficient"] == 0.6 and params["opening"]["airSpeedMs"] == 0.2
    assert params["volumesM3"] == {"ROOM": {"SMALL": 20, "MEDIUM": 35, "LARGE": 55},
                                   "BATHROOM": {"SMALL": 6, "MEDIUM": 10, "LARGE": 15}}
    o = params["opening"]
    assert round(o["dischargeCoefficient"] * o["heightM"] * o["sashWidthM"] * o["airSpeedMs"] * 3600, 2) == 13.17
    assert [p.name for p in PARAMS_DIR.glob("vent-timeline.*.json")] == ["vent-timeline.2026-12-17.1.json"]
    for bad in ("vent-timeline.2099-01-01.1", "../model"):
        with pytest.raises(UnknownTimelineVersion):
            load_params(bad)


def test_half_up_rounding():
    assert half_up(0.25, 1) == 0.3 and half_up(0.35, 1) == 0.3  # 0.35 is 0.34999... in binary: exact value is used
    assert half_up(2.5, 0) == 3.0 and half_up(44.5, 0) == 45.0 and half_up(1.00005, 4) == 1.0001
