"""pytest configuration and fixtures for Bol Didi tests."""
import os
import sys
import tempfile
from pathlib import Path

# Set before server is imported: it reads these, and creates its data folder, at import time.
# SARVAM_API_KEY is empty, not unset, so a repo-root .env can't re-enable real mode.
os.environ["SARVAM_API_KEY"] = ""
os.environ["SEED_DEMO"] = "1"
os.environ["SUPERVISOR_CODE"] = "demo-code"
os.environ["DATA_DIR"] = tempfile.mkdtemp()

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))  # repo root: import as backend.server

import pytest  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402


@pytest.fixture
def test_client():
    """A FastAPI test client in demo mode, against the temporary data folder."""
    from backend import server
    return TestClient(server.app)


@pytest.fixture
def demo_user(test_client):
    """Log in as a demo worker."""
    response = test_client.post("/api/demo-login", json={"who": "worker-hi"})
    assert response.status_code == 200
    return response.json()["user"]


@pytest.fixture
def demo_supervisor(test_client):
    """Log in as a demo supervisor."""
    response = test_client.post("/api/demo-login", json={"who": "supervisor"})
    assert response.status_code == 200
    return response.json()["user"]
