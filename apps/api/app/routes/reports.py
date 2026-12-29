"""Post-session evaluation report generation, replay timeline, and PDF export routes."""

from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from fastapi import APIRouter, Depends, File, HTTPException, Request, Response, UploadFile, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.agents.evaluator import coverage_list_to_dict, evaluate_session
from app.agents.interviewer import evaluate_interview_session
from app.core.auth import CurrentUser, get_current_user
from app.core.config import Settings, get_settings
from app.db import repository
from app.db.models import CanvasSnapshot, EvaluationReport
from app.db.session import get_db_session
from app.services.doc_ingest import retrieve_grounded_chunks
from app.services.report_pdf import render_evaluation_pdf
from app.services.session_bus import SessionBusManager
from app.services.storage import AUDIO_MIME_BY_EXT, load_replay_audio, save_replay_audio

router = APIRouter(prefix="/api/v1/sessions", tags=["reports"])

_MAX_AUDIO_BYTES = 25 * 1024 * 1024


def _report_to_dict(report: EvaluationReport) -> dict[str, Any]:
    return {
        "id": report.id,
        "session_id": report.session_id,
        "workspace_id": report.workspace_id,
        "syllabus_coverage": report.syllabus_coverage,
        "strengths": report.strengths,
        "gaps_identified": report.gaps_identified,
        "overall_score": report.overall_score,
        "pdf_report_url": report.pdf_report_url,
        "generated_at": report.generated_at.isoformat(),
    }


@router.post("/{session_id}/evaluate")
async def generate_post_session_report(
    session_id: str,
    request: Request,
    user: CurrentUser = Depends(get_current_user),  # noqa: B008
    db: AsyncSession = Depends(get_db_session),  # noqa: B008
    settings: Settings = Depends(get_settings),  # noqa: B008
) -> dict[str, Any]:
    """Run the Evaluator Agent, mark session completed, and free live room runtime."""
    session = await repository.get_session_for_access(db, session_id, user)
    if session is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Session not found")
    if user.workspace_id != session.workspace_id and user.user_id not in (
        session.host_user_id,
        session.active_presenter_id,
    ):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Only the classroom host or workspace members can end & evaluate this session",
        )

    bus: SessionBusManager = request.app.state.session_bus
    if session.status == "completed":
        existing_stmt = select(EvaluationReport).where(EvaluationReport.session_id == session.id)
        existing_report = (await db.execute(existing_stmt)).scalar_one_or_none()
        if existing_report is not None:
            await bus.close_room(session.id)
            return _report_to_dict(existing_report)

    events = await repository.list_events_since(db, session.id, after_seq_id=0, limit=500)
    transcripts: list[str] = []
    questions_asked: list[str] = []
    questions_answered = 0
    for ev in events:
        payload = ev.payload or {}
        if ev.event_type == "transcript_chunk" and payload.get("text"):
            transcripts.append(str(payload["text"]))
        elif ev.event_type == "hand_raise" and payload.get("question_text"):
            questions_asked.append(str(payload["question_text"]))
        elif ev.event_type == "hand_lower":
            questions_answered += 1

    latest_snap = await repository.get_latest_canvas_snapshot(db, session.id)
    canvas_summary = ""
    if latest_snap and isinstance(latest_snap.semantic_graph, dict):
        canvas_summary = str(latest_snap.semantic_graph.get("prompt_summary") or "")

    dag = session.syllabus_dag or {}
    syllabus_topics = list(dag.get("approved_concepts") or dag.get("topics") or [])
    grounded = await retrieve_grounded_chunks(
        db,
        settings,
        workspace_id=session.workspace_id,
        query_text=" ".join(transcripts) or session.title,
        session_id=session.id,
        top_k=6,
    )

    if dag.get("mode") == "interview":
        config = dict(dag.get("interview_config") or {})
        state = dict(dag.get("interview_state") or {})
        qa_lines: list[str] = []
        for ev in events:
            p = ev.payload or {}
            if ev.event_type == "interview_answer":
                qa_lines.append(
                    f"Q ({p.get('interviewer_id', 'panel')}): {p.get('question', '')}\n"
                    f"A: {p.get('answer_text', '')}\n"
                    f"Notes: {p.get('notes_excerpt', '')}\n"
                    f"Flags: {p.get('red_flag_detected', '')}"
                )
        combined_transcript = "\n\n".join(qa_lines) or "\n".join(transcripts)
        debrief = await evaluate_interview_session(
            topic=session.title,
            company_id=str(config.get("target_company") or "google"),
            interview_type=str(config.get("interview_type") or "full_panel"),
            seniority=str(config.get("seniority") or "mid"),
            transcript_text=combined_transcript,
            canvas_summary=canvas_summary,
            hints_used=int(state.get("hints_used") or 0),
            grounded_chunks=grounded,
            canvas_image_b64=latest_snap.image_storage_path if latest_snap else None,
            settings=settings,
        )
        coverage_dict = debrief.model_dump()
        strengths_list = debrief.strengths
        gaps_list = debrief.gaps_identified
        overall_val = float(debrief.overall_score)
    else:
        result = await evaluate_session(
            topic=session.title,
            target_level=session.target_level,
            syllabus_topics=syllabus_topics,
            transcript_texts=transcripts,
            canvas_summary=canvas_summary,
            questions_asked=questions_asked,
            questions_answered=questions_answered,
            grounded_chunks=grounded,
            settings=settings,
            canvas_image_b64=latest_snap.image_storage_path if latest_snap else None,
        )
        coverage_dict = coverage_list_to_dict(result.syllabus_coverage)
        coverage_dict["persona_summary"] = result.persona_summary
        strengths_list = result.strengths
        gaps_list = result.gaps_identified
        overall_val = result.overall_score

    stmt = select(EvaluationReport).where(EvaluationReport.session_id == session.id)
    report = (await db.execute(stmt)).scalar_one_or_none()
    pdf_url = f"/api/v1/sessions/{session.id}/report/pdf"

    if report is None:
        report = EvaluationReport(
            workspace_id=session.workspace_id,
            session_id=session.id,
            syllabus_coverage=coverage_dict,
            strengths=strengths_list,
            gaps_identified=gaps_list,
            overall_score=overall_val,
            pdf_report_url=pdf_url,
        )
        db.add(report)
    else:
        report.syllabus_coverage = coverage_dict
        report.strengths = strengths_list
        report.gaps_identified = gaps_list
        report.overall_score = overall_val
        report.pdf_report_url = pdf_url
        report.generated_at = datetime.now(UTC)

    session.status = "completed"
    session.ended_at = datetime.now(UTC)
    await db.commit()
    await db.refresh(report)
    await bus.close_room(session.id)
    return _report_to_dict(report)


@router.get("/{session_id}/report")
async def get_post_session_report(
    session_id: str,
    user: CurrentUser = Depends(get_current_user),  # noqa: B008
    db: AsyncSession = Depends(get_db_session),  # noqa: B008
) -> dict[str, Any]:
    """Fetch evaluation report along with complete replay event timeline."""
    session = await repository.get_session_for_access(db, session_id, user)
    if session is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Session not found")

    stmt = select(EvaluationReport).where(EvaluationReport.session_id == session.id)
    report = (await db.execute(stmt)).scalar_one_or_none()
    if report is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Report not generated yet",
        )

    events = await repository.list_events_since(db, session.id, after_seq_id=0, limit=500)
    snap_stmt = (
        select(CanvasSnapshot)
        .where(CanvasSnapshot.session_id == session.id)
        .order_by(CanvasSnapshot.seq_id.asc())
        .limit(50)
    )
    snapshots = (await db.execute(snap_stmt)).scalars().all()
    return {
        "session": {
            "id": session.id,
            "title": session.title,
            "target_level": session.target_level,
            "status": session.status,
            "replay_audio_url": session.replay_audio_url,
        },
        "report": _report_to_dict(report),
        "replay_events": [
            {
                "seq_id": ev.seq_id,
                "actor_type": ev.actor_type,
                "actor_id": ev.actor_id,
                "event_type": ev.event_type,
                "payload": ev.payload,
                "created_at": ev.created_at.isoformat(),
            }
            for ev in events
        ],
        "canvas_snapshots": [
            {
                "seq_id": snap.seq_id,
                "prompt_summary": (
                    str(snap.semantic_graph.get("prompt_summary") or "")
                    if isinstance(snap.semantic_graph, dict)
                    else ""
                ),
                "image_data_url": snap.image_storage_path,
                "captured_at": snap.captured_at.isoformat(),
            }
            for snap in snapshots
        ],
    }


@router.get("/{session_id}/report/pdf")
async def download_report_pdf(
    session_id: str,
    user: CurrentUser = Depends(get_current_user),  # noqa: B008
    db: AsyncSession = Depends(get_db_session),  # noqa: B008
) -> Response:
    """Export post-session evaluation summary as a valid downloadable PDF."""
    session = await repository.get_session_for_access(db, session_id, user)
    if session is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Session not found")

    stmt = select(EvaluationReport).where(EvaluationReport.session_id == session.id)
    report = (await db.execute(stmt)).scalar_one_or_none()
    if report is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Report not generated yet",
        )

    pdf_bytes = render_evaluation_pdf(
        title=session.title,
        target_level=session.target_level,
        overall_score=report.overall_score,
        coverage_topics=list((report.syllabus_coverage or {}).get("topics", [])),
        strengths=report.strengths,
        gaps=report.gaps_identified,
    )
    return Response(
        content=pdf_bytes,
        media_type="application/pdf",
        headers={
            "Content-Disposition": f'attachment; filename="feynman-report-{session.id[:8]}.pdf"'
        },
    )


@router.post("/{session_id}/replay-audio")
async def upload_session_replay_audio(
    session_id: str,
    file: UploadFile = File(...),  # noqa: B008
    user: CurrentUser = Depends(get_current_user),  # noqa: B008
    db: AsyncSession = Depends(get_db_session),  # noqa: B008
    settings: Settings = Depends(get_settings),  # noqa: B008
) -> dict[str, str]:
    """Persist recorded classroom audio replay scoped to session access."""
    session = await repository.get_session_for_access(db, session_id, user)
    if session is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Session not found")
    if user.workspace_id != session.workspace_id and user.user_id not in (
        session.host_user_id,
        session.active_presenter_id,
    ):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Only the classroom host or workspace members can end & evaluate this session",
        )

    raw = await file.read()
    if not raw or len(raw) > _MAX_AUDIO_BYTES:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Audio recording is empty or exceeds 25 MB limit",
        )

    suffix = Path(file.filename or "replay.webm").suffix.lower()
    ext = suffix if suffix in AUDIO_MIME_BY_EXT else ".webm"
    await save_replay_audio(settings, session.id, ext, raw)

    replay_url = f"/api/v1/sessions/{session.id}/replay-audio"
    session.replay_audio_url = replay_url
    await db.commit()
    return {"session_id": session.id, "replay_audio_url": replay_url}


@router.get("/{session_id}/replay-audio")
async def get_session_replay_audio(
    session_id: str,
    user: CurrentUser = Depends(get_current_user),  # noqa: B008
    db: AsyncSession = Depends(get_db_session),  # noqa: B008
    settings: Settings = Depends(get_settings),  # noqa: B008
) -> Response:
    """Stream saved session audio replay after tenant/session authorization."""
    session = await repository.get_session_for_access(db, session_id, user)
    if session is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Session not found")

    found = await load_replay_audio(settings, session.id)
    if found is not None:
        audio_bytes, media_type = found
        return Response(content=audio_bytes, media_type=media_type)

    raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Replay audio not found")
