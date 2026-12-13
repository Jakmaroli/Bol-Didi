"""
Bol Didi backend.

Pipeline:  audio -> speech-to-text -> field extraction -> validation
           -> read-back sentence in the worker's language -> text-to-speech -> confirm -> SQLite

Run:   uvicorn server:app --reload --port 8000
Demo:  with no SARVAM_API_KEY set, every outside call is faked so the whole flow can be
       clicked through without spending credit. Demo accounts let anyone log in with one tap.

Layout of this file
  CONFIG   environment settings
  DOMAIN   fields, vaccines, extraction prompt, checks, read-back (the anganwadi-specific part)
  ENGINE   stt(), extract(), tts(): reusable for any voice form
  STORAGE  SQLite tables: users, sessions, visits
  AUTH     phone + 4-digit PIN, sessions in an HttpOnly cookie, lockout after 5 wrong PINs
  API      JSON endpoints, CSV export, printable register, static pages
All words the user sees or hears live in static/i18n.json (7 languages), shared with the frontend.
"""
import csv
import hashlib
import hmac
import html
import io
import json
import os
import re
import secrets
import sqlite3
import math
import time
import uuid
from pathlib import Path

import httpx
from fastapi import FastAPI, File, Form, HTTPException, Request, UploadFile
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse, Response
from fastapi.staticfiles import StaticFiles

# ----------------------------------------------------------------------------
# CONFIG (all overridable from the environment / .env)
# ----------------------------------------------------------------------------
BASE = Path(__file__).parent.parent
STATIC = BASE / "frontend"


def _load_env():
    # .env lives at the repo root (next to .env.example), not inside backend/.
    for env in (BASE / ".env", Path(__file__).parent / ".env"):
        if env.exists():
            for line in env.read_text().splitlines():
                if "=" in line and not line.strip().startswith("#"):
                    k, v = line.split("=", 1)
                    os.environ.setdefault(k.strip(), v.strip())
            return


_load_env()

DATA = Path(os.getenv("DATA_DIR") or BASE / "data")
AUDIO = DATA / "audio"
AUDIO.mkdir(parents=True, exist_ok=True)
DB_PATH = DATA / "boldidi.sqlite3"

SARVAM_KEY = os.getenv("SARVAM_API_KEY", "")
MOCK = not SARVAM_KEY
SUPERVISOR_CODE = os.getenv("SUPERVISOR_CODE", "")
SEED_DEMO = os.getenv("SEED_DEMO", "1") != "0"   # demo accounts + one-tap demo login
DEFAULT_LANG = os.getenv("DEFAULT_LANG", "hi")

# Checked against docs.sarvam.ai on 27 Nov 2026.
# Speech-to-text: saaras:v4, "codemix" mode (Indic script + English terms in Latin),
# "keyterms" = JSON list of up to 50 domain words (v4 only). REST handles clips under 30 s.
STT_URL = os.getenv("STT_URL", "https://api.sarvam.ai/speech-to-text")
STT_MODEL = os.getenv("STT_MODEL", "saaras:v4")
STT_MODE = os.getenv("STT_MODE", "codemix")
# Text-to-speech: bulbul:v3; the language field is "language_code"; speaker must exist for the model.
TTS_URL = os.getenv("TTS_URL", "https://api.sarvam.ai/text-to-speech")
TTS_MODEL = os.getenv("TTS_MODEL", "bulbul:v3")
TTS_SPEAKER = os.getenv("TTS_SPEAKER", "ritu")

# Any OpenAI-compatible chat endpoint. Default: Sarvam's own, so one key runs everything.
LLM_URL = os.getenv("LLM_URL", "https://api.sarvam.ai/v1/chat/completions")
LLM_KEY = os.getenv("LLM_API_KEY", SARVAM_KEY)
LLM_MODEL = os.getenv("LLM_MODEL", "sarvam-105b-conversations")

I18N = json.loads((STATIC / "i18n.json").read_text(encoding="utf-8"))
LANGS = {l["code"]: l for l in I18N["langs"]}


def L(lang):
    return I18N.get(lang) or I18N[DEFAULT_LANG]


# ----------------------------------------------------------------------------
# DOMAIN: everything that makes this "Bol Didi" rather than a generic voice form
# ----------------------------------------------------------------------------
VACCINES = [
    "BCG", "OPV-0", "OPV-1", "OPV-2", "OPV-3",
    "Pentavalent-1", "Pentavalent-2", "Pentavalent-3",
    "Measles-1", "Measles-2", "Hepatitis B", "Vitamin A",
    "OPV", "Pentavalent", "Measles",   # bare names, when no dose number is said
]

KEYTERMS = [
    "BCG", "OPV", "Pentavalent", "Measles", "Hepatitis B", "Vitamin A", "ORS",
    "SAM", "MAM", "MUAC", "kilo", "gram", "centimetre", "height", "weight",
    "normal", "underweight", "anganwadi", "Poshan Tracker", "THR", "IFA",
    "dose", "booster", "teeka", "mahine", "vazan", "lambai",
]

FIELDS = ["mother_name", "child_name", "age_months", "weight_kg", "height_cm",
          "vaccines_done", "vaccines_pending", "nutrition_status"]
REQUIRED = ["child_name", "weight_kg"]
# Sanity ranges to catch misheard numbers (72 kilo for 7.2). Not official ICDS limits.
RANGES = {"age_months": (0, 72), "weight_kg": (1.0, 30.0), "height_cm": (40.0, 130.0)}

EXTRACT_PROMPT = f"""You extract one child-visit record from an anganwadi worker's spoken note.
The note may be in Hindi, Kannada, Tamil, Telugu, Marathi, Bengali or English, usually mixed
with English medical terms, and it may contain speech-recognition errors.

Return ONLY a JSON object with exactly these keys:
  "mother_name": string or null
  "child_name": string or null
  "age_months": integer or null        (years to months: "dedh saal" / "ಒಂದೂವರೆ ವರ್ಷ" = 18, "2 saal" = 24)
  "weight_kg": number or null          ("7 kilo 200 gram" = 7.2)
  "height_cm": number or null
  "vaccines_done": list of strings     (only from: {", ".join(VACCINES)})
  "vaccines_pending": list of strings  (same set)
  "nutrition_status": "Normal" | "MAM" | "SAM" | null   (ONLY if the worker says it)

Rules:
- Never guess. If something was not said, use null (or [] for the lists).
- Map vaccine names in any script to the fixed set: "बीसीजी", "ಬಿಸಿಜಿ", "பிசிஜி" -> "BCG";
  "पोलियो", "polio drops" -> "OPV"; "खसरा", "ದಡಾರ" -> "Measles".
- Given / done / ho gayi / ಆಗಿದೆ / போட்டாச்சு -> vaccines_done.
  Due / pending / baaki / ಬಾಕಿ / நிலுவை / మిగిలి -> vaccines_pending.
- Write names exactly as spoken, in the script the note uses.
- No explanation, no markdown, JSON only."""


def _num(v):
    return str(int(v)) if float(v).is_integer() else str(v)


def label(lang, field):
    return L(lang)["fields"][field]


def clean_name(raw) -> str | None:
    if not isinstance(raw, str):
        return None
    s = re.sub(r"[^\w\s.'\-̀-ͯऀ-෿฀-໿က-႟]", "", raw, flags=re.UNICODE)
    s = re.sub(r"\d+", "", s)
    s = " ".join(s.split())
    return s if any(ch.isalpha() for ch in s) else None


def clean_centre(raw) -> str | None:
    """A centre name is stored as the worker typed it (just trimmed and length-capped):
    commas, digits and the like are kept so it reads right on the register. Matching one
    centre to another is done on centre_key(), which ignores case, spaces and punctuation."""
    if not isinstance(raw, str):
        return None
    s = " ".join(raw.split())[:80]
    return s if any(ch.isalpha() for ch in s) else None


def normalise(rec: dict) -> dict:
    """Force the LLM output into the schema; drop anything outside it."""
    _vac_lower = {v.lower(): v for v in VACCINES}
    _vac_alias = {"polio": "OPV", "khasra": "Measles", "penta": "Pentavalent",
                  "measles1": "Measles-1", "measles2": "Measles-2",
                  "pentavalent1": "Pentavalent-1", "pentavalent2": "Pentavalent-2", "pentavalent3": "Pentavalent-3",
                  "opv0": "OPV-0", "opv1": "OPV-1", "opv2": "OPV-2", "opv3": "OPV-3"}
    _nutr_lower = {x.lower(): x for x in ("Normal", "MAM", "SAM")}

    def _safe_num(v):
        try:
            f = float(v)
            if math.isnan(f) or math.isinf(f):
                return None
            return f
        except (TypeError, ValueError):
            return None

    def _norm_vac(lst):
        out = []
        for x in (lst or []):
            if not isinstance(x, str):
                continue
            key = x.strip().lower().replace("-", "").replace(" ", "")
            if x.strip() in VACCINES:
                out.append(x.strip())
            elif x.strip().lower() in _vac_lower:
                out.append(_vac_lower[x.strip().lower()])
            elif key in _vac_alias:
                out.append(_vac_alias[key])
        return out

    out = {}
    for f in FIELDS:
        v = rec.get(f)
        if f in ("vaccines_done", "vaccines_pending"):
            v = _norm_vac(v)
        elif f == "age_months":
            n = _safe_num(v)
            v = int(n) if n is not None and isinstance(v, (int, float)) and not isinstance(v, bool) else (int(n) if n is not None else None)
        elif f in ("weight_kg", "height_cm"):
            n = _safe_num(v)
            v = round(n, 1) if n is not None else None
        elif f == "nutrition_status":
            v = _nutr_lower.get(str(v).strip().lower()) if isinstance(v, str) else None
        else:
            v = clean_name(v) if isinstance(v, str) else None
        out[f] = v
    out["vaccines_pending"] = [x for x in out["vaccines_pending"] if x not in out["vaccines_done"]]
    return out


def validate(rec: dict, lang: str) -> list:
    """Problems as [{'field', 'kind': 'missing'|'range', 'say'}], worded in the worker's language."""
    s, issues = L(lang)["say"], []
    for f in REQUIRED:
        if rec.get(f) in (None, ""):
            issues.append({"field": f, "kind": "missing", "say": s["missing"].format(f=label(lang, f))})
    for f, (lo, hi) in RANGES.items():
        v = rec.get(f)
        if v is not None and not (lo <= v <= hi):
            issues.append({"field": f, "kind": "range", "say": s["range"].format(f=label(lang, f), v=_num(v))})
    return issues


def readback(rec: dict, lang: str) -> str:
    """The sentence the phone speaks back, in the worker's language."""
    s, u = L(lang)["say"], L(lang)["units"]
    parts = []
    c, m = rec["child_name"], rec["mother_name"]
    if c and m:
        parts.append(s["child_mother"].format(c=c, m=m))
    elif c:
        parts.append(c)
    if rec["age_months"] is not None:
        parts.append(f"{rec['age_months']} {u['months']}")
    if rec["weight_kg"] is not None:
        parts.append(f"{_num(rec['weight_kg'])} {u['kg']}")
    if rec["height_cm"] is not None:
        parts.append(f"{_num(rec['height_cm'])} {u['cm_long']}")
    out = ", ".join(parts) + s["stop"]
    joiner = f" {s['and']} "
    if rec["vaccines_done"]:
        out += " " + s["done"].format(list=joiner.join(rec["vaccines_done"]))
    if rec["vaccines_pending"]:
        out += " " + s["pending"].format(list=joiner.join(rec["vaccines_pending"]))
    if rec["nutrition_status"]:
        out += " " + s["nutrition"].format(x=rec["nutrition_status"])
    return out + " " + s["question"]


# Demo mode (no API key): each worker's recordings cycle through three visits in her language:
# a complete one, one with the weight missing, one with a misheard weight. "truth" is what
# re-speaking the field returns. Languages with one sample get the other two generated.
def samples_for(lang):
    s = L(lang)["samples"]
    if len(s) >= 3:
        return s
    base = s[0]
    w, wt = base["record"]["weight_kg"], base.get("weight_text", "")
    wrong = round(w * 10)
    return [
        base,
        {"transcript": base["transcript"].replace(", " + wt, ""),
         "record": {**base["record"], "weight_kg": None}, "truth": {"weight_kg": w}},
        {"transcript": base["transcript"].replace(wt, wt.replace(_num(w), str(wrong), 1)),
         "record": {**base["record"], "weight_kg": wrong}, "truth": {"weight_kg": w}},
    ]


_mock_n: dict = {}        # (user id, language) -> how many demo recordings so far
_mock_by_visit: dict = {}  # visit id -> the demo sample it came from

# In-memory rate limits: {bucket_key: [timestamp, ...]}
_rl: dict = {}

def _rl_check(key: str, limit: int, window: int):
    now = time.time()
    times = [t for t in _rl.get(key, []) if now - t < window]
    if len(times) >= limit:
        raise HTTPException(429, "slowDown")
    times.append(now)
    _rl[key] = times

def _ip(request: Request) -> str:
    parts = [p.strip() for p in request.headers.get("x-forwarded-for", "").split(",") if p.strip()]
    return parts[-1] if parts else (request.client.host if request.client else None) or "unknown"


def mock_next(user_id, lang):
    smp = samples_for(lang)
    n = _mock_n.get((user_id, lang), 0)
    _mock_n[(user_id, lang)] = n + 1
    return smp[n % len(smp)]


# ----------------------------------------------------------------------------
# ENGINE: speech-to-text, extraction, text-to-speech (reusable for any problem)
# ----------------------------------------------------------------------------
async def stt(audio: bytes, filename: str, content_type: str, lang: str) -> str:
    data = {"model": STT_MODEL, "language_code": LANGS.get(lang, LANGS[DEFAULT_LANG])["bcp"],
            "mode": "transcribe" if lang == "en" else STT_MODE}
    if STT_MODEL.endswith("v4"):
        data["keyterms"] = json.dumps(KEYTERMS[:50], ensure_ascii=False)
    send_type = content_type.split(";")[0].strip() if content_type else "audio/webm"
    async with httpx.AsyncClient(timeout=60) as c:
        r = await c.post(STT_URL, headers={"api-subscription-key": SARVAM_KEY},
                         data=data, files={"file": (filename, audio, send_type)})
    if r.status_code != 200:
        print(f"Speech-to-text failed: {r.status_code} {r.text[:300]}", flush=True)
        raise HTTPException(502, "sttFailed")
    return (r.json().get("transcript") or "").strip()


async def extract(transcript: str) -> dict:
    body = {"model": LLM_MODEL, "temperature": 0, "max_tokens": 600,
            "response_format": {"type": "json_object"},
            "messages": [{"role": "system", "content": EXTRACT_PROMPT},
                         {"role": "user", "content": transcript}]}
    headers = {"Authorization": f"Bearer {LLM_KEY}", "api-subscription-key": LLM_KEY}
    async with httpx.AsyncClient(timeout=60) as c:
        r = await c.post(LLM_URL, json=body, headers=headers)
        if r.status_code in (400, 422):  # a provider without JSON mode: retry without it
            body.pop("response_format")
            r = await c.post(LLM_URL, json=body, headers=headers)
    if r.status_code != 200:
        print(f"Extraction failed: {r.status_code} {r.text[:300]}", flush=True)
        raise HTTPException(502, "extractFailed")
    text = r.json()["choices"][0]["message"].get("content") or ""
    m = re.search(r"\{.*\}", text, re.S)  # tolerate ```json fences or stray words
    try:
        return json.loads(m.group(0)) if m else {}
    except json.JSONDecodeError:
        return {}


async def tts(text: str, lang: str) -> str:
    """Base64 wav, or '' (the page then uses the phone's own voice; the text is always shown)."""
    if MOCK:
        return ""
    body = {"text": text, "language_code": LANGS.get(lang, LANGS[DEFAULT_LANG])["bcp"],
            "speaker": TTS_SPEAKER, "model": TTS_MODEL, "output_audio_codec": "wav", "pace": 0.9}
    try:
        async with httpx.AsyncClient(timeout=60) as c:
            r = await c.post(TTS_URL, json=body, headers={"api-subscription-key": SARVAM_KEY})
        if r.status_code == 200:
            return (r.json().get("audios") or [""])[0]
    except httpx.HTTPError:
        pass
    return ""


# ----------------------------------------------------------------------------
# STORAGE
# ----------------------------------------------------------------------------
TURSO_URL   = os.getenv("TURSO_DATABASE_URL", "")
TURSO_TOKEN = os.getenv("TURSO_AUTH_TOKEN", "")
_USE_TURSO  = bool(TURSO_URL and TURSO_TOKEN)

if _USE_TURSO:
    import libsql as _libsql  # type: ignore

    class _Row:
        __slots__ = ("_t", "_d")
        def __init__(self, row, desc):
            self._t = row
            self._d = {desc[i][0]: row[i] for i in range(len(desc))} if desc else {}
        def __getitem__(self, k):
            return self._t[k] if isinstance(k, int) else self._d[k]
        def keys(self):  return self._d.keys()
        def __iter__(self): return iter(self._t)

    class _Cur:
        def __init__(self, c):  self._c = c
        @property
        def lastrowid(self):    return self._c.lastrowid
        def fetchone(self):
            r = self._c.fetchone()
            return _Row(r, self._c.description) if r is not None else None
        def fetchall(self):
            d = self._c.description
            return [_Row(r, d) for r in self._c.fetchall()]
        def __iter__(self):
            return iter(self.fetchall())

    class _Con:
        def __init__(self, c):  self._c = c
        def execute(self, sql, params=()):
            return _Cur(self._c.execute(sql, params))
        def executescript(self, sql):
            for stmt in (s.strip() for s in sql.split(";") if s.strip()):
                self._c.execute(stmt)
        def commit(self):   self._c.commit()
        def close(self):    self._c.close()


def db():
    if _USE_TURSO:
        return _Con(_libsql.connect(database=TURSO_URL, auth_token=TURSO_TOKEN))
    con = sqlite3.connect(DB_PATH)
    con.row_factory = sqlite3.Row
    return con


def init_db():
    con = db()
    con.executescript("""
    CREATE TABLE IF NOT EXISTS users (
        id INTEGER PRIMARY KEY AUTOINCREMENT, name TEXT NOT NULL, phone TEXT UNIQUE NOT NULL,
        pin_hash TEXT NOT NULL, salt TEXT NOT NULL, role TEXT NOT NULL, centre TEXT NOT NULL,
        centre_key TEXT NOT NULL, lang TEXT NOT NULL, demo INTEGER DEFAULT 0, created REAL,
        failed INTEGER DEFAULT 0, locked_until REAL DEFAULT 0);
    CREATE TABLE IF NOT EXISTS sessions (token TEXT PRIMARY KEY, user_id INTEGER NOT NULL, expires REAL NOT NULL);
    CREATE TABLE IF NOT EXISTS visits (
        id TEXT PRIMARY KEY, created REAL, recorded_at REAL, status TEXT,
        transcript TEXT, record TEXT, audio_file TEXT, user_id INTEGER);
    """)
    if "lang" not in {r["name"] for r in con.execute("PRAGMA table_info(sessions)")}:  # demo language lives on the session
        con.execute("ALTER TABLE sessions ADD COLUMN lang TEXT")
    cols = {r["name"] for r in con.execute("PRAGMA table_info(visits)")}
    if "user_id" not in cols:  # databases made before login existed
        con.execute("ALTER TABLE visits ADD COLUMN user_id INTEGER")
    if "session_token" not in cols:
        con.execute("ALTER TABLE visits ADD COLUMN session_token TEXT")
    con.commit()
    con.close()


def save(vid, **cols):
    con = db()
    if con.execute("SELECT 1 FROM visits WHERE id=?", (vid,)).fetchone():
        sets = ", ".join(f"{k}=?" for k in cols)
        con.execute(f"UPDATE visits SET {sets} WHERE id=?", (*cols.values(), vid))
    else:
        cols = {"id": vid, "created": time.time(), **cols}
        con.execute(f"INSERT INTO visits ({', '.join(cols)}) VALUES ({', '.join('?' * len(cols))})",
                    tuple(cols.values()))
    con.commit()
    con.close()


def load_own(vid, user):
    con = db()
    row = con.execute("SELECT * FROM visits WHERE id=? AND user_id=?", (vid, user["id"])).fetchone()
    con.close()
    if not row:
        raise HTTPException(404, "notFound")
    return row


# ----------------------------------------------------------------------------
# AUTH: mobile number + 4-digit PIN (no SMS provider, so it runs without any key)
# ----------------------------------------------------------------------------
COOKIE = "bd_session"
SESSION_DAYS = 30
PIN_ITER = 120_000
LOCK_AFTER, LOCK_SECONDS = 5, 300

DEMO_CENTRE = "Demo Centre, Mysuru"
DEMO_PIN = "1234"
DEMO_USERS = {  # one-tap demo login key -> (name, phone, role, language)
    "worker-hi": ("Radha Devi", "9000000001", "worker", "hi"),
    "worker-kn": ("Lakshmi", "9000000002", "worker", "kn"),
    "supervisor": ("Meena (Supervisor)", "9000000003", "supervisor", "en"),
}


def hash_pin(pin: str, salt_hex: str = None):
    salt = bytes.fromhex(salt_hex) if salt_hex else secrets.token_bytes(16)
    return hashlib.pbkdf2_hmac("sha256", pin.encode(), salt, PIN_ITER).hex(), salt.hex()


def _sha(t):
    return hashlib.sha256(t.encode()).hexdigest()


def centre_key(c):
    s = re.sub(r"[^\w\s\u0300-\u036f\u0900-\u0dff\u0e00-\u0eff\u1000-\u109f]|[\d_]", "", str(c or "").lower(), flags=re.UNICODE)
    return " ".join(s.split())


def create_user(con, name, phone, pin, role, centre, lang, demo=0):
    h, salt = hash_pin(pin)
    cur = con.execute(
        "INSERT INTO users (name, phone, pin_hash, salt, role, centre, centre_key, lang, demo, created) "
        "VALUES (?,?,?,?,?,?,?,?,?,?)", (name, phone, h, salt, role, centre, centre_key(centre), lang, demo, time.time()))
    return cur.lastrowid


def seed_demo():
    if not SEED_DEMO:
        return
    con = db()
    for name, phone, role, lang in DEMO_USERS.values():
        if not con.execute("SELECT 1 FROM users WHERE phone=?", (phone,)).fetchone():
            create_user(con, name, phone, DEMO_PIN, role, DEMO_CENTRE, lang, demo=1)
    con.commit()
    con.close()


def public(u):
    return {"id": u["id"], "name": u["name"], "role": u["role"], "centre": u["centre"],
            "lang": u["lang"], "phone": "******" + u["phone"][-4:], "demo": bool(u["demo"])}


def current_user(request: Request):
    tok = request.cookies.get(COOKIE)
    if not tok:
        return None
    con = db()
    row = con.execute("SELECT u.*, s.lang AS session_lang, s.token AS session FROM sessions s JOIN users u ON u.id=s.user_id "
                      "WHERE s.token=? AND s.expires>?", (_sha(tok), time.time())).fetchone()
    con.close()
    if not row:
        return None
    u = dict(row)
    if u["demo"] and u["session_lang"] in LANGS:  # a demo visitor's language choice stays with her session
        u["lang"] = u["session_lang"]
    return u


def require_user(request: Request, role: str = None):
    u = current_user(request)
    if not u:
        raise HTTPException(401, "login")
    if role and u["role"] != role:
        raise HTTPException(403, "forbidden")
    return u


def start_session(request: Request, user_row) -> JSONResponse:
    tok = secrets.token_urlsafe(32)
    con = db()
    con.execute("DELETE FROM sessions WHERE expires<?", (time.time(),))
    con.execute("INSERT INTO sessions (token, user_id, expires) VALUES (?,?,?)", (_sha(tok), user_row["id"], time.time() + SESSION_DAYS * 86400))
    con.commit()
    con.close()
    resp = JSONResponse({"user": public(user_row)})
    https = request.url.scheme == "https" or request.headers.get("x-forwarded-proto") == "https"
    resp.set_cookie(COOKIE, tok, max_age=SESSION_DAYS * 86400, httponly=True, samesite="lax", secure=https)
    return resp


# ----------------------------------------------------------------------------
# API
# ----------------------------------------------------------------------------
app = FastAPI(title="Bol Didi")
init_db()
seed_demo()


@app.get("/api/health")
def health():
    return {"ok": True, "mock": MOCK, "demo_login": SEED_DEMO, "languages": list(LANGS),
            "stt_model": STT_MODEL, "llm_model": LLM_MODEL}


@app.post("/api/signup")
def signup(payload: dict, request: Request):
    _rl_check(f"signup:{_ip(request)}", 5, 3600)
    name = clean_name(str(payload.get("name", "")))
    centre = clean_centre(str(payload.get("centre", "")))
    phone = re.sub(r"\D", "", str(payload.get("phone", "")))
    pin, role = str(payload.get("pin", "")), payload.get("role")
    lang = payload.get("lang") if payload.get("lang") in LANGS else DEFAULT_LANG
    invite = str(payload.get("invite_code", "")).strip()
    if not (name and centre):
        raise HTTPException(400, "badName")
    if not re.fullmatch(r"[6-9]\d{9}", phone):
        raise HTTPException(400, "badInput")
    if not (re.fullmatch(r"\d{4}", pin) and role in ("worker", "supervisor")):
        raise HTTPException(400, "badInput")
    if pin in ("1111","2222","3333","4444","5555","6666","7777","8888","9999","0000","1234","4321","0123","9876"):
        raise HTTPException(400, "weakPin")
    if role == "supervisor":
        if not SUPERVISOR_CODE or invite != SUPERVISOR_CODE:
            raise HTTPException(403, "supervisorInvite")
    con = db()
    try:
        uid = create_user(con, name, phone, pin, role, centre, lang)
        con.commit()
    except sqlite3.IntegrityError:
        raise HTTPException(409, "phoneTaken")
    finally:
        user = con.execute("SELECT * FROM users WHERE phone=?", (phone,)).fetchone()
        con.close()
    return start_session(request, user)


@app.post("/api/login")
def login(payload: dict, request: Request):
    _rl_check(f"login:{_ip(request)}", 20, 900)
    phone = re.sub(r"\D", "", str(payload.get("phone", "")))
    pin = str(payload.get("pin", ""))
    now = time.time()
    con = db()
    u = con.execute("SELECT * FROM users WHERE phone=?", (phone,)).fetchone()
    if u and not u["demo"] and u["locked_until"] > now:
        con.close()
        raise HTTPException(429, "locked")
    ok = bool(u) and hmac.compare_digest(hash_pin(pin, u["salt"])[0], u["pin_hash"])
    if not u:
        hash_pin(pin)  # same work either way, so timing doesn't reveal which numbers exist
    if not ok:
        if u and not u["demo"]:
            failed = u["failed"] + 1
            lock = now + LOCK_SECONDS if failed >= LOCK_AFTER else 0
            con.execute("UPDATE users SET failed=?, locked_until=? WHERE id=?", (0 if lock else failed, lock, u["id"]))
            con.commit()
        con.close()
        raise HTTPException(401, "wrongPin")
    con.execute("UPDATE users SET failed=0, locked_until=0 WHERE id=?", (u["id"],))
    con.commit()
    con.close()
    return start_session(request, u)


@app.post("/api/demo-login")
def demo_login(payload: dict, request: Request):
    who = DEMO_USERS.get(payload.get("who"))
    if not SEED_DEMO or not who:
        raise HTTPException(404, "notFound")
    con = db()
    u = con.execute("SELECT * FROM users WHERE phone=?", (who[1],)).fetchone()
    con.close()
    return start_session(request, u)


@app.post("/api/logout")
def logout(request: Request):
    tok = request.cookies.get(COOKIE)
    if tok:
        con = db()
        con.execute("DELETE FROM sessions WHERE token=?", (_sha(tok),))
        con.commit()
        con.close()
    resp = JSONResponse({"ok": True})
    resp.delete_cookie(COOKIE)
    return resp


@app.get("/api/me")
def me(request: Request, soft: int = 0):
    """soft=1 (used at start-up): answer {"user": null} instead of 401, so a logged-out visit logs no error."""
    if soft and not current_user(request):
        return {"user": None, "mock": MOCK}
    return {"user": public(require_user(request)), "mock": MOCK}


@app.patch("/api/me")
def update_me(payload: dict, request: Request):
    u = require_user(request)
    lang = payload.get("lang")
    if lang not in LANGS:
        raise HTTPException(400, "badInput")
    con = db()
    if u["demo"]:  # shared demo accounts: keep the choice on this session only, never on the shared account
        con.execute("UPDATE sessions SET lang=? WHERE token=?", (lang, u["session"]))
    else:
        con.execute("UPDATE users SET lang=? WHERE id=?", (lang, u["id"]))
    con.commit()
    con.close()
    return {"user": public({**u, "lang": lang})}


async def respond(vid, transcript, rec, lang):
    issues = validate(rec, lang)
    say = issues[0]["say"] if issues else readback(rec, lang)
    return {"id": vid, "transcript": transcript, "record": rec, "issues": issues,
            "say": say, "lang": lang, "audio_b64": await tts(say, lang), "mock": MOCK}


AUDIO_EXT = {".webm", ".ogg", ".oga", ".wav", ".mp3", ".m4a", ".mp4", ".aac"}
MAX_AUDIO = 5_000_000  # about 30 s of audio is far below this


@app.post("/api/visits")
async def create_visit(request: Request, file: UploadFile = File(...), recorded_at: float = Form(0)):
    """A new voice note -> transcript -> record -> read-back, in the worker's language."""
    user = require_user(request, "worker")
    _rl_check(f"visits:{user['id']}", 40, 3600)
    lang = user["lang"]
    ct = (file.content_type or "").lower()
    if not (ct.startswith("audio/") or ct in ("video/webm", "video/mp4")):
        raise HTTPException(415, "badInput")
    audio = await file.read()
    if len(audio) > MAX_AUDIO:
        raise HTTPException(413, "tooLong")
    vid = uuid.uuid4().hex[:12]
    ext = Path(file.filename or "").suffix.lower()
    ext = ext if ext in AUDIO_EXT else ".webm"
    (AUDIO / f"{vid}{ext}").write_bytes(audio)
    s = L(lang)["say"]
    if MOCK:
        smp = mock_next(user["session"] if user["demo"] else user["id"], lang)
        _mock_by_visit[vid] = smp
        transcript, rec = smp["transcript"], normalise(smp["record"])
    else:
        transcript = await stt(audio, file.filename or "clip.webm", file.content_type or "audio/webm", lang)
        if len(transcript.split()) < 3:
            try: (AUDIO / f"{vid}{ext}").unlink(missing_ok=True)
            except Exception: pass
            return JSONResponse({"id": vid, "unclear": True, "transcript": transcript,
                                 "say": s["unclear"], "audio_b64": await tts(s["unclear"], lang)})
        rec = normalise(await extract(transcript))
        if not any(v for v in rec.values()):
            try: (AUDIO / f"{vid}{ext}").unlink(missing_ok=True)
            except Exception: pass
            return JSONResponse({"id": vid, "unclear": True, "transcript": transcript,
                                 "say": s["nothing"], "audio_b64": await tts(s["nothing"], lang)})
    now = time.time()
    if recorded_at and not (now - 30 * 86400 <= recorded_at <= now + 600):
        recorded_at = now
    save(vid, user_id=user["id"], recorded_at=recorded_at or now, status="draft",
         transcript=transcript, record=json.dumps(rec, ensure_ascii=False),
         audio_file=f"{vid}{ext}", session_token=user.get("session"))
    return await respond(vid, transcript, rec, lang)


@app.post("/api/visits/{vid}/field")
async def speak_field(vid: str, request: Request, field: str = Form(...), file: UploadFile = File(...)):
    """Missing or misheard field: she speaks only that field, and it is merged in."""
    user = require_user(request, "worker")
    _rl_check(f"visits:{user['id']}", 40, 3600)
    lang = user["lang"]
    if field not in FIELDS:
        raise HTTPException(400, "badInput")
    row = load_own(vid, user)
    rec = json.loads(row["record"])
    audio = await file.read()
    if MOCK:
        smp = _mock_by_visit.get(vid) or samples_for(lang)[0]
        value = {**smp["record"], **smp.get("truth", {})}[field]
        clip, patch = f"{value}", {field: value}
    else:
        clip = await stt(audio, file.filename or "clip.webm", file.content_type or "audio/webm", lang)
        patch = normalise(await extract(f"{label(lang, field)}: {clip}"))  # hint which field this is
    if patch.get(field) not in (None, "", []):
        rec[field] = patch[field]
    rec = normalise(rec)
    transcript = f"{row['transcript']} | {clip}"
    save(vid, transcript=transcript, record=json.dumps(rec, ensure_ascii=False))
    return await respond(vid, transcript, rec, lang)


@app.post("/api/visits/{vid}/confirm")
async def confirm(vid: str, payload: dict, request: Request):
    """'Haan'. The body carries the record as shown on screen, after any keyboard edits."""
    user = require_user(request, "worker")
    row = load_own(vid, user)
    rec = normalise(payload.get("record") or {})
    issues = validate(rec, user["lang"])  # missing required fields and impossible numbers both block saving
    if issues:
        raise HTTPException(422, issues[0]["say"])
    save(vid, status="confirmed", record=json.dumps(rec, ensure_ascii=False), audio_file=None)
    # the clip has done its job once she confirms; drop it so it never lingers on disk
    if row["audio_file"]:
        try: (AUDIO / row["audio_file"]).unlink(missing_ok=True)
        except Exception: pass
    return {"ok": True, "id": vid}


@app.patch("/api/visits/{vid}")
async def update_visit(vid: str, payload: dict, request: Request):
    """Correct a saved visit. Owner only; missing fields and impossible numbers are refused as on confirm."""
    user = require_user(request, "worker")
    row = load_own(vid, user)
    if row["status"] != "confirmed":
        raise HTTPException(409, "notSaved")
    rec = normalise(payload.get("record") or {})
    issues = validate(rec, user["lang"])
    if issues:
        raise HTTPException(422, issues[0]["say"])
    save(vid, record=json.dumps(rec, ensure_ascii=False))
    return {"ok": True, "id": vid, "record": rec}


@app.delete("/api/visits/{vid}")
def discard(vid: str, request: Request):
    user = require_user(request)
    con = db()
    row = con.execute("SELECT audio_file FROM visits WHERE id=? AND user_id=? AND status='draft'",
                      (vid, user["id"])).fetchone()
    con.execute("DELETE FROM visits WHERE id=? AND user_id=? AND status='draft'", (vid, user["id"]))
    con.commit()
    con.close()
    if row and row["audio_file"]:
        try: (AUDIO / row["audio_file"]).unlink(missing_ok=True)
        except Exception: pass
    return {"ok": True}


def confirmed_rows(user, since=0):
    """A worker sees her own visits; a supervisor sees every worker in her centre."""
    con = db()
    if user["role"] == "supervisor":
        rows = con.execute(
            "SELECT v.*, u.name AS worker_name, u.id AS worker_id FROM visits v JOIN users u ON u.id=v.user_id "
            "WHERE v.status='confirmed' AND u.centre_key=? AND v.recorded_at>=? ORDER BY v.recorded_at DESC",
            (user["centre_key"], since)).fetchall()
    elif user.get("demo") and user.get("session"):
        rows = con.execute(
            "SELECT v.*, ? AS worker_name, v.user_id AS worker_id FROM visits v WHERE v.status='confirmed' AND v.user_id=? "
            "AND v.session_token=? AND v.recorded_at>=? ORDER BY v.recorded_at DESC",
            (user["name"], user["id"], user["session"], since)).fetchall()
    else:
        rows = con.execute(
            "SELECT v.*, ? AS worker_name, v.user_id AS worker_id FROM visits v WHERE v.status='confirmed' AND v.user_id=? "
            "AND v.recorded_at>=? ORDER BY v.recorded_at DESC", (user["name"], user["id"], since)).fetchall()
    con.close()
    return [{"id": r["id"], "recorded_at": r["recorded_at"], "worker": r["worker_name"], "worker_id": r["worker_id"],
             **json.loads(r["record"])}
            for r in rows]


def month_start():
    t = time.localtime()
    return time.mktime((t.tm_year, t.tm_mon, 1, 0, 0, 0, 0, 0, -1))


@app.get("/api/visits")
def list_visits(request: Request):
    return confirmed_rows(require_user(request))


@app.get("/api/team")
def team(request: Request):
    """Supervisor view: each worker in her centre, visits this month and the last visit."""
    user = require_user(request, "supervisor")
    con = db()
    rows = con.execute(
        "SELECT u.id, u.name, u.lang, "
        "(SELECT COUNT(*) FROM visits v WHERE v.user_id=u.id AND v.status='confirmed' AND v.recorded_at>=?) AS month, "
        "(SELECT MAX(recorded_at) FROM visits v WHERE v.user_id=u.id AND v.status='confirmed') AS last "
        "FROM users u WHERE u.role='worker' AND u.centre_key=? ORDER BY month DESC, u.name",
        (month_start(), user["centre_key"])).fetchall()
    week = con.execute(
        "SELECT COUNT(DISTINCT v.user_id) FROM visits v JOIN users u ON u.id=v.user_id "
        "WHERE v.status='confirmed' AND u.centre_key=? AND v.recorded_at>=?",
        (user["centre_key"], time.time() - 7 * 86400)).fetchone()[0]
    con.close()
    workers = [dict(r) for r in rows]
    due = vaccines_due(user)
    return {"centre": user["centre"], "workers": workers, "due": due,
            "tiles": {"month": sum(w["month"] for w in workers), "active_week": week,
                      "due": sum(len(g["children"]) for g in due)}}


def child_key(r):
    return (r["worker_id"], " ".join(str(r.get("child_name") or "").lower().split()),
            " ".join(str(r.get("mother_name") or "").lower().split()))


def vaccines_due(user):
    """Children in the centre whose LATEST saved visit still lists vaccines_pending, grouped by vaccine."""
    latest = {}
    for r in sorted(confirmed_rows(user), key=lambda r: r["recorded_at"]):  # oldest first, newest wins
        if r.get("child_name"):
            latest[child_key(r)] = r
    groups = {}
    for r in latest.values():
        for vac in r.get("vaccines_pending") or []:
            groups.setdefault(vac, []).append({"child": r["child_name"], "mother": r.get("mother_name"),
                                               "worker": r["worker"], "worker_id": r["worker_id"],
                                               "date": r["recorded_at"], "id": r["id"]})
    order = {v: i for i, v in enumerate(VACCINES)}
    return [{"vaccine": v, "children": sorted(c, key=lambda x: -x["date"])}
            for v, c in sorted(groups.items(), key=lambda kv: (order.get(kv[0], 99), kv[0]))]


@app.get("/api/export.csv")
def export_csv(request: Request):
    user = require_user(request)
    buf = io.StringIO()
    w = csv.writer(buf)
    w.writerow(["date", "worker", *FIELDS])
    for r in confirmed_rows(user):
        w.writerow([time.strftime("%Y-%m-%d", time.localtime(r["recorded_at"])), r["worker"],
                    *[", ".join(r[f]) if isinstance(r[f], list) else ("" if r[f] is None else r[f]) for f in FIELDS]])
    return Response("﻿" + buf.getvalue(), media_type="text/csv",
                    headers={"Content-Disposition": "attachment; filename=boldidi_visits.csv"})


FAVICON = "data:image/svg+xml,%3Csvg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 24 24'%3E%3Crect width='24' height='24' rx='6' fill='%23C2255C'/%3E%3Crect x='9' y='4' width='6' height='10' rx='3' fill='%23fff'/%3E%3Cpath d='M6.5 11a5.5 5.5 0 0 0 11 0M12 16.5V20' stroke='%23fff' stroke-width='2' fill='none' stroke-linecap='round'/%3E%3C/svg%3E"
FONTS_LINK = ("https://fonts.googleapis.com/css2?family=Mukta:wght@400;700;800&family=Noto+Sans+Kannada:wght@400;700"
              "&family=Noto+Sans+Tamil:wght@400;700&family=Noto+Sans+Telugu:wght@400;700&family=Noto+Sans+Bengali:wght@400;700&display=swap")


@app.get("/register", response_class=HTMLResponse)
def register(request: Request):
    """Printable monthly register in the user's language. Print -> Save as PDF makes the PDF."""
    user = require_user(request)
    lang = user["lang"]
    t, f, e = L(lang)["register"], L(lang)["fields"], html.escape
    sup = user["role"] == "supervisor"
    rows = confirmed_rows(user, since=month_start())
    cell = lambda v: "" if v is None else e(", ".join(v) if isinstance(v, list) else str(v))
    head = [t["date"]] + ([t["worker"]] if sup else []) + [f[k] for k in FIELDS]
    body = "".join(
        "<tr><td>" + time.strftime("%d-%m-%Y", time.localtime(r["recorded_at"])) + "</td>"
        + (f"<td>{cell(r['worker'])}</td>" if sup else "")
        + f"<td>{cell(r['mother_name'])}</td>"
        + f"<td><b>{cell(r['child_name'])}</b></td><td>{cell(r['age_months'])}</td><td>{cell(r['weight_kg'])}</td>"
        + f"<td>{cell(r['height_cm'])}</td><td>{cell(r['vaccines_done'])}</td><td><b>{cell(r['vaccines_pending'])}</b></td>"
        + f"<td>{cell(r['nutrition_status'])}</td></tr>" for r in rows)
    who = "" if sup else f"<span>{t['worker']}: <b>{e(user['name'])}</b></span>"
    return f"""<!doctype html><html lang="{lang}"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>{t['title']}</title><link rel="icon" href="{FAVICON}"><link rel="stylesheet" href="{FONTS_LINK}">
<style>@page{{size:A4 landscape;margin:14mm}}body{{font-family:Mukta,'Noto Sans Kannada','Noto Sans Tamil','Noto Sans Telugu','Noto Sans Bengali',sans-serif;color:#121014;margin:24px}}
h1{{margin:0;font-size:26px}}.meta{{display:flex;flex-wrap:wrap;gap:12px 32px;margin:6px 0 14px;font-size:15px}}
.wrap{{overflow-x:auto}}table{{width:100%;border-collapse:collapse;font-size:14px}}th,td{{border:1px solid #12211D;padding:6px 8px;text-align:left}}
th{{background:#FCE4EE}}.sign{{display:flex;flex-wrap:wrap;gap:40px 80px;margin-top:56px}}.sign div{{flex:1 1 200px;border-top:1.5px solid #12211D;padding-top:6px;font-weight:700}}
@media print{{button{{display:none}}}}</style></head><body>
<button onclick="print()" style="float:right;font:inherit;padding:8px 16px">{t['print']}</button>
<div style="color:#C2255C;font-weight:700">Bol Didi · बोल दीदी</div><h1>{t['title']} · {time.strftime('%m-%Y')}</h1>
<div class="meta"><span>{t['centre']}: <b>{e(user['centre'])}</b></span>{who}<span>{t['total']}: <b>{len(rows)}</b></span></div>
<div class="wrap"><table><tr>{''.join(f'<th>{e(h)}</th>' for h in head)}</tr>{body}</table></div>
<p style="font-size:13px;color:#4A5A55">{t['note']}</p>
<div class="sign"><div>{t['signWorker']}</div><div>{t['signSupervisor']}</div></div></body></html>"""


@app.get("/app")
def app_page():
    return FileResponse(STATIC / "app.html")


@app.get("/manifest.webmanifest")
def manifest():
    return FileResponse(STATIC / "manifest.webmanifest", media_type="application/manifest+json")


@app.get("/sw.js")
def service_worker():
    # never cache the worker script itself, so a new version is picked up on the next visit
    return FileResponse(STATIC / "sw.js", media_type="text/javascript",
                        headers={"Cache-Control": "no-cache", "Service-Worker-Allowed": "/"})


app.mount("/", StaticFiles(directory=STATIC, html=True), name="static")
