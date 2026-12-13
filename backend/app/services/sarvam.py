"""ENGINE: speech-to-text, extraction, text-to-speech with Sarvam (reusable for any voice form)."""
import json
import re

import httpx
from fastapi import HTTPException

from ..core.config import (
    DEFAULT_LANG, LANGS, LLM_KEY, LLM_MODEL, LLM_URL, MOCK, SARVAM_KEY, STT_MODE, STT_MODEL, STT_URL,
    TTS_MODEL, TTS_SPEAKER, TTS_URL,
)
from .domain import EXTRACT_PROMPT, KEYTERMS


async def stt(audio: bytes, filename: str, content_type: str, lang: str) -> str:
    data = {"model": STT_MODEL, "language_code": LANGS.get(lang, LANGS[DEFAULT_LANG])["bcp"],
            "mode": "transcribe" if lang == "en" else STT_MODE}
    if STT_MODEL.endswith("v4"):
        data["keyterms"] = json.dumps(KEYTERMS[:50], ensure_ascii=False)
    send_type = content_type.split(";")[0].strip() if content_type else "audio/webm"
    try:
        async with httpx.AsyncClient(timeout=60) as c:
            r = await c.post(STT_URL, headers={"api-subscription-key": SARVAM_KEY},
                             data=data, files={"file": (filename, audio, send_type)})
    except httpx.HTTPError as e:  # timeout or no connection: same answer as an error status
        print(f"Speech-to-text failed: {type(e).__name__}", flush=True)
        raise HTTPException(502, "sttFailed")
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
    try:
        async with httpx.AsyncClient(timeout=60) as c:
            r = await c.post(LLM_URL, json=body, headers=headers)
            if r.status_code in (400, 422):  # a provider without JSON mode: retry without it
                body.pop("response_format")
                r = await c.post(LLM_URL, json=body, headers=headers)
    except httpx.HTTPError as e:  # timeout or no connection: same answer as an error status
        print(f"Extraction failed: {type(e).__name__}", flush=True)
        raise HTTPException(502, "extractFailed")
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
