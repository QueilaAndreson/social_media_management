import io
import os
import tempfile
from collections.abc import Callable, Iterator
from dataclasses import dataclass
from typing import Any

# Settings are read when the app is imported, so these come first. CI sets
# TEST_DATABASE_URL to run the same tests on PostgreSQL.
_workdir = tempfile.mkdtemp(prefix="adda-tests-")
os.environ["SECRET_KEY"] = "test-secret-key-that-is-long-enough-to-use"
os.environ["DATABASE_URL"] = os.getenv("TEST_DATABASE_URL", f"sqlite:///{_workdir}/test.db")
os.environ["MEDIA_DIR"] = f"{_workdir}/media"
os.environ["COOKIE_SECURE"] = "false"

import pytest
from fastapi.testclient import TestClient
from httpx import Response
from PIL import Image

from app.core.db import get_engine
from app.core.rate_limit import auth_limiter
from app.main import app
from app.models import Base

PASSWORD = "correct-horse-battery"


@dataclass
class Account:
    """A logged-in test user."""

    username: str
    client: TestClient

    def call(self, method: str, path: str, **kwargs: Any) -> Response:
        return self.client.request(method, f"/api/v1{path}", **kwargs)

    def get(self, path: str) -> Any:
        response = self.call("GET", path)
        assert response.status_code == 200, response.text
        return response.json()

    def post(self, body: str = "Hello", image: bytes | None = None) -> Any:
        files = {"image": ("photo.png", image, "image/png")} if image else None
        response = self.call("POST", "/posts", data={"body": body}, files=files)
        assert response.status_code == 201, response.text
        return response.json()

    def follow(self, other: "Account") -> str:
        response = self.call("PUT", f"/users/{other.username}/follow")
        assert response.status_code == 200, response.text
        return response.json()["relationship"]

    def accept(self, other: "Account") -> None:
        response = self.call("POST", f"/follow-requests/{other.username}/accept")
        assert response.status_code == 204, response.text

    def set_private(self, value: bool = True) -> None:
        response = self.call("PATCH", "/users/me", json={"is_private": value})
        assert response.status_code == 200, response.text


@pytest.fixture(autouse=True)
def clean_state() -> Iterator[None]:
    engine = get_engine()
    Base.metadata.drop_all(engine)
    Base.metadata.create_all(engine)
    auth_limiter.reset()
    yield


@pytest.fixture
def client() -> TestClient:
    return TestClient(app)


@pytest.fixture
def signup() -> Callable[..., Account]:
    def create(username: str, *, private: bool = False) -> Account:
        client = TestClient(app)
        response = client.post(
            "/api/v1/auth/register",
            json={
                "username": username,
                "email": f"{username}@example.com",
                "full_name": username.title(),
                "password": PASSWORD,
            },
        )
        assert response.status_code == 201, response.text
        client.headers["Authorization"] = f"Bearer {response.json()['access_token']}"
        account = Account(username, client)
        if private:
            account.set_private()
        return account

    return create


@pytest.fixture
def png() -> bytes:
    buffer = io.BytesIO()
    Image.new("RGB", (40, 20), "orange").save(buffer, "PNG")
    return buffer.getvalue()
