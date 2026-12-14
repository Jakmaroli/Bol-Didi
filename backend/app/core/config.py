"""Settings from the environment / .env, file locations, and the shared i18n text."""
import json
import os
from pathlib import Path

BASE = Path(__file__).resolve().parents[3]
STATIC = BASE / "frontend"


def _load_env():
    # .env lives at the repo root (next to .env.example), not inside backend/.
    for env in (BASE / ".env", Path(__file__).resolve().parents[2] / ".env"):
        if env.exists():
            for line in env.read_text().splitlines():
                if "=" in line and not line.strip().startswith("#"):
                    k, v = line.split("=", 1)
                    os.environ.setdefault(k.strip(), v.strip())
            return


_load_env()

DATA = Path(os.getenv("DATA_DIR") or BASE / "data")
AUDIO = DATA / "audio"
AUDIO.mkdir(parents=True, exist_ok=True)
DB_PATH = DATA / "boldidi.sqlite3"

SARVAM_KEY = os.getenv("SARVAM_API_KEY", "")
MOCK = not SARVAM_KEY
SUPERVISOR_CODE = os.getenv("SUPERVISOR_CODE", "")
SEED_DEMO = os.getenv("SEED_DEMO", "1") != "0"   # demo accounts + one-tap demo login
DEFAULT_LANG = os.getenv("DEFAULT_LANG", "hi")

# Checked against docs.sarvam.ai on 27 Nov 2026.
# Speech-to-text: saaras:v4, "codemix" mode (Indic script + English terms in Latin),
# "keyterms" = JSON list of up to 50 domain words (v4 only). REST handles clips under 30 s.
STT_URL = os.getenv("STT_URL", "https://api.sarvam.ai/speech-to-text")
STT_MODEL = os.getenv("STT_MODEL", "saaras:v4")
STT_MODE = os.getenv("STT_MODE", "codemix")
# Text-to-speech: bulbul:v3; the language field is "language_code"; speaker must exist for the model.
TTS_URL = os.getenv("TTS_URL", "https://api.sarvam.ai/text-to-speech")
TTS_MODEL = os.getenv("TTS_MODEL", "bulbul:v3")
TTS_SPEAKER = os.getenv("TTS_SPEAKER", "ritu")

# Any OpenAI-compatible chat endpoint. Default: Sarvam's own, so one key runs everything.
LLM_URL = os.getenv("LLM_URL", "https://api.sarvam.ai/v1/chat/completions")
LLM_KEY = os.getenv("LLM_API_KEY", SARVAM_KEY)
LLM_MODEL = os.getenv("LLM_MODEL", "sarvam-105b-conversations")

I18N = json.loads((STATIC / "i18n.json").read_text(encoding="utf-8"))
LANGS = {l["code"]: l for l in I18N["langs"]}


def deployed_commit() -> str:
    """The first 7 characters of the commit Render deployed (it sets RENDER_GIT_COMMIT), or "local"."""
    return (os.getenv("RENDER_GIT_COMMIT") or "")[:7] or "local"


def L(lang):
    return I18N.get(lang) or I18N[DEFAULT_LANG]


# Turso (hosted libSQL) when both are set; a local SQLite file otherwise.
TURSO_URL   = os.getenv("TURSO_DATABASE_URL", "")
TURSO_TOKEN = os.getenv("TURSO_AUTH_TOKEN", "")
_USE_TURSO  = bool(TURSO_URL and TURSO_TOKEN)
