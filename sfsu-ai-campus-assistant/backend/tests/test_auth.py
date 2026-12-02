from tests.conftest import TEST_EMAIL, TEST_PASSWORD


def test_me_requires_session(client):
    assert client.get("/api/auth/me").status_code == 401


def test_login_me_logout(client):
    res = client.post(
        "/api/auth/login", json={"email": TEST_EMAIL.upper(), "password": TEST_PASSWORD}
    )
    assert res.status_code == 200
    assert res.json() == {"user": {"email": TEST_EMAIL}}
    cookie = res.headers["set-cookie"].lower()
    assert "httponly" in cookie and "samesite=lax" in cookie

    assert client.get("/api/auth/me").json() == {"user": {"email": TEST_EMAIL}}
    assert client.post("/api/auth/logout").status_code == 204
    assert client.get("/api/auth/me").status_code == 401


def test_wrong_password_and_unknown_email_look_the_same(client):
    wrong = client.post("/api/auth/login", json={"email": TEST_EMAIL, "password": "wrong-password"})
    unknown = client.post(
        "/api/auth/login", json={"email": "nobody@sfsu.edu", "password": "wrong-password"}
    )
    assert wrong.status_code == unknown.status_code == 401
    assert wrong.json() == unknown.json()


def test_no_public_signup_route(client):
    assert client.post(
        "/api/auth/signup", json={"email": "a@sfsu.edu", "password": "12345678"}
    ).status_code in (404, 405)


def test_login_rate_limit(client, monkeypatch):
    monkeypatch.setenv("LOGIN_RATE_LIMIT", "3/300")
    bad = {"email": TEST_EMAIL, "password": "wrong-password"}
    for _ in range(3):
        assert client.post("/api/auth/login", json=bad).status_code == 401
    # Even the right password is refused while the limit is hit.
    good = {"email": TEST_EMAIL, "password": TEST_PASSWORD}
    assert client.post("/api/auth/login", json=good).status_code == 429
