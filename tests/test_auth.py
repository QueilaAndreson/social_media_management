from datetime import UTC, datetime, timedelta

import jwt
import pytest

from app.core.config import get_settings
from tests.conftest import PASSWORD

REGISTER = {
    "username": "Asha",
    "email": "Asha@Example.com",
    "full_name": "Asha Rao",
    "password": PASSWORD,
}


def test_register_then_login_by_username_or_email(client):
    assert client.post("/api/v1/auth/register", json=REGISTER).status_code == 201
    for identifier in ("asha", "ASHA@example.com"):
        login = {"identifier": identifier, "password": PASSWORD}
        assert client.post("/api/v1/auth/login", json=login).status_code == 200


@pytest.mark.parametrize(
    ("change", "field"),
    [({"email": "other@example.com"}, "username"), ({"username": "other"}, "email")],
)
def test_duplicate_accounts_are_rejected_ignoring_case(client, change, field):
    client.post("/api/v1/auth/register", json=REGISTER)
    response = client.post("/api/v1/auth/register", json=REGISTER | change)
    assert response.status_code == 409
    assert field in response.json()["detail"]


@pytest.mark.parametrize(
    "change", [{"username": "a b"}, {"email": "nope"}, {"password": "short"}, {"full_name": "  "}]
)
def test_invalid_registration_is_rejected(client, change):
    assert client.post("/api/v1/auth/register", json=REGISTER | change).status_code == 422


def test_wrong_password_and_unknown_user_look_the_same(client):
    client.post("/api/v1/auth/register", json=REGISTER)
    wrong = client.post("/api/v1/auth/login", json={"identifier": "asha", "password": "x"})
    unknown = client.post("/api/v1/auth/login", json={"identifier": "nobody", "password": "x"})
    assert wrong.status_code == unknown.status_code == 401
    assert wrong.json() == unknown.json()


def test_login_attempts_are_limited(client):
    login = {"identifier": "asha", "password": "x"}
    codes = [client.post("/api/v1/auth/login", json=login).status_code for _ in range(11)]
    assert codes == [401] * 10 + [429]


def test_every_private_endpoint_needs_a_token(client):
    open_paths = {"/register", "/login", "/refresh", "/logout"}
    paths = client.get("/api/openapi.json").json()["paths"]
    checked = 0
    for path, methods in paths.items():
        if path == "/api/health" or path.removeprefix("/api/v1/auth") in open_paths:
            continue
        url = path.replace("{post_id}", "1").replace("{comment_id}", "1")
        for method in methods:
            assert client.request(method, url).status_code == 401, f"{method} {path}"
            checked += 1
    assert checked > 20


def test_expired_and_forged_tokens_are_rejected(client):
    past = datetime.now(UTC) - timedelta(minutes=1)
    future = datetime.now(UTC) + timedelta(minutes=5)
    client.post("/api/v1/auth/register", json=REGISTER)
    for expiry, key in ((past, get_settings().secret_key), (future, "wrong-key" * 5)):
        token = jwt.encode({"sub": "1", "exp": expiry}, key, algorithm="HS256")
        headers = {"Authorization": f"Bearer {token}"}
        assert client.get("/api/v1/users/me", headers=headers).status_code == 401


def test_refresh_rotates_and_reuse_ends_the_session(client):
    client.post("/api/v1/auth/register", json=REGISTER)
    stolen = client.cookies["refresh_token"]
    assert client.post("/api/v1/auth/refresh").status_code == 200
    current = client.cookies["refresh_token"]
    assert current != stolen

    for token in (stolen, current):
        client.cookies.clear()
        response = client.post("/api/v1/auth/refresh", headers={"Cookie": f"refresh_token={token}"})
        assert response.status_code == 401


def test_logout_revokes_the_refresh_token(client):
    client.post("/api/v1/auth/register", json=REGISTER)
    token = client.cookies["refresh_token"]
    assert client.post("/api/v1/auth/logout").status_code == 204
    client.cookies.clear()
    response = client.post("/api/v1/auth/refresh", headers={"Cookie": f"refresh_token={token}"})
    assert response.status_code == 401


def test_refresh_cookie_is_hidden_from_scripts_and_other_sites(client):
    cookie = client.post("/api/v1/auth/register", json=REGISTER).headers["set-cookie"].lower()
    assert "httponly" in cookie
    assert "samesite=strict" in cookie
