"""Authentication tests."""
import pytest


def test_demo_login(test_client):
    """Test demo worker login."""
    response = test_client.post("/api/demo-login", json={"who": "worker-hi"})
    assert response.status_code == 200
    data = response.json()
    assert "user" in data
    assert data["user"]["role"] == "worker"


def test_demo_supervisor_login(test_client):
    """Test demo supervisor login."""
    response = test_client.post("/api/demo-login", json={"who": "supervisor"})
    assert response.status_code == 200
    data = response.json()
    assert data["user"]["role"] == "supervisor"


def test_me_soft_logged_out(test_client):
    """Test /api/me?soft=1 returns quietly when logged out."""
    response = test_client.get("/api/me?soft=1")
    assert response.status_code == 200
    assert response.json()["user"] is None


def test_me_requires_login(test_client):
    """Test /api/me requires login."""
    response = test_client.get("/api/me")
    assert response.status_code == 401


def test_logged_in_me(test_client, demo_user):
    """Test /api/me returns user when logged in."""
    response = test_client.get("/api/me")
    assert response.status_code == 200
    assert response.json()["user"] is not None


def test_weak_pin_rejected(test_client):
    """Test weak PINs are rejected."""
    # Test just one weak PIN to avoid rate limiting
    response = test_client.post("/api/signup", json={
        "name": "Test User", "phone": "9876543210", "centre": "Test Centre",
        "pin": "1234", "role": "worker", "lang": "hi"
    })
    assert response.status_code == 400, "Weak PIN 1234 should be rejected"


def test_logout(test_client, demo_user):
    """Test logout clears session."""
    response = test_client.post("/api/logout")
    assert response.status_code == 200

    # After logout, /api/me should require login
    response = test_client.get("/api/me")
    assert response.status_code == 401
