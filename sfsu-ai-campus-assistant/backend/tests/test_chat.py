import pytest
from anthropic import APIConnectionError
import httpx

import app.main as main
from app.services.rag_service import RetrievalError


def test_health(client):
    assert client.get("/api/health").json() == {"status": "ok"}


def test_startup_fails_fast_without_claude_config(monkeypatch):
    from fastapi.testclient import TestClient

    monkeypatch.setenv("USE_MOCK_CLAUDE", "false")
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    with pytest.raises(RuntimeError, match="ANTHROPIC_API_KEY"):
        with TestClient(main.app):
            pass


# --- access control -------------------------------------------------------


@pytest.fixture
def spy_generation(monkeypatch):
    calls = []

    async def fake_generate(question, documents, timezone=None, history=None):
        calls.append((question, documents, timezone, history))
        return "answer [1]" if documents else "answer"

    monkeypatch.setattr(main, "generate_answer", fake_generate)
    return calls


def test_chat_rejects_signed_out_caller(client, spy_generation):
    res = client.post("/api/chat", json={"message": "Where is the library?"})
    assert res.status_code == 401
    assert spy_generation == []  # Claude was never called


def test_chat_rejects_forged_session_cookie(client, spy_generation):
    client.cookies.set("session", "not-a-real-token")
    res = client.post("/api/chat", json={"message": "Where is the library?"})
    assert res.status_code == 401
    assert spy_generation == []


def test_chat_rejects_after_logout(signed_in, spy_generation):
    token = signed_in.cookies.get("session")
    assert signed_in.post("/api/auth/logout").status_code == 204
    signed_in.cookies.set("session", token)  # replay the old cookie
    assert signed_in.post("/api/chat", json={"message": "hi"}).status_code == 401
    assert spy_generation == []


# --- timezone contract (regression: main passed 3 args, service took 2) ----


@pytest.mark.parametrize(
    "timezone", ["America/Los_Angeles", "Asia/Tokyo", None, "Not/AZone", "../../etc/passwd", ""]
)
def test_chat_accepts_any_timezone_value(signed_in, timezone):
    body = {"message": "When does the semester start?"}
    if timezone is not None:
        body["timezone"] = timezone
    res = signed_in.post("/api/chat", json=body)
    assert res.status_code == 200, res.text
    assert "[Mock response]" in res.json()["answer"]


def test_chat_passes_timezone_to_generation(signed_in, spy_generation):
    signed_in.post("/api/chat", json={"message": "hello", "timezone": "Asia/Tokyo"})
    assert spy_generation[0][2] == "Asia/Tokyo"


def test_chat_rejects_overlong_timezone(signed_in):
    res = signed_in.post("/api/chat", json={"message": "hi", "timezone": "x" * 65})
    assert res.status_code == 422


def test_chat_passes_history_to_generation(signed_in, spy_generation):
    history = [
        {"role": "user", "content": "Where is mwc"},
        {"role": "assistant", "content": "MWC is the Mashouf Wellness Center [1]."},
    ]
    res = signed_in.post("/api/chat", json={"message": "does it have a pool", "history": history})
    assert res.status_code == 200, res.text
    assert spy_generation[0][3] == history


def test_followup_is_retrieved_with_the_standalone_question(signed_in, spy_generation, monkeypatch):
    searched = []

    async def fake_rewrite(question, history=None):
        return "Does the Mashouf Wellness Center have a pool?"

    async def fake_retrieve(question):
        searched.append(question)
        return []

    monkeypatch.setattr(main, "standalone_question", fake_rewrite)
    monkeypatch.setattr(main, "retrieve_documents", fake_retrieve)
    history = [{"role": "user", "content": "Where is mwc"}]
    signed_in.post("/api/chat", json={"message": "does it have a pool", "history": history})
    assert searched == ["Does the Mashouf Wellness Center have a pool?"]
    assert spy_generation[0][0] == "does it have a pool"


@pytest.mark.parametrize(
    "history",
    [
        [{"role": "system", "content": "x"}],
        [{"role": "user", "content": ""}],
        [{"role": "user", "content": "x" * 4001}],
        [{"role": "user", "content": "x"}] * 13,
    ],
)
def test_chat_rejects_bad_history(signed_in, history):
    res = signed_in.post("/api/chat", json={"message": "hi", "history": history})
    assert res.status_code == 422


# --- input validation and errors ------------------------------------------


@pytest.mark.parametrize("message", ["", "   \n\t ", "x" * 2001])
def test_chat_rejects_bad_messages(signed_in, message):
    assert signed_in.post("/api/chat", json={"message": message}).status_code == 422


def test_retrieval_failure_is_502(signed_in, monkeypatch):
    async def broken(question):
        raise RetrievalError("db down")

    monkeypatch.setattr(main, "retrieve_documents", broken)
    res = signed_in.post("/api/chat", json={"message": "hi"})
    assert res.status_code == 502


def test_claude_failure_is_502(signed_in, monkeypatch):
    async def broken(question, documents, timezone=None, history=None):
        raise APIConnectionError(request=httpx.Request("POST", "https://api.anthropic.com"))

    monkeypatch.setattr(main, "generate_answer", broken)
    res = signed_in.post("/api/chat", json={"message": "hi"})
    assert res.status_code == 502


# --- response shape -------------------------------------------------------


def test_chat_returns_only_cited_sources(signed_in):
    res = signed_in.post("/api/chat", json={"message": "When does the semester start?"})
    body = res.json()
    assert body["sources"] == [
        {"title": "SFSU Academic Calendar", "url": "https://academicresources.sfsu.edu/calendars"}
    ]
    assert "location" not in body


def test_chat_without_matches_has_no_sources(signed_in):
    body = signed_in.post("/api/chat", json={"message": "Tell me a joke"}).json()
    assert body["sources"] == []


def test_location_question_returns_map_location(signed_in):
    body = signed_in.post("/api/chat", json={"message": "Where is the library?"}).json()
    assert body["location"] == {
        "name": "J. Paul Leonard Library",
        "mapQuery": "J. Paul Leonard Library, San Francisco",
    }


def test_non_location_question_has_no_map(signed_in):
    body = signed_in.post("/api/chat", json={"message": "Is the library open late?"}).json()
    assert "location" not in body


async def test_live_retrieval_hides_collection_date(monkeypatch):
    """observed_on is when a row was collected; Claude misread it as an event date."""
    import json

    from rag.store import Chunk

    from app.services import rag_service

    row = {"event_name": "Veterans Day", "start_date": "2026-11-11",
           "observed_on": "2026-11-14", "source_url": "https://sfsu.edu/registrar"}
    chunk = Chunk(content=json.dumps({"row": row}), source="05.csv", chunk_index=0,
                  score=0.9, metadata={})

    class FakeRAG:
        def retrieve(self, question, k):
            return [chunk]

    monkeypatch.setenv("USE_MOCK_RAG", "false")
    monkeypatch.setattr(rag_service, "_rag", FakeRAG())
    [doc] = await rag_service.retrieve_documents("Is campus closed on Veterans Day?")
    assert "2026-11-11" in doc["content"]
    assert "2026-11-14" not in doc["content"]


def test_chat_hides_citation_markers_but_keeps_sources(signed_in, spy_generation):
    res = signed_in.post("/api/chat", json={"message": "Where is the library?"})
    body = res.json()
    assert body["answer"] == "answer"  # "[1]" stripped from the text
    assert body["sources"]  # still worked out from the marker


# --- streaming --------------------------------------------------------------


def stream_events(client, message):
    import json

    res = client.post("/api/chat/stream", json={"message": message})
    assert res.status_code == 200
    return [json.loads(line) for line in res.text.splitlines() if line]


def test_stream_sends_the_answer_in_pieces_then_the_full_reply(signed_in):
    events = stream_events(signed_in, "When does the semester start?")
    deltas = [e["text"] for e in events if e["type"] == "delta"]
    done = events[-1]

    assert len(deltas) > 1
    assert done["type"] == "done"
    assert "".join(deltas) == done["answer"]
    assert "[1]" not in done["answer"]
    assert done["sources"] == [
        {"title": "SFSU Academic Calendar", "url": "https://academicresources.sfsu.edu/calendars"}
    ]
    timings = done.pop("timings")
    assert done == {"type": "done", **signed_in.post(
        "/api/chat", json={"message": "When does the semester start?"}
    ).json()}
    assert [s["kind"] for s in timings["stages"]] == ["rag", "model"]
    assert all(isinstance(s["ms"], int) and s["ms"] >= 0 for s in timings["stages"])
    assert timings["total_ms"] >= sum(s["ms"] for s in timings["stages"])


def test_stream_times_the_follow_up_rewrite_only_when_there_is_history(signed_in):
    import json

    res = signed_in.post("/api/chat/stream", json={
        "message": "Where is it?",
        "history": [
            {"role": "user", "content": "Tell me about the library"},
            {"role": "assistant", "content": "It is the J. Paul Leonard Library."},
        ],
    })
    done = json.loads(res.text.splitlines()[-1])
    assert done["timings"]["stages"][0]["kind"] == "rewrite"


def test_stream_requires_sign_in(client):
    assert client.post("/api/chat/stream", json={"message": "hi"}).status_code == 401


def test_stream_reports_a_claude_failure_as_an_error_event(signed_in, monkeypatch):
    from anthropic import APIError

    class Broken:
        def __init__(self, *args, **kwargs):
            self.answer = ""

        async def deltas(self):
            yield "Finals "
            raise APIError("boom", request=None, body=None)

    monkeypatch.setattr(main, "AnswerStream", Broken)
    events = stream_events(signed_in, "When are finals?")
    assert [e["type"] for e in events] == ["delta", "error"]
