"""Multi-provider structured LLM helper (Gemini, OpenAI-compatible, Anthropic) with failover."""

import base64
import json
import logging
import re
import time
from collections import OrderedDict
from typing import Any

import httpx
from pydantic import BaseModel

from app.core.ai_override import AIProviderOverride, get_ai_override
from app.core.config import Settings

logger = logging.getLogger(__name__)

_MAX_CLIENT_CACHE = 32
_CLIENT_CACHE: OrderedDict[tuple[str, int], Any] = OrderedDict()
_UNAVAILABLE_UNTIL: dict[tuple[str, str], float] = {}
_UNAVAILABLE_COOLDOWN_SEC = 60.0
_JSON_FENCE_RE = re.compile(r"^```(?:json)?\s*|\s*```$", re.IGNORECASE)
_IMAGE_MIMES = frozenset({"image/png", "image/jpeg", "image/webp"})
_WHISPER_MODELS = {
    "openai": "whisper-1",
    "groq": "whisper-large-v3-turbo",
}


def get_genai_client(api_key: str, timeout_ms: int = 15_000) -> Any:
    """Return a bounded-LRU cached Gemini API client to keep TLS connections warm."""
    from google import genai
    from google.genai import types

    cache_key = (api_key, timeout_ms)
    client = _CLIENT_CACHE.get(cache_key)
    if client is not None:
        _CLIENT_CACHE.move_to_end(cache_key)
        return client
    client = genai.Client(
        api_key=api_key,
        http_options=types.HttpOptions(
            timeout=timeout_ms,
            retry_options=types.HttpRetryOptions(attempts=1),
        ),
    )
    _CLIENT_CACHE[cache_key] = client
    _CLIENT_CACHE.move_to_end(cache_key)
    while len(_CLIENT_CACHE) > _MAX_CLIENT_CACHE:
        _CLIENT_CACHE.popitem(last=False)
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


def _strip_json_fences(raw_text: str) -> str:
    cleaned = _JSON_FENCE_RE.sub("", raw_text.strip()).strip()
    if cleaned.startswith("{") or cleaned.startswith("["):
        return cleaned
    start = cleaned.find("{")
    end = cleaned.rfind("}")
    if start != -1 and end > start:
        return cleaned[start : end + 1]
    return cleaned


def _schema_instruction[SchemaT: BaseModel](response_schema: type[SchemaT]) -> str:
    schema_json = json.dumps(response_schema.model_json_schema())
    return (
        "Return ONLY valid JSON matching this JSON Schema (no markdown fences, no prose):\n"
        f"{schema_json}"
    )


async def _call_openai_compatible[SchemaT: BaseModel](
    *,
    override: AIProviderOverride,
    prompt: str,
    response_schema: type[SchemaT],
    temperature: float,
    image_bytes: bytes | None,
    image_mime_type: str,
) -> SchemaT | None:
    base_url = override.effective_base_url()
    if not base_url:
        return None
    model = override.effective_model()
    headers = {"Content-Type": "application/json"}
    if override.api_key:
        headers["Authorization"] = f"Bearer {override.api_key}"

    user_content: Any = prompt
    if image_bytes and image_mime_type in _IMAGE_MIMES:
        b64 = base64.b64encode(image_bytes).decode("ascii")
        user_content = [
            {"type": "text", "text": prompt},
            {
                "type": "image_url",
                "image_url": {"url": f"data:{image_mime_type};base64,{b64}"},
            },
        ]

    payload: dict[str, Any] = {
        "model": model,
        "temperature": temperature,
        "messages": [
            {"role": "system", "content": _schema_instruction(response_schema)},
            {"role": "user", "content": user_content},
        ],
        "response_format": {"type": "json_object"},
    }

    async with httpx.AsyncClient(timeout=20.0) as client:
        for attempt_json_mode in (True, False):
            try:
                body = dict(payload)
                if not attempt_json_mode:
                    body.pop("response_format", None)
                resp = await client.post(
                    f"{base_url}/chat/completions",
                    headers=headers,
                    json=body,
                )
                if attempt_json_mode and resp.status_code == 400:
                    continue
                if resp.status_code >= 400:
                    logger.warning(
                        "OpenAI-compatible call failed provider=%s model=%s status=%s",
                        override.provider,
                        model,
                        resp.status_code,
                    )
                    return None
                data = resp.json()
                text = str(data["choices"][0]["message"]["content"] or "")
                return response_schema.model_validate_json(_strip_json_fences(text))
            except Exception as exc:
                logger.warning(
                    "OpenAI-compatible error provider=%s model=%s (%s)",
                    override.provider,
                    model,
                    type(exc).__name__,
                )
                if not attempt_json_mode:
                    return None
    return None


async def _call_anthropic[SchemaT: BaseModel](
    *,
    override: AIProviderOverride,
    prompt: str,
    response_schema: type[SchemaT],
    temperature: float,
    image_bytes: bytes | None,
    image_mime_type: str,
) -> SchemaT | None:
    if not override.api_key:
        return None
    base_url = override.effective_base_url()
    model = override.effective_model()
    headers = {
        "Content-Type": "application/json",
        "x-api-key": override.api_key,
        "anthropic-version": "2023-06-01",
    }

    content: list[dict[str, Any]] = []
    if image_bytes and image_mime_type in _IMAGE_MIMES:
        b64 = base64.b64encode(image_bytes).decode("ascii")
        content.append(
            {
                "type": "image",
                "source": {
                    "type": "base64",
                    "media_type": image_mime_type,
                    "data": b64,
                },
            }
        )
    content.append({"type": "text", "text": prompt})

    payload: dict[str, Any] = {
        "model": model,
        "max_tokens": 2048,
        "temperature": temperature,
        "system": _schema_instruction(response_schema),
        "messages": [{"role": "user", "content": content}],
    }
    try:
        async with httpx.AsyncClient(timeout=20.0) as client:
            resp = await client.post(f"{base_url}/messages", headers=headers, json=payload)
            if resp.status_code >= 400:
                logger.warning(
                    "Anthropic call failed model=%s status=%s",
                    model,
                    resp.status_code,
                )
                return None
            data = resp.json()
            blocks = data.get("content") or []
            raw_text = "".join(
                str(b.get("text") or "") for b in blocks if isinstance(b, dict)
            )
            return response_schema.model_validate_json(_strip_json_fences(raw_text))
    except Exception as exc:
        logger.warning("Anthropic error model=%s (%s)", model, type(exc).__name__)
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
    """Call active BYOK provider or server Gemini with strict Pydantic JSON validation."""
    override = get_ai_override()
    if override is not None:
        if override.provider in ("openai", "groq", "openrouter", "custom"):
            return await _call_openai_compatible(
                override=override,
                prompt=prompt,
                response_schema=response_schema,
                temperature=temperature,
                image_bytes=image_bytes,
                image_mime_type=image_mime_type,
            )
        if override.provider == "anthropic":
            return await _call_anthropic(
                override=override,
                prompt=prompt,
                response_schema=response_schema,
                temperature=temperature,
                image_bytes=image_bytes,
                image_mime_type=image_mime_type,
            )

    api_key = (
        override.api_key
        if (override and override.provider == "gemini")
        else settings.gemini_api_key
    )
    if not api_key:
        return None

    from google.genai import types

    requested_primary = (
        override.effective_model(primary_model)
        if (override and override.provider == "gemini")
        else primary_model
    )
    candidates: list[str] = []
    fallback_pool = (
        () if (override and override.provider == "gemini") else settings.llm_fallback_models
    )
    for candidate in (requested_primary, *fallback_pool):
        clean = candidate.strip()
        if clean and clean not in candidates:
            candidates.append(clean)

    now = time.monotonic()
    active_candidates = [
        m for m in candidates if _UNAVAILABLE_UNTIL.get((api_key, m), 0.0) <= now
    ]
    if not active_candidates:
        active_candidates = candidates

    contents: Any = prompt
    if image_bytes:
        contents = [
            prompt,
            types.Part.from_bytes(data=image_bytes, mime_type=image_mime_type),
        ]

    client = _get_genai_client(api_key, timeout_ms=15_000)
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
                    _UNAVAILABLE_UNTIL[(api_key, model_name)] = (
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


async def _transcribe_whisper(
    *,
    override: AIProviderOverride,
    audio_bytes: bytes,
    mime_type: str,
    topic_hint: str,
) -> str | None:
    base_url = override.effective_base_url()
    whisper_model = _WHISPER_MODELS.get(override.provider)
    if not base_url or not whisper_model or not override.api_key:
        return None
    ext = "ogg" if "ogg" in mime_type else "webm"
    try:
        async with httpx.AsyncClient(timeout=20.0) as client:
            resp = await client.post(
                f"{base_url}/audio/transcriptions",
                headers={"Authorization": f"Bearer {override.api_key}"},
                data={
                    "model": whisper_model,
                    "language": "en",
                    "prompt": topic_hint or "computer science and software engineering",
                },
                files={"file": (f"speech.{ext}", audio_bytes, mime_type)},
            )
            if resp.status_code >= 400:
                logger.warning(
                    "Whisper STT failed provider=%s status=%s",
                    override.provider,
                    resp.status_code,
                )
                return None
            return str(resp.json().get("text") or "").strip()
    except Exception as exc:
        logger.warning("Whisper STT error provider=%s (%s)", override.provider, type(exc).__name__)
        return None


async def transcribe_audio_bytes(
    *,
    audio_bytes: bytes,
    mime_type: str,
    settings: Settings,
    topic_hint: str = "",
) -> str | None:
    """Transcribe a short recorded speech segment via active provider (Gemini or Whisper)."""
    if not audio_bytes:
        return None
    override = get_ai_override()
    if override is not None:
        if override.provider in _WHISPER_MODELS:
            return await _transcribe_whisper(
                override=override,
                audio_bytes=audio_bytes,
                mime_type=mime_type,
                topic_hint=topic_hint,
            )
        if override.provider != "gemini":
            return None

    active_key = (
        override.api_key
        if (override and override.provider == "gemini")
        else settings.gemini_api_key
    )
    if not active_key:
        return None
    prompt = (
        "Transcribe the human voice speech in this audio clip accurately and verbatim "
        "with proper punctuation and capitalization. "
        f"Domain context: {topic_hint or 'computer science and software engineering'}. "
        "Preserve exact technical terms, acronyms, and programming names. "
        "Do NOT guess or invent words during background noise or silence. "
        "If there is no clear human speech, set spoken_text to ''."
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
