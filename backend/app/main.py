"""Bol Didi backend.

Pipeline:  audio -> speech-to-text -> field extraction -> validation
           -> read-back sentence in the worker's language -> text-to-speech -> confirm -> database

Run:   uvicorn backend.app.main:app --reload --port 8000   (from the repo root)
Demo:  with no SARVAM_API_KEY set, every outside call is faked so the whole flow can be
       clicked through without spending credit. Demo accounts let anyone log in with one tap.

Layout of backend/app/
  core/          config (environment settings), security (PIN, sessions, lockout), rate_limit
  db/            connection (SQLite or Turso) and numbered SQL migrations
  repositories/  all SQL: users, sessions, visits
  schemas/       request bodies
  services/      domain (fields, vaccines, checks, read-back), sarvam (stt, extract, tts)
  routers/       auth, visits, supervisor, pages
All words the user sees or hears live in frontend/i18n.json (7 languages), shared with the frontend.
"""
from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.staticfiles import StaticFiles

from .core.config import STATIC
from .core.security import seed_demo
from .db.migrate import init_db
from .routers import auth, pages, supervisor, visits
from .schemas.errors import validation_error

app = FastAPI(title="Bol Didi")
app.add_exception_handler(RequestValidationError, validation_error)
init_db()
seed_demo()

# The app shell: the browser must check with the server on every load and reuse its copy only when
# the server answers 304 (unchanged). Without this it may keep showing an old version after a deploy.
NO_CACHE = {"/", "/app", "/i18n.json", "/tokens.css", "/sw.js", "/manifest.webmanifest"}


@app.middleware("http")
async def revalidate_shell(request: Request, call_next):
    response = await call_next(request)
    if request.url.path in NO_CACHE:
        response.headers["Cache-Control"] = "no-cache"
    return response


for r in (pages, auth, visits, supervisor):
    app.include_router(r.router)

app.mount("/", StaticFiles(directory=STATIC, html=True), name="static")  # last, so the API routes win
