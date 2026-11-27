"""
Bol Didi backend.

Pipeline:  audio -> speech-to-text -> field extraction -> validation
           -> Hindi read-back sentence -> text-to-speech -> confirm -> SQLite

Run:   uvicorn server:app --reload --port 8000
Mock:  with no SARVAM_API_KEY set, every outside call is faked so the whole
       flow can be clicked through on a phone without spending credit.

EVERYTHING SPECIFIC TO BOL DIDI lives in the "DOMAIN" block below. If the
Round 2 problem is different, rewrite that block and the frontend labels;
the engine (stt / extract / tts / queue / storage) stays as it is.
"""
import base64
import csv
import html
import io
import json
import os
import re
import sqlite3
import time
import uuid
from pathlib import Path

import httpx
from fastapi import FastAPI, File, Form, HTTPException, UploadFile
from fastapi.responses import HTMLResponse, JSONResponse, Response
from fastapi.staticfiles import StaticFiles

# ----------------------------------------------------------------------------
# CONFIG (all overridable from the environment / .env)
# ----------------------------------------------------------------------------
BASE = Path(__file__).parent
DATA = BASE / "data"
AUDIO = DATA / "audio"
AUDIO.mkdir(parents=True, exist_ok=True)
DB_PATH = DATA / "boldidi.sqlite3"


def _load_env():
    env = BASE / ".env"
    if env.exists():
        for line in env.read_text().splitlines():
            if "=" in line and not line.strip().startswith("#"):
                k, v = line.split("=", 1)
                os.environ.setdefault(k.strip(), v.strip())


_load_env()

SARVAM_KEY = os.getenv("SARVAM_API_KEY", "")
MOCK = not SARVAM_KEY

# Checked against docs.sarvam.ai on 27 Nov 2026.
# Speech-to-text: saaras:v4, "codemix" mode (Hindi in Devanagari, English terms in Latin),
# "keyterms" = JSON list of up to 50 domain words (v4 only). REST handles clips under 30 s.
STT_URL = os.getenv("STT_URL", "https://api.sarvam.ai/speech-to-text")
STT_MODEL = os.getenv("STT_MODEL", "saaras:v4")
STT_MODE = os.getenv("STT_MODE", "codemix")
# Text-to-speech: bulbul:v3; the language field is "language_code"; speaker must exist for the model.
TTS_URL = os.getenv("TTS_URL", "https://api.sarvam.ai/text-to-speech")
TTS_MODEL = os.getenv("TTS_MODEL", "bulbul:v3")
TTS_SPEAKER = os.getenv("TTS_SPEAKER", "ritu")
LANG = os.getenv("LANGUAGE_CODE", "hi-IN")

# Any OpenAI-compatible chat endpoint. Default: Sarvam's own, so one key runs everything.
# sarvam-105b-conversations runs with reasoning off, which keeps extraction fast.
LLM_URL = os.getenv("LLM_URL", "https://api.sarvam.ai/v1/chat/completions")
LLM_KEY = os.getenv("LLM_API_KEY", SARVAM_KEY)
LLM_MODEL = os.getenv("LLM_MODEL", "sarvam-105b-conversations")

# ----------------------------------------------------------------------------
# DOMAIN: everything that makes this "Bol Didi" rather than a generic voice form
# ----------------------------------------------------------------------------
VACCINES = [
    "BCG", "OPV-0", "OPV-1", "OPV-2", "OPV-3",
    "Pentavalent-1", "Pentavalent-2", "Pentavalent-3",
    "Measles-1", "Measles-2", "Hepatitis B", "Vitamin A",
    # bare names, used when the worker does not say a dose number
    "OPV", "Pentavalent", "Measles",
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

FIELD_HINDI = {
    "mother_name": "माँ का नाम", "child_name": "बच्चे का नाम", "age_months": "उम्र",
    "weight_kg": "वज़न", "height_cm": "लंबाई", "vaccines_done": "टीके लगे",
    "vaccines_pending": "टीके बाकी", "nutrition_status": "पोषण स्थिति",
}

EXTRACT_PROMPT = f"""You extract one child-visit record from an anganwadi worker's spoken note.
The note is Hindi mixed with English medical terms; it may contain recognition errors.

Return ONLY a JSON object with exactly these keys:
  "mother_name": string or null
  "child_name": string or null
  "age_months": integer or null        (convert "dedh saal" = 18, "2 saal" = 24)
  "weight_kg": number or null          (convert "7 kilo 200 gram" = 7.2)
  "height_cm": number or null
  "vaccines_done": list of strings     (only from: {", ".join(VACCINES)})
  "vaccines_pending": list of strings  (same set)
  "nutrition_status": "Normal" | "MAM" | "SAM" | null   (ONLY if the worker says it)

Rules:
- Never guess. If something was not said, use null (or [] for the lists).
- Map spelling variants to the fixed set: "बीसीजी"/"bee see jee" -> "BCG", "पोलियो" -> "OPV".
- Keep names in Devanagari if the note is in Devanagari.
- No explanation, no markdown, JSON only."""

# Demo mode (no API key): recordings cycle through these three visits so a judge sees the
# happy path, a missing field and a misheard number. "truth" is what re-speaking a field returns.
MOCK_SAMPLES = [
    {"transcript": "सुनीता की बेटी प्रिया, 18 महीने, 7.2 किलो, height 74 cm, BCG और OPV हो गई है, Pentavalent बाकी है",
     "record": {"mother_name": "सुनीता", "child_name": "प्रिया", "age_months": 18, "weight_kg": 7.2,
                "height_cm": 74, "vaccines_done": ["BCG", "OPV"], "vaccines_pending": ["Pentavalent"],
                "nutrition_status": None}},
    {"transcript": "रेखा का बेटा आरव, 9 महीने, Measles बाकी है, BCG OPV Pentavalent सब हो गया",
     "record": {"mother_name": "रेखा", "child_name": "आरव", "age_months": 9, "weight_kg": None,
                "height_cm": None, "vaccines_done": ["BCG", "OPV", "Pentavalent"],
                "vaccines_pending": ["Measles"], "nutrition_status": None},
     "truth": {"weight_kg": 8.1}},
    {"transcript": "फ़ातिमा की बेटी ज़ोया, 2 साल, 72 किलो, 84 cm, Measles-1 हो गया, Vitamin A बाकी",
     "record": {"mother_name": "फ़ातिमा", "child_name": "ज़ोया", "age_months": 24, "weight_kg": 72,
                "height_cm": 84, "vaccines_done": ["Measles-1"], "vaccines_pending": ["Vitamin A"],
                "nutrition_status": None},
     "truth": {"weight_kg": 7.2}},
]
_mock_i = {"n": 0, "cur": MOCK_SAMPLES[0]}


def _mock_next():
    smp = MOCK_SAMPLES[_mock_i["n"] % len(MOCK_SAMPLES)]
    _mock_i["n"] += 1
    _mock_i["cur"] = smp
    return smp


def normalise(rec: dict) -> dict:
    """Force the LLM output into the schema; drop anything outside it."""
    out = {}
    for f in FIELDS:
        v = rec.get(f)
        if f in ("vaccines_done", "vaccines_pending"):
            v = [x for x in (v or []) if x in VACCINES]
        elif f == "age_months":
            v = int(v) if isinstance(v, (int, float)) else None
        elif f in ("weight_kg", "height_cm"):
            v = round(float(v), 1) if isinstance(v, (int, float)) else None
        elif f == "nutrition_status":
            v = v if v in ("Normal", "MAM", "SAM") else None
        else:
            v = v.strip() if isinstance(v, str) and v.strip() else None
        out[f] = v
    out["vaccines_pending"] = [x for x in out["vaccines_pending"] if x not in out["vaccines_done"]]
    return out


def validate(rec: dict) -> list:
    """Return a list of problems: [{'field', 'kind': 'missing'|'range', 'say'}]."""
    issues = []
    for f in REQUIRED:
        if rec.get(f) in (None, ""):
            issues.append({"field": f, "kind": "missing",
                           "say": f"{FIELD_HINDI[f]} नहीं मिला। कृपया सिर्फ़ {FIELD_HINDI[f]} बोलें।"})
    for f, (lo, hi) in RANGES.items():
        v = rec.get(f)
        if v is not None and not (lo <= v <= hi):
            issues.append({"field": f, "kind": "range",
                           "say": f"{FIELD_HINDI[f]} {_num(v)} सुना। क्या यह सही है? कृपया {FIELD_HINDI[f]} फिर से बोलें।"})
    return issues


def _num(v):
    return str(int(v)) if float(v).is_integer() else str(v)


def readback(rec: dict) -> str:
    """Build the Hindi sentence the phone speaks back."""
    parts = []
    if rec["mother_name"] and rec["child_name"]:
        parts.append(f"{rec['child_name']}, माँ {rec['mother_name']}")
    elif rec["child_name"]:
        parts.append(rec["child_name"])
    if rec["age_months"] is not None:
        parts.append(f"{rec['age_months']} महीने")
    if rec["weight_kg"] is not None:
        parts.append(f"{_num(rec['weight_kg'])} किलो")
    if rec["height_cm"] is not None:
        parts.append(f"{_num(rec['height_cm'])} सेंटीमीटर")
    s = ", ".join(parts) + "।"
    if rec["vaccines_done"]:
        s += f" {' और '.join(rec['vaccines_done'])} हो गई।"
    if rec["vaccines_pending"]:
        s += f" {' और '.join(rec['vaccines_pending'])} बाकी।"
    if rec["nutrition_status"]:
        s += f" पोषण स्थिति {rec['nutrition_status']}।"
    return s + " क्या यह सही है?"


# ----------------------------------------------------------------------------
# ENGINE: speech-to-text, extraction, text-to-speech (reusable for any problem)
# ----------------------------------------------------------------------------
async def stt(audio: bytes, filename: str, content_type: str) -> str:
    if MOCK:
        return _mock_next()["transcript"]
    data = {"model": STT_MODEL, "language_code": LANG, "mode": STT_MODE}
    if STT_MODEL.endswith("v4"):
        data["keyterms"] = json.dumps(KEYTERMS[:50], ensure_ascii=False)
    async with httpx.AsyncClient(timeout=60) as c:
        r = await c.post(STT_URL, headers={"api-subscription-key": SARVAM_KEY},
                         data=data, files={"file": (filename, audio, content_type)})
    if r.status_code != 200:
        raise HTTPException(502, f"Speech-to-text failed: {r.status_code} {r.text[:300]}")
    return (r.json().get("transcript") or "").strip()


async def extract(transcript: str) -> dict:
    if MOCK:
        return dict(_mock_i["cur"]["record"])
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
        raise HTTPException(502, f"Extraction failed: {r.status_code} {r.text[:300]}")
    text = r.json()["choices"][0]["message"].get("content") or ""
    m = re.search(r"\{.*\}", text, re.S)  # tolerate ```json fences or stray words
    try:
        return json.loads(m.group(0)) if m else {}
    except json.JSONDecodeError:
        return {}


async def tts(text: str) -> str:
    """Return base64 audio (wav) or '' — the read-back text is always shown, so audio is optional."""
    if MOCK:
        return ""
    body = {"text": text, "language_code": LANG, "speaker": TTS_SPEAKER, "model": TTS_MODEL,
            "output_audio_codec": "wav", "pace": 0.9}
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
def db():
    con = sqlite3.connect(DB_PATH)
    con.row_factory = sqlite3.Row
    con.execute("""CREATE TABLE IF NOT EXISTS visits (
        id TEXT PRIMARY KEY, created REAL, recorded_at REAL, status TEXT,
        transcript TEXT, record TEXT, audio_file TEXT)""")
    return con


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


def load(vid):
    con = db()
    row = con.execute("SELECT * FROM visits WHERE id=?", (vid,)).fetchone()
    con.close()
    if not row:
        raise HTTPException(404, "Visit not found")
    return row


async def respond(vid, transcript, rec):
    issues = validate(rec)
    say = issues[0]["say"] if issues else readback(rec)
    return {"id": vid, "transcript": transcript, "record": rec, "issues": issues,
            "say": say, "audio_b64": await tts(say), "mock": MOCK}


# ----------------------------------------------------------------------------
# API
# ----------------------------------------------------------------------------
app = FastAPI(title="Bol Didi")


@app.get("/api/health")
def health():
    return {"ok": True, "mock": MOCK, "stt_model": STT_MODEL, "llm_model": LLM_MODEL}


@app.post("/api/visits")
async def create_visit(file: UploadFile = File(...), recorded_at: float = Form(0)):
    """Step 2-4: a new voice note -> transcript -> record -> read-back."""
    audio = await file.read()
    vid = uuid.uuid4().hex[:12]
    ext = Path(file.filename or "clip.webm").suffix or ".webm"
    (AUDIO / f"{vid}{ext}").write_bytes(audio)
    transcript = await stt(audio, file.filename or "clip.webm", file.content_type or "audio/webm")
    if len(transcript.split()) < 3:
        say = "आपकी आवाज़ साफ़ नहीं आई, कृपया शांत जगह में फिर से बोलें।"
        return JSONResponse({"id": vid, "unclear": True, "transcript": transcript,
                             "say": say, "audio_b64": await tts(say)})
    rec = normalise(await extract(transcript))
    if not any(v for v in rec.values()):
        say = "कुछ समझ नहीं आया, कृपया फिर से बोलें।"
        return JSONResponse({"id": vid, "unclear": True, "transcript": transcript,
                             "say": say, "audio_b64": await tts(say)})
    save(vid, recorded_at=recorded_at or time.time(), status="draft",
         transcript=transcript, record=json.dumps(rec, ensure_ascii=False), audio_file=f"{vid}{ext}")
    return await respond(vid, transcript, rec)


@app.post("/api/visits/{vid}/field")
async def speak_field(vid: str, field: str = Form(...), file: UploadFile = File(...)):
    """Missing / out-of-range field: she speaks only that field, we merge it in."""
    if field not in FIELDS:
        raise HTTPException(400, "Unknown field")
    row = load(vid)
    rec = json.loads(row["record"])
    audio = await file.read()
    if MOCK:
        smp = next((m for m in MOCK_SAMPLES if m["transcript"] == row["transcript"].split(" | ")[0]), MOCK_SAMPLES[0])
        value = {**smp["record"], **smp.get("truth", {})}[field]
        clip = f"{value}"
        patch = {field: value}
    else:
        clip = await stt(audio, file.filename or "clip.webm", file.content_type or "audio/webm")
        # Give the extractor a hint of which field this short clip is about.
        patch = normalise(await extract(f"{FIELD_HINDI[field]}: {clip}"))
    if patch.get(field) not in (None, "", []):
        rec[field] = patch[field]
    transcript = f"{row['transcript']} | {clip}"
    save(vid, transcript=transcript, record=json.dumps(rec, ensure_ascii=False))
    return await respond(vid, transcript, rec)


@app.post("/api/visits/{vid}/confirm")
async def confirm(vid: str, payload: dict):
    """Step 5: 'Haan'. The body carries the record as shown on screen (after any keyboard edits)."""
    load(vid)
    rec = normalise(payload.get("record") or {})
    issues = [i for i in validate(rec) if i["kind"] == "missing"]
    if issues:
        raise HTTPException(422, issues[0]["say"])
    save(vid, status="confirmed", record=json.dumps(rec, ensure_ascii=False))
    return {"ok": True, "id": vid}


@app.delete("/api/visits/{vid}")
def discard(vid: str):
    con = db()
    con.execute("DELETE FROM visits WHERE id=? AND status='draft'", (vid,))
    con.commit()
    con.close()
    return {"ok": True}


def confirmed_rows():
    con = db()
    rows = con.execute("SELECT * FROM visits WHERE status='confirmed' ORDER BY recorded_at DESC").fetchall()
    con.close()
    return [{"id": r["id"], "recorded_at": r["recorded_at"], **json.loads(r["record"])} for r in rows]


@app.get("/api/visits")
def list_visits():
    return confirmed_rows()


@app.get("/api/export.csv")
def export_csv():
    buf = io.StringIO()
    w = csv.writer(buf)
    w.writerow(["date", *FIELDS])
    for r in confirmed_rows():
        w.writerow([time.strftime("%Y-%m-%d", time.localtime(r["recorded_at"])),
                    *[", ".join(r[f]) if isinstance(r[f], list) else ("" if r[f] is None else r[f]) for f in FIELDS]])
    return Response("﻿" + buf.getvalue(), media_type="text/csv",
                    headers={"Content-Disposition": "attachment; filename=boldidi_visits.csv"})


@app.get("/register", response_class=HTMLResponse)
def register(centre: str = "", worker: str = ""):
    """Printable monthly register. The browser's Print -> Save as PDF makes the PDF (no PDF library needed)."""
    e = html.escape
    rows = confirmed_rows()
    cell = lambda v: "" if v is None else e(", ".join(v) if isinstance(v, list) else str(v))
    body = "".join(
        f"<tr><td>{time.strftime('%d-%m-%Y', time.localtime(r['recorded_at']))}</td>"
        f"<td><b>{cell(r['child_name'])}</b></td><td>{cell(r['mother_name'])}</td><td>{cell(r['age_months'])}</td>"
        f"<td>{cell(r['weight_kg'])}</td><td>{cell(r['height_cm'])}</td><td>{cell(r['vaccines_done'])}</td>"
        f"<td><b>{cell(r['vaccines_pending'])}</b></td><td>{cell(r['nutrition_status'])}</td></tr>" for r in rows)
    return f"""<!doctype html><html lang="hi"><head><meta charset="utf-8"><title>मासिक रजिस्टर</title>
<link rel="stylesheet" href="https://fonts.googleapis.com/css2?family=Mukta:wght@400;700;800&display=swap">
<style>@page{{size:A4 landscape;margin:14mm}}body{{font-family:Mukta,sans-serif;color:#12211D;margin:24px}}
h1{{margin:0;font-size:26px}}.meta{{display:flex;gap:32px;margin:6px 0 14px;font-size:15px}}
table{{width:100%;border-collapse:collapse;font-size:14px}}th,td{{border:1px solid #12211D;padding:6px 8px;text-align:left}}
th{{background:#E3F1EC}}.sign{{display:flex;gap:80px;margin-top:56px}}.sign div{{flex:1;border-top:1.5px solid #12211D;padding-top:6px;font-weight:700}}
@media print{{button{{display:none}}}}</style></head><body>
<button onclick="print()" style="float:right;font:inherit;padding:8px 16px">PDF / प्रिंट</button>
<div style="color:#0B6B57;font-weight:700">बोल दीदी</div><h1>मासिक रजिस्टर · {time.strftime('%m-%Y')}</h1>
<div class="meta"><span>केंद्र: <b>{e(centre) or '________'}</b></span><span>कार्यकर्ता: <b>{e(worker) or '________'}</b></span><span>कुल विज़िट: <b>{len(rows)}</b></span></div>
<table><tr><th>तारीख</th><th>बच्चे का नाम</th><th>माँ का नाम</th><th>उम्र (महीने)</th><th>वज़न (किलो)</th><th>लंबाई (सेमी)</th><th>टीके लगे</th><th>टीके बाकी</th><th>पोषण स्थिति</th></tr>{body}</table>
<p style="font-size:13px;color:#4A5A55">हर लाइन कार्यकर्ता की आवाज़ से बनी है और उसने सुनकर “हाँ” कहा है। आवाज़ की रिकॉर्डिंग जाँच के लिए सेव है।</p>
<div class="sign"><div>कार्यकर्ता के हस्ताक्षर</div><div>पर्यवेक्षक के हस्ताक्षर और तारीख</div></div></body></html>"""


app.mount("/", StaticFiles(directory=BASE / "static", html=True), name="static")
