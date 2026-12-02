"""Turn retrieved chunks into numbered sources, and Claude's answer back into
the sources and map location the frontend shows.

Retrieval returns chunks, and several chunks often come from the same page (all
the building rows share the campus map page). Grouping them first means each
number Claude can cite is one distinct source, and the answer's [n] markers
map directly onto the source list.
"""

import re

_CITATION = re.compile(r"\[(\d+(?:\s*,\s*\d+)*)\]")

# Questions that ask where something is, rather than about it.
_LOCATION_INTENT = re.compile(
    r"\b(where|located|location|find|directions?|map|how (do|can) i get|get to|"
    r"which building|what building|building)\b",
    re.IGNORECASE,
)

CAMPUS_MAP_SUFFIX = "San Francisco State University, San Francisco, CA"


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


def _mentions(text: str, building: dict) -> bool:
    if building["name"].lower() in text.lower():
        return True
    alias = building.get("alias")
    # Aliases are short codes like "BH": match whole words, case-sensitively,
    # so "bus" in a sentence doesn't select the Business building.
    return bool(alias) and re.search(rf"\b{re.escape(alias)}\b", text) is not None


def find_location(question: str, answer: str, documents: list[dict]) -> dict | None:
    """A verified campus building to show on the map, or None.

    Only for questions about where something is, and only for a building row
    from a source the answer cites. Prefer a building named in the question,
    then one named in the answer."""
    if not _LOCATION_INTENT.search(question):
        return None
    candidates = [
        building
        for n in cited_numbers(answer, len(documents))
        for building in documents[n - 1]["buildings"]
    ]
    for text in (question, answer):
        for building in candidates:
            if _mentions(text, building):
                return {
                    "name": building["name"],
                    "mapQuery": f"{building['name']}, {CAMPUS_MAP_SUFFIX}",
                }
    return None
