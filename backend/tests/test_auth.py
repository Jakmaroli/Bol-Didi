"""Sign-up, login, lockout, sessions and the current user."""
from conftest import new_ip, new_phone
from fastapi.testclient import TestClient

from backend import server


def signup(client, **fields):
    body = {"name": "Test User", "phone": new_phone(), "centre": "Test Centre", "pin": "5678", "role": "worker", "lang": "hi"}
    return client.post("/api/signup", json={**body, **fields}, headers=new_ip())


def test_demo_login(test_client):
    response = test_client.post("/api/demo-login", json={"who": "worker-hi"})
    assert response.status_code == 200
    assert response.json()["user"]["role"] == "worker"


def test_demo_supervisor_login(test_client):
    response = test_client.post("/api/demo-login", json={"who": "supervisor"})
    assert response.status_code == 200
    assert response.json()["user"]["role"] == "supervisor"


def test_me_soft_logged_out(test_client):
    response = test_client.get("/api/me?soft=1")
    assert response.status_code == 200
    assert response.json()["user"] is None


def test_me_requires_login(test_client):
    assert test_client.get("/api/me").status_code == 401


def test_logged_in_me(test_client, demo_user):
    response = test_client.get("/api/me")
    assert response.status_code == 200
    assert response.json()["user"] is not None


def test_logout(test_client, demo_user):
    assert test_client.post("/api/logout").status_code == 200
    assert test_client.get("/api/me").status_code == 401


def test_weak_pin_rejected(test_client):
    r = signup(test_client, pin="1234")
    assert (r.status_code, r.json()["detail"]) == (400, "weakPin")


def test_five_wrong_pins_lock(test_client):
    phone = new_phone()
    assert signup(test_client, phone=phone, pin="7531").status_code == 200
    ip = new_ip()
    codes = [test_client.post("/api/login", json={"phone": phone, "pin": "0000"}, headers=ip).json()["detail"]
             for _ in range(6)]
    assert codes == ["wrongPin"] * 5 + ["locked"]


def test_bad_signup_input_is_a_code(test_client):
    r = test_client.post("/api/signup", json={"phone": "1", "name": "Test User", "centre": "C", "pin": "5678"}, headers=new_ip())
    assert r.json()["detail"] == "badInput"


def test_demo_language_stays_on_session(login):
    d1, d2 = login("worker-hi"), login("worker-hi")
    d1.patch("/api/me", json={"lang": "ta"})
    langs = tuple(c.get("/api/me").json()["user"]["lang"] for c in (d1, d2, login("worker-hi")))
    assert langs == ("ta", "hi", "hi")


def test_supervisor_signup_needs_invite(test_client):
    assert signup(test_client, role="supervisor").status_code == 403


def test_phone_starting_0_rejected(test_client):
    assert signup(test_client, phone="0000000000").status_code == 400


def test_spoofed_forwarded_for_still_rate_limited(test_client):
    # the proxy appends the real client IP last; only that hop counts, so a spoofed first hop doesn't help
    statuses = [test_client.post("/api/signup", headers={"X-Forwarded-For": f"10.99.0.{i}, 198.51.100.42"},
                                 json={"phone": new_phone(), "pin": "5678", "name": "Rate Test", "centre": "RL",
                                       "role": "worker", "lang": "hi"}).status_code
                for i in range(8)]
    assert statuses == [200] * 5 + [429] * 3


def test_digit_only_name_rejected(test_client):
    assert signup(test_client, name="123").status_code == 400


def test_centre_stored_verbatim(test_client):
    r = signup(test_client, centre="Ward 7, Block-B")
    assert r.json()["user"]["centre"] == "Ward 7, Block-B"


def test_duplicate_phone_is_phone_taken():
    # a client that turns a server crash into a 500 response instead of raising it in the test
    c = TestClient(server.app, raise_server_exceptions=False)
    phone = new_phone()
    assert signup(c, phone=phone).status_code == 200
    r = signup(c, phone=phone)
    assert r.status_code == 409, f"{r.status_code} {r.text}"
    assert r.json() == {"detail": "phoneTaken"}
