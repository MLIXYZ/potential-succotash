"""Turn retrieved chunks into numbered sources, and Claude's answer back into
the sources and map location the frontend shows.

Retrieval returns chunks, and several chunks often come from the same page (all
the building rows share the campus map page). Grouping them first means each
number Claude can cite is one distinct source, and the answer's [n] markers
map directly onto the source list.
"""

import math
import re
from itertools import combinations

_CITATION = re.compile(r"\[(\d+(?:\s*,\s*\d+)*)\]")

# Questions that ask where something is, rather than about it. "how do I get"
# alone is not enough ("how do I get counseling?"); it has to be "get to".
_LOCATION_INTENT = re.compile(
    r"\b(where|located|location|find|directions?|map|get to|"
    r"which building|what building|building)\b",
    re.IGNORECASE,
)

# Words that say nothing about which place is meant.
_STOPWORDS = frozenset(
    "where what which building campus located location find directions does "
    "have with from that this there sfsu state university near closest the".split()
)

CAMPUS_MAP_SUFFIX = "San Francisco"

_DISTANCE_INTENT = re.compile(
    r"\b(how far|far|distance|close|near|nearest|closest|walk|walking|between)\b",
    re.IGNORECASE,
)
_ALIAS_WORDS = frozenset({"bus"})
_MAX_DISTANCE_BUILDINGS = 5
_SAME_PLACE_M = 30
_EARTH_RADIUS_M = 6371000
_METERS_PER_MILE = 1609.344


# A marker plus the spaces before it, so "December 18 [1]." becomes
# "December 18." Not "[1](url)": that's a Markdown link, not a citation.
_CITATION_WITH_SPACE = re.compile(r"[ \t]*\[\d+(?:\s*,\s*\d+)*\](?!\()")


def strip_citations(text: str) -> str:
    """The answer as students see it: no [n] markers. Sources and the map are
    worked out from the markers first, so they still show."""
    return _CITATION_WITH_SPACE.sub("", text).strip()


def streamable_text(raw: str) -> str:
    opened = raw.rfind("[")
    if opened != -1 and ("]" not in raw[opened:] or raw.endswith("]")):
        raw = raw[:opened]
    return strip_citations(raw)


def group_by_source(chunks: list[dict]) -> list[dict]:
    """Merge chunks that share a URL, keeping the best-ranked chunk's position."""
    documents: dict[str, dict] = {}
    for chunk in chunks:
        doc = documents.get(chunk["source"])
        if doc is None:
            documents[chunk["source"]] = {
                "title": chunk["title"],
                "source": chunk["source"],
                "content": chunk["content"],
                "buildings": [chunk["building"]] if chunk.get("building") else [],
            }
        else:
            doc["content"] += "\n\n" + chunk["content"]
            if chunk.get("building"):
                doc["buildings"].append(chunk["building"])
    return list(documents.values())


def cited_numbers(answer: str, count: int) -> list[int]:
    """1-based document numbers cited in the answer, in first-cited order.
    Numbers outside 1..count (hallucinated citations) are ignored."""
    seen: list[int] = []
    for match in _CITATION.finditer(answer):
        for part in match.group(1).split(","):
            n = int(part)
            if 1 <= n <= count and n not in seen:
                seen.append(n)
    return seen


def cited_sources(answer: str, documents: list[dict]) -> list[dict]:
    """Only the sources the answer actually cites, each once.

    A general-knowledge answer cites nothing, so it shows no sources rather
    than implying the retrieved pages back it up."""
    return [
        {"title": documents[n - 1]["title"], "url": documents[n - 1]["source"]}
        for n in cited_numbers(answer, len(documents))
    ]


def _match_score(question: str, building: dict, answer: str = "") -> int:
    """How strongly the question points at this building: 0 for not at all.

    A name or abbreviation in the question is the strongest match. Otherwise
    count the question's words found in the building's description, so "Where
    is the planetarium?" matches Thornton Hall ("...containing the Planetarium").
    The answer's text never selects a building by itself: an answer like "the
    sources only list the Student Services Building" must not put that building
    on the map. It only confirms an alias typed in another case ("mwc")."""
    if building["name"].lower() in question.lower():
        return 100
    alias = building.get("alias")
    # Aliases are short codes like "BH": match whole words, case-sensitively,
    # so "bus" in a sentence doesn't select the Business building.
    if alias and re.search(rf"\b{re.escape(alias)}\b", question):
        return 100
    if (
        alias
        and re.search(rf"\b{re.escape(alias)}\b", question, re.IGNORECASE)
        and building["name"].lower() in answer.lower()
    ):
        return 90
    described = f"{building['name']} {building.get('fact') or ''}".lower()
    words = {w for w in re.findall(r"[a-z]{4,}", question.lower()) if w not in _STOPWORDS}
    return sum(1 for w in words if re.search(rf"\b{w}\b", described))


def find_location(
    question: str,
    answer: str,
    documents: list[dict],
    coordinates: dict[str, tuple[float, float]] | None = None,
) -> dict | None:
    """A verified campus building to show on the map, or None.

    Only for questions about where something is, only for a building row from
    a source the answer cites, and only when the question itself points at
    that building (see _match_score). The best match wins."""
    if not _LOCATION_INTENT.search(question):
        return None
    candidates = [
        building
        for n in cited_numbers(answer, len(documents))
        for building in documents[n - 1]["buildings"]
    ]
    scored = [(_match_score(question, b, answer), i, b) for i, b in enumerate(candidates)]
    best = max(scored, key=lambda s: (s[0], -s[1]), default=None)
    if not best or best[0] == 0:
        return None
    building = best[2]
    location = {"name": building["name"], "mapQuery": f"{building['name']}, {CAMPUS_MAP_SUFFIX}"}
    if coordinates and building["name"] in coordinates:
        location["lat"], location["lon"] = coordinates[building["name"]]
    return location


def _haversine_m(a: tuple[float, float], b: tuple[float, float]) -> float:
    lat1, lon1, lat2, lon2 = map(math.radians, (*a, *b))
    h = (
        math.sin((lat2 - lat1) / 2) ** 2
        + math.cos(lat1) * math.cos(lat2) * math.sin((lon2 - lon1) / 2) ** 2
    )
    return 2 * _EARTH_RADIUS_M * math.asin(math.sqrt(h))


def _distance_buildings(
    question: str,
    documents: list[dict],
    coordinates: dict[str, tuple[float, float]] | None,
    aliases: dict[str, str] | None = None,
) -> list[str]:
    if not coordinates or not _DISTANCE_INTENT.search(question):
        return []
    found: dict[str, int] = {}

    def note(name: str, term: str, ignore_case: bool = True) -> None:
        if name not in coordinates:
            return
        flags = re.IGNORECASE if ignore_case else 0
        match = re.search(rf"\b{re.escape(term)}\b", question, flags)
        if match:
            found[name] = min(match.start(), found.get(name, match.start()))

    def note_alias(name: str, alias: str | None) -> None:
        if alias:
            note(name, alias, len(alias) >= 3 and alias.lower() not in _ALIAS_WORDS)

    for name in coordinates:
        if len(name) >= 4:
            note(name, name)
    for alias, name in (aliases or {}).items():
        note_alias(name, alias)
    for doc in documents:
        for building in doc["buildings"]:
            note(building["name"], building["name"])
            note_alias(building["name"], building.get("alias"))
    distinct: list[str] = []
    for name in sorted(found, key=lambda n: (found[n], -len(n))):
        if all(
            _haversine_m(coordinates[name], coordinates[kept]) >= _SAME_PLACE_M
            for kept in distinct
        ):
            distinct.append(name)
    return distinct[:_MAX_DISTANCE_BUILDINGS]


def has_distance_intent(question: str) -> bool:
    return bool(_DISTANCE_INTENT.search(question))


def building_points(
    question: str,
    documents: list[dict],
    coordinates: dict[str, tuple[float, float]] | None,
    aliases: dict[str, str] | None = None,
) -> list[dict]:
    return [
        {"name": name, "lat": coordinates[name][0], "lon": coordinates[name][1]}
        for name in _distance_buildings(question, documents, coordinates, aliases)
    ]


def _format_distance(meters: float) -> str:
    miles = meters / _METERS_PER_MILE
    if meters >= 1000:
        return f"about {meters / 1000:.1f} km ({miles:.1f} mi)"
    return f"about {round(meters, -1):.0f} m ({miles:.2f} mi)"


def _meters_between(a: dict, b: dict) -> float:
    return _haversine_m((a["lat"], a["lon"]), (b["lat"], b["lon"]))


def distance_lines(points: list[dict]) -> list[str]:
    return [
        f"{a['name']} to {b['name']}: {_format_distance(_meters_between(a, b))} in a straight line"
        for a, b in combinations(points, 2)
    ]


def points_location(points: list[dict]) -> dict | None:
    if len(points) < 2:
        return None
    a, b = points[:2]
    return {
        "name": f"{a['name']} to {b['name']}",
        "mapQuery": f"{a['name']}, {CAMPUS_MAP_SUFFIX}",
        "lat": a["lat"],
        "lon": a["lon"],
        "points": [a, b],
        "distanceMeters": round(_meters_between(a, b)),
    }


def distance_location(
    question: str,
    documents: list[dict],
    coordinates: dict[str, tuple[float, float]] | None,
    aliases: dict[str, str] | None = None,
) -> dict | None:
    return points_location(building_points(question, documents, coordinates, aliases))


def building_distances(
    question: str,
    documents: list[dict],
    coordinates: dict[str, tuple[float, float]] | None,
    aliases: dict[str, str] | None = None,
) -> list[str]:
    return distance_lines(building_points(question, documents, coordinates, aliases))
