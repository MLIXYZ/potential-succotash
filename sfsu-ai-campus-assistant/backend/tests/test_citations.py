from app.services.citations import cited_numbers, cited_sources, find_location, group_by_source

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
    loc = find_location("Where is Burk Hall?", "It's on the map [1].", docs)
    assert loc["name"] == "Burk Hall"
    assert "San Francisco State University" in loc["mapQuery"]


def test_find_location_matches_alias_as_whole_word():
    docs = group_by_source([chunk(MAP, "rows", BURK), chunk(MAP, "rows", BUS)])
    assert find_location("Where is BH?", "See [1].", docs)["name"] == "Burk Hall"
    # "bus" in lowercase is not the BUS building code.
    assert find_location("where do I catch the bus", "See [1].", docs) is None


def test_find_location_needs_location_intent_and_a_citation():
    docs = group_by_source([chunk(MAP, "rows", BURK)])
    assert find_location("What is taught in Burk Hall?", "Education [1].", docs) is None
    assert find_location("Where is Burk Hall?", "I don't know.", docs) is None
