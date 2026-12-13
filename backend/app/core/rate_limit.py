"""In-memory rate limits per key (IP or user), and the client IP behind a proxy."""
import time

from fastapi import HTTPException, Request

# In-memory rate limits: {bucket_key: [timestamp, ...]}
_rl: dict = {}

def _rl_check(key: str, limit: int, window: int):
    now = time.time()
    times = [t for t in _rl.get(key, []) if now - t < window]
    if len(times) >= limit:
        raise HTTPException(429, "slowDown")
    times.append(now)
    _rl[key] = times

def _ip(request: Request) -> str:
    parts = [p.strip() for p in request.headers.get("x-forwarded-for", "").split(",") if p.strip()]
    return parts[-1] if parts else (request.client.host if request.client else None) or "unknown"
