"""Recording a visit, re-speaking one field, confirming, correcting, discarding and listing visits."""
import json
import time
import uuid
from pathlib import Path

from fastapi import APIRouter, File, Form, HTTPException, Request, UploadFile
from fastapi.responses import JSONResponse

from ..core.config import (
    AUDIO,
    MOCK,
    L,
)
from ..core.rate_limit import _rl_check
from ..core.security import (
    require_user,
)
from ..repositories import visits
from ..schemas.visits import RecordIn
from ..services.domain import (
    FIELDS,
    _mock_by_visit,
    label,
    mock_next,
    normalise,
    readback,
    samples_for,
    validate,
)
from ..services.sarvam import extract, stt, tts

router = APIRouter()


def load_own(vid, user):
    row = visits.get_own(vid, user["id"])
    if not row:
        raise HTTPException(404, "notFound")
    return row

async def respond(vid, transcript, rec, lang):
    issues = validate(rec, lang)
    say = issues[0]["say"] if issues else readback(rec, lang)
    return {"id": vid, "transcript": transcript, "record": rec, "issues": issues,
            "say": say, "lang": lang, "audio_b64": await tts(say, lang), "mock": MOCK}

AUDIO_EXT = {".webm", ".ogg", ".oga", ".wav", ".mp3", ".m4a", ".mp4", ".aac"}

MAX_AUDIO = 5_000_000  # about 30 s of audio is far below this

@router.post("/api/visits")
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
    visits.save(vid, user_id=user["id"], recorded_at=recorded_at or now, status="draft",
         transcript=transcript, record=json.dumps(rec, ensure_ascii=False),
         audio_file=f"{vid}{ext}", session_token=user.get("session"))
    return await respond(vid, transcript, rec, lang)

@router.post("/api/visits/{vid}/field")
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
    visits.save(vid, transcript=transcript, record=json.dumps(rec, ensure_ascii=False))
    return await respond(vid, transcript, rec, lang)

def record_in(payload: RecordIn) -> dict:
    """The record from the request body; anything but a JSON object is bad input."""
    rec = payload.record or {}
    if not isinstance(rec, dict):
        raise HTTPException(400, "badInput")
    return rec


@router.post("/api/visits/{vid}/confirm")
async def confirm(vid: str, payload: RecordIn, request: Request):
    """'Haan'. The body carries the record as shown on screen, after any keyboard edits."""
    user = require_user(request, "worker")
    row = load_own(vid, user)
    rec = normalise(record_in(payload))
    issues = validate(rec, user["lang"])  # missing required fields and impossible numbers both block saving
    if issues:
        raise HTTPException(422, issues[0]["say"])
    visits.save(vid, status="confirmed", record=json.dumps(rec, ensure_ascii=False), audio_file=None)
    # the clip has done its job once she confirms; drop it so it never lingers on disk
    if row["audio_file"]:
        try: (AUDIO / row["audio_file"]).unlink(missing_ok=True)
        except Exception: pass
    return {"ok": True, "id": vid}

@router.patch("/api/visits/{vid}")
async def update_visit(vid: str, payload: RecordIn, request: Request):
    """Correct a saved visit. Owner only; missing fields and impossible numbers are refused as on confirm."""
    user = require_user(request, "worker")
    row = load_own(vid, user)
    if row["status"] != "confirmed":
        raise HTTPException(409, "notSaved")
    rec = normalise(record_in(payload))
    issues = validate(rec, user["lang"])
    if issues:
        raise HTTPException(422, issues[0]["say"])
    visits.save(vid, record=json.dumps(rec, ensure_ascii=False))
    return {"ok": True, "id": vid, "record": rec}

@router.delete("/api/visits/{vid}")
def discard(vid: str, request: Request):
    user = require_user(request)
    row = visits.delete_draft(vid, user["id"])
    if row and row["audio_file"]:
        try: (AUDIO / row["audio_file"]).unlink(missing_ok=True)
        except Exception: pass
    return {"ok": True}

@router.get("/api/visits")
def list_visits(request: Request):
    return visits.confirmed_rows(require_user(request))
