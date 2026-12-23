import os
import socket

import pytest
from fastapi.testclient import TestClient


@pytest.fixture(autouse=True)
def offline(monkeypatch):
    """No real AWS profiles, metadata discovery or outgoing connections in unit tests."""
    for key in list(os.environ):
        if key.startswith("AWS_") or key == "S3_BUCKET_NAME":
            monkeypatch.delenv(key)
    monkeypatch.setenv("AWS_EC2_METADATA_DISABLED", "true")
    monkeypatch.setenv("AWS_CONFIG_FILE", os.devnull)
    monkeypatch.setenv("AWS_SHARED_CREDENTIALS_FILE", os.devnull)
    monkeypatch.setenv("BOTO_CONFIG", os.devnull)

    def blocked(*args, **kwargs):
        pytest.fail("Unexpected network request in offline tests")

    monkeypatch.setattr(socket.socket, "connect", blocked)
    monkeypatch.setattr(socket.socket, "connect_ex", blocked)
    monkeypatch.setattr(socket, "getaddrinfo", blocked)


@pytest.fixture
def client(anonymous, admin):
    assert anonymous.post("/login", json={"username":"tester","password":admin[0]}).status_code == 200
    return anonymous


@pytest.fixture(scope="session")
def admin():
    import secrets
    from argon2 import PasswordHasher
    password = secrets.token_urlsafe()
    return password, PasswordHasher(time_cost=1, memory_cost=8192).hash(password)


@pytest.fixture
def anonymous(offline, monkeypatch, admin):
    import secrets
    from app.main import app
    from app import security
    security.failures.clear()
    security.sessions.clear()
    origin = "https://testserver"
    monkeypatch.setenv("APP_ORIGIN", origin)
    monkeypatch.setenv("ADMIN_USERNAME", "tester")
    monkeypatch.setenv("ADMIN_PASSWORD_HASH", admin[1])
    monkeypatch.setenv("SESSION_SECRET", secrets.token_urlsafe(48))
    with TestClient(app, base_url=origin, headers={"Origin": origin}) as browser:
        yield browser
