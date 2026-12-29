"""Sliding-window in-memory rate limiter protecting expensive AI & upload routes."""

import math
import time
from collections import deque
from dataclasses import dataclass

from fastapi import Request
from fastapi.responses import JSONResponse

from app.core.config import Settings


@dataclass(frozen=True, slots=True)
class RateLimitRule:
    bucket: str
    limit_server_key: int
    limit_byok: int
    window_seconds: float = 60.0


_RULES: tuple[tuple[str, RateLimitRule], ...] = (
    ("/api/v1/ai/test", RateLimitRule("ai_test", 15, 30, 60.0)),
    ("/voice/speak", RateLimitRule("tts", 40, 60, 60.0)),
    ("/voice/transcribe", RateLimitRule("stt", 30, 90, 60.0)),
    ("/interview/turn", RateLimitRule("interview", 30, 90, 60.0)),
    ("/agents/evaluate", RateLimitRule("agents", 30, 90, 60.0)),
    ("/context/", RateLimitRule("context", 20, 40, 60.0)),
    ("/evaluate", RateLimitRule("evaluate", 10, 30, 60.0)),
)


def match_rate_limit_rule(method: str, path: str) -> RateLimitRule | None:
    """Return the strictest matching rate limit rule for a mutating request path."""
    if method.upper() != "POST":
        return None
    if path == "/api/v1/sessions":
        return RateLimitRule("session_create", 15, 30, 60.0)
    for fragment, rule in _RULES:
        if fragment in path:
            return rule
    return None


def _client_key(request: Request) -> str:
    forwarded = request.headers.get("x-forwarded-for", "").split(",")[0].strip()
    if forwarded:
        return forwarded
    auth = request.headers.get("authorization", "")
    if auth.lower().startswith("bearer ") and len(auth) > 24:
        return f"tok:{auth[-16:]}"
    dev_uid = request.headers.get("x-dev-user-id", "").strip()
    if dev_uid:
        return f"dev:{dev_uid}"
    return request.client.host if request.client else "unknown"


class SlidingWindowRateLimiter:
    """Bounded in-memory sliding-window rate limiter (single-process MVP)."""

    def __init__(self, max_keys: int = 2048) -> None:
        self._max_keys = max(64, max_keys)
        self._hits: dict[str, deque[float]] = {}

    def check(self, key: str, limit: int, window_seconds: float) -> tuple[bool, int]:
        """Record a hit if within limit; returns (allowed, retry_after_seconds)."""
        now = time.monotonic()
        cutoff = now - window_seconds
        dq = self._hits.get(key)
        if dq is None:
            if len(self._hits) >= self._max_keys:
                oldest_key = next(iter(self._hits))
                self._hits.pop(oldest_key, None)
            dq = deque()
            self._hits[key] = dq

        while dq and dq[0] <= cutoff:
            dq.popleft()

        if len(dq) >= limit:
            retry_after = max(1, math.ceil(window_seconds - (now - dq[0])))
            return False, retry_after

        dq.append(now)
        return True, 0


def enforce_rate_limit(
    request: Request,
    settings: Settings,
    limiter: SlidingWindowRateLimiter,
) -> JSONResponse | None:
    """Check rate limit for incoming HTTP request; return 429 JSONResponse if blocked."""
    if not settings.rate_limit_enabled:
        return None
    rule = match_rate_limit_rule(request.method, request.url.path)
    if rule is None:
        return None

    has_byok_key = bool(request.headers.get("x-ai-api-key", "").strip())
    limit = rule.limit_byok if has_byok_key else rule.limit_server_key
    key = f"{rule.bucket}:{_client_key(request)}"
    allowed, retry_after = limiter.check(key, limit=limit, window_seconds=rule.window_seconds)
    if allowed:
        return None
    return JSONResponse(
        status_code=429,
        content={
            "detail": (
                f"Rate limit reached ({limit}/min). Wait {retry_after}s "
                "or add your own API key in AI Settings."
            )
        },
        headers={"Retry-After": str(retry_after)},
    )
