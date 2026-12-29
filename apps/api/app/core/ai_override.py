"""Per-request BYOK (Bring Your Own AI) override context and SSRF-safe header parsing."""

from collections.abc import Mapping
from contextvars import ContextVar, Token
from dataclasses import dataclass
from typing import Literal

from app.core.config import Settings
from app.services.url_ingest import validate_public_http_url

AIProviderName = Literal[
    "default",
    "gemini",
    "openai",
    "groq",
    "openrouter",
    "anthropic",
    "custom",
]

VALID_PROVIDERS: frozenset[str] = frozenset(
    {"default", "gemini", "openai", "groq", "openrouter", "anthropic", "custom"}
)

DEFAULT_BASE_URLS: dict[str, str] = {
    "openai": "https://api.openai.com/v1",
    "groq": "https://api.groq.com/openai/v1",
    "openrouter": "https://openrouter.ai/api/v1",
    "anthropic": "https://api.anthropic.com/v1",
}

DEFAULT_MODELS: dict[str, str] = {
    "gemini": "gemini-3.5-flash-lite",
    "openai": "gpt-4o-mini",
    "groq": "llama-3.3-70b-versatile",
    "openrouter": "google/gemini-2.0-flash-001",
    "anthropic": "claude-3-5-haiku-latest",
    "custom": "llama3.2",
}


@dataclass(frozen=True, slots=True)
class AIProviderOverride:
    """Ephemeral per-request AI provider override (never persisted or logged)."""

    provider: AIProviderName
    api_key: str
    model: str
    base_url: str = ""

    def effective_base_url(self) -> str:
        raw = self.base_url.strip().rstrip("/")
        if raw:
            return raw
        return DEFAULT_BASE_URLS.get(self.provider, "")

    def effective_model(self, fallback_model: str = "") -> str:
        if self.model.strip():
            return self.model.strip()
        return DEFAULT_MODELS.get(self.provider, fallback_model or "gpt-4o-mini")


_CURRENT_AI_OVERRIDE: ContextVar[AIProviderOverride | None] = ContextVar(
    "current_ai_override", default=None
)


def get_ai_override() -> AIProviderOverride | None:
    """Return the active per-request AI provider override, if any."""
    return _CURRENT_AI_OVERRIDE.get()


def has_active_ai(settings: Settings) -> bool:
    """Return True when a BYOK override or server Gemini key is active."""
    return get_ai_override() is not None or bool(settings.gemini_api_key)


def set_ai_override(override: AIProviderOverride | None) -> Token[AIProviderOverride | None]:
    """Activate an ephemeral AI override for the current async task."""
    return _CURRENT_AI_OVERRIDE.set(override)


def reset_ai_override(token: Token[AIProviderOverride | None]) -> None:
    """Restore previous AI override context cleanly."""
    _CURRENT_AI_OVERRIDE.reset(token)


def build_ai_override(
    *,
    provider_raw: str,
    api_key_raw: str,
    model_raw: str,
    base_url_raw: str,
    settings: Settings,
) -> AIProviderOverride | None:
    """Validate and build an AIProviderOverride from headers or WS configure frame."""
    provider = provider_raw.strip().lower()
    if not provider or provider == "default":
        return None
    if provider not in VALID_PROVIDERS:
        raise ValueError(f"Unsupported AI provider '{provider}'.")

    api_key = api_key_raw.strip()[:512]
    model = model_raw.strip()[:160]
    base_url = base_url_raw.strip().rstrip("/")[:500]

    # Non-custom providers require an API key; custom may point to local keyless Ollama in dev
    if provider != "custom" and not api_key:
        return None

    if provider == "custom":
        if not base_url:
            raise ValueError("Custom OpenAI-compatible provider requires a Base URL.")
        if not base_url.startswith(("http://", "https://")):
            raise ValueError("Custom Base URL must start with http:// or https://.")
        if settings.app_env.lower() == "production":
            validate_public_http_url(base_url)

    return AIProviderOverride(
        provider=provider,  # type: ignore[arg-type]
        api_key=api_key,
        model=model or DEFAULT_MODELS.get(provider, ""),
        base_url=base_url,
    )


def parse_ai_override_headers(
    headers: Mapping[str, str],
    settings: Settings,
) -> AIProviderOverride | None:
    """Extract X-AI-* BYOK headers safely (case-insensitive mapping)."""
    lowered = {k.lower(): v for k, v in headers.items()}
    return build_ai_override(
        provider_raw=lowered.get("x-ai-provider", ""),
        api_key_raw=lowered.get("x-ai-api-key", ""),
        model_raw=lowered.get("x-ai-model", ""),
        base_url_raw=lowered.get("x-ai-base-url", ""),
        settings=settings,
    )
