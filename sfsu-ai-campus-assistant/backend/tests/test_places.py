import pytest

from app.services import places
from app.services.citations import distance_lines, points_location

COORDS = {"Administration": (37.7211761, -122.4767616), "Library": (37.7213821, -122.4781507)}
ALIASES = {"ADM": "Administration", "LIB": "Library"}
DOWNTOWN = (37.7875138, -122.407159)


def test_parse_places_needs_exactly_two_places():
    assert places.parse_places("SFSU campus\nDowntown San Francisco") == [
        "SFSU campus", "Downtown San Francisco",
    ]
    assert places.parse_places("- SFSU campus\n- Oakland, California\n") == [
        "SFSU campus", "Oakland, California",
    ]
    assert places.parse_places("NONE") == []
    assert places.parse_places("SFSU campus") == []
    assert places.parse_places("a\nb\nc") == []


def test_known_point_resolves_campus_buildings_and_codes():
    assert places._known_point("SFSU campus", COORDS, ALIASES)["name"] == places.CAMPUS_NAME
    assert places._known_point("campus", COORDS, ALIASES)["name"] == places.CAMPUS_NAME
    assert places._known_point("adm", COORDS, ALIASES)["name"] == "Administration"
    assert places._known_point("Library building", COORDS, ALIASES)["name"] == "Library"
    assert places._known_point("Downtown San Francisco", COORDS, ALIASES) is None


async def test_resolve_places_is_off_in_mock_mode():
    assert await places.resolve_places("How far is campus from downtown?", COORDS, ALIASES) == []


@pytest.fixture
def live(monkeypatch):
    monkeypatch.setenv("USE_MOCK_CLAUDE", "false")
    looked_up = []

    async def fake_extract(question):
        return ["SFSU campus", "Downtown San Francisco"]

    async def fake_geocode(place):
        looked_up.append(place)
        return DOWNTOWN

    monkeypatch.setattr(places, "extract_places", fake_extract)
    monkeypatch.setattr(places, "geocode", fake_geocode)
    return looked_up


async def test_resolve_places_geocodes_only_what_is_not_on_campus(live):
    points = await places.resolve_places("How far is campus from DT SF?", COORDS, ALIASES)
    assert live == ["Downtown San Francisco"]
    assert [p["name"] for p in points] == ["SFSU campus", "Downtown San Francisco"]
    assert distance_lines(points) == [
        "SFSU campus to Downtown San Francisco: about 9.6 km (6.0 mi) in a straight line"
    ]
    assert points_location(points)["distanceMeters"] == 9591


async def test_resolve_places_gives_nothing_when_a_place_is_not_found(live, monkeypatch):
    async def not_found(place):
        return None

    monkeypatch.setattr(places, "geocode", not_found)
    assert await places.resolve_places("How far is campus from Narnia?", COORDS, ALIASES) == []


async def test_resolve_places_can_be_switched_off(live, monkeypatch):
    monkeypatch.setenv("OSM_GEOCODE", "false")
    assert await places.resolve_places("How far is campus from DT SF?", COORDS, ALIASES) == []
