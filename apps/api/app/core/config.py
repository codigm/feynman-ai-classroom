"""Centralized application settings and AI model registry."""

import json
from functools import lru_cache
from pathlib import Path
from typing import Annotated, Any

from pydantic import field_validator, model_validator
from pydantic_settings import BaseSettings, NoDecode, SettingsConfigDict

_CONFIG_PATH = Path(__file__).resolve()
_API_ENV_FILE = _CONFIG_PATH.parents[2] / ".env"
_ROOT_ENV_FILE = _CONFIG_PATH.parents[4] / ".env"

DEV_CORS_ORIGIN_REGEX = (
    r"^https?://(localhost|127\.0\.0\.1|"
    r"10\.\d{1,3}\.\d{1,3}\.\d{1,3}|"
    r"192\.168\.\d{1,3}\.\d{1,3}|"
    r"172\.(1[6-9]|2\d|3[0-1])\.\d{1,3}\.\d{1,3})(:\d+)?$"
)


class Settings(BaseSettings):
    """Runtime settings loaded from environment variables or .env."""

    model_config = SettingsConfigDict(
        env_file=(str(_ROOT_ENV_FILE), str(_API_ENV_FILE), ".env"),
        extra="ignore",
    )

    app_env: str = "development"
    auth_dev_bypass: bool = True
    guest_mode_enabled: bool = False

    database_url: str = "sqlite+aiosqlite:///./feynman_dev.db"

    # Centralized AI model & embedding registry (never hardcode model strings in business logic)
    gemini_api_key: str = ""
    llm_fast_model: str = "gemini-3.5-flash-lite"
    llm_eval_model: str = "gemini-3.1-flash-lite"
    llm_fallback_models: list[str] = [
        "gemini-3.5-flash-lite",
        "gemini-3.1-flash-lite",
        "gemini-3.5-flash",
        "gemini-3.6-flash",
    ]
    embedding_model: str = "gemini-embedding-001"
    embedding_dimensions: int = 768

    # Clerk authentication & RBAC
    clerk_jwks_url: str = ""
    clerk_issuer: str = ""

    # LiveKit WebRTC & STT Verification (Phase 2)
    livekit_url: str = ""
    livekit_api_key: str = ""
    livekit_api_secret: str = ""
    stt_confidence_threshold: float = 0.85
    # Delay automatic AI student questions for the first N seconds of a class (default: 1 min)
    initial_listening_seconds: int = 60

    # Sentry SRE & Webhook Verification (Phase 6)
    sentry_dsn: str = ""
    sentry_webhook_secret: str = ""
    sre_default_workspace_id: str = "dev-workspace-1"

    # Production launch safeguards & persistent replay audio storage
    rate_limit_enabled: bool = True
    supabase_url: str = ""
    supabase_service_role_key: str = ""
    supabase_storage_bucket: str = "replays"

    cors_origins: Annotated[list[str], NoDecode] = [
        "http://localhost:3000",
        "http://127.0.0.1:3000",
    ]
    cors_origin_regex: str | None = None

    @field_validator("cors_origins", mode="before")
    @classmethod
    def _parse_cors_origins(cls, value: Any) -> list[str]:
        if isinstance(value, list):
            return [str(v).strip().rstrip("/") for v in value if str(v).strip()]
        if isinstance(value, str):
            raw = value.strip()
            if not raw:
                return []
            if raw.startswith("["):
                parsed = json.loads(raw)
                if isinstance(parsed, list):
                    return [str(v).strip().rstrip("/") for v in parsed if str(v).strip()]
            return [part.strip().rstrip("/") for part in raw.split(",") if part.strip()]
        return ["http://localhost:3000", "http://127.0.0.1:3000"]

    def effective_cors_origin_regex(self) -> str | None:
        """Return configured regex or permit local/LAN dev origins outside production."""
        if self.cors_origin_regex:
            return self.cors_origin_regex
        if self.app_env.lower() != "production":
            return DEV_CORS_ORIGIN_REGEX
        return None

    @model_validator(mode="after")
    def _validate_runtime_settings(self) -> "Settings":
        url = self.database_url.strip()
        if url.startswith("postgres://"):
            self.database_url = "postgresql+asyncpg://" + url[len("postgres://") :]
        elif url.startswith("postgresql://"):
            self.database_url = "postgresql+asyncpg://" + url[len("postgresql://") :]
        if self.app_env.lower() == "production" and self.auth_dev_bypass:
            raise ValueError("auth_dev_bypass cannot be enabled when app_env is production")
        if (
            self.app_env.lower() == "test"
            and "initial_listening_seconds" not in self.model_fields_set
        ):
            self.initial_listening_seconds = 0
        if self.app_env.lower() == "test" and "rate_limit_enabled" not in self.model_fields_set:
            self.rate_limit_enabled = False
        return self


@lru_cache
def get_settings() -> Settings:
    """Return cached Settings instance."""
    return Settings()
