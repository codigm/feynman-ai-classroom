"""AI provider configuration test endpoint (supports BYOK header validation)."""

import time
from typing import Any

from fastapi import APIRouter, Depends
from pydantic import BaseModel

from app.core.ai_override import get_ai_override
from app.core.config import Settings, get_settings
from app.core.llm import generate_structured_json

router = APIRouter(prefix="/api/v1/ai", tags=["ai"])


class _PingSchema(BaseModel):
    ok: bool
    reply: str


@router.post("/test")
async def test_ai_provider_connection(
    settings: Settings = Depends(get_settings),  # noqa: B008
) -> dict[str, Any]:
    """Ping the caller's selected AI provider/model (or server default) without logging keys."""
    override = get_ai_override()
    provider = (
        override.provider if override else ("gemini" if settings.gemini_api_key else "offline")
    )
    model = (
        override.effective_model(settings.llm_fast_model)
        if override
        else settings.llm_fast_model
    )

    if override is None and not settings.gemini_api_key:
        return {
            "ok": False,
            "provider": "offline",
            "model": model,
            "latency_ms": 0,
            "error": "No server GEMINI_API_KEY configured. Add your own key above.",
        }

    started = time.perf_counter()
    parsed = await generate_structured_json(
        prompt="Respond with JSON {\"ok\": true, \"reply\": \"pong\"}.",
        response_schema=_PingSchema,
        primary_model=model,
        settings=settings,
        temperature=0.0,
        thinking_minimal=True,
    )
    latency_ms = int((time.perf_counter() - started) * 1000)

    if parsed is None:
        return {
            "ok": False,
            "provider": provider,
            "model": model,
            "latency_ms": latency_ms,
            "error": (
                "Provider call failed or returned invalid JSON. "
                "Verify API key, model name, and base URL."
            ),
        }

    return {
        "ok": True,
        "provider": provider,
        "model": model,
        "latency_ms": latency_ms,
        "reply": parsed.reply,
    }
