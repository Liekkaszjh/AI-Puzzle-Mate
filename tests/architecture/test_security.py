from contextlib import ExitStack

import pytest
from fastapi.testclient import TestClient

from module1_puzzles.puzzles import DEMO_PUZZLES
from module3_host.api.app import create_app
from module3_host.api.security import MAX_BODY_BYTES
from module3_host.api.service import initial_game
from module3_host.storage import AuthError, Repository


def load_session(client):
    client.headers["X-CSRF-Token"] = client.get("/api/state").json()["csrf"]


def test_default_deployment_and_request_body_limit(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    monkeypatch.delenv("COOKIE_SECURE", raising=False)
    monkeypatch.setenv("API_DOCS", "false")
    with TestClient(create_app(tmp_path / "api.sqlite3"), base_url="https://testserver") as client:
        cookie = client.get("/api/state").headers["Set-Cookie"].lower()
        assert all(setting in cookie for setting in ("; secure", "httponly", "samesite=strict"))
        for path in ("/docs", "/redoc", "/openapi.json"):
            assert client.get(path).status_code == 404
        oversized = client.post("/api/users/login", content=iter([b"x" * MAX_BODY_BYTES, b"x"]),
                                headers={"Content-Type": "application/json"})
        assert oversized.status_code == 413


def test_registration_code_requires_the_same_email_and_session(tmp_path, registration_codes):
    payload = {"email": "player@example.com", "password": "test-password", "display_name": "玩家"}
    app = create_app(tmp_path / "registration.sqlite3")
    with TestClient(app) as owner, TestClient(app) as other:
        load_session(owner)
        load_session(other)
        requested = owner.post("/api/users/registration-code", json={"email": payload["email"]})
        assert requested.status_code == 202
        code = registration_codes[payload["email"]]
        assert code not in requested.text
        assert owner.post("/api/users/register", json=payload).status_code == 422
        verified = {**payload, "verification_code": code}
        assert other.post("/api/users/register", json=verified).status_code == 400
        assert owner.post("/api/users/register", json={**verified, "email": "other@example.com"}).status_code == 400
        assert owner.post("/api/users/register", json=verified).status_code == 200
        duplicate = other.post("/api/users/registration-code", json={"email": payload["email"]})
        assert duplicate.status_code == 202
        assert duplicate.json() == requested.json()


def test_login_limit_applies_to_the_account_across_sessions(tmp_path):
    path = tmp_path / "login.sqlite3"
    Repository(path).create_admin("admin@example.com", "correct-password", "管理员")
    with TestClient(create_app(path)) as client:
        load_session(client)
        for _ in range(5):
            rejected = client.post("/api/users/login", json={"email": "admin@example.com", "password": "incorrect"})
            assert rejected.status_code == 401
        client.cookies.clear()
        load_session(client)
        limited = client.post("/api/users/login", json={"email": "ADMIN@example.com", "password": "correct-password"})
        assert limited.status_code == 429
        assert int(limited.headers["Retry-After"]) > 0


def test_model_quota_counts_provider_calls_on_the_normal_api_path(tmp_path, monkeypatch, register_account):
    class FakeModel:
        demo = False
        calls = 0

        def complete_json(self, system, payload, max_tokens=1200):
            self.calls += 1
            return {"verdict": "无关", "feedback": ""}

    model = FakeModel()
    monkeypatch.setattr("module3_host.api.app.ModelClient", lambda: model)
    with TestClient(create_app(tmp_path / "quota.sqlite3")) as client:
        load_session(client)
        registered = register_account(client, {
            "email": "quota@example.com", "password": "test-password", "display_name": "玩家"
        })
        client.headers["X-CSRF-Token"] = registered.json()["csrf"]
        assert client.post("/api/new", json={"play_mode": "solo"}).status_code == 200
        for _ in range(10):
            assert client.post("/api/question", json={"text": "人物认识吗？"}).status_code == 200
        assert client.post("/api/question", json={"text": "事件发生在晚上吗？"}).status_code == 429
        assert model.calls == 10


def test_model_concurrency_is_shared_by_repository_instances(tmp_path):
    path = tmp_path / "concurrency.sqlite3"
    first, second = Repository(path), Repository(path)
    with ExitStack() as stack:
        for index in range(4):
            stack.enter_context(first.model_slot(f"player-{index}"))
        with pytest.raises(AuthError) as error:
            with second.model_slot("another-player"):
                pytest.fail("Expected the global quota to be full")
        assert error.value.status == 429
    with second.model_slot("another-player"), pytest.raises(AuthError) as error:
        with first.model_slot("another-player"):
            pytest.fail("Expected the account quota to be full")
    assert error.value.status == 429


def test_cleanup_removes_expired_guest_and_respects_game_retention(tmp_path):
    repo = Repository(tmp_path / "cleanup.sqlite3")
    repo.seed(DEMO_PUZZLES)
    guest, _ = repo.session()
    archive, _ = repo.session()
    game = {**initial_game(), "puzzle": DEMO_PUZZLES[0], "status": "playing"}
    repo.start_game(archive["id"], game, None)
    with repo.connect() as db:
        db.execute("UPDATE sessions SET expires_at=0")
        db.execute("UPDATE games SET created_at=0")
    repo.cleanup()
    assert repo.user(guest["user_id"]) is None
    assert repo.load_game(archive["id"]) is not None
    repo.cleanup(game_retention_days=30)
    assert repo.user(archive["user_id"]) is None
    assert repo.load_game(archive["id"]) is None
