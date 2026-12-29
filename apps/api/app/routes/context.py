"""Pre-flight MCP document upload, checklist, clarification loop, and mid-session note drop."""

from typing import Any

import httpx
from fastapi import APIRouter, Depends, File, Form, HTTPException, Request, UploadFile, status
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.agents.inquiry import ClarificationAssessment, assess_context_sufficiency
from app.core.auth import CurrentUser, ensure_session_active, get_current_user
from app.core.config import Settings, get_settings
from app.db import repository
from app.db.models import Document, DocumentChunk, Session
from app.db.session import get_db_session
from app.services.doc_ingest import IngestionResult, ingest_document_for_session
from app.services.project_ingest import (
    analyze_project_screenshot,
    extract_zip_project_context,
    fetch_github_repo_context,
)
from app.services.session_bus import SessionBusManager
from app.services.url_ingest import fetch_and_extract_webpage

router = APIRouter(prefix="/api/v1/sessions", tags=["context"])


class UrlContextRequest(BaseModel):
    url: str = Field(min_length=8, max_length=2000)
    title: str = Field(default="", max_length=200)


class GithubContextRequest(BaseModel):
    repo_url: str = Field(min_length=15, max_length=500)


class RawNoteUploadRequest(BaseModel):
    title: str = Field(min_length=1, max_length=200)
    text_content: str = Field(min_length=1)


class ClarificationAnswer(BaseModel):
    concept: str
    question: str
    answer: str


class PreflightChecklistRequest(BaseModel):
    approved_concepts: list[str] = Field(default_factory=list)
    rejected_concepts: list[str] = Field(default_factory=list)
    clarifications: list[ClarificationAnswer] = Field(default_factory=list)


def _merge_unique(existing: list[str], extra: list[str]) -> list[str]:
    seen = {item.strip().lower() for item in existing if item.strip()}
    out = [item.strip() for item in existing if item.strip()]
    for item in extra:
        clean = item.strip()
        if clean and clean.lower() not in seen:
            seen.add(clean.lower())
            out.append(clean)
    return out


async def _load_session_docs(
    db: AsyncSession,
    workspace_id: str,
    session_id: str,
) -> list[dict[str, Any]]:
    stmt = select(Document).where(Document.workspace_id == workspace_id)
    docs = (await db.execute(stmt)).scalars().all()
    matched: list[dict[str, Any]] = []
    for doc in docs:
        if (doc.metadata_json or {}).get("session_id") == session_id:
            chunk_stmt = select(DocumentChunk).where(DocumentChunk.document_id == doc.id)
            chunks = (await db.execute(chunk_stmt)).scalars().all()
            matched.append(
                {
                    "id": doc.id,
                    "title": doc.title,
                    "file_sha256": doc.file_sha256,
                    "chunk_count": len(chunks),
                }
            )
    return matched


async def _build_context_state(
    db: AsyncSession,
    session: Session,
    settings: Settings,
) -> dict[str, Any]:
    dag = dict(session.syllabus_dag or {})
    expected: list[str] = list(dag.get("topics") or [])
    detected: list[str] = list(dag.get("detected_concepts") or [])
    approved: list[str] = list(dag.get("approved_concepts") or [])
    rejected: list[str] = list(dag.get("rejected_concepts") or [])
    docs = await _load_session_docs(db, session.workspace_id, session.id)

    assessment: ClarificationAssessment = await assess_context_sufficiency(
        topic=session.title,
        target_level=session.target_level,
        expected_concepts=_merge_unique(expected, [c for c in detected if c not in rejected]),
        approved_concepts=approved,
        has_docs=len(docs) > 0,
        settings=settings,
    )
    return {
        "session_id": session.id,
        "documents": docs,
        "expected_concepts": expected,
        "detected_concepts": detected,
        "approved_concepts": approved,
        "rejected_concepts": rejected,
        "assessment": assessment.model_dump(),
    }


async def _apply_ingestion_to_room(
    db: AsyncSession,
    session: Session,
    room_bus: SessionBusManager,
    result: IngestionResult,
) -> None:
    dag = dict(session.syllabus_dag or {})
    detected = _merge_unique(
        list(dag.get("detected_concepts") or []),
        list(result.detected_concepts),
    )
    topics = _merge_unique(list(dag.get("topics") or []), list(result.detected_concepts[:5]))
    dag["detected_concepts"] = detected
    dag["topics"] = topics
    session.syllabus_dag = dag
    await db.commit()
    await db.refresh(session)

    room = await room_bus.get_or_load_room(db, session.id, session.workspace_id, session=session)
    async with room.lock:
        for concept in detected:
            room.glossary_trie.insert(concept)


@router.get("/{session_id}/context")
async def get_session_context(
    session_id: str,
    user: CurrentUser = Depends(get_current_user),  # noqa: B008
    db: AsyncSession = Depends(get_db_session),  # noqa: B008
    settings: Settings = Depends(get_settings),  # noqa: B008
) -> dict[str, Any]:
    """Fetch uploaded documents, detected/approved concepts, and sufficiency assessment."""
    session = await repository.get_session_for_access(db, session_id, user)
    if session is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Session not found")
    return await _build_context_state(db, session, settings)


@router.post("/{session_id}/context/upload")
async def upload_context_document(
    session_id: str,
    request: Request,
    file: UploadFile | None = File(default=None),  # noqa: B008
    title: str = Form(default=""),
    text_content: str = Form(default=""),
    user: CurrentUser = Depends(get_current_user),  # noqa: B008
    db: AsyncSession = Depends(get_db_session),  # noqa: B008
    settings: Settings = Depends(get_settings),  # noqa: B008
) -> dict[str, Any]:
    """Ingest a PDF/Markdown file or raw note via FastMCP chunker + SHA-256 diff."""
    session = await repository.get_session_for_access(db, session_id, user)
    if session is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Session not found")
    ensure_session_active(session)

    if file is not None:
        raw_bytes = await file.read()
        filename = file.filename or "notes.md"
        doc_title = title.strip() or filename
    elif text_content.strip():
        filename = "notes.md"
        doc_title = title.strip() or "Session Notes"
        raw_bytes = text_content.encode("utf-8")
    else:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="Provide either a file upload or text_content",
        )

    try:
        result = await ingest_document_for_session(
            db,
            settings,
            workspace_id=session.workspace_id,
            session_id=session.id,
            title=doc_title,
            filename=filename,
            raw_bytes=raw_bytes,
        )
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=str(exc),
        ) from exc
    bus: SessionBusManager = request.app.state.session_bus
    await _apply_ingestion_to_room(db, session, bus, result)
    state = await _build_context_state(db, session, settings)
    return {
        **state,
        "ingestion": {
            "document_id": result.document_id,
            "title": result.title,
            "total_chunks": result.total_chunks,
            "chunks_added": result.chunks_added,
            "chunks_reused": result.chunks_reused,
        },
    }


@router.post("/{session_id}/context/preflight")
async def submit_preflight_checklist(
    session_id: str,
    body: PreflightChecklistRequest,
    request: Request,
    user: CurrentUser = Depends(get_current_user),  # noqa: B008
    db: AsyncSession = Depends(get_db_session),  # noqa: B008
    settings: Settings = Depends(get_settings),  # noqa: B008
) -> dict[str, Any]:
    """Approve/reject extracted concepts and answer clarifying questions until >= 0.90."""
    session = await repository.get_session_for_access(db, session_id, user)
    if session is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Session not found")
    ensure_session_active(session)

    dag = dict(session.syllabus_dag or {})
    approved = _merge_unique(list(dag.get("approved_concepts") or []), body.approved_concepts)
    rejected_set = {r.strip().lower() for r in body.rejected_concepts if r.strip()}
    approved = [c for c in approved if c.lower() not in rejected_set]

    if body.clarifications:
        clar_lines = []
        for item in body.clarifications:
            if item.answer.strip():
                clar_lines.append(f"## {item.concept}\nQ: {item.question}\nA: {item.answer}")
                approved = _merge_unique(approved, [item.concept])
        if clar_lines:
            await ingest_document_for_session(
                db,
                settings,
                workspace_id=session.workspace_id,
                session_id=session.id,
                title="Teacher Clarifications",
                filename="clarifications.md",
                raw_bytes="\n\n".join(clar_lines).encode("utf-8"),
            )

    dag["approved_concepts"] = approved
    dag["rejected_concepts"] = [r.strip() for r in body.rejected_concepts if r.strip()]
    session.syllabus_dag = dag
    await db.commit()
    await db.refresh(session)

    bus: SessionBusManager = request.app.state.session_bus
    room = await bus.get_or_load_room(db, session.id, session.workspace_id, session=session)
    async with room.lock:
        for concept in approved:
            room.glossary_trie.insert(concept)

    return await _build_context_state(db, session, settings)


@router.post("/{session_id}/context/note")
async def drop_mid_session_note(
    session_id: str,
    body: RawNoteUploadRequest,
    request: Request,
    user: CurrentUser = Depends(get_current_user),  # noqa: B008
    db: AsyncSession = Depends(get_db_session),  # noqa: B008
    settings: Settings = Depends(get_settings),  # noqa: B008
) -> dict[str, Any]:
    """Mid-session dynamic note drop directly onto the classroom board."""
    session = await repository.get_session_for_access(db, session_id, user)
    if session is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Session not found")
    ensure_session_active(session)

    result = await ingest_document_for_session(
        db,
        settings,
        workspace_id=session.workspace_id,
        session_id=session.id,
        title=body.title,
        filename=f"{body.title.lower().replace(' ', '_')}.md",
        raw_bytes=body.text_content.encode("utf-8"),
    )
    bus: SessionBusManager = request.app.state.session_bus
    await _apply_ingestion_to_room(db, session, bus, result)
    room = await bus.get_or_load_room(db, session.id, session.workspace_id, session=session)
    await bus.publish_event(
        db=db,
        room=room,
        actor_type=user.role.value,
        actor_id=user.user_id,
        event_type="context_updated",
        payload={
            "document_id": result.document_id,
            "title": result.title,
            "chunks_added": result.chunks_added,
            "chunks_reused": result.chunks_reused,
            "detected_concepts": list(result.detected_concepts),
        },
    )
    return {
        "document_id": result.document_id,
        "title": result.title,
        "chunks_added": result.chunks_added,
        "chunks_reused": result.chunks_reused,
        "detected_concepts": list(result.detected_concepts),
    }


@router.post("/{session_id}/context/url")
async def ingest_context_url(
    session_id: str,
    body: UrlContextRequest,
    request: Request,
    user: CurrentUser = Depends(get_current_user),  # noqa: B008
    db: AsyncSession = Depends(get_db_session),  # noqa: B008
    settings: Settings = Depends(get_settings),  # noqa: B008
) -> dict[str, Any]:
    """Fetch a public web link safely (SSRF-guarded), extract text, and ingest into RAG."""
    session = await repository.get_session_for_access(db, session_id, user)
    if session is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Session not found")
    ensure_session_active(session)

    try:
        page_title, extracted_text = await fetch_and_extract_webpage(body.url)
    except (ValueError, httpx.HTTPError) as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=str(exc),
        ) from exc

    doc_title = body.title.strip() or page_title
    result = await ingest_document_for_session(
        db,
        settings,
        workspace_id=session.workspace_id,
        session_id=session.id,
        title=doc_title,
        filename="webpage.md",
        raw_bytes=extracted_text.encode("utf-8"),
    )
    bus: SessionBusManager = request.app.state.session_bus
    await _apply_ingestion_to_room(db, session, bus, result)
    state = await _build_context_state(db, session, settings)
    return {
        **state,
        "ingestion": {
            "document_id": result.document_id,
            "title": result.title,
            "total_chunks": result.total_chunks,
            "chunks_added": result.chunks_added,
            "chunks_reused": result.chunks_reused,
        },
    }


@router.post("/{session_id}/context/github")
async def ingest_github_project(
    session_id: str,
    body: GithubContextRequest,
    request: Request,
    user: CurrentUser = Depends(get_current_user),  # noqa: B008
    db: AsyncSession = Depends(get_db_session),  # noqa: B008
    settings: Settings = Depends(get_settings),  # noqa: B008
) -> dict[str, Any]:
    """Fetch a public GitHub repo (tree, commits, README, key source files) into RAG context."""
    session = await repository.get_session_for_access(db, session_id, user)
    if session is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Session not found")
    ensure_session_active(session)

    try:
        doc_title, repo_markdown = await fetch_github_repo_context(body.repo_url)
    except (ValueError, httpx.HTTPError) as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=str(exc),
        ) from exc

    result = await ingest_document_for_session(
        db,
        settings,
        workspace_id=session.workspace_id,
        session_id=session.id,
        title=doc_title,
        filename="github_repo.md",
        raw_bytes=repo_markdown.encode("utf-8"),
    )
    bus: SessionBusManager = request.app.state.session_bus
    await _apply_ingestion_to_room(db, session, bus, result)
    state = await _build_context_state(db, session, settings)
    return {
        **state,
        "ingestion": {
            "document_id": result.document_id,
            "title": result.title,
            "total_chunks": result.total_chunks,
            "chunks_added": result.chunks_added,
            "chunks_reused": result.chunks_reused,
        },
    }


@router.post("/{session_id}/context/zip")
async def ingest_zip_project(
    session_id: str,
    request: Request,
    file: UploadFile = File(...),  # noqa: B008
    user: CurrentUser = Depends(get_current_user),  # noqa: B008
    db: AsyncSession = Depends(get_db_session),  # noqa: B008
    settings: Settings = Depends(get_settings),  # noqa: B008
) -> dict[str, Any]:
    """Upload a zipped local/private project (zip-slip & secret filtered) into RAG context."""
    session = await repository.get_session_for_access(db, session_id, user)
    if session is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Session not found")
    ensure_session_active(session)

    raw = await file.read()
    try:
        doc_title, zip_markdown = extract_zip_project_context(file.filename or "project.zip", raw)
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=str(exc),
        ) from exc

    result = await ingest_document_for_session(
        db,
        settings,
        workspace_id=session.workspace_id,
        session_id=session.id,
        title=doc_title,
        filename="zip_project.md",
        raw_bytes=zip_markdown.encode("utf-8"),
    )
    bus: SessionBusManager = request.app.state.session_bus
    await _apply_ingestion_to_room(db, session, bus, result)
    state = await _build_context_state(db, session, settings)
    return {
        **state,
        "ingestion": {
            "document_id": result.document_id,
            "title": result.title,
            "total_chunks": result.total_chunks,
            "chunks_added": result.chunks_added,
            "chunks_reused": result.chunks_reused,
        },
    }


@router.post("/{session_id}/context/screenshot")
async def ingest_project_screenshot(
    session_id: str,
    request: Request,
    file: UploadFile = File(...),  # noqa: B008
    user: CurrentUser = Depends(get_current_user),  # noqa: B008
    db: AsyncSession = Depends(get_db_session),  # noqa: B008
    settings: Settings = Depends(get_settings),  # noqa: B008
) -> dict[str, Any]:
    """Analyze a UI or architecture screenshot via Gemini Vision and store it in RAG context."""
    session = await repository.get_session_for_access(db, session_id, user)
    if session is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Session not found")
    ensure_session_active(session)

    raw = await file.read()
    mime = (file.content_type or "image/png").split(";", maxsplit=1)[0].strip().lower()
    try:
        doc_title, md = await analyze_project_screenshot(
            filename=file.filename or "screenshot.png",
            image_bytes=raw,
            mime_type=mime,
            settings=settings,
        )
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=str(exc),
        ) from exc

    result = await ingest_document_for_session(
        db,
        settings,
        workspace_id=session.workspace_id,
        session_id=session.id,
        title=doc_title,
        filename="screenshot_analysis.md",
        raw_bytes=md.encode("utf-8"),
    )
    bus: SessionBusManager = request.app.state.session_bus
    await _apply_ingestion_to_room(db, session, bus, result)
    state = await _build_context_state(db, session, settings)
    return {
        **state,
        "ingestion": {
            "document_id": result.document_id,
            "title": result.title,
            "total_chunks": result.total_chunks,
            "chunks_added": result.chunks_added,
            "chunks_reused": result.chunks_reused,
        },
    }
