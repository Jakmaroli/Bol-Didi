"""Sarvam AI integration: speech-to-text, LLM extraction, text-to-speech."""
import json
import re
import httpx
from fastapi import HTTPException
from app.core.config import (
    SARVAM_KEY, MOCK, STT_URL, STT_MODEL, STT_MODE, KEYTERMS,
    LLM_URL, LLM_KEY, LLM_MODEL, TTS_URL, TTS_MODEL, TTS_SPEAKER,
    DEFAULT_LANG
)
from app.services.domain import L, LANGS, EXTRACT_PROMPT


async def stt(audio: bytes, filename: str, content_type: str, lang: str) -> str:
    """Speech-to-text using Sarvam API."""
    data = {
        "model": STT_MODEL,
        "language_code": LANGS.get(lang, LANGS[DEFAULT_LANG])["bcp"],
        "mode": "transcribe" if lang == "en" else STT_MODE
    }
    if STT_MODEL.endswith("v4"):
        data["keyterms"] = json.dumps(KEYTERMS[:50], ensure_ascii=False)

    send_type = content_type.split(";")[0].strip() if content_type else "audio/webm"
    async with httpx.AsyncClient(timeout=60) as c:
        r = await c.post(
            STT_URL,
            headers={"api-subscription-key": SARVAM_KEY},
            data=data,
            files={"file": (filename, audio, send_type)}
        )
    if r.status_code != 200:
        print(f"Speech-to-text failed: {r.status_code} {r.text[:300]}", flush=True)
        raise HTTPException(502, "sttFailed")
    return (r.json().get("transcript") or "").strip()


async def extract(transcript: str) -> dict:
    """Extract structured data from transcript using LLM."""
    body = {
        "model": LLM_MODEL,
        "temperature": 0,
        "max_tokens": 600,
        "response_format": {"type": "json_object"},
        "messages": [
            {"role": "system", "content": EXTRACT_PROMPT},
            {"role": "user", "content": transcript}
        ]
    }
    headers = {"Authorization": f"Bearer {LLM_KEY}", "api-subscription-key": LLM_KEY}

    async with httpx.AsyncClient(timeout=60) as c:
        r = await c.post(LLM_URL, json=body, headers=headers)
        if r.status_code in (400, 422):
            body.pop("response_format")
            r = await c.post(LLM_URL, json=body, headers=headers)

    if r.status_code != 200:
        print(f"Extraction failed: {r.status_code} {r.text[:300]}", flush=True)
        raise HTTPException(502, "extractFailed")

    text = r.json()["choices"][0]["message"].get("content") or ""
    m = re.search(r"\{.*\}", text, re.S)
    try:
        return json.loads(m.group(0)) if m else {}
    except json.JSONDecodeError:
        return {}


async def tts(text: str, lang: str) -> str:
    """Text-to-speech using Sarvam API. Returns base64 wav or empty string."""
    if MOCK:
        return ""

    body = {
        "text": text,
        "language_code": LANGS.get(lang, LANGS[DEFAULT_LANG])["bcp"],
        "speaker": TTS_SPEAKER,
        "model": TTS_MODEL,
        "output_audio_codec": "wav",
        "pace": 0.9
    }
    try:
        async with httpx.AsyncClient(timeout=60) as c:
            r = await c.post(TTS_URL, json=body, headers={"api-subscription-key": SARVAM_KEY})
        if r.status_code == 200:
            return (r.json().get("audios") or [""])[0]
    except httpx.HTTPError:
        pass
    return ""
