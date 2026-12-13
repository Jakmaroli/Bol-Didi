"""Health check and the app's own files (the rest of frontend/ is served by the static mount in main.py)."""
from fastapi import APIRouter
from fastapi.responses import FileResponse

from ..core.config import (
    LANGS,
    LLM_MODEL,
    MOCK,
    SEED_DEMO,
    STATIC,
    STT_MODEL,
)

router = APIRouter()


@router.get("/api/health")
def health():
    return {"ok": True, "mock": MOCK, "demo_login": SEED_DEMO, "languages": list(LANGS),
            "stt_model": STT_MODEL, "llm_model": LLM_MODEL}

@router.get("/app")
def app_page():
    return FileResponse(STATIC / "app.html")

@router.get("/manifest.webmanifest")
def manifest():
    return FileResponse(STATIC / "manifest.webmanifest", media_type="application/manifest+json")

@router.get("/sw.js")
def service_worker():
    # never cache the worker script itself, so a new version is picked up on the next visit
    return FileResponse(STATIC / "sw.js", media_type="text/javascript",
                        headers={"Cache-Control": "no-cache", "Service-Worker-Allowed": "/"})
