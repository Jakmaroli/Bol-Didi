"""pytest fixtures: demo mode, a temporary data folder, and logged-in clients."""
import itertools
import os
import sys
import tempfile
from pathlib import Path

# Set before the app is imported: it reads these, and creates its data folder, at import time.
# SARVAM_API_KEY is empty, not unset, so a repo-root .env can't re-enable real mode.
os.environ["SARVAM_API_KEY"] = ""
os.environ["SEED_DEMO"] = "1"
os.environ["SUPERVISOR_CODE"] = "demo-code"
os.environ["DATA_DIR"] = tempfile.mkdtemp()

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))  # repo root: import as backend.server

import pytest  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

from backend import server  # noqa: E402
from backend.app.core import rate_limit  # noqa: E402

_ips = itertools.count(1)


def new_ip() -> dict:
    """A fresh client IP, so each sign-up or login gets its own rate-limit bucket."""
    n = next(_ips)
    return {"X-Forwarded-For": f"10.{n // 65536 % 256}.{n // 256 % 256}.{n % 256}"}


def clip(name="clip.webm", ctype="audio/webm"):
    return {"file": (name, b"\x1aE\xdf\xa3" + b"\0" * 400, ctype)}


_phones = itertools.count(7300000000)


def new_phone() -> str:
    return str(next(_phones))


@pytest.fixture(autouse=True)
def _fresh_rate_limits():
    # The limits are per process; tests share one, so start each test with empty buckets.
    rate_limit._rl.clear()
    yield


@pytest.fixture
def test_client():
    """A logged-out client."""
    return TestClient(server.app)


@pytest.fixture
def login():
    """login("worker-hi") -> a client logged in to that demo account, on its own session."""
    def _login(who):
        c = TestClient(server.app)
        r = c.post("/api/demo-login", json={"who": who})
        assert r.status_code == 200, r.text
        return c
    return _login


@pytest.fixture
def demo_user(test_client):
    """Log the test_client in as the Hindi demo worker."""
    response = test_client.post("/api/demo-login", json={"who": "worker-hi"})
    assert response.status_code == 200
    return response.json()["user"]


@pytest.fixture
def demo_supervisor(test_client):
    """Log the test_client in as the demo supervisor."""
    response = test_client.post("/api/demo-login", json={"who": "supervisor"})
    assert response.status_code == 200
    return response.json()["user"]
