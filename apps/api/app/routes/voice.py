"""Voice WebRTC token, glossary indexing, and STT verification HTTP routes."""

from typing import Any

from fastapi import APIRouter, Depends, File, HTTPException, Request, Response, UploadFile, status
from pydantic import BaseModel, Field
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.auth import CurrentUser, Role, ensure_session_active, get_current_user
from app.core.config import Settings, get_settings
from app.core.llm import transcribe_audio_bytes
from app.db import repository
from app.db.session import get_db_session
from app.services.livekit_tokens import LiveKitTokenResult, mint_room_token
from app.services.session_bus import SessionBusManager
from app.services.stt_verifier import verify_transcript_segment
from app.services.tts_pregen import synthesize_tts_audio

router = APIRouter(prefix="/api/v1/sessions", tags=["voice"])


class GlossaryUpdateRequest(BaseModel):
    terms: list[str] = Field(default_factory=list, max_length=200)
    explained_terms: list[str] = Field(default_factory=list, max_length=200)


class GlossaryUpdateResponse(BaseModel):
    session_id: str
    added_terms: int
    explained_count: int


class VerifyTranscriptRequest(BaseModel):
    raw_text: str = ""
    words: list[dict[str, Any]] = Field(default_factory=list)
    default_confidence: float = Field(default=1.0, ge=0.0, le=1.0)


class SpeakTtsRequest(BaseModel):
    persona_id: str = Field(default="priya", max_length=32)
    text: str = Field(min_length=1, max_length=600)


@router.post("/{session_id}/livekit-token", response_model=LiveKitTokenResult)
async def issue_livekit_token(
    session_id: str,
    user: CurrentUser = Depends(get_current_user),  # noqa: B008
    db: AsyncSession = Depends(get_db_session),  # noqa: B008
    settings: Settings = Depends(get_settings),  # noqa: B008
) -> LiveKitTokenResult:
    """Issue a LiveKit room JWT or indicate browser Web Speech API fallback."""
    session = await repository.get_session_for_access(db, session_id, user)
    if session is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Session not found")
    ensure_session_active(session)

    can_publish = (
        user.user_id in (session.active_presenter_id, session.host_user_id)
        or user.role == Role.TEACHER
    )
    return mint_room_token(settings, session.id, user, can_publish=can_publish)


@router.post("/{session_id}/glossary", response_model=GlossaryUpdateResponse)
async def update_session_glossary(
    session_id: str,
    body: GlossaryUpdateRequest,
    request: Request,
    user: CurrentUser = Depends(get_current_user),  # noqa: B008
    db: AsyncSession = Depends(get_db_session),  # noqa: B008
) -> GlossaryUpdateResponse:
    """Seed domain glossary terms into the room's O(L) GlossaryTrie."""
    session = await repository.get_session_for_access(db, session_id, user)
    if session is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Session not found")
    ensure_session_active(session)

    bus: SessionBusManager = request.app.state.session_bus
    room = await bus.get_or_load_room(db, session.id, session.workspace_id, session=session)
    added = 0
    async with room.lock:
        for term in body.terms:
            clean = term.strip()
            if clean and not room.glossary_trie.contains(clean):
                room.glossary_trie.insert(clean)
                added += 1
        for exp in body.explained_terms:
            clean_exp = exp.strip().lower()
            if clean_exp:
                room.explained_terms.add(clean_exp)

    return GlossaryUpdateResponse(
        session_id=session.id,
        added_terms=added,
        explained_count=len(room.explained_terms),
    )


@router.post("/{session_id}/transcript/verify")
async def preview_verify_transcript(
    session_id: str,
    body: VerifyTranscriptRequest,
    request: Request,
    user: CurrentUser = Depends(get_current_user),  # noqa: B008
    db: AsyncSession = Depends(get_db_session),  # noqa: B008
    settings: Settings = Depends(get_settings),  # noqa: B008
) -> dict[str, Any]:
    """Verify STT tokens against the room's GlossaryTrie without mutating room history."""
    session = await repository.get_session_for_access(db, session_id, user)
    if session is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Session not found")
    ensure_session_active(session)

    bus: SessionBusManager = request.app.state.session_bus
    room = await bus.get_or_load_room(db, session.id, session.workspace_id, session=session)
    async with room.lock:
        result = verify_transcript_segment(
            room.glossary_trie,
            room.explained_terms,
            raw_text=body.raw_text,
            words=body.words or None,
            default_confidence=body.default_confidence,
            threshold=settings.stt_confidence_threshold,
        )
    return result.to_payload()


@router.post("/{session_id}/voice/transcribe")
async def transcribe_voice_chunk(
    session_id: str,
    file: UploadFile = File(...),  # noqa: B008
    user: CurrentUser = Depends(get_current_user),  # noqa: B008
    db: AsyncSession = Depends(get_db_session),  # noqa: B008
    settings: Settings = Depends(get_settings),  # noqa: B008
) -> dict[str, Any]:
    """Transcribe a short recorded speech clip via Gemini when Browser STT is unavailable."""
    session = await repository.get_session_for_access(db, session_id, user)
    if session is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Session not found")
    ensure_session_active(session)

    raw = await file.read()
    if not raw or len(raw) > 10 * 1024 * 1024:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Audio clip is empty or exceeds 10 MB limit",
        )

    mime_type = (file.content_type or "audio/webm").split(";", maxsplit=1)[0].strip()
    if not mime_type.startswith("audio/"):
        mime_type = "audio/webm"

    text = await transcribe_audio_bytes(
        audio_bytes=raw,
        mime_type=mime_type,
        settings=settings,
        topic_hint=session.title,
    )
    return {
        "session_id": session.id,
        "text": text or "",
        "available": text is not None,
    }


@router.post("/{session_id}/voice/speak")
async def speak_persona_tts(
    session_id: str,
    body: SpeakTtsRequest,
    user: CurrentUser = Depends(get_current_user),  # noqa: B008
    db: AsyncSession = Depends(get_db_session),  # noqa: B008
) -> Response:
    """Synthesize AI student speech server-side (bypasses broken Linux browser TTS)."""
    session = await repository.get_session_for_access(db, session_id, user)
    if session is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Session not found")

    result = await synthesize_tts_audio(body.persona_id, body.text)
    if result is None:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Server TTS backend unavailable.",
        )
    audio_bytes, media_type = result
    return Response(content=audio_bytes, media_type=media_type)
