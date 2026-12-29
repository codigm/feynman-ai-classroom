"""Round-robin panel interview REST endpoints and company playbook metadata."""

from typing import Any, Literal

from fastapi import APIRouter, Depends, HTTPException, Request, status
from pydantic import BaseModel, Field
from sqlalchemy.ext.asyncio import AsyncSession

from app.agents.interviewer import (
    COMPANY_PLAYBOOKS,
    INTERVIEW_PANEL,
    MAX_FOLLOWUPS_BY_LENGTH,
    evaluate_interview_turn,
    generate_interview_hint,
    generate_opening_question,
    get_company_playbook,
    get_company_rounds,
)
from app.core.auth import CurrentUser, ensure_session_active, get_current_user
from app.core.config import Settings, get_settings
from app.db import repository
from app.db.session import get_db_session
from app.services.doc_ingest import retrieve_grounded_chunks
from app.services.session_bus import SessionBusManager

router = APIRouter(prefix="/api/v1", tags=["interview"])


class InterviewTurnRequest(BaseModel):
    action: Literal["start", "done_answering", "hint", "skip"] = "done_answering"
    answer_text: str = Field(default="", max_length=12000)
    notes_text: str = Field(default="", max_length=12000)
    image_data_url: str | None = None


@router.get("/interview/companies")
async def list_interview_companies() -> list[dict[str, Any]]:
    """Return all calibrated company interview playbooks and numbered round pipelines."""
    return [
        {
            "id": pb.id,
            "display_name": pb.display_name,
            "hiring_bar": pb.hiring_bar,
            "rubric_dimensions": list(pb.rubric_dimensions),
            "rounds": [
                {
                    "number": r.number,
                    "title": r.title,
                    "focus": r.focus,
                    "persona_id": r.persona_id,
                    "persona_name": INTERVIEW_PANEL[r.persona_id].name,
                    "requires_project": r.requires_project,
                }
                for r in get_company_rounds(pb.id, "full_panel")
            ],
        }
        for pb in COMPANY_PLAYBOOKS.values()
    ]


@router.post("/sessions/{session_id}/interview/turn")
async def advance_interview_turn(
    session_id: str,
    body: InterviewTurnRequest,
    request: Request,
    user: CurrentUser = Depends(get_current_user),  # noqa: B008
    db: AsyncSession = Depends(get_db_session),  # noqa: B008
    settings: Settings = Depends(get_settings),  # noqa: B008
) -> dict[str, Any]:
    """Advance the round-robin interview panel (start, done_answering, hint, skip)."""
    session = await repository.get_session_for_access(db, session_id, user)
    if session is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Session not found")
    ensure_session_active(session)

    dag = dict(session.syllabus_dag or {})
    if dag.get("mode") != "interview":
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Session is not in interview mode",
        )

    config = dict(dag.get("interview_config") or {})
    company_id = str(config.get("target_company") or "google")
    interview_type = str(config.get("interview_type") or "full_panel")
    seniority = str(config.get("seniority") or "mid")
    round_length = str(config.get("round_length") or "standard")
    feedback_style = str(config.get("feedback_style") or "realistic")
    rounds = list(get_company_rounds(company_id, interview_type))
    panel_order = [r.persona_id for r in rounds]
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
    max_followups = MAX_FOLLOWUPS_BY_LENGTH.get(round_length, 1)
    playbook = get_company_playbook(company_id)

    state = dict(dag.get("interview_state") or {})
    round_index = int(state.get("round_index") or 0) % len(rounds)
    current_round = rounds[round_index]
    current_pid = current_round.persona_id
    followups_used = int(state.get("followups_used") or 0)
    turns_completed = int(state.get("turns_completed") or 0)
    hints_used = int(state.get("hints_used") or 0)
    current_question = str(state.get("active_question") or "")
    last_hint = ""
    last_feedback = ""
    last_bridge = ""
    tts_cue: dict[str, Any] | None = None

    bus: SessionBusManager = request.app.state.session_bus
    room = await bus.get_or_load_room(db, session.id, session.workspace_id, session=session)
    latest_snap = await repository.get_latest_canvas_snapshot(db, session.id)
    canvas_summary = ""
    canvas_image = body.image_data_url
    if latest_snap:
        if isinstance(latest_snap.semantic_graph, dict):
            canvas_summary = str(latest_snap.semantic_graph.get("prompt_summary") or "")
        if not canvas_image and latest_snap.image_storage_path:
            canvas_image = latest_snap.image_storage_path

    # Gather recent transcript from room + request body
    answer_parts: list[str] = []
    if body.answer_text.strip():
        answer_parts.append(body.answer_text.strip())
    if not answer_parts:
        recent_events = await repository.list_events_since(
            db, session.id, after_seq_id=0, limit=120
        )
        for ev in recent_events[-8:]:
            if ev.event_type == "transcript_chunk" and (ev.payload or {}).get("text"):
                answer_parts.append(str(ev.payload["text"]))
    answer_text = " ".join(answer_parts).strip()

    grounded = await retrieve_grounded_chunks(
        db,
        settings,
        workspace_id=session.workspace_id,
        query_text=f"{session.title} {answer_text[:400]} {body.notes_text[:300]}".strip(),
        session_id=session.id,
        top_k=5,
    )

    if body.action == "hint":
        if not current_question:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Start the interview before requesting a hint",
            )
        last_hint = await generate_interview_hint(
            persona_id=current_pid,
            company_id=company_id,
            current_question=current_question,
            answer_so_far=f"{answer_text}\n{body.notes_text}".strip(),
            settings=settings,
        )
        hints_used += 1
        state = {
            **state,
            "hints_used": hints_used,
            "last_hint": last_hint,
        }
        dag["interview_state"] = state
        session.syllabus_dag = dag
        await db.commit()
        await db.refresh(session)
        return {
            "session_id": session.id,
            "interview_state": state,
            "hint_text": last_hint,
            "tts_cue": None,
        }

    if body.action == "start":
        round_index = 0
        current_round = rounds[0]
        current_pid = current_round.persona_id
        followups_used = 0
        opened = await generate_opening_question(
            persona_id=current_pid,
            company_id=company_id,
            topic=session.title,
            seniority=seniority,
            interview_type=interview_type,
            grounded_chunks=grounded,
            settings=settings,
            round_spec=current_round,
        )
        current_question = str(opened["question_text"])
        last_signal = str(opened["signal_tested"])
        citations = list(opened["citation_ids"])
        tts_cue = dict(opened["tts_cue"])
        action_taken = "start"
    elif body.action == "skip":
        next_index = (round_index + 1) % len(rounds)
        round_index = next_index
        current_round = rounds[round_index]
        current_pid = current_round.persona_id
        followups_used = 0
        turns_completed += 1
        opened = await generate_opening_question(
            persona_id=current_pid,
            company_id=company_id,
            topic=session.title,
            seniority=seniority,
            interview_type=interview_type,
            grounded_chunks=grounded,
            settings=settings,
            round_spec=current_round,
        )
        current_question = str(opened["question_text"])
        last_signal = str(opened["signal_tested"])
        last_bridge = f"Moving to Round {current_round.number}: {current_round.title}."
        citations = list(opened["citation_ids"])
        tts_cue = dict(opened["tts_cue"])
        action_taken = "rotate"
    else:
        next_index = (round_index + 1) % len(rounds)
        next_round = rounds[next_index]
        next_pid = next_round.persona_id
        step = await evaluate_interview_turn(
            current_persona_id=current_pid,
            next_persona_id=next_pid,
            company_id=company_id,
            topic=session.title,
            seniority=seniority,
            interview_type=interview_type,
            current_question=current_question or f"Initial discussion on {session.title}",
            answer_text=answer_text,
            notes_text=body.notes_text,
            canvas_summary=canvas_summary,
            canvas_image_b64=canvas_image,
            grounded_chunks=grounded,
            followups_used=followups_used,
            max_followups=max_followups,
            settings=settings,
            current_round=current_round,
            next_round=next_round,
        )
        turns_completed += 1
        action_taken = str(step["action"])
        last_feedback = str(step["feedback_note"]) if feedback_style == "coach" else ""
        if action_taken == "followup":
            followups_used += 1
        else:
            round_index = next_index
            current_round = rounds[round_index]
            current_pid = current_round.persona_id
            followups_used = 0
            last_bridge = str(step["bridge_text"])
        current_question = str(step["question_text"])
        last_signal = str(step["signal_tested"])
        citations = list(step["citation_ids"])
        tts_cue = dict(step["tts_cue"])

        # Persist Q&A turn in interaction_events so evaluator sees complete interview history
        prev_interviewer_idx = (
            (round_index - 1) % len(panel_order) if action_taken == "rotate" else round_index
        )
        await bus.publish_event(
            db=db,
            room=room,
            actor_type="user",
            actor_id=user.user_id,
            event_type="interview_answer",
            payload={
                "interviewer_id": panel_order[prev_interviewer_idx],
                "question": str(state.get("active_question") or ""),
                "answer_text": answer_text[:3000],
                "notes_excerpt": body.notes_text[:1000],
                "feedback_note": str(step["feedback_note"]),
                "strength_observed": str(step["strength_observed"]),
                "red_flag_detected": str(step["red_flag_detected"]),
            },
        )

    state = {
        "active_interviewer_id": current_pid,
        "active_interviewer_name": INTERVIEW_PANEL[current_pid].name,
        "active_interviewer_role": INTERVIEW_PANEL[current_pid].panel_role,
        "company_name": playbook.display_name,
        "panel_order": panel_order,
        "rounds_pipeline": rounds_pipeline,
        "round_index": round_index,
        "round_number": current_round.number,
        "round_title": current_round.title,
        "round_focus": current_round.focus,
        "requires_project": current_round.requires_project,
        "followups_used": followups_used,
        "max_followups": max_followups,
        "turns_completed": turns_completed,
        "hints_used": hints_used,
        "active_question": current_question,
        "last_signal": last_signal,
        "last_bridge": last_bridge,
        "last_feedback": last_feedback,
        "last_hint": last_hint,
        "citation_ids": citations,
        "started": True,
    }
    dag["interview_state"] = state
    session.syllabus_dag = dag
    await db.commit()
    await db.refresh(session)

    await bus.publish_event(
        db=db,
        room=room,
        actor_type="ai_interviewer",
        actor_id=current_pid,
        event_type="interview_turn",
        payload={
            "action": action_taken,
            "interview_state": state,
            "tts_cue": tts_cue,
        },
    )

    return {
        "session_id": session.id,
        "action": action_taken,
        "interview_state": state,
        "tts_cue": tts_cue,
    }
