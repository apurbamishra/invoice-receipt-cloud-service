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
def client(offline):
    # Import only after network isolation, and exercise the full lifespan.
    from app.main import app

    with TestClient(app) as test_client:
        yield test_client
