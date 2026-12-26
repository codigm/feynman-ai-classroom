"""API endpoints to invoke LangGraph persona evaluation, mute personas, and inspect memory."""

from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Request, status
from pydantic import BaseModel, Field
from sqlalchemy.ext.asyncio import AsyncSession

from app.agents.personas import ORDERED_PERSONA_IDS
from app.core.auth import CurrentUser, ensure_session_active, get_current_user
from app.core.config import Settings, get_settings
from app.core.primitives import PersonaState
from app.db import repository
from app.db.session import get_db_session
from app.services.session_bus import SessionBusManager

router = APIRouter(prefix="/api/v1/sessions", tags=["agents"])


class EvaluateAgentsRequest(BaseModel):
    latest_text: str = ""
    current_topic: str = ""
    covered_topics: list[str] = Field(default_factory=list)


class ToggleMuteRequest(BaseModel):
    muted: bool


@router.post("/{session_id}/agents/evaluate")
async def trigger_agent_evaluation(
    session_id: str,
    body: EvaluateAgentsRequest,
    request: Request,
    user: CurrentUser = Depends(get_current_user),  # noqa: B008
    db: AsyncSession = Depends(get_db_session),  # noqa: B008
    settings: Settings = Depends(get_settings),  # noqa: B008
) -> dict[str, Any]:
    """Run the LangGraph Two-Stage Gatekeeper & emit hand_raise events onto the room bus."""
    session = await repository.get_session_for_access(db, session_id, user)
    if session is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Session not found")
    ensure_session_active(session)

    bus: SessionBusManager = request.app.state.session_bus
    room = await bus.get_or_load_room(db, session.id, session.workspace_id, session=session)
    raised = await bus.evaluate_room_agents(
        db=db,
        room=room,
        session=session,
        settings=settings,
        latest_text=body.latest_text,
        current_topic=body.current_topic,
        covered_topics=body.covered_topics,
    )
    return {
        "session_id": session.id,
        "raised": raised,
        "persona_states": room.persona_states_snapshot(),
    }


@router.post("/{session_id}/personas/{persona_id}/mute")
async def toggle_persona_mute(
    session_id: str,
    persona_id: str,
    body: ToggleMuteRequest,
    request: Request,
    user: CurrentUser = Depends(get_current_user),  # noqa: B008
    db: AsyncSession = Depends(get_db_session),  # noqa: B008
) -> dict[str, Any]:
    """Enable or mute a specific AI student persona cleanly via PersonaLifecycleFSM."""
    if persona_id not in ORDERED_PERSONA_IDS:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Unknown persona")

    session = await repository.get_session_for_access(db, session_id, user)
    if session is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Session not found")
    ensure_session_active(session)

    bus: SessionBusManager = request.app.state.session_bus
    room = await bus.get_or_load_room(db, session.id, session.workspace_id, session=session)

    target_state = PersonaState.DISABLED if body.muted else PersonaState.IDLE
    async with room.lock:
        fsm = room.persona_fsms[persona_id]
        if body.muted:
            room.hand_queue.remove(persona_id)
            if fsm.state != PersonaState.DISABLED:
                fsm.transition(PersonaState.DISABLED)
        elif fsm.state == PersonaState.DISABLED:
            fsm.transition(PersonaState.IDLE)

    await bus.publish_event(
        db=db,
        room=room,
        actor_type="system",
        actor_id=user.user_id,
        event_type="persona_state_changed",
        payload={"persona_id": persona_id, "state": target_state.value},
    )
    return {
        "persona_id": persona_id,
        "state": room.persona_fsms[persona_id].state.value,
        "persona_states": room.persona_states_snapshot(),
    }


@router.get("/{session_id}/personas/memories")
async def list_persona_memories(
    session_id: str,
    user: CurrentUser = Depends(get_current_user),  # noqa: B008
    db: AsyncSession = Depends(get_db_session),  # noqa: B008
) -> dict[str, Any]:
    """Return persistent cross-session persona memories for the current topic."""
    session = await repository.get_session_for_access(db, session_id, user)
    if session is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Session not found")

    memories = await repository.get_persona_memories(
        db, session.workspace_id, session.host_user_id, session.title
    )
    return {
        "session_id": session.id,
        "topic": session.title,
        "memories": {
            pid: {
                "comprehension_score": mem.comprehension_score,
                "notes": mem.persistent_notes.get("entries", []),
            }
            for pid, mem in memories.items()
        },
    }
