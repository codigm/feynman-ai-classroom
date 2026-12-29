"""Sentry webhook, SRE Triangulation trigger, and Final Human PR Approval routes."""

import hashlib
import hmac
from datetime import UTC, datetime
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Request, status
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.agents.sre_triangle import (
    SreTriangleState,
    build_sre_triangle_graph,
    sanitize_untrusted_payload,
)
from app.core.auth import CurrentUser, Role, get_current_user, resolve_principal
from app.core.config import Settings, get_settings
from app.core.primitives import (
    CircuitBreakerFSM,
    StackTraceDeduplicator,
    sha256_canonical,
    verify_approval_hash,
)
from app.db import repository
from app.db.models import ApprovalMutation, SreIncident
from app.db.session import get_db_session

router = APIRouter(prefix="/api/v1/sre", tags=["sre"])


class SentryWebhookPayload(BaseModel):
    sentry_issue_id: str = Field(min_length=1, max_length=64)
    error_message: str = Field(min_length=1)
    stack_trace: str = Field(min_length=1)


class ApprovePrRequest(BaseModel):
    expected_payload_sha256: str = Field(min_length=64, max_length=64)


def _get_sre_primitives(request: Request) -> tuple[StackTraceDeduplicator, CircuitBreakerFSM]:
    deduper: StackTraceDeduplicator | None = getattr(request.app.state, "sre_deduper", None)
    breaker: CircuitBreakerFSM | None = getattr(request.app.state, "sre_breaker", None)
    if deduper is None:
        deduper = StackTraceDeduplicator(max_entries=256, ttl_seconds=3600.0)
        request.app.state.sre_deduper = deduper
    if breaker is None:
        breaker = CircuitBreakerFSM(failure_threshold=3, recovery_timeout_sec=60.0)
        request.app.state.sre_breaker = breaker
    return deduper, breaker


def _verify_sentry_hmac(raw_body: bytes, signature: str | None, secret: str) -> bool:
    if not secret:
        return True
    if not signature:
        return False
    expected = hmac.new(secret.encode("utf-8"), raw_body, hashlib.sha256).hexdigest()
    return hmac.compare_digest(expected, signature.strip())


@router.post("/sentry-webhook", status_code=status.HTTP_201_CREATED)
async def handle_sentry_webhook(
    body: SentryWebhookPayload,
    request: Request,
    db: AsyncSession = Depends(get_db_session),  # noqa: B008
    settings: Settings = Depends(get_settings),  # noqa: B008
) -> dict[str, Any]:
    """Capture failure -> Deduplicate -> Triangulate (Triage/Fix/Critic) -> Human Gate."""
    raw_bytes = await request.body()
    signature = request.headers.get("sentry-hook-signature")
    if settings.sentry_webhook_secret and not _verify_sentry_hmac(
        raw_bytes,
        signature,
        settings.sentry_webhook_secret,
    ):
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid signature")

    if settings.sentry_webhook_secret and signature:
        try:
            user = await resolve_principal(
                auth_header=request.headers.get("authorization"),
                headers=request.headers,
                query_params=request.query_params,
                settings=settings,
            )
        except HTTPException:
            user = CurrentUser(
                user_id="sentry-webhook",
                workspace_id=settings.sre_default_workspace_id,
                role=Role.TEACHER,
                email="sentry@webhook.local",
            )
    else:
        user = await resolve_principal(
            auth_header=request.headers.get("authorization"),
            headers=request.headers,
            query_params=request.query_params,
            settings=settings,
        )

    deduper, breaker = _get_sre_primitives(request)
    if not breaker.allow_request():
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="SRE circuit breaker is OPEN due to repeated failures",
        )

    full_trace = f"{body.error_message}\n{body.stack_trace}"
    should_run, fingerprint = deduper.should_process(full_trace)
    existing_stmt = select(SreIncident).where(SreIncident.fingerprint_sha256 == fingerprint)
    existing = (await db.execute(existing_stmt)).scalar_one_or_none()
    if not should_run or existing is not None:
        return {
            "deduplicated": True,
            "fingerprint_sha256": fingerprint,
            "incident_id": existing.id if existing else None,
            "status": existing.status if existing else "suppressed",
        }

    await repository.ensure_workspace_and_user(db, user)
    graph = build_sre_triangle_graph(settings)
    initial_state: SreTriangleState = {
        "fingerprint": fingerprint,
        "sentry_issue_id": body.sentry_issue_id,
        "sanitized_trace": sanitize_untrusted_payload(full_trace),
        "triage": None,
        "fix": None,
        "critic": None,
    }
    try:
        result = await graph.ainvoke(initial_state)
        triage = result["triage"]
        fix = result["fix"]
        critic = result["critic"]
        assert triage is not None and fix is not None and critic is not None
    except Exception as exc:
        breaker.record_failure()
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="SRE triangulation failed",
        ) from exc

    if critic.approved_for_pr:
        breaker.record_success()
    else:
        breaker.record_failure()

    incident_status = "ready_for_human_review" if critic.approved_for_pr else "blocked_by_critic"
    pr_url = f"https://github.com/org/feynman-classroom/tree/{fix.branch_name}"

    incident = SreIncident(
        workspace_id=user.workspace_id,
        fingerprint_sha256=fingerprint,
        sentry_issue_id=body.sentry_issue_id,
        status=incident_status,
        pr_url=pr_url if critic.approved_for_pr else None,
    )
    db.add(incident)
    await db.flush()

    gate_payload = {
        "incident_id": incident.id,
        "fingerprint_sha256": fingerprint,
        "target_file": fix.target_file,
        "branch_name": fix.branch_name,
        "patch_diff": fix.patch_diff,
    }
    mutation = ApprovalMutation(
        workspace_id=user.workspace_id,
        requested_by_id="sre_triangle_agent",
        action_type="sre_pr_merge",
        target_table="repository",
        diff_preview={
            "incident_id": incident.id,
            "sentry_issue_id": body.sentry_issue_id,
            "triage": triage.model_dump(),
            "fix": fix.model_dump(),
            "critic": critic.model_dump(),
        },
        payload_sha256=sha256_canonical(gate_payload),
        status="pending" if critic.approved_for_pr else "rejected",
    )
    db.add(mutation)
    await db.commit()
    await db.refresh(incident)
    await db.refresh(mutation)

    return {
        "deduplicated": False,
        "incident_id": incident.id,
        "mutation_id": mutation.id,
        "payload_sha256": mutation.payload_sha256,
        "status": incident.status,
        "pr_url": incident.pr_url,
        "triage": triage.model_dump(),
        "fix": fix.model_dump(),
        "critic": critic.model_dump(),
    }


@router.get("/incidents")
async def list_sre_incidents(
    request: Request,
    user: CurrentUser = Depends(get_current_user),  # noqa: B008
    db: AsyncSession = Depends(get_db_session),  # noqa: B008
) -> dict[str, Any]:
    """List workspace SRE incidents and linked Human Review PR gates."""
    _, breaker = _get_sre_primitives(request)
    inc_stmt = (
        select(SreIncident)
        .where(SreIncident.workspace_id == user.workspace_id)
        .order_by(SreIncident.created_at.desc())
        .limit(30)
    )
    incidents = (await db.execute(inc_stmt)).scalars().all()

    gate_stmt = select(ApprovalMutation).where(
        ApprovalMutation.workspace_id == user.workspace_id,
        ApprovalMutation.action_type == "sre_pr_merge",
    )
    gates = (await db.execute(gate_stmt)).scalars().all()
    gate_by_inc = {
        str((g.diff_preview or {}).get("incident_id") or ""): g for g in gates
    }

    return {
        "circuit_state": breaker.state.value,
        "incidents": [
            {
                "id": inc.id,
                "sentry_issue_id": inc.sentry_issue_id,
                "fingerprint_sha256": inc.fingerprint_sha256,
                "status": inc.status,
                "pr_url": inc.pr_url,
                "created_at": inc.created_at.isoformat(),
                "gate": (
                    {
                        "mutation_id": g.id,
                        "status": g.status,
                        "payload_sha256": g.payload_sha256,
                        "diff_preview": g.diff_preview,
                    }
                    if (g := gate_by_inc.get(inc.id))
                    else None
                ),
            }
            for inc in incidents
        ],
    }


@router.post("/incidents/{incident_id}/approve-pr")
async def approve_sre_fix_pr(
    incident_id: str,
    body: ApprovePrRequest,
    user: CurrentUser = Depends(get_current_user),  # noqa: B008
    db: AsyncSession = Depends(get_db_session),  # noqa: B008
) -> dict[str, Any]:
    """Final Human Approval Gate before merging an AI-generated Sentry Fix PR."""
    incident = await db.get(SreIncident, incident_id)
    if incident is None or incident.workspace_id != user.workspace_id:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Incident not found")
    if incident.status != "ready_for_human_review":
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Incident status is '{incident.status}', cannot approve",
        )

    gate_stmt = select(ApprovalMutation).where(
        ApprovalMutation.workspace_id == user.workspace_id,
        ApprovalMutation.action_type == "sre_pr_merge",
    )
    gates = (await db.execute(gate_stmt)).scalars().all()
    mutation = next(
        (g for g in gates if (g.diff_preview or {}).get("incident_id") == incident.id),
        None,
    )
    if mutation is None or mutation.status != "pending":
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Pending PR gate missing")

    fix_data = (mutation.diff_preview or {}).get("fix") or {}
    expected_obj = {
        "incident_id": incident.id,
        "fingerprint_sha256": incident.fingerprint_sha256,
        "target_file": fix_data.get("target_file"),
        "branch_name": fix_data.get("branch_name"),
        "patch_diff": fix_data.get("patch_diff"),
    }
    if body.expected_payload_sha256 != mutation.payload_sha256 or not verify_approval_hash(
        mutation.payload_sha256, expected_obj
    ):
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="PR approval hash mismatch",
        )

    mutation.status = "approved"
    mutation.approved_by_id = user.user_id
    mutation.resolved_at = datetime.now(UTC)
    incident.status = "merged_approved"
    await db.commit()
    await db.refresh(incident)
    return {
        "incident_id": incident.id,
        "status": incident.status,
        "approved_by": user.user_id,
    }
