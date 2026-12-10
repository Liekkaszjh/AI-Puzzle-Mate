import pytest

import module3_host.api.app as api_app


@pytest.fixture(autouse=True)
def local_cookies(monkeypatch):
    monkeypatch.setenv("COOKIE_SECURE", "false")


@pytest.fixture
def registration_codes(monkeypatch):
    codes = {}
    monkeypatch.setattr(api_app, "send_registration_code", codes.__setitem__)
    return codes


@pytest.fixture
def register_account(registration_codes):
    def register(client, payload):
        email = payload["email"].lower()
        response = client.post("/api/users/registration-code", json={"email": email})
        assert response.status_code == 202, response.text
        return client.post("/api/users/register", json={**payload, "verification_code": registration_codes[email]})

    return register
