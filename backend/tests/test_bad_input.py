"""Wrong-typed JSON values get the same answer as other bad values of that field, never a 500."""
import pytest
from conftest import clip, new_ip, new_phone
from fastapi.testclient import TestClient

from backend import server

WRONG = {"list": ["hi"], "object": {"a": 1}}            # unhashable: can't be looked up in a dict
NOT_A_RECORD = {"list": ["hi"], "number": 5, "float": 1.5, "true": True, "string": "x"}


def client(who=None):
    c = TestClient(server.app, raise_server_exceptions=False)   # a crash shows up as a 500
    if who:
        assert c.post("/api/demo-login", json={"who": who}).status_code == 200
    return c


def answer(r):
    return r.status_code, (r.json() if "json" in r.headers.get("content-type", "") else r.text)


@pytest.mark.parametrize("kind", WRONG)
def test_signup_lang_wrong_type_falls_back_to_default(kind):
    r = client().post("/api/signup", headers=new_ip(), json={"name": "Asha", "phone": new_phone(), "centre": "C1",
                                                              "pin": "4826", "role": "worker", "lang": WRONG[kind]})
    assert r.status_code == 200, answer(r)
    assert r.json()["user"]["lang"] == "hi"


@pytest.mark.parametrize("kind", WRONG)
def test_demo_login_who_wrong_type_is_not_found(kind):
    assert answer(client().post("/api/demo-login", json={"who": WRONG[kind]})) == (404, {"detail": "notFound"})


@pytest.mark.parametrize("kind", WRONG)
def test_me_lang_wrong_type_is_bad_input(kind):
    assert answer(client("worker-hi").patch("/api/me", json={"lang": WRONG[kind]})) == (400, {"detail": "badInput"})


@pytest.fixture
def worker_with_visits():
    """A fresh demo session: one draft visit and one saved visit (the complete demo sample)."""
    w = client("worker-hi")
    saved = w.post("/api/visits", files=clip()).json()           # demo sample 1: complete
    assert w.post(f"/api/visits/{saved['id']}/confirm", json={"record": saved["record"]}).status_code == 200
    draft = w.post("/api/visits", files=clip()).json()
    return w, draft, saved


@pytest.mark.parametrize("kind", NOT_A_RECORD)
def test_confirm_record_not_an_object_is_bad_input(worker_with_visits, kind):
    w, draft, _ = worker_with_visits
    r = w.post(f"/api/visits/{draft['id']}/confirm", json={"record": NOT_A_RECORD[kind]})
    assert answer(r) == (400, {"detail": "badInput"})


@pytest.mark.parametrize("kind", NOT_A_RECORD)
def test_edit_record_not_an_object_is_bad_input(worker_with_visits, kind):
    w, _, saved = worker_with_visits
    r = w.patch(f"/api/visits/{saved['id']}", json={"record": NOT_A_RECORD[kind]})
    assert answer(r) == (400, {"detail": "badInput"})


@pytest.mark.parametrize("value", [True, 5, 1.5])
@pytest.mark.parametrize("field", ["vaccines_done", "vaccines_pending"])
def test_vaccine_list_wrong_type_counts_as_none(worker_with_visits, field, value):
    w, _, saved = worker_with_visits
    r = w.patch(f"/api/visits/{saved['id']}", json={"record": dict(saved["record"], **{field: value})})
    assert r.status_code == 200, answer(r)
    assert r.json()["record"][field] == []
