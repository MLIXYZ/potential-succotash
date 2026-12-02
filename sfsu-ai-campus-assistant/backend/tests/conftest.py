"""Shared fixtures. Every test runs fully offline: mock Claude, mock retrieval
and in-memory auth, whatever backend/.env says (env vars set here win, because
load_dotenv never overrides variables that are already set)."""

import os

TEST_EMAIL = "student@sfsu.edu"
TEST_PASSWORD = "correct-horse-battery"

os.environ.update(
    {
        "USE_MOCK_CLAUDE": "true",
        "USE_MOCK_RAG": "true",
        "USE_MOCK_AUTH": "true",
        "AUTH_DEV_EMAIL": TEST_EMAIL,
        "AUTH_DEV_PASSWORD": TEST_PASSWORD,
        "AUTH_BCRYPT_ROUNDS": "4",  # fast hashing for tests
        "LOGIN_RATE_LIMIT": "100/60",
        "CHAT_RATE_LIMIT": "100/60",
    }
)

import pytest  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

from app.main import app  # noqa: E402
from app.ratelimit import chat_limiter, login_limiter  # noqa: E402


@pytest.fixture(autouse=True)
def _reset_limits():
    login_limiter.reset()
    chat_limiter.reset()
    yield
    login_limiter.reset()
    chat_limiter.reset()


@pytest.fixture
def client():
    # The context manager runs the app's lifespan, so each test gets a fresh
    # in-memory auth store seeded with the test account.
    with TestClient(app) as c:
        yield c


@pytest.fixture
def signed_in(client):
    res = client.post("/api/auth/login", json={"email": TEST_EMAIL, "password": TEST_PASSWORD})
    assert res.status_code == 200
    return client
