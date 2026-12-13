"""pytest configuration and fixtures for Bol Didi tests."""
import os
import sqlite3
import tempfile
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

# Set up for demo/mock mode (no Sarvam key needed)
os.environ.pop("SARVAM_API_KEY", None)
os.environ["SARVAM_API_KEY"] = ""


@pytest.fixture
def temp_db():
    """Create a temporary SQLite database for testing."""
    with tempfile.NamedTemporaryFile(delete=False, suffix=".db") as f:
        db_path = f.name
    yield db_path
    # Cleanup
    try:
        os.unlink(db_path)
    except FileNotFoundError:
        pass


@pytest.fixture
def temp_audio_dir():
    """Create a temporary directory for audio files."""
    with tempfile.TemporaryDirectory() as tmpdir:
        yield Path(tmpdir)


@pytest.fixture
def test_client():
    """Create a FastAPI test client in demo mode."""
    # Set up demo/mock environment
    os.environ["SARVAM_API_KEY"] = ""
    os.environ["SEED_DEMO"] = "1"
    os.environ["SUPERVISOR_CODE"] = "demo-code"

    # Import and create app
    from server import app, init_db, seed_demo

    # Initialize
    init_db()
    seed_demo()

    # Create test client
    client = TestClient(app)
    yield client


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
