"""Two-Phase Granular Human Approval Write Gate (Prepare -> Diff -> Signed Hash -> Execute)."""

from datetime import UTC, datetime
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.auth import CurrentUser
from app.core.primitives import sha256_canonical, verify_approval_hash
from app.db import repository
from app.db.models import (
    ApprovalMutation,
    Document,
    Session,
    StudentPersonaMemory,
)
from app.services.session_bus import SessionBusManager


class GateConflictError(Exception):
    """Raised when DB state drifted after prepare (TOCTOU protection)."""


class GateValidationError(Exception):
    """Raised on invalid target table, item, or confirmation payload."""


async def _snapshot_cleanup_candidates(
    db: AsyncSession,
    workspace_id: str,
    target_table: str,
    *,
    session_id: str | None = None,
) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    items: list[dict[str, Any]] = []
    live_state: dict[str, Any] = {"target_table": target_table, "rows": []}

    if target_table == "documents":
        doc_stmt = select(Document).where(Document.workspace_id == workspace_id)
        for doc in (await db.execute(doc_stmt)).scalars().all():
            if session_id and (doc.metadata_json or {}).get("session_id") != session_id:
                continue
            item = {
                "item_id": f"documents:{doc.id}:row",
                "row_id": doc.id,
                "column": "*",
                "label": doc.title,
                "current_value": doc.storage_path,
                "proposed_action": "delete_row",
            }
            items.append(item)
            live_state["rows"].append({"id": doc.id, "sha": doc.file_sha256})

    elif target_table == "student_persona_memories":
        mem_stmt = select(StudentPersonaMemory).where(
            StudentPersonaMemory.workspace_id == workspace_id
        )
        for mem in (await db.execute(mem_stmt)).scalars().all():
            items.append(
                {
                    "item_id": f"student_persona_memories:{mem.id}:notes",
                    "row_id": mem.id,
                    "column": "persistent_notes",
                    "label": f"{mem.persona_id} ({mem.topic_name})",
                    "current_value": str(mem.persistent_notes),
                    "proposed_action": "null_cell",
                }
            )
            items.append(
                {
                    "item_id": f"student_persona_memories:{mem.id}:row",
                    "row_id": mem.id,
                    "column": "*",
                    "label": f"{mem.persona_id} ({mem.topic_name})",
                    "current_value": f"score={mem.comprehension_score}",
                    "proposed_action": "delete_row",
                }
            )
            live_state["rows"].append(
                {
                    "id": mem.id,
                    "score": mem.comprehension_score,
                    "notes": mem.persistent_notes,
                }
            )

    elif target_table == "sessions":
        sess_stmt = select(Session).where(Session.workspace_id == workspace_id)
        for sess in (await db.execute(sess_stmt)).scalars().all():
            if session_id and sess.id == session_id:
                continue
            items.append(
                {
                    "item_id": f"sessions:{sess.id}:replay_audio_url",
                    "row_id": sess.id,
                    "column": "replay_audio_url",
                    "label": sess.title,
                    "current_value": sess.replay_audio_url or "(none)",
                    "proposed_action": "null_cell",
                }
            )
            live_state["rows"].append(
                {
                    "id": sess.id,
                    "status": sess.status,
                    "replay_audio_url": sess.replay_audio_url,
                }
            )
    else:
        raise GateValidationError(f"Unsupported cleanup table: {target_table}")

    return items, live_state


async def prepare_mutation(
    db: AsyncSession,
    principal: CurrentUser,
    *,
    action_type: str,
    target_table: str,
    session_id: str | None = None,
    proposed_changes: dict[str, Any] | None = None,
) -> ApprovalMutation:
    """Phase 1: Build per-cell/per-row diff preview and lock SHA-256 payload hash."""
    await repository.ensure_workspace_and_user(db, principal)
    changes = proposed_changes or {}
    diff_preview: dict[str, Any]
    canonical_state: dict[str, Any]

    if action_type == "cleanup_unused_rows":
        items, live_state = await _snapshot_cleanup_candidates(
            db, principal.workspace_id, target_table, session_id=session_id
        )
        diff_preview = {"session_id": session_id, "items": items}
        canonical_state = live_state

    elif action_type == "toggle_room_privacy":
        if not session_id:
            raise GateValidationError("session_id is required for toggle_room_privacy")
        sess = await db.get(Session, session_id)
        if sess is None or sess.workspace_id != principal.workspace_id:
            raise GateValidationError("Session not found in workspace")
        target_public = not sess.is_public
        diff_preview = {
            "session_id": sess.id,
            "items": [
                {
                    "item_id": f"sessions:{sess.id}:is_public",
                    "row_id": sess.id,
                    "column": "is_public",
                    "label": sess.title,
                    "current_value": str(sess.is_public),
                    "proposed_value": str(target_public),
                    "proposed_action": "toggle_privacy",
                }
            ],
        }
        canonical_state = {"session_id": sess.id, "is_public": sess.is_public}

    elif action_type == "clear_canvas":
        if not session_id:
            raise GateValidationError("session_id is required for clear_canvas")
        sess = await db.get(Session, session_id)
        if sess is None or sess.workspace_id != principal.workspace_id:
            raise GateValidationError("Session not found in workspace")
        snap = await repository.get_latest_canvas_snapshot(db, sess.id)
        snap_seq = snap.seq_id if snap else 0
        diff_preview = {
            "session_id": sess.id,
            "items": [
                {
                    "item_id": f"canvas:{sess.id}:board",
                    "row_id": sess.id,
                    "column": "tldraw_document",
                    "label": f"Whiteboard ({sess.title})",
                    "current_value": f"snapshot seq #{snap_seq}",
                    "proposed_value": "empty canvas",
                    "proposed_action": "clear_canvas",
                }
            ],
        }
        canonical_state = {"session_id": sess.id, "latest_snapshot_seq": snap_seq}

    elif action_type == "revise_persona_memory":
        updates = changes.get("updates")
        if not isinstance(updates, list):
            raise GateValidationError("proposed_changes.updates must be a list")
        items = []
        for idx, upd in enumerate(updates):
            if not isinstance(upd, dict):
                continue
            pid = str(upd.get("persona_id") or "")
            topic = str(upd.get("topic_name") or "")
            delta = float(upd.get("comprehension_delta") or 0.0)
            note = str(upd.get("note") or "")
            items.append(
                {
                    "item_id": f"memory:{pid}:{idx}",
                    "row_id": pid,
                    "column": "comprehension_score",
                    "label": f"{pid} ({topic})",
                    "current_value": f"delta {delta:+.2f}",
                    "proposed_value": note,
                    "proposed_action": "upsert_memory",
                    "meta": {
                        "persona_id": pid,
                        "topic_name": topic,
                        "comprehension_delta": delta,
                        "note": note,
                    },
                }
            )
        diff_preview = {"session_id": session_id, "items": items}
        canonical_state = {"session_id": session_id, "items": items}
    else:
        raise GateValidationError(f"Unsupported action_type: {action_type}")

    mutation = ApprovalMutation(
        workspace_id=principal.workspace_id,
        requested_by_id=principal.user_id,
        action_type=action_type,
        target_table=target_table,
        diff_preview=diff_preview,
        payload_sha256=sha256_canonical(canonical_state),
        status="pending",
    )
    db.add(mutation)
    await db.commit()
    await db.refresh(mutation)
    return mutation


async def approve_and_execute_mutation(
    db: AsyncSession,
    principal: CurrentUser,
    mutation: ApprovalMutation,
    *,
    expected_payload_sha256: str,
    approved_item_ids: list[str],
    bus: SessionBusManager | None = None,
) -> ApprovalMutation:
    """Phase 2: Constant-time hash check against live DB state, then execute approved items."""
    if mutation.status != "pending":
        raise GateConflictError(f"Mutation already resolved with status '{mutation.status}'")
    if expected_payload_sha256 != mutation.payload_sha256:
        raise GateConflictError("Approval hash mismatch; refresh preview before approving")

    selected = set(approved_item_ids)
    items = list((mutation.diff_preview or {}).get("items", []))
    session_id = (mutation.diff_preview or {}).get("session_id")
    executed_ids: list[str] = []

    if mutation.action_type == "cleanup_unused_rows":
        _, live_state = await _snapshot_cleanup_candidates(
            db, principal.workspace_id, mutation.target_table, session_id=session_id
        )
        if not verify_approval_hash(mutation.payload_sha256, live_state):
            raise GateConflictError("Database state changed since preview (TOCTOU detected)")

        for item in items:
            if item["item_id"] not in selected:
                continue
            row_id = str(item["row_id"])
            action = str(item["proposed_action"])
            if mutation.target_table == "documents" and action == "delete_row":
                doc = await db.get(Document, row_id)
                if doc and doc.workspace_id == principal.workspace_id:
                    await db.delete(doc)
                    executed_ids.append(item["item_id"])
            elif mutation.target_table == "student_persona_memories":
                mem = await db.get(StudentPersonaMemory, row_id)
                if mem and mem.workspace_id == principal.workspace_id:
                    if action == "null_cell":
                        mem.persistent_notes = {"entries": []}
                    elif action == "delete_row":
                        await db.delete(mem)
                    executed_ids.append(item["item_id"])
            elif mutation.target_table == "sessions":
                sess = await db.get(Session, row_id)
                if sess and sess.workspace_id == principal.workspace_id and action == "null_cell":
                    sess.replay_audio_url = None
                    executed_ids.append(item["item_id"])

    elif mutation.action_type == "toggle_room_privacy":
        sess = await db.get(Session, str(session_id))
        if sess is None or sess.workspace_id != principal.workspace_id:
            raise GateConflictError("Session missing")
        if not verify_approval_hash(
            mutation.payload_sha256, {"session_id": sess.id, "is_public": sess.is_public}
        ):
            raise GateConflictError("Room privacy changed since preview")
        if items and items[0]["item_id"] in selected:
            sess.is_public = not sess.is_public
            executed_ids.append(items[0]["item_id"])

    elif mutation.action_type == "clear_canvas":
        sess = await db.get(Session, str(session_id))
        if sess is None or sess.workspace_id != principal.workspace_id:
            raise GateConflictError("Session missing")
        snap = await repository.get_latest_canvas_snapshot(db, sess.id)
        snap_seq = snap.seq_id if snap else 0
        if not verify_approval_hash(
            mutation.payload_sha256, {"session_id": sess.id, "latest_snapshot_seq": snap_seq}
        ):
            raise GateConflictError("Canvas changed since preview")
        if items and items[0]["item_id"] in selected:
            if bus is not None:
                room = await bus.get_or_load_room(
                    db, sess.id, sess.workspace_id, session=sess
                )
                await bus.publish_event(
                    db=db,
                    room=room,
                    actor_type=principal.role.value,
                    actor_id=principal.user_id,
                    event_type="canvas_snapshot",
                    payload={"shapes": [], "tldraw_document": {}, "cleared": True},
                )
            executed_ids.append(items[0]["item_id"])

    elif mutation.action_type == "revise_persona_memory":
        if not verify_approval_hash(
            mutation.payload_sha256, {"session_id": session_id, "items": items}
        ):
            raise GateConflictError("Memory proposal hash invalid")
        for item in items:
            if item["item_id"] not in selected:
                continue
            meta = item.get("meta") or {}
            await repository.upsert_persona_memory(
                db=db,
                workspace_id=principal.workspace_id,
                persona_id=str(meta.get("persona_id") or ""),
                user_id=principal.user_id,
                topic_name=str(meta.get("topic_name") or ""),
                comprehension_delta=float(meta.get("comprehension_delta") or 0.0),
                note=str(meta.get("note") or ""),
            )
            executed_ids.append(item["item_id"])

    mutation.status = "approved"
    mutation.approved_by_id = principal.user_id
    mutation.resolved_at = datetime.now(UTC)
    mutation.diff_preview = {**(mutation.diff_preview or {}), "executed_item_ids": executed_ids}
    await db.commit()
    await db.refresh(mutation)
    return mutation


async def reject_mutation(
    db: AsyncSession,
    principal: CurrentUser,
    mutation: ApprovalMutation,
) -> ApprovalMutation:
    """Reject a pending write gate mutation without modifying target state."""
    if mutation.status != "pending":
        raise GateConflictError(f"Mutation already resolved with status '{mutation.status}'")
    mutation.status = "rejected"
    mutation.approved_by_id = principal.user_id
    mutation.resolved_at = datetime.now(UTC)
    await db.commit()
    await db.refresh(mutation)
    return mutation
