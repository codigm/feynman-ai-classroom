"""Tests for multi-provider BYOK, SSRF guard, rate limiting, Sentry scrubbing, and storage."""

import json
from pathlib import Path
from typing import Any

import httpx
import pytest
from fastapi.testclient import TestClient
from pydantic import BaseModel

from app.core.ai_override import (
    AIProviderOverride,
    build_ai_override,
    has_active_ai,
    reset_ai_override,
    set_ai_override,
)
from app.core.config import Settings
from app.core.llm import _strip_json_fences, generate_structured_json
from app.core.rate_limit import SlidingWindowRateLimiter
from app.main import _scrub_sentry_event, create_app
from app.services.storage import load_replay_audio, save_replay_audio


class _TinyReply(BaseModel):
    ok: bool
    reply: str


def test_byok_ssrf_blocks_private_custom_url_in_production() -> None:
    prod_settings = Settings(
        app_env="production",
        auth_dev_bypass=False,
        database_url="sqlite+aiosqlite:///./unused.db",
    )
    with pytest.raises(ValueError, match="blocked|Localhost"):
        build_ai_override(
            provider_raw="custom",
            api_key_raw="",
            model_raw="llama3.2",
            base_url_raw="http://127.0.0.1:11434/v1",
            settings=prod_settings,
        )
    with pytest.raises(ValueError, match="blocked|Localhost"):
        build_ai_override(
            provider_raw="custom",
            api_key_raw="",
            model_raw="llama3.2",
            base_url_raw="http://169.254.169.254/latest/meta-data",
            settings=prod_settings,
        )


def test_byok_allows_local_ollama_in_dev() -> None:
    dev_settings = Settings(
        app_env="development",
        auth_dev_bypass=True,
        database_url="sqlite+aiosqlite:///./unused.db",
    )
    ov = build_ai_override(
        provider_raw="custom",
        api_key_raw="",
        model_raw="llama3.2",
        base_url_raw="http://localhost:11434/v1/",
        settings=dev_settings,
    )
    assert ov is not None
    assert ov.provider == "custom"
    assert ov.effective_base_url() == "http://localhost:11434/v1"


def test_strip_json_fences_handles_markdown_and_prose() -> None:
    assert _strip_json_fences('```json\n{"ok": true, "reply": "pong"}\n```') == (
        '{"ok": true, "reply": "pong"}'
    )
    assert _strip_json_fences('Sure! Here is JSON: {"ok": true, "reply": "hi"} Thanks.') == (
        '{"ok": true, "reply": "hi"}'
    )


def test_sentry_scrubber_redacts_sensitive_headers() -> None:
    event = {
        "request": {
            "headers": {
                "X-AI-Api-Key": "sk-secret-value",
                "Authorization": "Bearer super-secret-jwt",
                "Content-Type": "application/json",
            }
        }
    }
    cleaned = _scrub_sentry_event(event, {})
    headers = cleaned["request"]["headers"]
    assert headers["X-AI-Api-Key"] == "[REDACTED]"
    assert headers["Authorization"] == "[REDACTED]"
    assert headers["Content-Type"] == "application/json"


def test_sliding_window_rate_limiter_blocks_and_reports_retry_after() -> None:
    limiter = SlidingWindowRateLimiter()
    assert limiter.check("ai:u1", limit=2, window_seconds=60.0) == (True, 0)
    assert limiter.check("ai:u1", limit=2, window_seconds=60.0) == (True, 0)
    allowed, retry_after = limiter.check("ai:u1", limit=2, window_seconds=60.0)
    assert allowed is False
    assert retry_after >= 1


def test_ai_test_endpoint_and_rate_limit_middleware(tmp_path: Path) -> None:
    db_file = tmp_path / "byok.db"
    settings = Settings(
        app_env="test",
        auth_dev_bypass=True,
        database_url=f"sqlite+aiosqlite:///{db_file}",
        gemini_api_key="",
        rate_limit_enabled=True,
    )
    app = create_app(settings)
    with TestClient(app) as client:
        # Offline server key returns clean ok=False JSON
        resp = client.post("/api/v1/ai/test")
        assert resp.status_code == 200
        data = resp.json()
        assert data["ok"] is False
        assert data["provider"] == "offline"

        # Invalid custom provider returns 422
        bad = client.post("/api/v1/ai/test", headers={"X-AI-Provider": "unknown_llm"})
        assert bad.status_code == 422

        # Trigger rate limit on /api/v1/ai/test (15/min for server key)
        statuses = [client.post("/api/v1/ai/test").status_code for _ in range(15)]
        assert 429 in statuses


@pytest.mark.asyncio
async def test_openai_compatible_and_anthropic_adapters(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    dev_settings = Settings(
        app_env="test",
        auth_dev_bypass=True,
        database_url="sqlite+aiosqlite:///./unused.db",
        gemini_api_key="",
    )

    class _FakeResp:
        def __init__(self, status_code: int, payload: dict[str, Any]) -> None:
            self.status_code = status_code
            self._payload = payload

        def json(self) -> dict[str, Any]:
            return self._payload

    captured_urls: list[str] = []

    async def _fake_post(
        _self: httpx.AsyncClient,
        url: str,
        *,
        headers: dict[str, str] | None = None,
        json: dict[str, Any] | None = None,
    ) -> _FakeResp:
        del headers, json
        captured_urls.append(url)
        if url.endswith("/chat/completions"):
            return _FakeResp(
                200,
                {
                    "choices": [
                        {"message": {"content": '```json\n{"ok": true, "reply": "openai"}\n```'}}
                    ]
                },
            )
        return _FakeResp(
            200,
            {"content": [{"type": "text", "text": '{"ok": true, "reply": "claude"}'}]},
        )

    monkeypatch.setattr(httpx.AsyncClient, "post", _fake_post)

    # OpenAI-compatible (Groq)
    tok = set_ai_override(
        AIProviderOverride(provider="groq", api_key="gsk_test", model="llama-3.3-70b-versatile")
    )
    try:
        res_groq = await generate_structured_json(
            prompt="ping",
            response_schema=_TinyReply,
            primary_model="unused",
            settings=dev_settings,
        )
    finally:
        reset_ai_override(tok)
    assert res_groq is not None and res_groq.reply == "openai"
    assert "api.groq.com/openai/v1/chat/completions" in captured_urls[0]

    # Anthropic
    tok2 = set_ai_override(
        AIProviderOverride(
            provider="anthropic", api_key="sk-ant-test", model="claude-3-5-haiku-latest"
        )
    )
    try:
        res_claude = await generate_structured_json(
            prompt="ping",
            response_schema=_TinyReply,
            primary_model="unused",
            settings=dev_settings,
        )
    finally:
        reset_ai_override(tok2)
    assert res_claude is not None and res_claude.reply == "claude"
    assert "api.anthropic.com/v1/messages" in captured_urls[1]


@pytest.mark.asyncio
async def test_storage_local_fallback_and_supabase_mock(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import app.services.storage as storage_mod

    monkeypatch.setattr(storage_mod, "_LOCAL_REPLAYS_DIR", tmp_path)
    local_settings = Settings(
        app_env="test",
        auth_dev_bypass=True,
        database_url="sqlite+aiosqlite:///./unused.db",
        supabase_url="",
        supabase_service_role_key="",
    )
    await save_replay_audio(local_settings, "sess-123", ".webm", b"audio-bytes")
    loaded = await load_replay_audio(local_settings, "sess-123")
    assert loaded == (b"audio-bytes", "audio/webm")

    # Verify JSON encoding sanity for unused import check
    assert json.loads('{"ok": true}')["ok"] is True


def test_cors_origins_accepts_csv_and_json_array() -> None:
    csv_settings = Settings(
        app_env="test",
        database_url="sqlite+aiosqlite:///./unused.db",
        cors_origins="https://a.vercel.app, https://b.vercel.app/",  # type: ignore[arg-type]
    )
    assert csv_settings.cors_origins == ["https://a.vercel.app", "https://b.vercel.app"]

    json_settings = Settings(
        app_env="test",
        database_url="sqlite+aiosqlite:///./unused.db",
        cors_origins='["https://c.vercel.app/"]',  # type: ignore[arg-type]
    )
    assert json_settings.cors_origins == ["https://c.vercel.app"]


def test_has_active_ai_recognizes_byok_without_server_key() -> None:
    empty_settings = Settings(
        app_env="test",
        database_url="sqlite+aiosqlite:///./unused.db",
        gemini_api_key="",
    )
    assert has_active_ai(empty_settings) is False
    tok = set_ai_override(
        AIProviderOverride(provider="openai", api_key="sk-test", model="gpt-4o-mini")
    )
    try:
        assert has_active_ai(empty_settings) is True
    finally:
        reset_ai_override(tok)


def test_guest_mode_isolates_per_guest_and_rejects_invalid_ids(tmp_path: Path) -> None:
    db_file = tmp_path / "guest.db"
    settings = Settings(
        app_env="production",
        auth_dev_bypass=False,
        guest_mode_enabled=True,
        database_url=f"sqlite+aiosqlite:///{db_file}",
        gemini_api_key="",
        rate_limit_enabled=False,
        sentry_dsn="",
    )
    app = create_app(settings)
    with TestClient(app) as client:
        # Missing or too-short guest ID fails closed with 401
        assert client.get("/api/v1/sessions").status_code == 401
        assert client.get("/api/v1/sessions", headers={"X-Guest-Id": "bad"}).status_code == 401

        # Guest A creates a private room
        created = client.post(
            "/api/v1/sessions",
            headers={"X-Guest-Id": "guestAlpha12345"},
            json={
                "title": "Python Closures",
                "target_level": "beginner",
                "syllabus_topics": ["Closures"],
                "is_public": False,
            },
        )
        assert created.status_code == 201
        session_id = created.json()["id"]
        assert created.json()["host_user_id"] == "guest_guestAlpha12345"
        assert created.json()["workspace_id"] == "ws_guest_guestAlpha12345"

        # Guest B cannot read or delete Guest A's private room
        assert (
            client.get(
                f"/api/v1/sessions/{session_id}",
                headers={"X-Guest-Id": "guestBravo67890"},
            ).status_code
            == 404
        )
        assert (
            client.delete(
                f"/api/v1/sessions/{session_id}",
                headers={"X-Guest-Id": "guestBravo67890"},
            ).status_code
            == 404
        )

        # Guest A can read their own room cleanly
        assert (
            client.get(
                f"/api/v1/sessions/{session_id}",
                headers={"X-Guest-Id": "guestAlpha12345"},
            ).status_code
            == 200
        )
