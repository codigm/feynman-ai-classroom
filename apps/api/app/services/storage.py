"""Persistent replay audio storage via Supabase Storage REST API with local fallback."""

import logging
from pathlib import Path

import httpx

from app.core.config import Settings

logger = logging.getLogger(__name__)

_LOCAL_REPLAYS_DIR = Path(__file__).resolve().parents[2] / ".replays"
AUDIO_MIME_BY_EXT: dict[str, str] = {
    ".webm": "audio/webm",
    ".ogg": "audio/ogg",
    ".mp4": "audio/mp4",
    ".wav": "audio/wav",
}


def _safe_session_id(session_id: str) -> str:
    return "".join(ch for ch in session_id if ch.isalnum() or ch in ("-", "_")) or "session"


def _local_path(session_id: str, ext: str) -> Path:
    _LOCAL_REPLAYS_DIR.mkdir(parents=True, exist_ok=True)
    return (_LOCAL_REPLAYS_DIR / f"{_safe_session_id(session_id)}{ext}").resolve()


def _supabase_enabled(settings: Settings) -> bool:
    return bool(settings.supabase_url.strip() and settings.supabase_service_role_key.strip())


def _supabase_object_url(settings: Settings, object_name: str) -> str:
    base = settings.supabase_url.strip().rstrip("/")
    bucket = settings.supabase_storage_bucket.strip().strip("/") or "replays"
    return f"{base}/storage/v1/object/{bucket}/{object_name}"


def _supabase_headers(settings: Settings, content_type: str | None = None) -> dict[str, str]:
    key = settings.supabase_service_role_key.strip()
    headers = {
        "Authorization": f"Bearer {key}",
        "apikey": key,
    }
    if content_type:
        headers["Content-Type"] = content_type
        headers["x-upsert"] = "true"
    return headers


async def save_replay_audio(
    settings: Settings,
    session_id: str,
    ext: str,
    raw_bytes: bytes,
) -> None:
    """Upload replay audio to Supabase Storage when configured, else write local disk."""
    safe_ext = ext if ext in AUDIO_MIME_BY_EXT else ".webm"
    mime_type = AUDIO_MIME_BY_EXT[safe_ext]

    if _supabase_enabled(settings):
        object_name = f"{_safe_session_id(session_id)}{safe_ext}"
        url = _supabase_object_url(settings, object_name)
        async with httpx.AsyncClient(timeout=20.0) as client:
            resp = await client.put(
                url,
                content=raw_bytes,
                headers=_supabase_headers(settings, content_type=mime_type),
            )
            if resp.status_code < 300:
                # Best-effort cleanup of stale formats
                for other_ext in AUDIO_MIME_BY_EXT:
                    if other_ext != safe_ext:
                        other_url = _supabase_object_url(
                            settings, f"{_safe_session_id(session_id)}{other_ext}"
                        )
                        try:
                            await client.delete(other_url, headers=_supabase_headers(settings))
                        except Exception:
                            pass
                return
            logger.warning(
                "Supabase Storage upload failed (%s); falling back to local disk: %s",
                resp.status_code,
                resp.text[:200],
            )

    target = _local_path(session_id, safe_ext)
    for existing_ext in AUDIO_MIME_BY_EXT:
        old = _local_path(session_id, existing_ext)
        if old != target and old.exists():
            old.unlink()
    target.write_bytes(raw_bytes)


async def load_replay_audio(
    settings: Settings,
    session_id: str,
) -> tuple[bytes, str] | None:
    """Fetch replay audio bytes and MIME type from Supabase Storage or local disk."""
    if _supabase_enabled(settings):
        async with httpx.AsyncClient(timeout=20.0) as client:
            for ext, media_type in AUDIO_MIME_BY_EXT.items():
                url = _supabase_object_url(settings, f"{_safe_session_id(session_id)}{ext}")
                try:
                    resp = await client.get(url, headers=_supabase_headers(settings))
                    if resp.status_code == 200 and resp.content:
                        return resp.content, media_type
                except Exception as exc:
                    logger.warning(
                        "Supabase Storage fetch failed (%s): %s", type(exc).__name__, exc
                    )

    for ext, media_type in AUDIO_MIME_BY_EXT.items():
        candidate = _local_path(session_id, ext)
        if candidate.exists():
            return candidate.read_bytes(), media_type
    return None
