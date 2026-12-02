import pytest
from anthropic import APIConnectionError
import httpx

import app.main as main
from app.services.rag_service import RetrievalError


def test_health(client):
    assert client.get("/api/health").json() == {"status": "ok"}


def test_ready_in_mock_mode(client):
    res = client.get("/api/ready")
    assert res.status_code == 200
    assert res.json()["checks"] == {"auth": True, "retrieval": True, "generation": True}


def test_ready_reports_missing_claude_config(client, monkeypatch):
    monkeypatch.setenv("USE_MOCK_CLAUDE", "false")
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    res = client.get("/api/ready")
    assert res.status_code == 503
    assert res.json()["checks"]["generation"] is False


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

    async def fake_generate(question, documents, timezone=None):
        calls.append((question, documents, timezone))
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
    async def broken(question, documents, timezone=None):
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
        "mapQuery": "J. Paul Leonard Library, San Francisco State University, San Francisco, CA",
    }


def test_non_location_question_has_no_map(signed_in):
    body = signed_in.post("/api/chat", json={"message": "Is the library open late?"}).json()
    assert "location" not in body


# --- rate limiting --------------------------------------------------------


def test_chat_rate_limit(signed_in, monkeypatch):
    monkeypatch.setenv("CHAT_RATE_LIMIT", "2/60")
    for _ in range(2):
        assert signed_in.post("/api/chat", json={"message": "hi"}).status_code == 200
    res = signed_in.post("/api/chat", json={"message": "hi"})
    assert res.status_code == 429
    assert int(res.headers["Retry-After"]) >= 1
