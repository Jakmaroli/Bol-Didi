"""Health check and the app's own files (the rest of frontend/ is served by the static mount in main.py)."""
import os

from fastapi import APIRouter, Request
from fastapi.staticfiles import StaticFiles

from ..core.config import LANGS, LLM_MODEL, MOCK, SEED_DEMO, STATIC, STT_MODEL, deployed_commit

router = APIRouter()
_files = StaticFiles(directory=STATIC)


def shell_file(request: Request, name: str, media_type: str, headers: dict = None):
    """A file from frontend/ that answers 304 when the browser's copy is current, like the static mount does."""
    path = STATIC / name
    resp = _files.file_response(str(path), os.stat(path), request.scope)
    if resp.status_code == 200:
        resp.headers["content-type"] = media_type
    resp.headers.update(headers or {})
    return resp


@router.get("/api/health")
def health():
    return {"ok": True, "mock": MOCK, "demo_login": SEED_DEMO, "languages": list(LANGS),
            "stt_model": STT_MODEL, "llm_model": LLM_MODEL, "commit": deployed_commit()}


@router.get("/app")
def app_page(request: Request):
    return shell_file(request, "app.html", "text/html; charset=utf-8")


@router.get("/manifest.webmanifest")
def manifest(request: Request):
    return shell_file(request, "manifest.webmanifest", "application/manifest+json")


@router.get("/sw.js")
def service_worker(request: Request):
    return shell_file(request, "sw.js", "text/javascript; charset=utf-8", {"Service-Worker-Allowed": "/"})
