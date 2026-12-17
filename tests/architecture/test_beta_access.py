from fastapi.testclient import TestClient

from module3_host.api.app import INVITE_COOKIE, create_app


def test_invitation_is_required_before_using_account_or_game_apis(tmp_path, monkeypatch):
    monkeypatch.setenv("BETA_INVITE_CODE", "invite-only-test")
    with TestClient(create_app(tmp_path / "beta.sqlite3")) as client:
        assert client.get("/api/health").status_code == 200
        assert client.get("/api/beta-access").json() == {"granted": False}
        for path in ("/api/state", "/api/users/me", "/api/admin/users"):
            result = client.get(path)
            assert result.status_code == 403
            assert result.json()["code"] == "invite_required"
        for path in ("/api/users/login", "/api/users/register", "/api/new"):
            assert client.post(path, json={}).json()["code"] == "invite_required"

        wrong = client.post("/api/beta-access", json={"code": "incorrect"})
        assert wrong.status_code == 403
        assert INVITE_COOKIE not in client.cookies

        accepted = client.post("/api/beta-access", json={"code": "invite-only-test"})
        assert accepted.json() == {"granted": True}
        assert "HttpOnly" in accepted.headers["Set-Cookie"]
        assert "invite-only-test" not in accepted.headers["Set-Cookie"]
        assert client.get("/api/beta-access").json() == {"granted": True}

        client.headers["X-CSRF-Token"] = client.get("/api/state").json()["csrf"]
        account = client.post("/api/users/register", json={"username": "beta-player", "password": "beta-password"})
        assert account.status_code == 200
        client.headers["X-CSRF-Token"] = account.json()["csrf"]
        assert client.post("/api/new", json={}).status_code == 200

        expires = int(client.cookies[INVITE_COOKIE].split(".")[0])
        monkeypatch.setattr("module3_host.api.app.time", lambda: expires + 1)
        assert client.get("/api/beta-access").json() == {"granted": False}
        assert client.get("/api/state").json()["code"] == "invite_required"


def test_invite_attempts_are_limited(tmp_path, monkeypatch):
    monkeypatch.setenv("BETA_INVITE_CODE", "invite-only-test")
    with TestClient(create_app(tmp_path / "beta.sqlite3")) as client:
        for _ in range(10):
            assert client.post("/api/beta-access", json={"code": "incorrect"}).status_code == 403
        assert client.post("/api/beta-access", json={"code": "invite-only-test"}).status_code == 429
