"""The supervisor's centre view, register and invite-only sign-up, and what workers can't reach."""
import pytest
from conftest import clip, new_ip, new_phone

from backend.app.routers import auth as auth_router


@pytest.fixture
def saved_priya(login):
    """The Hindi demo worker saves the complete demo visit (Priya, Pentavalent due)."""
    w = login("worker-hi")
    v = w.post("/api/visits", files=clip()).json()
    assert w.post(f"/api/visits/{v['id']}/confirm", json={"record": v["record"]}).status_code == 200
    return v


def test_supervisor_cannot_record(login):
    assert login("supervisor").post("/api/visits", files=clip()).status_code == 403


def test_worker_cannot_open_team(login):
    assert login("worker-hi").get("/api/team").status_code == 403


def test_team_tiles_count_saved_visit(saved_priya, login):
    assert login("supervisor").get("/api/team").json()["tiles"]["month"] >= 1


def test_vaccines_due_lists_pentavalent(saved_priya, login):
    due = login("supervisor").get("/api/team").json()["due"]
    assert any(g["vaccine"] == "Pentavalent" and any(c["child"] == saved_priya["record"]["child_name"] for c in g["children"])
               for g in due)


def test_register_has_worker_column(saved_priya, login):
    assert "Radha Devi" in login("supervisor").get("/register").text


def test_supervisor_signup_with_invite_sees_demo_workers(test_client, monkeypatch):
    monkeypatch.setattr(auth_router, "SUPERVISOR_CODE", "test-invite")
    r = test_client.post("/api/signup", headers=new_ip(),
                         json={"phone": new_phone(), "pin": "5678", "name": "New Super", "centre": "Demo Centre, Mysuru",
                               "role": "supervisor", "lang": "en", "invite_code": "test-invite"})
    assert r.status_code == 200
    names = [w["name"] for w in test_client.get("/api/team").json()["workers"]]
    assert "Radha Devi" in names and "Lakshmi" in names
