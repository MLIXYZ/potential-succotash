from app.services.citations import (
    building_distances,
    cited_numbers,
    cited_sources,
    find_location,
    group_by_source,
    streamable_text,
    strip_citations,
)
import pytest

MAP = "https://sfsu.edu/campus-maps"


def chunk(source, content, building=None, title=None):
    return {"title": title or source, "source": source, "content": content,
            "score": 0.8, "building": building}


BURK = {"name": "Burk Hall", "alias": "BH"}
BUS = {"name": "Business", "alias": "BUS"}


def test_group_by_source_merges_same_url_in_rank_order():
    docs = group_by_source([
        chunk(MAP, "Burk row", BURK),
        chunk("https://cal", "calendar row"),
        chunk(MAP, "Business row", BUS),
    ])
    assert [d["source"] for d in docs] == [MAP, "https://cal"]
    assert docs[0]["content"] == "Burk row\n\nBusiness row"
    assert docs[0]["buildings"] == [BURK, BUS]


def test_cited_numbers_dedupes_and_ignores_out_of_range():
    assert cited_numbers("A [2]. B [1, 2]. C [7]. D [0].", 3) == [2, 1]
    assert cited_numbers("no citations here", 3) == []


def test_cited_sources_only_returns_cited():
    docs = group_by_source([chunk("https://a", "a", title="A"), chunk("https://b", "b", title="B")])
    assert cited_sources("See [2].", docs) == [{"title": "B", "url": "https://b"}]
    assert cited_sources("General knowledge answer.", docs) == []


def test_find_location_prefers_building_named_in_question():
    docs = group_by_source([chunk(MAP, "rows", BUS), chunk(MAP, "rows", BURK)])
    coords = {"Burk Hall": (37.7229, -122.47961)}
    loc = find_location("Where is Burk Hall?", "It's on the map [1].", docs, coords)
    assert loc["name"] == "Burk Hall"
    assert loc["mapQuery"].endswith(", San Francisco")
    assert (loc["lat"], loc["lon"]) == (37.7229, -122.47961)


def test_find_location_without_stored_coordinates_has_no_lat_lon():
    unknown = {"name": "Modular Building K", "alias": None}
    docs = group_by_source([chunk(MAP, "rows", unknown)])
    loc = find_location("Where is Modular Building K?", "See [1].", docs, {"Burk Hall": (0, 0)})
    assert loc["name"] == "Modular Building K"
    assert "lat" not in loc and "lon" not in loc


def test_find_location_matches_alias_as_whole_word():
    docs = group_by_source([chunk(MAP, "rows", BURK), chunk(MAP, "rows", BUS)])
    assert find_location("Where is BH?", "See [1].", docs)["name"] == "Burk Hall"
    # "bus" in lowercase is not the BUS building code.
    assert find_location("where do I catch the bus", "See [1].", docs) is None


def test_find_location_matches_lowercase_alias_when_answer_names_building():
    mwc = {"name": "Mashouf Wellness Center", "alias": "MWC"}
    docs = [{"title": "Map", "source": "u", "content": "", "buildings": [mwc, BUS]}]
    answer = "MWC is the Mashouf Wellness Center [1]."
    assert find_location("where is mwc", answer, docs)["name"] == "Mashouf Wellness Center"
    assert find_location("where is mwc", "I'm not sure [1].", docs) is None
    assert find_location("where do I catch the bus", answer, docs) is None


def test_find_location_needs_location_intent_and_a_citation():
    docs = group_by_source([chunk(MAP, "rows", BURK)])
    assert find_location("What is taught in Burk Hall?", "Education [1].", docs) is None
    assert find_location("Where is Burk Hall?", "I don't know.", docs) is None


THORNTON = {"name": "Thornton Hall", "alias": "TH",
            "fact": "Academic building containing the Planetarium"}
SSB = {"name": "Student Services Building", "alias": "SSB",
       "fact": "Student services facility containing the OneStop Center"}


def test_find_location_matches_building_description():
    docs = group_by_source([chunk(MAP, "rows", SSB), chunk(MAP, "rows", THORNTON)])
    assert find_location("Where is the planetarium?", "Thornton Hall [1].", docs)["name"] == (
        "Thornton Hall"
    )
    assert find_location("Where is the OneStop Center?", "In SSB [1].", docs)["name"] == (
        "Student Services Building"
    )


def test_find_location_ignores_buildings_only_named_in_the_answer():
    # Baseline bug: the answer mentioned SSB while saying tutoring isn't listed.
    docs = group_by_source([chunk(MAP, "rows", SSB)])
    answer = "The sources only list the Student Services Building [1], not tutoring."
    assert find_location("Where can I get tutoring?", answer, docs) is None


def test_how_do_i_get_needs_to():
    docs = group_by_source([chunk(MAP, "rows", BURK)])
    assert find_location("How do I get counseling near Burk Hall?", "See [1].", docs) is None
    assert find_location("How do I get to Burk Hall?", "See [1].", docs)["name"] == "Burk Hall"


COORDS = {
    "Library": (37.7213821, -122.4781507),
    "Mashouf Wellness Center": (37.7228244, -122.4844303),
}
MWC = {"name": "Mashouf Wellness Center", "alias": "MWC"}


def test_building_distances_between_named_and_retrieved_buildings():
    docs = group_by_source([chunk(MAP, "MWC row", MWC)])
    lines = building_distances("How far is the J. Paul Leonard Library from the MWC?", docs, COORDS)
    assert lines == [
        "Library to Mashouf Wellness Center: about 580 m (0.36 mi) in a straight line"
    ]


def test_building_distances_matches_lowercase_aliases():
    coords = {**COORDS, "Administration": (37.7211761, -122.4767616), "Business": (37.72, -122.47)}
    adm = {"name": "Administration", "alias": "ADM"}
    docs = group_by_source([chunk(MAP, "MWC row", MWC), chunk(MAP, "ADM row", adm)])
    lines = building_distances("how far is adm from mwc", docs, coords)
    assert lines == [
        "Administration to Mashouf Wellness Center: about 700 m (0.43 mi) in a straight line"
    ]
    docs = group_by_source([chunk(MAP, "MWC row", MWC), chunk(MAP, "BUS row", BUS)])
    assert building_distances("how far is the bus stop from mwc", docs, coords) == []


def test_building_distances_treats_two_names_for_one_place_as_one():
    coords = {
        **COORDS,
        "HSS": (37.7219099, -122.4760359),
        "Health and Social Sciences": (37.72192, -122.47612),
    }
    aliases = {"HSS": "Health and Social Sciences", "MWC": "Mashouf Wellness Center"}
    lines = building_distances("How far is HSS to MWC", [], coords, aliases)
    assert len(lines) == 1
    assert lines[0].startswith("Health and Social Sciences to Mashouf Wellness Center: ")


def test_building_distances_uses_known_aliases_when_rows_were_not_retrieved():
    coords = {**COORDS, "Administration": (37.7211761, -122.4767616)}
    aliases = {"ADM": "Administration", "MWC": "Mashouf Wellness Center", "BH": "Burk Hall"}
    lines = building_distances("How far is ADM building to MWC", [], coords, aliases)
    assert lines == [
        "Administration to Mashouf Wellness Center: about 700 m (0.43 mi) in a straight line"
    ]
    assert building_distances("How far is ADM building to MWC", [], coords) == []


def test_building_distances_needs_distance_intent_and_two_buildings():
    docs = group_by_source([chunk(MAP, "MWC row", MWC)])
    assert building_distances("Where is the library and the MWC?", docs, COORDS) == []
    assert building_distances("How far is the MWC?", docs, COORDS) == []
    assert building_distances("How far is the library from the MWC?", docs, None) == []


@pytest.mark.parametrize(
    "raw, shown",
    [
        ("Finals run December 12 to 18 [1].", "Finals run December 12 to 18."),
        ("Classes end December 11 [1][2], per [1, 3].", "Classes end December 11, per."),
        ("* Aug 19 [1]\n* Aug 24 [2]", "* Aug 19\n* Aug 24"),
        ("See [1](https://sfsu.edu/) for more.", "See [1](https://sfsu.edu/) for more."),
        ("No citations here.", "No citations here."),
    ],
)
def test_strip_citations_leaves_clean_text(raw, shown):
    assert strip_citations(raw) == shown


def test_streamable_text_holds_back_unfinished_citation_markers():
    assert streamable_text("Finals end Dec 18 [") == "Finals end Dec 18"
    assert streamable_text("Finals end Dec 18 [1") == "Finals end Dec 18"
    assert streamable_text("Finals end Dec 18 [1]") == "Finals end Dec 18"
    assert streamable_text("Finals end Dec 18 [1].") == "Finals end Dec 18."
    assert streamable_text("See [the site](https://sfsu.edu/) now") == (
        "See [the site](https://sfsu.edu/) now"
    )


def test_streamable_text_only_ever_grows():
    raw = "Classes end Dec 11 [1][2], per [1, 3].\n\nSee [the site](https://sfsu.edu/) [4]."
    shown = ""
    for end in range(len(raw) + 1):
        visible = streamable_text(raw[:end])
        assert visible.startswith(shown)
        shown = visible
    assert shown == strip_citations(raw)
