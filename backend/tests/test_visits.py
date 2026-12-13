"""Recording, re-speaking a field, confirming, correcting, and who can touch which visit."""
import time

import pytest
from conftest import clip

from backend.app.core import config


@pytest.fixture
def three(login):
    """A fresh demo session for the Hindi worker and her three demo recordings:
    complete, weight missing, impossible weight (72 kg)."""
    w = login("worker-hi")
    return w, [w.post("/api/visits", files=clip()).json() for _ in range(3)]


def test_demo_visit_cycle(three):
    _, (v1, v2, v3) = three
    assert v1["issues"] == [] and v1["record"]["weight_kg"] is not None
    assert [i["kind"] for i in v2["issues"]] == ["missing"]
    assert [i["kind"] for i in v3["issues"]] == ["range"]


def test_visit_requires_auth(test_client):
    assert test_client.post("/api/visits", files=clip()).status_code == 401


def test_respeak_only_weight_fills_it(three):
    w, (_, v2, _) = three
    r = w.post(f"/api/visits/{v2['id']}/field", data={"field": "weight_kg"}, files=clip()).json()
    assert r["record"]["weight_kg"] is not None and r["issues"] == []


def test_confirm_impossible_weight_refused(three):
    w, (_, _, v3) = three
    assert w.post(f"/api/visits/{v3['id']}/confirm", json={"record": v3["record"]}).status_code == 422


def test_confirm_visit(three):
    w, (v1, _, _) = three
    assert w.post(f"/api/visits/{v1['id']}/confirm", json={"record": v1["record"]}).status_code == 200


def test_visits_list(three):
    w, (v1, _, _) = three
    w.post(f"/api/visits/{v1['id']}/confirm", json={"record": v1["record"]})
    assert any(v["id"] == v1["id"] for v in w.get("/api/visits").json())


@pytest.fixture
def saved(three):
    w, (v1, _, _) = three
    assert w.post(f"/api/visits/{v1['id']}/confirm", json={"record": v1["record"]}).status_code == 200
    return w, v1


def test_owner_can_correct_saved_visit(saved):
    w, v1 = saved
    assert w.patch(f"/api/visits/{v1['id']}", json={"record": dict(v1["record"], height_cm=77)}).status_code == 200
    stored = [x for x in w.get("/api/visits").json() if x["id"] == v1["id"]][0]
    assert stored["height_cm"] == 77


def test_correction_to_impossible_weight_refused(saved):
    w, v1 = saved
    assert w.patch(f"/api/visits/{v1['id']}", json={"record": dict(v1["record"], weight_kg=72)}).status_code == 422


def test_other_worker_cannot_confirm(saved, login):
    _, v1 = saved
    assert login("worker-kn").post(f"/api/visits/{v1['id']}/confirm", json={"record": v1["record"]}).status_code == 404


def test_other_worker_cannot_edit(saved, login):
    _, v1 = saved
    assert login("worker-kn").patch(f"/api/visits/{v1['id']}", json={"record": v1["record"]}).status_code == 404


def test_other_worker_cannot_see(saved, login):
    _, v1 = saved
    assert all(x["id"] != v1["id"] for x in login("worker-kn").get("/api/visits").json())


def test_old_recorded_at_clamped_to_now(login):
    w = login("worker-hi")
    v = w.post("/api/visits", files=clip(), data={"recorded_at": "1000000000"}).json()  # 2001: outside +-30 days
    w.post(f"/api/visits/{v['id']}/confirm", json={"record": v["record"]})
    stored = [x for x in w.get("/api/visits").json() if x["id"] == v["id"]][0]
    assert abs(stored["recorded_at"] - time.time()) < 60


def test_clip_deleted_after_confirm(login):
    w = login("worker-hi")
    v = w.post("/api/visits", files=clip()).json()
    assert len(list(config.AUDIO.glob(v["id"] + "*"))) == 1, "the clip is on disk right after recording"
    w.post(f"/api/visits/{v['id']}/confirm", json={"record": v["record"]})
    assert not list(config.AUDIO.glob(v["id"] + "*")), "the clip is gone from disk after confirm"
