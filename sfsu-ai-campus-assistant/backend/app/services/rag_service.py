import asyncio
import os
import threading

TOP_K = 10

_rag = None
_rag_lock = threading.Lock()
_coordinates: dict[str, tuple[float, float]] = {}
_aliases: dict[str, str] = {}


class RetrievalError(Exception):
    pass


def _use_mock() -> bool:
    return os.getenv("USE_MOCK_RAG", "true").lower() == "true"


def _min_score() -> float:
    """Chunks whose semantic (cosine) similarity is below this are dropped, so a
    question with no good match reaches Claude as "no documents" instead of five
    loosely related ones. 0 disables the cutoff.

    0.35 was calibrated on 2026-12-02 against the db.603 corpus with
    Qwen3-Embedding-0.6B: off-topic questions scored <= 0.27, relevant matches
    >= 0.42. Re-check it if the embedding model changes."""
    return float(os.getenv("RAG_MIN_SCORE", "0.35"))


def init_rag() -> None:
    global _rag, _coordinates, _aliases
    if _use_mock():
        return
    with _rag_lock:
        if _rag is None:
            from rag import RAG

            _rag = RAG.from_env()
            _coordinates = _rag.store.building_coordinates()
            _aliases = _rag.store.building_aliases()


def building_coordinates() -> dict[str, tuple[float, float]]:
    return _coordinates


def building_aliases() -> dict[str, str]:
    return _aliases


def close_rag() -> None:
    global _rag
    with _rag_lock:
        if _rag is not None:
            _rag.close()
            _rag = None


# Mock records mirror the shape of real ones, including the building row, so the
# frontend's map card can be developed without the database.
_MOCK_LIBRARY = {
    "title": "J. Paul Leonard Library",
    "content": (
        "The official J. Paul Leonard Library website is https://library.sfsu.edu/. "
        "This mock record does not contain hours or directions."
    ),
    "source": "https://library.sfsu.edu/",
    "score": 1.0,
    "building": {
        "name": "J. Paul Leonard Library",
        "alias": "LIB",
        "fact": "Library containing Sutro Library and Labor Archives",
    },
}
_MOCK_CALENDAR = {
    "title": "SFSU Academic Calendar",
    "content": (
        "SFSU publishes academic calendars at "
        "https://academicresources.sfsu.edu/calendars. "
        "No semester start date is included in this mock."
    ),
    "source": "https://academicresources.sfsu.edu/calendars",
    "score": 1.0,
    "building": None,
}


# observed_on is when a row was collected, not an event date. Claude read it as
# one ("Veterans Day ... observed date of November 14"), so it is not shown to Claude.
_HIDDEN_FIELDS = frozenset({"observed_on"})


def _building(row: dict | None) -> dict | None:
    if not row or not row.get("building_name"):
        return None
    return {
        "name": row["building_name"],
        "alias": row.get("abbreviation_or_alias"),
        "fact": row.get("building_fact"),
    }


async def retrieve_documents(question: str) -> list[dict]:
    """Retrieved chunks, best first, as dicts with title, content, source (URL),
    score (cosine similarity) and building (name/alias/fact for building rows)."""
    if _use_mock():
        lowered = question.lower()
        if "library" in lowered:
            return [dict(_MOCK_LIBRARY)]
        if "semester" in lowered:
            return [dict(_MOCK_CALENDAR)]
        return []

    try:
        if _rag is None:
            await asyncio.to_thread(init_rag)
        chunks = await asyncio.to_thread(_rag.retrieve, question, TOP_K)
    except Exception as exc:
        raise RetrievalError("RAG retrieval failed") from exc

    from rag.store import render_text

    cutoff = _min_score()
    return [
        {
            "title": c.title,
            "content": render_text(c.content, _HIDDEN_FIELDS),
            "source": c.url,
            "score": c.score,
            "building": _building(c.row),
        }
        for c in chunks
        if c.score >= cutoff
    ]
