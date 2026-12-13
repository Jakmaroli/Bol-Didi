"""stt(), extract() and tts() against a mocked Sarvam API (no network), and the real (non-demo)
recording pipeline through POST /api/visits. Timeouts are tested as they behave today: tts()
falls back to the phone's voice, while stt() and extract() let the timeout through (a 500)."""
import asyncio
import json
from types import SimpleNamespace

import httpx
import pytest
from conftest import clip
from fastapi import HTTPException
from fastapi.testclient import TestClient

from backend import server
from backend.app.core import config
from backend.app.routers import visits as visits_router
from backend.app.services import sarvam

RECORD = {"mother_name": "सुनीता", "child_name": "प्रिया", "age_months": 18, "weight_kg": 7.2, "height_cm": None,
          "vaccines_done": ["BCG"], "vaccines_pending": ["Pentavalent"], "nutrition_status": None}


class FakeSarvam:
    """Answers STT, LLM and TTS calls; each can be set to a status code or 'timeout'."""

    def __init__(self, stt=200, llm=200, tts=200, transcript="सुनीता की बेटी प्रिया 18 महीने 7.2 किलो BCG हो गई",
                 llm_text=None):
        self.mode = {config.STT_URL: stt, config.LLM_URL: llm, config.TTS_URL: tts}
        self.transcript = transcript
        self.llm_text = llm_text if llm_text is not None else json.dumps(RECORD, ensure_ascii=False)
        self.calls = []

    def handler(self, request: httpx.Request) -> httpx.Response:
        url = str(request.url)
        self.calls.append(request)
        mode = self.mode[url]
        if mode == "timeout":
            raise httpx.ReadTimeout("timed out", request=request)
        if isinstance(mode, list):          # a sequence of statuses, one per call
            mode = mode.pop(0)
        if mode != 200:
            return httpx.Response(mode, json={"error": {"message": f"status {mode}"}})
        if url == config.STT_URL:
            return httpx.Response(200, json={"transcript": f"  {self.transcript}  "})
        if url == config.LLM_URL:
            return httpx.Response(200, json={"choices": [{"message": {"content": self.llm_text}}]})
        return httpx.Response(200, json={"audios": ["UklGRg=="]})


@pytest.fixture
def fake(monkeypatch):
    """Route sarvam's HTTP calls to a FakeSarvam; returns a function that installs one."""
    def install(**kw):
        f = FakeSarvam(**kw)
        client = lambda **args: httpx.AsyncClient(transport=httpx.MockTransport(f.handler), **args)  # noqa: E731
        monkeypatch.setattr(sarvam, "httpx", SimpleNamespace(AsyncClient=client, HTTPError=httpx.HTTPError))
        return f
    return install


def run(coro):
    return asyncio.run(coro)


# ---- stt -------------------------------------------------------------------------------------
def test_stt_success_sends_plain_audio_type(fake):
    f = fake()
    assert run(sarvam.stt(b"abc", "clip.webm", "audio/webm;codecs=opus", "hi")).startswith("सुनीता")
    body = f.calls[0].content
    assert b'filename="clip.webm"' in body and b"Content-Type: audio/webm\r\n" in body  # ;codecs=opus stripped
    assert f.calls[0].headers["api-subscription-key"] == config.SARVAM_KEY


@pytest.mark.parametrize("status", [400, 503])
def test_stt_error_is_502_sttFailed(fake, status):
    fake(stt=status)
    with pytest.raises(HTTPException) as e:
        run(sarvam.stt(b"abc", "clip.webm", "audio/webm", "hi"))
    assert (e.value.status_code, e.value.detail) == (502, "sttFailed")


def test_stt_timeout_is_not_caught(fake):
    fake(stt="timeout")
    with pytest.raises(httpx.TimeoutException):
        run(sarvam.stt(b"abc", "clip.webm", "audio/webm", "hi"))


# ---- extract ---------------------------------------------------------------------------------
def test_extract_success_tolerates_code_fences(fake):
    fake(llm_text="```json\n" + json.dumps(RECORD) + "\n```")
    assert run(sarvam.extract("...")) == RECORD


def test_extract_retries_without_json_mode_on_400(fake):
    f = fake(llm=[400, 200])
    assert run(sarvam.extract("...")) == RECORD
    first, second = (json.loads(c.content) for c in f.calls)
    assert "response_format" in first and "response_format" not in second


@pytest.mark.parametrize("status", [401, 500])
def test_extract_error_is_502_extractFailed(fake, status):
    fake(llm=status)
    with pytest.raises(HTTPException) as e:
        run(sarvam.extract("..."))
    assert (e.value.status_code, e.value.detail) == (502, "extractFailed")


def test_extract_timeout_is_not_caught(fake):
    fake(llm="timeout")
    with pytest.raises(httpx.TimeoutException):
        run(sarvam.extract("..."))


# ---- tts -------------------------------------------------------------------------------------
def test_tts_in_demo_mode_makes_no_call(fake):
    f = fake()
    assert run(sarvam.tts("नमस्ते", "hi")) == "" and f.calls == []


def test_tts_success_returns_audio(fake, monkeypatch):
    monkeypatch.setattr(sarvam, "MOCK", False)
    fake()
    assert run(sarvam.tts("नमस्ते", "hi")) == "UklGRg=="


@pytest.mark.parametrize("mode", [400, 500, "timeout"])
def test_tts_failure_falls_back_to_phone_voice(fake, monkeypatch, mode):
    monkeypatch.setattr(sarvam, "MOCK", False)
    fake(tts=mode)
    assert run(sarvam.tts("नमस्ते", "hi")) == ""


# ---- the real pipeline through POST /api/visits ----------------------------------------------
@pytest.fixture
def real(monkeypatch, login):
    monkeypatch.setattr(visits_router, "MOCK", False)
    monkeypatch.setattr(sarvam, "MOCK", False)
    return login("worker-hi")


def test_real_pipeline_records_a_visit(fake, real):
    f = fake()
    r = real.post("/api/visits", files=clip(ctype="audio/webm;codecs=opus"))
    assert r.status_code == 200
    body = r.json()
    assert body["record"]["child_name"] == "प्रिया" and body["record"]["weight_kg"] == 7.2
    assert body["audio_b64"] == "UklGRg==" and body["mock"] is False
    assert [str(c.url) for c in f.calls] == [config.STT_URL, config.LLM_URL, config.TTS_URL]


def test_real_pipeline_short_transcript_asks_again(fake, real):
    fake(transcript="हाँ")
    body = real.post("/api/visits", files=clip()).json()
    assert body["unclear"] is True


def test_real_pipeline_stt_error_is_502(fake, real):
    fake(stt=400)
    r = real.post("/api/visits", files=clip())
    assert (r.status_code, r.json()) == (502, {"detail": "sttFailed"})


def test_real_pipeline_stt_timeout_is_500(fake, monkeypatch, login):
    monkeypatch.setattr(visits_router, "MOCK", False)
    fake(stt="timeout")
    c = TestClient(server.app, raise_server_exceptions=False)
    assert c.post("/api/demo-login", json={"who": "worker-hi"}).status_code == 200
    assert c.post("/api/visits", files=clip()).status_code == 500
