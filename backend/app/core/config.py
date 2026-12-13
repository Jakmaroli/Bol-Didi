"""Application configuration from environment variables."""
import os
from pathlib import Path

BASE = Path(__file__).parent.parent.parent.parent
STATIC = BASE / "frontend"
DATA = BASE / "data"
AUDIO = DATA / "audio"
AUDIO.mkdir(parents=True, exist_ok=True)
DB_PATH = DATA / "boldidi.sqlite3"


def _load_env():
    """Load .env file from repo root."""
    for env in (BASE / ".env", Path(__file__).parent.parent.parent / ".env"):
        if env.exists():
            for line in env.read_text().splitlines():
                if "=" in line and not line.strip().startswith("#"):
                    k, v = line.split("=", 1)
                    os.environ.setdefault(k.strip(), v.strip())
            return


_load_env()

# Sarvam API credentials
SARVAM_KEY = os.getenv("SARVAM_API_KEY", "")
MOCK = not SARVAM_KEY
SUPERVISOR_CODE = os.getenv("SUPERVISOR_CODE", "")
SEED_DEMO = os.getenv("SEED_DEMO", "1") != "0"
DEFAULT_LANG = os.getenv("DEFAULT_LANG", "hi")

# Speech-to-text settings
STT_URL = os.getenv("STT_URL", "https://api.sarvam.ai/speech-to-text")
STT_MODEL = os.getenv("STT_MODEL", "saaras:v4")
STT_MODE = os.getenv("STT_MODE", "codemix")

# Text-to-speech settings
TTS_URL = os.getenv("TTS_URL", "https://api.sarvam.ai/text-to-speech")
TTS_MODEL = os.getenv("TTS_MODEL", "bulbul:v3")
TTS_SPEAKER = os.getenv("TTS_SPEAKER", "ritu")

# LLM settings (OpenAI-compatible endpoint)
LLM_URL = os.getenv("LLM_URL", "https://api.sarvam.ai/v1/chat/completions")
LLM_KEY = os.getenv("LLM_API_KEY", SARVAM_KEY)
LLM_MODEL = os.getenv("LLM_MODEL", "sarvam-105b-conversations")

# Turso database settings
TURSO_DATABASE_URL = os.getenv("TURSO_DATABASE_URL", "")
TURSO_AUTH_TOKEN = os.getenv("TURSO_AUTH_TOKEN", "")
_USE_TURSO = bool(TURSO_DATABASE_URL and TURSO_AUTH_TOKEN)
