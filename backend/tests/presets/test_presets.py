"""demo-presets.2026-12-17.1.json against the 12.12.1 table, with no extra fields."""
import pytest

from bk import presets, rooms

# The 12.12.1 table, written out once more here so a change to the file shows up as a failing test.
TABLE = {
    "PRE_ANGITHI_ROOM": dict(name="Demo: bedroom with angithi", use="SLEEPING", size="SMALL", occupants=4, start="22:00",
                             declared=["CHARCOAL_ANGITHI"],
                             watch={"mode": "NIGHT", "simStartLocal": "22:00", "simEndLocal": "06:00", "intervalMin": 60},
                             target="02:00"),
    "PRE_GEYSER_BATHROOM": dict(name="Demo: bathroom with gas geyser", use="BATHING", size="SMALL", occupants=1, start=None,
                                declared=["GAS_GEYSER"], watch={"mode": "SHOWER", "showerMin": 15}, target="END_OF_SHOWER"),
    "PRE_ROOM_HEATER": dict(name="Demo: bedroom with gas room heater", use="SLEEPING", size="MEDIUM", occupants=2, start="22:30",
                            declared=["GAS_HEATER"],
                            watch={"mode": "NIGHT", "simStartLocal": "22:30", "simEndLocal": "06:00", "intervalMin": 60},
                            target="02:00"),
}
ITEM_FIELDS = {"presetId", "roomProfile", "declaredSources", "watch", "fastForwardTarget"}
PROFILE_FIELDS = {"roomName", "roomUse", "sizeClass", "occupants", "plannedStartLocal"}


@pytest.fixture(scope="module")
def data():
    return presets.load()


def test_version_and_exactly_three_presets(data):
    assert data["version"] == "demo-presets.2026-12-17.1" and set(data) == {"version", "items"}
    assert [i["presetId"] for i in data["items"]] == list(TABLE)


@pytest.mark.parametrize("preset_id", list(TABLE))
def test_each_preset_matches_the_table(data, preset_id):
    item = next(i for i in data["items"] if i["presetId"] == preset_id)
    want = TABLE[preset_id]
    assert set(item) == ITEM_FIELDS
    profile = item["roomProfile"]
    assert set(profile) <= PROFILE_FIELDS
    assert (profile["roomName"], profile["roomUse"], profile["sizeClass"], profile["occupants"], profile.get("plannedStartLocal")) == \
           (want["name"], want["use"], want["size"], want["occupants"], want["start"])
    assert item["declaredSources"] == want["declared"] and item["watch"] == want["watch"]
    assert item["fastForwardTarget"] == want["target"]


@pytest.mark.parametrize("preset_id", list(TABLE))
def test_profiles_are_valid_room_profiles_and_flagged_as_demo(data, preset_id):
    """Every preset room is named "Demo: ..." (12.12.1), and its profile passes the normal room validation."""
    item = next(i for i in data["items"] if i["presetId"] == preset_id)
    assert item["roomProfile"]["roomName"].startswith("Demo: ")
    validated = rooms.validate_profile(item["roomProfile"], item["roomProfile"]["roomUse"])
    assert validated["roomName"] == item["roomProfile"]["roomName"]
    assert "NONE" not in item["declaredSources"] and item["declaredSources"]


def test_unknown_versions_are_refused():
    for bad in ("../x", "demo-presets.2099-01-01.1", ""):
        with pytest.raises(FileNotFoundError):
            presets.load(bad)
