"""Shared structured Gemini helper with multimodal vision, failover, and logging."""

import base64
import logging
import time
from typing import Any

from pydantic import BaseModel

from app.core.config import Settings

logger = logging.getLogger(__name__)

_CLIENT_CACHE: dict[tuple[str, int], Any] = {}
_UNAVAILABLE_UNTIL: dict[tuple[str, str], float] = {}
_UNAVAILABLE_COOLDOWN_SEC = 60.0


def get_genai_client(api_key: str, timeout_ms: int = 15_000) -> Any:
    """Return a cached Gemini API client to keep TLS/HTTP connections warm."""
    from google import genai
    from google.genai import types

    cache_key = (api_key, timeout_ms)
    client = _CLIENT_CACHE.get(cache_key)
    if client is None:
        client = genai.Client(
            api_key=api_key,
            http_options=types.HttpOptions(
                timeout=timeout_ms,
                retry_options=types.HttpRetryOptions(attempts=1),
            ),
        )
        _CLIENT_CACHE[cache_key] = client
    return client


def _get_genai_client(api_key: str, timeout_ms: int = 15_000) -> Any:
    return get_genai_client(api_key, timeout_ms)


def decode_image_data_url(raw_value: str | None) -> bytes | None:
    """Safely decode raw base64 or data:image/...;base64 payloads."""
    if not raw_value:
        return None
    clean = raw_value.strip()
    if "," in clean and clean.startswith("data:"):
        clean = clean.split(",", 1)[1]
    try:
        decoded = base64.b64decode(clean, validate=True)
        return decoded if decoded else None
    except Exception:
        return None


async def generate_structured_json[SchemaT: BaseModel](
    *,
    prompt: str,
    response_schema: type[SchemaT],
    primary_model: str,
    settings: Settings,
    temperature: float = 0.2,
    image_bytes: bytes | None = None,
    image_mime_type: str = "image/png",
    thinking_minimal: bool = True,
) -> SchemaT | None:
    """Call Gemini with strict JSON schema output and model failover; returns None offline."""
    if not settings.gemini_api_key:
        return None

    from google.genai import types

    candidates: list[str] = []
    for candidate in (primary_model, *settings.llm_fallback_models):
        clean = candidate.strip()
        if clean and clean not in candidates:
            candidates.append(clean)

    now = time.monotonic()
    active_candidates = [
        m for m in candidates if _UNAVAILABLE_UNTIL.get((settings.gemini_api_key, m), 0.0) <= now
    ]
    if not active_candidates:
        active_candidates = candidates

    contents: Any = prompt
    if image_bytes:
        contents = [
            prompt,
            types.Part.from_bytes(data=image_bytes, mime_type=image_mime_type),
        ]

    client = _get_genai_client(settings.gemini_api_key, timeout_ms=15_000)
    thinking_cfg = (
        types.ThinkingConfig(thinking_level=types.ThinkingLevel.MINIMAL)
        if thinking_minimal and hasattr(types, "ThinkingConfig") and hasattr(types, "ThinkingLevel")
        else None
    )

    for model_name in active_candidates:
        for use_thinking in (True, False) if thinking_cfg is not None else (False,):
            try:
                config = types.GenerateContentConfig(
                    response_mime_type="application/json",
                    response_schema=response_schema,
                    temperature=temperature,
                    thinking_config=thinking_cfg if use_thinking else None,
                )
                response = await client.aio.models.generate_content(
                    model=model_name,
                    contents=contents,
                    config=config,
                )
                if response.text:
                    return response_schema.model_validate_json(response.text)
                break
            except Exception as exc:
                err_str = str(exc)
                if use_thinking and ("400" in err_str or "INVALID_ARGUMENT" in err_str):
                    continue
                if any(tok in err_str for tok in ("429", "RESOURCE_EXHAUSTED", "404", "NOT_FOUND")):
                    _UNAVAILABLE_UNTIL[(settings.gemini_api_key, model_name)] = (
                        time.monotonic() + _UNAVAILABLE_COOLDOWN_SEC
                    )
                logger.warning(
                    "Gemini structured generation failed for model=%s (%s): %s",
                    model_name,
                    type(exc).__name__,
                    err_str[:220],
                )
                break
    return None


class _AudioTranscript(BaseModel):
    spoken_text: str


async def transcribe_audio_bytes(
    *,
    audio_bytes: bytes,
    mime_type: str,
    settings: Settings,
    topic_hint: str = "",
) -> str | None:
    """Transcribe a short recorded speech segment via Gemini audio input."""
    if not settings.gemini_api_key or not audio_bytes:
        return None
    prompt = (
        "Transcribe the human voice speech in this audio clip accurately and verbatim. "
        f"Technical lecture context: {topic_hint or 'computer science'}. "
        "If the clip is only silence or background noise with no clear spoken words, "
        "set spoken_text to ''."
    )
    parsed = await generate_structured_json(
        prompt=prompt,
        response_schema=_AudioTranscript,
        primary_model=settings.llm_fast_model,
        settings=settings,
        temperature=0.0,
        image_bytes=audio_bytes,
        image_mime_type=mime_type,
        thinking_minimal=True,
    )
    if parsed is None:
        return None
    clean = parsed.spoken_text.strip()
    if clean.lower() in {"", "[silence]", "(silence)", "silence", "none", "n/a"}:
        return ""
    return clean
