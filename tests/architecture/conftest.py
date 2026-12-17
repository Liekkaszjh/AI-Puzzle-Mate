import pytest


@pytest.fixture(autouse=True)
def local_cookies(monkeypatch):
    monkeypatch.setenv("COOKIE_SECURE", "false")


@pytest.fixture
def register_account():
    def register(client, payload):
        return client.post("/api/users/register", json=payload)

    return register
