"""Tenant-scoped classroom session REST endpoints and Presenter Baton handoff."""

from typing import Any, Literal

from fastapi import APIRouter, Depends, HTTPException, Request, Response, status
from pydantic import BaseModel, Field
from sqlalchemy.ext.asyncio import AsyncSession

from app.agents.interviewer import (
    INTERVIEW_PANEL,
    MAX_FOLLOWUPS_BY_LENGTH,
    get_company_playbook,
    get_company_rounds,
)
from app.core.auth import CurrentUser, ensure_session_active, get_current_user
from app.db import repository
from app.db.models import Session
from app.db.session import get_db_session
from app.services.session_bus import SessionBusManager

router = APIRouter(prefix="/api/v1/sessions", tags=["sessions"])


class CreateSessionRequest(BaseModel):
    title: str = Field(min_length=2, max_length=200)
    target_level: str = Field(
        default="beginner",
        pattern="^(beginner|undergraduate|senior_architect)$",
    )
    syllabus_topics: list[str] = Field(default_factory=list, max_length=50)
    is_public: bool = False
    mode: Literal["classroom", "interview"] = "classroom"
    target_company: str = Field(default="google", max_length=40)
    interview_type: Literal["full_panel", "coding_dsa", "system_design", "behavioral"] = (
        "full_panel"
    )
    seniority: Literal["intern", "mid", "senior"] = "mid"
    round_length: Literal["quick", "standard", "full"] = "standard"
    feedback_style: Literal["realistic", "coach"] = "realistic"


class TransferBatonRequest(BaseModel):
    new_presenter_id: str = Field(min_length=1, max_length=64)


class SessionResponse(BaseModel):
    id: str
    workspace_id: str
    host_user_id: str
    active_presenter_id: str
    title: str
    target_level: str
    syllabus_dag: dict[str, Any]
    status: str
    is_public: bool
    invite_code: str
    replay_audio_url: str | None = None
    started_at: str | None = None
    initial_listening_seconds: int = 60
    mode: Literal["classroom", "interview"] = "classroom"
    interview_config: dict[str, Any] | None = None
    interview_state: dict[str, Any] | None = None


def _to_response(session: Session) -> SessionResponse:
    from app.core.config import get_settings

    settings = get_settings()
    dag = session.syllabus_dag if isinstance(session.syllabus_dag, dict) else {}
    raw_mode = dag.get("mode")
    mode: Literal["classroom", "interview"] = (
        "interview" if raw_mode == "interview" else "classroom"
    )
    return SessionResponse(
        id=session.id,
        workspace_id=session.workspace_id,
        host_user_id=session.host_user_id,
        active_presenter_id=session.active_presenter_id,
        title=session.title,
        target_level=session.target_level,
        syllabus_dag=dag,
        status=session.status,
        is_public=session.is_public,
        invite_code=session.invite_code,
        replay_audio_url=session.replay_audio_url,
        started_at=session.started_at.isoformat() if session.started_at else None,
        initial_listening_seconds=settings.initial_listening_seconds,
        mode=mode,
        interview_config=dag.get("interview_config") if mode == "interview" else None,
        interview_state=dag.get("interview_state") if mode == "interview" else None,
    )


@router.post("", response_model=SessionResponse, status_code=status.HTTP_201_CREATED)
async def create_classroom_session(
    body: CreateSessionRequest,
    user: CurrentUser = Depends(get_current_user),  # noqa: B008
    db: AsyncSession = Depends(get_db_session),  # noqa: B008
) -> SessionResponse:
    """Create a new Feynman classroom or mock interview session scoped to the caller's workspace."""
    extra_meta: dict[str, Any] | None = None
    if body.mode == "interview":
        playbook = get_company_playbook(body.target_company)
        rounds = list(get_company_rounds(playbook.id, body.interview_type))
        panel_order = [r.persona_id for r in rounds]
        first_round = rounds[0]
        first_pid = first_round.persona_id
        rounds_pipeline = [
            {
                "number": r.number,
                "title": r.title,
                "focus": r.focus,
                "persona_id": r.persona_id,
                "persona_name": INTERVIEW_PANEL[r.persona_id].name,
                "requires_project": r.requires_project,
            }
            for r in rounds
        ]
        extra_meta = {
            "mode": "interview",
            "interview_config": {
                "target_company": playbook.id,
                "company_name": playbook.display_name,
                "interview_type": body.interview_type,
                "seniority": body.seniority,
                "round_length": body.round_length,
                "feedback_style": body.feedback_style,
            },
            "interview_state": {
                "active_interviewer_id": first_pid,
                "active_interviewer_name": INTERVIEW_PANEL[first_pid].name,
                "active_interviewer_role": INTERVIEW_PANEL[first_pid].panel_role,
                "company_name": playbook.display_name,
                "panel_order": panel_order,
                "rounds_pipeline": rounds_pipeline,
                "round_index": 0,
                "round_number": first_round.number,
                "round_title": first_round.title,
                "round_focus": first_round.focus,
                "requires_project": first_round.requires_project,
                "followups_used": 0,
                "max_followups": MAX_FOLLOWUPS_BY_LENGTH.get(body.round_length, 1),
                "turns_completed": 0,
                "hints_used": 0,
                "active_question": "",
                "last_signal": "",
                "last_bridge": "",
                "last_feedback": "",
                "last_hint": "",
                "citation_ids": [],
                "started": False,
            },
        }
    session = await repository.create_session(
        db=db,
        principal=user,
        title=body.title,
        target_level=body.target_level,
        syllabus_topics=body.syllabus_topics,
        is_public=body.is_public,
        extra_dag_metadata=extra_meta,
    )
    return _to_response(session)


@router.get("", response_model=list[SessionResponse])
async def list_classroom_sessions(
    user: CurrentUser = Depends(get_current_user),  # noqa: B008
    db: AsyncSession = Depends(get_db_session),  # noqa: B008
) -> list[SessionResponse]:
    """List classroom sessions belonging strictly to the caller's workspace."""
    rows = await repository.list_workspace_sessions(db, user.workspace_id)
    return [_to_response(row) for row in rows]


@router.get("/public", response_model=list[SessionResponse])
async def list_public_classroom_sessions(
    _user: CurrentUser = Depends(get_current_user),  # noqa: B008
    db: AsyncSession = Depends(get_db_session),  # noqa: B008
) -> list[SessionResponse]:
    """Discover active public hybrid rooms available to join."""
    rows = await repository.list_public_sessions(db)
    return [_to_response(row) for row in rows]


@router.get("/{session_id}", response_model=SessionResponse)
async def get_classroom_session(
    session_id: str,
    user: CurrentUser = Depends(get_current_user),  # noqa: B008
    db: AsyncSession = Depends(get_db_session),  # noqa: B008
) -> SessionResponse:
    """Fetch classroom session if workspace-owned or public."""
    session = await repository.get_session_for_access(db, session_id, user)
    if session is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Session not found")
    return _to_response(session)


@router.post("/join/{invite_code}", response_model=SessionResponse)
async def join_classroom_by_code(
    invite_code: str,
    user: CurrentUser = Depends(get_current_user),  # noqa: B008
    db: AsyncSession = Depends(get_db_session),  # noqa: B008
) -> SessionResponse:
    """Join a public classroom session or same-workspace room by invite code."""
    session = await repository.join_session_by_invite(db, invite_code, user)
    if session is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Room not found or private to another workspace",
        )
    ensure_session_active(session)
    return _to_response(session)


@router.post("/{session_id}/baton", response_model=SessionResponse)
async def handoff_presenter_baton(
    session_id: str,
    body: TransferBatonRequest,
    request: Request,
    user: CurrentUser = Depends(get_current_user),  # noqa: B008
    db: AsyncSession = Depends(get_db_session),  # noqa: B008
) -> SessionResponse:
    """Hand off the whiteboard Presenter Baton to another participant mid-session."""
    session = await repository.get_session_for_access(db, session_id, user)
    if session is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Session not found")
    ensure_session_active(session)

    updated = await repository.transfer_presenter_baton(
        db=db,
        session=session,
        actor_user_id=user.user_id,
        new_presenter_id=body.new_presenter_id,
    )
    if updated is None:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Only the host or active presenter can transfer the Presenter Baton",
        )

    bus: SessionBusManager = request.app.state.session_bus
    room = await bus.get_or_load_room(db, updated.id, updated.workspace_id, session=updated)
    await bus.publish_event(
        db=db,
        room=room,
        actor_type="system",
        actor_id=user.user_id,
        event_type="baton_transfer",
        payload={"active_presenter_id": updated.active_presenter_id},
    )
    return _to_response(updated)


@router.get("/{session_id}/participants")
async def get_session_participants(
    session_id: str,
    request: Request,
    user: CurrentUser = Depends(get_current_user),  # noqa: B008
    db: AsyncSession = Depends(get_db_session),  # noqa: B008
) -> dict[str, Any]:
    """List currently connected participants and registered room members."""
    session = await repository.get_session_for_access(db, session_id, user)
    if session is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Session not found")

    bus: SessionBusManager = request.app.state.session_bus
    room = await bus.get_or_load_room(db, session.id, session.workspace_id, session=session)
    registered = await repository.list_session_participants(db, session.id)

    return {
        "session_id": session.id,
        "active_presenter_id": session.active_presenter_id,
        "connected": room.connected_participants_list(),
        "registered": [
            {"user_id": row.user_id, "role": row.session_role} for row in registered
        ],
    }


@router.delete("/{session_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_classroom_session(
    session_id: str,
    request: Request,
    user: CurrentUser = Depends(get_current_user),  # noqa: B008
    db: AsyncSession = Depends(get_db_session),  # noqa: B008
) -> Response:
    """Delete a workspace-owned classroom session and close any active room state."""
    session = await repository.get_session_for_access(db, session_id, user)
    if session is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Session not found")
    if session.workspace_id != user.workspace_id:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Cannot delete a session owned by another workspace",
        )
    if user.user_id != session.host_user_id and user.role.value not in ("admin", "teacher"):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Only the session host or a teacher can delete this classroom",
        )

    bus: SessionBusManager = request.app.state.session_bus
    await bus.close_room(session_id)
    await repository.delete_session(db, session)
    return Response(status_code=status.HTTP_204_NO_CONTENT)
