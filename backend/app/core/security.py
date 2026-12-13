"""AUTH: mobile number + 4-digit PIN (no SMS provider, so it runs without any key).
PINs are PBKDF2-hashed; sessions are an HttpOnly cookie holding a token stored hashed; 5 wrong PINs lock a number."""
import hashlib
import secrets
import time

from fastapi import HTTPException, Request
from fastapi.responses import JSONResponse

from ..repositories import sessions, users
from ..services.domain import centre_key
from .config import LANGS, SEED_DEMO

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


def create_user(name, phone, pin, role, centre, lang, demo=0):
    h, salt = hash_pin(pin)
    return users.insert(name, phone, h, salt, role, centre, centre_key(centre), lang, demo, time.time())


def seed_demo():
    if not SEED_DEMO:
        return
    for name, phone, role, lang in DEMO_USERS.values():
        if not users.exists(phone):
            create_user(name, phone, DEMO_PIN, role, DEMO_CENTRE, lang, demo=1)


def public(u):
    return {"id": u["id"], "name": u["name"], "role": u["role"], "centre": u["centre"],
            "lang": u["lang"], "phone": "******" + u["phone"][-4:], "demo": bool(u["demo"])}


def current_user(request: Request):
    tok = request.cookies.get(COOKIE)
    if not tok:
        return None
    row = sessions.user_for_token(_sha(tok), time.time())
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
    sessions.create(_sha(tok), user_row["id"], time.time() + SESSION_DAYS * 86400, time.time())
    resp = JSONResponse({"user": public(user_row)})
    https = request.url.scheme == "https" or request.headers.get("x-forwarded-proto") == "https"
    resp.set_cookie(COOKIE, tok, max_age=SESSION_DAYS * 86400, httponly=True, samesite="lax", secure=https)
    return resp
