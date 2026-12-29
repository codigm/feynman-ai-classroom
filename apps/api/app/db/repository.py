"""Tenant-scoped async repository operations enforcing workspace_id isolation."""

import secrets
from typing import Any

from sqlalchemy import delete, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.auth import CurrentUser
from app.core.primitives import SyllabusDAG
from app.db.models import (
    CanvasSnapshot,
    EvaluationReport,
    InteractionEvent,
    Session,
    SessionParticipant,
    StudentPersonaMemory,
    User,
    Workspace,
)


async def ensure_workspace_and_user(db: AsyncSession, principal: CurrentUser) -> None:
    """Idempotently ensure workspace and user rows exist for the authenticated principal."""
    workspace = await db.get(Workspace, principal.workspace_id)
    if workspace is None:
        db.add(
            Workspace(
                id=principal.workspace_id,
                name=f"Workspace {principal.workspace_id}",
                tier="solo",
            )
        )

    stmt = select(User).where(User.clerk_id == principal.user_id)
    existing_user = (await db.execute(stmt)).scalar_one_or_none()
    if existing_user is None:
        db.add(
            User(
                id=principal.user_id,
                workspace_id=principal.workspace_id,
                clerk_id=principal.user_id,
                email=principal.email or f"{principal.user_id}@local.dev",
                role=principal.role.value,
            )
        )
    await db.commit()


async def create_session(
    db: AsyncSession,
    principal: CurrentUser,
    title: str,
    target_level: str,
    syllabus_topics: list[str],
    is_public: bool,
    extra_dag_metadata: dict[str, Any] | None = None,
) -> Session:
    """Create a new classroom or interview session and register the host."""
    await ensure_workspace_and_user(db, principal)

    dag = SyllabusDAG()
    prev_topic: str | None = None
    for raw_topic in syllabus_topics:
        clean = raw_topic.strip()
        if not clean:
            continue
        prereqs = [prev_topic] if prev_topic is not None else []
        dag.add_topic(clean, prerequisites=prereqs)
        prev_topic = clean

    dag_payload: dict[str, Any] = {
        "topics": dag.topological_order() if syllabus_topics else []
    }
    if extra_dag_metadata:
        dag_payload.update(extra_dag_metadata)

    session = Session(
        workspace_id=principal.workspace_id,
        host_user_id=principal.user_id,
        active_presenter_id=principal.user_id,
        title=title.strip(),
        target_level=target_level,
        syllabus_dag=dag_payload,
        status="active",
        is_public=is_public,
        invite_code=secrets.token_urlsafe(6).upper()[:8],
    )
    db.add(session)
    await db.flush()

    db.add(
        SessionParticipant(
            workspace_id=principal.workspace_id,
            session_id=session.id,
            user_id=principal.user_id,
            session_role="teacher",
        )
    )
    await db.commit()
    await db.refresh(session)
    return session


async def list_workspace_sessions(db: AsyncSession, workspace_id: str) -> list[Session]:
    """List classroom sessions strictly scoped to a single workspace."""
    stmt = (
        select(Session)
        .where(Session.workspace_id == workspace_id)
        .order_by(Session.started_at.desc())
    )
    return list((await db.execute(stmt)).scalars().all())


async def list_public_sessions(db: AsyncSession, limit: int = 20) -> list[Session]:
    """List active public hybrid classrooms open for peer participation."""
    stmt = (
        select(Session)
        .where(Session.is_public.is_(True), Session.status == "active")
        .order_by(Session.started_at.desc())
        .limit(limit)
    )
    return list((await db.execute(stmt)).scalars().all())


async def get_session_for_access(
    db: AsyncSession,
    session_id: str,
    principal: CurrentUser,
) -> Session | None:
    """Fetch a session if owned by principal's workspace or explicitly marked public."""
    session = await db.get(Session, session_id)
    if session is None:
        return None
    if session.workspace_id == principal.workspace_id or session.is_public:
        return session
    return None


async def join_session_by_invite(
    db: AsyncSession,
    invite_code: str,
    principal: CurrentUser,
) -> Session | None:
    """Join a session by invite code if public or inside the same workspace."""
    await ensure_workspace_and_user(db, principal)
    stmt = select(Session).where(Session.invite_code == invite_code.strip().upper())
    session = (await db.execute(stmt)).scalar_one_or_none()
    if session is None:
        return None
    if not session.is_public and session.workspace_id != principal.workspace_id:
        return None

    participant_stmt = select(SessionParticipant).where(
        SessionParticipant.session_id == session.id,
        SessionParticipant.user_id == principal.user_id,
    )
    if (await db.execute(participant_stmt)).scalar_one_or_none() is None:
        db.add(
            SessionParticipant(
                workspace_id=session.workspace_id,
                session_id=session.id,
                user_id=principal.user_id,
                session_role="peer_student",
            )
        )
        await db.commit()
    return session


async def ensure_session_participant(
    db: AsyncSession,
    session: Session,
    principal: CurrentUser,
) -> None:
    """Register participant row if missing when joining or connecting to a room."""
    stmt = select(SessionParticipant).where(
        SessionParticipant.session_id == session.id,
        SessionParticipant.user_id == principal.user_id,
    )
    if (await db.execute(stmt)).scalar_one_or_none() is None:
        db.add(
            SessionParticipant(
                workspace_id=session.workspace_id,
                session_id=session.id,
                user_id=principal.user_id,
                session_role=principal.role.value,
            )
        )
        await db.commit()


async def list_session_participants(
    db: AsyncSession,
    session_id: str,
) -> list[SessionParticipant]:
    """Return all registered participants for a session."""
    stmt = (
        select(SessionParticipant)
        .where(SessionParticipant.session_id == session_id)
        .order_by(SessionParticipant.joined_at.asc())
    )
    return list((await db.execute(stmt)).scalars().all())


async def transfer_presenter_baton(
    db: AsyncSession,
    session: Session,
    actor_user_id: str,
    new_presenter_id: str,
) -> Session | None:
    """Swap active_presenter_id if actor currently holds presenter authority or hosts the room."""
    if actor_user_id not in (session.host_user_id, session.active_presenter_id):
        return None
    session.active_presenter_id = new_presenter_id
    await db.commit()
    await db.refresh(session)
    return session


async def delete_session(db: AsyncSession, session: Session) -> None:
    """Delete a classroom session and all dependent child records."""
    session_id = session.id
    await db.execute(delete(InteractionEvent).where(InteractionEvent.session_id == session_id))
    await db.execute(delete(CanvasSnapshot).where(CanvasSnapshot.session_id == session_id))
    await db.execute(delete(SessionParticipant).where(SessionParticipant.session_id == session_id))
    await db.execute(delete(EvaluationReport).where(EvaluationReport.session_id == session_id))
    await db.delete(session)
    await db.commit()


async def get_max_event_seq_id(db: AsyncSession, session_id: str) -> int:
    """Fetch highest persisted monotonic sequence ID for restart-safe event recovery."""
    stmt = select(func.coalesce(func.max(InteractionEvent.seq_id), 0)).where(
        InteractionEvent.session_id == session_id
    )
    val = (await db.execute(stmt)).scalar_one()
    return int(val)


async def append_interaction_event(
    db: AsyncSession,
    workspace_id: str,
    session_id: str,
    seq_id: int,
    actor_type: str,
    actor_id: str,
    event_type: str,
    payload: dict[str, Any],
) -> InteractionEvent:
    """Persist a classroom event indexed by monotonic seq_id."""
    event = InteractionEvent(
        workspace_id=workspace_id,
        session_id=session_id,
        seq_id=seq_id,
        actor_type=actor_type,
        actor_id=actor_id,
        event_type=event_type,
        payload=payload,
    )
    db.add(event)
    await db.commit()
    await db.refresh(event)
    return event


async def list_events_since(
    db: AsyncSession,
    session_id: str,
    after_seq_id: int,
    limit: int = 200,
) -> list[InteractionEvent]:
    """Replay events strictly newer than after_seq_id in deterministic sequence order."""
    stmt = (
        select(InteractionEvent)
        .where(
            InteractionEvent.session_id == session_id,
            InteractionEvent.seq_id > after_seq_id,
        )
        .order_by(InteractionEvent.seq_id.asc())
        .limit(limit)
    )
    return list((await db.execute(stmt)).scalars().all())


async def save_canvas_snapshot(
    db: AsyncSession,
    workspace_id: str,
    session_id: str,
    seq_id: int,
    semantic_graph: dict[str, Any],
    tldraw_document: dict[str, Any],
    image_storage_path: str | None = None,
) -> CanvasSnapshot:
    """Persist a canvas snapshot + extracted semantic graph for reconnect recovery."""
    snapshot = CanvasSnapshot(
        workspace_id=workspace_id,
        session_id=session_id,
        seq_id=seq_id,
        semantic_graph=semantic_graph,
        tldraw_document=tldraw_document,
        image_storage_path=image_storage_path,
    )
    db.add(snapshot)
    await db.commit()
    await db.refresh(snapshot)
    return snapshot


async def get_latest_canvas_snapshot(
    db: AsyncSession,
    session_id: str,
) -> CanvasSnapshot | None:
    """Fetch the most recent canvas snapshot for a session."""
    stmt = (
        select(CanvasSnapshot)
        .where(CanvasSnapshot.session_id == session_id)
        .order_by(CanvasSnapshot.seq_id.desc())
        .limit(1)
    )
    return (await db.execute(stmt)).scalar_one_or_none()


async def get_persona_memories(
    db: AsyncSession,
    workspace_id: str,
    user_id: str,
    topic_name: str,
) -> dict[str, StudentPersonaMemory]:
    """Load cross-session comprehension memories for all personas on a topic."""
    stmt = select(StudentPersonaMemory).where(
        StudentPersonaMemory.workspace_id == workspace_id,
        StudentPersonaMemory.user_id == user_id,
        StudentPersonaMemory.topic_name == topic_name.strip().lower(),
    )
    rows = (await db.execute(stmt)).scalars().all()
    return {row.persona_id: row for row in rows}


async def upsert_persona_memory(
    db: AsyncSession,
    workspace_id: str,
    persona_id: str,
    user_id: str,
    topic_name: str,
    comprehension_delta: float,
    note: str,
) -> StudentPersonaMemory:
    """Record a resolved question or lingering confusion in a persona's persistent memory."""
    norm_topic = topic_name.strip().lower()
    stmt = select(StudentPersonaMemory).where(
        StudentPersonaMemory.workspace_id == workspace_id,
        StudentPersonaMemory.persona_id == persona_id,
        StudentPersonaMemory.user_id == user_id,
        StudentPersonaMemory.topic_name == norm_topic,
    )
    row = (await db.execute(stmt)).scalar_one_or_none()
    if row is None:
        score = max(0.0, min(1.0, 0.5 + comprehension_delta))
        row = StudentPersonaMemory(
            workspace_id=workspace_id,
            persona_id=persona_id,
            user_id=user_id,
            topic_name=norm_topic,
            comprehension_score=score,
            persistent_notes={"entries": [note] if note else []},
        )
        db.add(row)
    else:
        row.comprehension_score = max(0.0, min(1.0, row.comprehension_score + comprehension_delta))
        entries = list(row.persistent_notes.get("entries", []))
        if note:
            entries.append(note)
        row.persistent_notes = {"entries": entries[-20:]}

    await db.commit()
    await db.refresh(row)
    return row
