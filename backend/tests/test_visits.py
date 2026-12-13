"""Visit recording and processing tests."""
import pytest


def clip():
    """Generate a dummy audio clip."""
    return {"file": ("clip.webm", b"\x1aE\xdf\xa3" + b"\0" * 400, "audio/webm")}


def test_demo_visit_cycle(test_client, demo_user):
    """Test the demo visit cycle: complete, missing, then misheard."""
    # Visit 1: complete
    r1 = test_client.post("/api/visits", files=clip()).json()
    assert not r1["issues"], "Demo visit 1 should be complete"
    assert r1["record"]["weight_kg"] is not None

    # Visit 2: missing weight
    r2 = test_client.post("/api/visits", files=clip()).json()
    assert any(i["kind"] == "missing" for i in r2["issues"]), "Demo visit 2 should be missing weight"

    # Visit 3: impossible weight
    r3 = test_client.post("/api/visits", files=clip()).json()
    assert any(i["kind"] == "range" for i in r3["issues"]), "Demo visit 3 should have weight out of range"


def test_visit_requires_auth(test_client):
    """Test that creating a visit requires authentication."""
    response = test_client.post("/api/visits", files=clip())
    assert response.status_code == 401


def test_confirm_visit(test_client, demo_user):
    """Test confirming a complete visit."""
    # Create a visit
    r = test_client.post("/api/visits", files=clip()).json()
    vid = r["id"]

    # Confirm it
    response = test_client.post(f"/api/visits/{vid}/confirm", json={"record": r["record"]})
    assert response.status_code == 200


def test_visits_list(test_client, demo_user):
    """Test retrieving the list of visits."""
    # Create and confirm a visit
    r = test_client.post("/api/visits", files=clip()).json()
    test_client.post(f"/api/visits/{r['id']}/confirm", json={"record": r["record"]})

    # Get the list
    response = test_client.get("/api/visits")
    assert response.status_code == 200
    visits = response.json()
    assert len(visits) > 0
    assert any(v["id"] == r["id"] for v in visits)
