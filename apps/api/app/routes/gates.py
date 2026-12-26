"""HTTP routes for the Two-Phase Granular Human Approval Write Gate."""

from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Request, status
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.auth import CurrentUser, get_current_user
from app.db.models import ApprovalMutation
from app.db.session import get_db_session
from app.services.approval_gate import (
    GateConflictError,
    GateValidationError,
    approve_and_execute_mutation,
    prepare_mutation,
    reject_mutation,
)
from app.services.session_bus import SessionBusManager

router = APIRouter(prefix="/api/v1/gates", tags=["approval-gates"])


class PrepareGateRequest(BaseModel):
    action_type: str = Field(
        pattern="^(cleanup_unused_rows|clear_canvas|toggle_room_privacy|revise_persona_memory)$"
    )
    target_table: str = Field(min_length=1, max_length=64)
    session_id: str | None = None
    proposed_changes: dict[str, Any] = Field(default_factory=dict)


class ApproveGateRequest(BaseModel):
    expected_payload_sha256: str = Field(min_length=64, max_length=64)
    approved_item_ids: list[str] = Field(default_factory=list)


def _to_gate_response(m: ApprovalMutation) -> dict[str, Any]:
    return {
        "id": m.id,
        "workspace_id": m.workspace_id,
        "requested_by_id": m.requested_by_id,
        "action_type": m.action_type,
        "target_table": m.target_table,
        "diff_preview": m.diff_preview,
        "payload_sha256": m.payload_sha256,
        "status": m.status,
        "approved_by_id": m.approved_by_id,
        "created_at": m.created_at.isoformat(),
        "resolved_at": m.resolved_at.isoformat() if m.resolved_at else None,
    }


@router.get("")
async def list_workspace_gates(
    user: CurrentUser = Depends(get_current_user),  # noqa: B008
    db: AsyncSession = Depends(get_db_session),  # noqa: B008
) -> list[dict[str, Any]]:
    """List pending and resolved human approval gates in the caller's workspace."""
    stmt = (
        select(ApprovalMutation)
        .where(ApprovalMutation.workspace_id == user.workspace_id)
        .order_by(ApprovalMutation.created_at.desc())
        .limit(50)
    )
    rows = (await db.execute(stmt)).scalars().all()
    return [_to_gate_response(row) for row in rows]


@router.post("/prepare", status_code=status.HTTP_201_CREATED)
async def prepare_gate_mutation(
    body: PrepareGateRequest,
    user: CurrentUser = Depends(get_current_user),  # noqa: B008
    db: AsyncSession = Depends(get_db_session),  # noqa: B008
) -> dict[str, Any]:
    """Phase 1: Generate per-cell/row diff preview and lock SHA-256 payload digest."""
    try:
        mutation = await prepare_mutation(
            db,
            user,
            action_type=body.action_type,
            target_table=body.target_table,
            session_id=body.session_id,
            proposed_changes=body.proposed_changes,
        )
    except GateValidationError as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=str(exc),
        ) from exc
    return _to_gate_response(mutation)


@router.post("/{mutation_id}/approve")
async def approve_gate_mutation(
    mutation_id: str,
    body: ApproveGateRequest,
    request: Request,
    user: CurrentUser = Depends(get_current_user),  # noqa: B008
    db: AsyncSession = Depends(get_db_session),  # noqa: B008
) -> dict[str, Any]:
    """Phase 2: Verify SHA-256 hash against live DB state and execute approved items."""
    mutation = await db.get(ApprovalMutation, mutation_id)
    if mutation is None or mutation.workspace_id != user.workspace_id:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Gate not found")

    bus: SessionBusManager | None = getattr(request.app.state, "session_bus", None)
    try:
        updated = await approve_and_execute_mutation(
            db,
            user,
            mutation,
            expected_payload_sha256=body.expected_payload_sha256,
            approved_item_ids=body.approved_item_ids,
            bus=bus,
        )
    except GateConflictError as exc:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(exc)) from exc
    return _to_gate_response(updated)


@router.post("/{mutation_id}/reject")
async def reject_gate_mutation(
    mutation_id: str,
    user: CurrentUser = Depends(get_current_user),  # noqa: B008
    db: AsyncSession = Depends(get_db_session),  # noqa: B008
) -> dict[str, Any]:
    """Reject a pending approval mutation cleanly."""
    mutation = await db.get(ApprovalMutation, mutation_id)
    if mutation is None or mutation.workspace_id != user.workspace_id:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Gate not found")
    try:
        updated = await reject_mutation(db, user, mutation)
    except GateConflictError as exc:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(exc)) from exc
    return _to_gate_response(updated)
