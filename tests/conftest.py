import pytest
from fastapi.testclient import TestClient

from app.main import app


@pytest.fixture
def client():
    # Use the context manager so FastAPI runs its startup and shutdown lifecycle.
    with TestClient(app) as test_client:
        yield test_client
