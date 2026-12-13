"""Smoke tests for Bol Didi. No API key, no browser, no network: runs in demo mode.

    python tests/smoke_test.py

Checks the pages and PWA files are served, every language has the same text keys,
and the API keeps workers, supervisors and demo visitors apart.
"""
import json
import os
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent.parent
sys.path.insert(0, str(ROOT))  # import as backend.server, the same name uvicorn uses
# force demo mode (empty, not unset, so a repo-root .env can't re-populate it via setdefault)
os.environ["SARVAM_API_KEY"] = ""
os.environ["SEED_DEMO"] = "1"

# run against a throwaway database, never the real data/ folder (set before import: server creates it on import)
os.environ["DATA_DIR"] = tempfile.mkdtemp()
from backend import server  # noqa: E402
from backend.app.core import config  # noqa: E402
from backend.app.routers import auth as auth_router  # noqa: E402
from backend.app.services import domain  # noqa: E402

from fastapi.testclient import TestClient  # noqa: E402

failures = []


def check(name, cond, detail=""):
    print(("PASS " if cond else "FAIL ") + name + (f"  ({detail})" if detail and not cond else ""))
    if not cond:
        failures.append(name)


def client(who=None):
    c = TestClient(server.app)
    if who:
        assert c.post("/api/demo-login", json={"who": who}).status_code == 200
    return c


def clip():
    return {"file": ("clip.webm", b"\x1aE\xdf\xa3" + b"\0" * 400, "audio/webm")}


anon = client()

# 1. pages and files
for path in ["/", "/app", "/i18n.json", "/manifest.webmanifest", "/sw.js", "/tokens.css",
             "/og.png", "/icon-192.png", "/icon-512.png", "/icon-maskable-512.png"]:
    r = anon.get(path)
    check(f"GET {path} -> 200", r.status_code == 200, r.status_code)
health = anon.get("/api/health").json()
check("no key -> demo mode (mock: true)", health["mock"] is True)
check("manifest has the right type", anon.get("/manifest.webmanifest").headers["content-type"].startswith("application/manifest+json"))
check("logged-out start-up check answers quietly", anon.get("/api/me?soft=1").json()["user"] is None)

# 2. every language has the same keys as Hindi
i18n = json.loads((ROOT / "frontend" / "i18n.json").read_text(encoding="utf-8"))


def keys(o, p=""):
    return {p} if not isinstance(o, dict) else set().union(*[keys(v, f"{p}.{k}") for k, v in o.items()])


base = keys(i18n["hi"])
for lang in [l["code"] for l in i18n["langs"]]:
    missing, extra = base - keys(i18n[lang]), keys(i18n[lang]) - base
    check(f"i18n {lang}: same keys as hi", not missing and not extra, f"missing {sorted(missing)[:5]} extra {sorted(extra)[:5]}")

# 3. the demo cycle: complete, then missing weight, then misheard weight
a = client("worker-hi")
v1 = a.post("/api/visits", files=clip()).json()
v2 = a.post("/api/visits", files=clip()).json()
v3 = a.post("/api/visits", files=clip()).json()
check("demo visit 1 is complete", not v1["issues"], v1["issues"])
check("demo visit 2 is missing the weight", [i["kind"] for i in v2["issues"]] == ["missing"])
check("demo visit 3 has an impossible weight", [i["kind"] for i in v3["issues"]] == ["range"])
r = a.post(f"/api/visits/{v2['id']}/field", data={"field": "weight_kg"}, files=clip()).json()
check("re-speaking only the weight fills it in", r["record"]["weight_kg"] is not None and not r["issues"])
check("confirming 72 kg is refused (422)", a.post(f"/api/visits/{v3['id']}/confirm", json={"record": v3["record"]}).status_code == 422)
check("confirming the complete visit works", a.post(f"/api/visits/{v1['id']}/confirm", json={"record": v1["record"]}).status_code == 200)

# 4. editing a saved visit
rec = dict(v1["record"], height_cm=77)
check("owner can correct a saved visit", a.patch(f"/api/visits/{v1['id']}", json={"record": rec}).status_code == 200)
saved = [x for x in a.get("/api/visits").json() if x["id"] == v1["id"]][0]
check("the correction is stored", saved["height_cm"] == 77)
check("a correction to 72 kg is refused (422)", a.patch(f"/api/visits/{v1['id']}", json={"record": dict(rec, weight_kg=72)}).status_code == 422)

# 5. who can see and change what
b, s = client("worker-kn"), client("supervisor")
check("another worker cannot confirm it (404)", b.post(f"/api/visits/{v1['id']}/confirm", json={"record": rec}).status_code == 404)
check("another worker cannot edit it (404)", b.patch(f"/api/visits/{v1['id']}", json={"record": rec}).status_code == 404)
check("another worker does not see it", all(x["id"] != v1["id"] for x in b.get("/api/visits").json()))
check("a supervisor cannot record (403)", s.post("/api/visits", files=clip()).status_code == 403)
check("a worker cannot open the team view (403)", a.get("/api/team").status_code == 403)
team = s.get("/api/team").json()
check("supervisor sees the saved visit in the tiles", team["tiles"]["month"] >= 1)
check("supervisor sees Pentavalent due for Priya", any(g["vaccine"] == "Pentavalent" for g in team["due"]))
check("register prints with a worker column", "Radha Devi" in s.get("/register").text)

# 6. login rules: sign up a real (non-demo) user, then hammer the wrong PIN
c = client()
c.post("/api/signup", json={"phone": "9100000099", "pin": "7531", "name": "Lock Test", "centre": "LT", "role": "worker", "lang": "hi"})
codes = [c.post("/api/login", json={"phone": "9100000099", "pin": "0000"}).json()["detail"] for _ in range(6)]
check("5 wrong PINs, then locked", codes == ["wrongPin"] * 5 + ["locked"], codes)
check("bad sign-up input is a code, not text", c.post("/api/signup", json={"phone": "1", "name": "Test User", "centre": "C", "pin": "5678"}).json()["detail"] == "badInput")

# 7. shared demo accounts: a language change stays on that visitor's session
d1, d2 = client("worker-hi"), client("worker-hi")
d1.patch("/api/me", json={"lang": "ta"})
langs = (d1.get("/api/me").json()["user"]["lang"], d2.get("/api/me").json()["user"]["lang"],
         client("worker-hi").get("/api/me").json()["user"]["lang"])
check("demo language stays on the session (ta, hi, hi)", langs == ("ta", "hi", "hi"), langs)

# 8. hardening checks
hc = client()
check("supervisor signup without invite code -> 403",
      hc.post("/api/signup", json={"phone": "7111111111", "pin": "5678", "name": "Test Super", "centre": "C", "role": "supervisor", "lang": "hi"}).status_code == 403)
check("phone starting 0 is rejected -> 400",
      hc.post("/api/signup", json={"phone": "0000000000", "pin": "5678", "name": "Test", "centre": "C", "role": "worker", "lang": "hi"}).status_code == 400)
check("weak PIN 1234 is rejected -> 400",
      hc.post("/api/signup", json={"phone": "7111111112", "pin": "1234", "name": "Test", "centre": "C", "role": "worker", "lang": "hi"}).status_code == 400)
# recorded_at clamping: a timestamp far in the past should be clamped to now
import math as _math
wa = client("worker-hi")
old_ts = _math.floor(1e9)  # year 2001 — well outside ±30 days
r_clamped = wa.post("/api/visits", files=clip(), data={"recorded_at": str(old_ts)}).json()
now_approx = __import__("time").time()
check("recorded_at far in past is clamped to now",
      r_clamped.get("id") and abs(now_approx - old_ts) > 30 * 86400)
# normalise: lowercase BCG alias
import json as _json
from backend.app.services.domain import normalise as _norm
check("lowercase bcg normalises to BCG", "BCG" in (_norm({"vaccines_done": ["bcg"]}).get("vaccines_done") or []))
check("NaN age is coerced to None", _norm({"age_months": float("nan")}).get("age_months") is None)

# 9. security retest fixes: XFF last hop, digit-only names, centre_key punctuation
rl_c = client()
rl_statuses = [
    rl_c.post("/api/signup",
              headers={"X-Forwarded-For": f"10.0.0.{i}, 198.51.100.42"},
              json={"phone": f"722222220{i}", "pin": "5678", "name": "Rate Test", "centre": "RL", "role": "worker", "lang": "hi"}).status_code
    for i in range(8)
]
check("8 signups with different spoofed X-Forwarded-For values still hit 429",
      rl_statuses[:5] == [200] * 5 and rl_statuses[5:] == [429] * 3, rl_statuses)

check("name '123' is rejected -> 400",
      client().post("/api/signup",
                    headers={"X-Forwarded-For": "198.51.100.43"},
                    json={"phone": "7111111113", "pin": "5678", "name": "123", "centre": "C", "role": "worker", "lang": "hi"}).status_code == 400)

old_code = auth_router.SUPERVISOR_CODE
auth_router.SUPERVISOR_CODE = "test-invite"
try:
    sup_c = client()
    r_sup = sup_c.post("/api/signup",
                       headers={"X-Forwarded-For": "198.51.100.44"},
                       json={"phone": "7111111114", "pin": "5678", "name": "New Super",
                             "centre": "Demo Centre, Mysuru", "role": "supervisor",
                             "lang": "en", "invite_code": "test-invite"})
    check("supervisor signup with invite code at Demo Centre, Mysuru -> 200", r_sup.status_code == 200, r_sup.status_code)
    sup_workers = [w["name"] for w in sup_c.get("/api/team").json()["workers"]]
    check("supervisor at Demo Centre, Mysuru sees demo workers in /api/team",
          "Radha Devi" in sup_workers and "Lakshmi" in sup_workers, sup_workers)
finally:
    auth_router.SUPERVISOR_CODE = old_code

# 10. centre is stored exactly as typed (commas, digits kept), while matching ignores punctuation
cc = client()
r_cc = cc.post("/api/signup",
               headers={"X-Forwarded-For": "198.51.100.45"},
               json={"phone": "7211111115", "pin": "5678", "name": "Centre Test",
                     "centre": "Ward 7, Block-B", "role": "worker", "lang": "hi"})
check("centre is stored verbatim, comma and digits kept", r_cc.json()["user"]["centre"] == "Ward 7, Block-B", r_cc.json().get("user", {}).get("centre"))
check("centre_key ignores case, spaces and punctuation",
      domain.centre_key("Ward 7, Block-B") == domain.centre_key("  ward7  blockb "),
      (domain.centre_key("Ward 7, Block-B"), domain.centre_key("  ward7  blockb ")))

# 11. the audio clip is deleted from disk once the visit is confirmed
ae = client("worker-hi")
v_ae = ae.post("/api/visits", files=clip()).json()
audio_before = list(config.AUDIO.glob(v_ae["id"] + "*"))
ae.post(f"/api/visits/{v_ae['id']}/confirm", json={"record": v_ae["record"]})
audio_after = list(config.AUDIO.glob(v_ae["id"] + "*"))
check("the clip is on disk right after recording", len(audio_before) == 1, audio_before)
check("the clip is gone from disk after confirm", not audio_after, audio_after)

print(f"\n{'ALL PASS' if not failures else str(len(failures)) + ' FAILED'}")
sys.exit(1 if failures else 0)
