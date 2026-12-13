"""Sign-up, login (phone + PIN), one-tap demo login, logout, and the current user."""
import hmac
import re
import time

from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import JSONResponse

from ..core.config import (
    DEFAULT_LANG,
    LANGS,
    MOCK,
    SEED_DEMO,
    SUPERVISOR_CODE,
)
from ..core.rate_limit import _ip, _rl_check
from ..core.security import (
    COOKIE,
    DEMO_USERS,
    LOCK_AFTER,
    LOCK_SECONDS,
    _sha,
    create_user,
    current_user,
    hash_pin,
    public,
    require_user,
    start_session,
)
from ..repositories import sessions, users
from ..schemas.auth import DemoLoginIn, LoginIn, MeUpdateIn, SignupIn
from ..services.domain import (
    clean_centre,
    clean_name,
)

router = APIRouter()


@router.post("/api/signup")
def signup(payload: SignupIn, request: Request):
    _rl_check(f"signup:{_ip(request)}", 5, 3600)
    name = clean_name(str(payload.name))
    centre = clean_centre(str(payload.centre))
    phone = re.sub(r"\D", "", str(payload.phone))
    pin, role = str(payload.pin), payload.role
    lang = payload.lang if isinstance(payload.lang, str) and payload.lang in LANGS else DEFAULT_LANG
    invite = str(payload.invite_code).strip()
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
    try:
        create_user(name, phone, pin, role, centre, lang)
    except users.PhoneTaken:
        raise HTTPException(409, "phoneTaken")
    finally:
        user = users.by_phone(phone)
    return start_session(request, user)

@router.post("/api/login")
def login(payload: LoginIn, request: Request):
    _rl_check(f"login:{_ip(request)}", 20, 900)
    phone = re.sub(r"\D", "", str(payload.phone))
    pin = str(payload.pin)
    now = time.time()
    u = users.by_phone(phone)
    if u and not u["demo"] and u["locked_until"] > now:
        raise HTTPException(429, "locked")
    ok = bool(u) and hmac.compare_digest(hash_pin(pin, u["salt"])[0], u["pin_hash"])
    if not u:
        hash_pin(pin)  # same work either way, so timing doesn't reveal which numbers exist
    if not ok:
        if u and not u["demo"]:
            failed = u["failed"] + 1
            lock = now + LOCK_SECONDS if failed >= LOCK_AFTER else 0
            users.set_failed(u["id"], 0 if lock else failed, lock)
        raise HTTPException(401, "wrongPin")
    users.set_failed(u["id"], 0, 0)
    return start_session(request, u)

@router.post("/api/demo-login")
def demo_login(payload: DemoLoginIn, request: Request):
    who = DEMO_USERS.get(payload.who) if isinstance(payload.who, str) else None
    if not SEED_DEMO or not who:
        raise HTTPException(404, "notFound")
    u = users.by_phone(who[1])
    return start_session(request, u)

@router.post("/api/logout")
def logout(request: Request):
    tok = request.cookies.get(COOKIE)
    if tok:
        sessions.delete(_sha(tok))
    resp = JSONResponse({"ok": True})
    resp.delete_cookie(COOKIE)
    return resp

@router.get("/api/me")
def me(request: Request, soft: int = 0):
    """soft=1 (used at start-up): answer {"user": null} instead of 401, so a logged-out visit logs no error."""
    if soft and not current_user(request):
        return {"user": None, "mock": MOCK}
    return {"user": public(require_user(request)), "mock": MOCK}

@router.patch("/api/me")
def update_me(payload: MeUpdateIn, request: Request):
    u = require_user(request)
    lang = payload.lang
    if not isinstance(lang, str) or lang not in LANGS:
        raise HTTPException(400, "badInput")
    if u["demo"]:  # shared demo accounts: keep the choice on this session only, never on the shared account
        sessions.set_lang(u["session"], lang)
    else:
        users.set_lang(u["id"], lang)
    return {"user": public({**u, "lang": lang})}
