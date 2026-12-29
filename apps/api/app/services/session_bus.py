"""Stateful classroom WebSocket bus, LangGraph coordinator runner, and DSA room runtime."""

import asyncio
import time
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Any

from fastapi import WebSocket
from sqlalchemy.ext.asyncio import AsyncSession

from app.agents.coordinator import ClassroomAgentState, build_classroom_graph
from app.agents.personas import ORDERED_PERSONA_IDS, PERSONAS
from app.core.config import Settings
from app.core.primitives import (
    BoundedEventWindow,
    CanvasShape,
    GlossaryTrie,
    HandRaiseItem,
    HandRaiseQueue,
    PersonaLifecycleFSM,
    PersonaState,
    SyllabusDAG,
    TokenBucket,
    extract_canvas_graph,
)
from app.db import repository
from app.db.models import Session
from app.services.doc_ingest import retrieve_grounded_chunks
from app.services.stt_verifier import apply_token_correction, verify_transcript_segment
from app.services.tts_pregen import build_tts_cue

PACING_PROFILES: dict[str, dict[str, float | int]] = {
    "quiet": {
        "min_gap_sec": 90.0,
        "cooldown_sec": 120.0,
        "min_new_words": 25,
        "max_raised_hands": 2,
    },
    "balanced": {
        "min_gap_sec": 45.0,
        "cooldown_sec": 90.0,
        "min_new_words": 18,
        "max_raised_hands": 2,
    },
    "active": {
        "min_gap_sec": 15.0,
        "cooldown_sec": 45.0,
        "min_new_words": 10,
        "max_raised_hands": 3,
    },
    "manual": {
        "min_gap_sec": 0.0,
        "cooldown_sec": 60.0,
        "min_new_words": 0,
        "max_raised_hands": 2,
    },
}


@dataclass
class RoomRuntime:
    """Per-session coordination runtime backed by bounded DSA structures and Postgres."""

    session_id: str
    workspace_id: str
    topic_title: str = ""
    target_level: str = "beginner"
    host_user_id: str = ""
    active_presenter_id: str = ""
    syllabus_topics: list[str] = field(default_factory=list)
    next_seq_id: int = 1
    connections: dict[str, WebSocket] = field(default_factory=dict)
    connected_roles: dict[str, str] = field(default_factory=dict)
    pending_baton_requests: set[str] = field(default_factory=set)
    event_window: BoundedEventWindow[dict[str, Any]] = field(
        default_factory=lambda: BoundedEventWindow(capacity=200)
    )
    transcript_window: BoundedEventWindow[dict[str, Any]] = field(
        default_factory=lambda: BoundedEventWindow(capacity=200)
    )
    glossary_trie: GlossaryTrie = field(default_factory=GlossaryTrie)
    syllabus_dag: SyllabusDAG = field(default_factory=SyllabusDAG)
    explained_terms: set[str] = field(default_factory=set)
    covered_topics: set[str] = field(default_factory=set)
    latest_semantic_summary: str = ""
    latest_canvas_image_b64: str | None = None
    recent_questions: list[str] = field(default_factory=list)
    active_questions: dict[str, dict[str, Any]] = field(default_factory=dict)
    hand_queue: HandRaiseQueue = field(default_factory=HandRaiseQueue)
    gatekeeper_bucket: TokenBucket = field(
        default_factory=lambda: TokenBucket(capacity=2.0, refill_per_sec=1.0 / 20.0)
    )
    pacing_mode: str = "quiet"
    last_auto_question_at: float = 0.0
    last_auto_eval_word_count: int = 0
    persona_fsms: dict[str, PersonaLifecycleFSM] = field(
        default_factory=lambda: {
            pid: PersonaLifecycleFSM(cooldown_seconds=120.0) for pid in ORDERED_PERSONA_IDS
        }
    )
    lock: asyncio.Lock = field(default_factory=asyncio.Lock)

    def allocate_seq_id(self) -> int:
        seq = self.next_seq_id
        self.next_seq_id += 1
        return seq

    def persona_states_snapshot(self) -> dict[str, str]:
        return {pid: fsm.state.value for pid, fsm in self.persona_fsms.items()}

    def connected_participants_list(self) -> list[dict[str, str]]:
        return [
            {"user_id": uid, "role": role}
            for uid, role in sorted(self.connected_roles.items())
        ]


def _seed_room_metadata(room: RoomRuntime, session: Session | None) -> None:
    if session is None:
        return
    room.topic_title = session.title
    room.target_level = session.target_level
    room.host_user_id = session.host_user_id
    room.active_presenter_id = session.active_presenter_id
    topics = session.syllabus_dag.get("topics") if isinstance(session.syllabus_dag, dict) else None
    if isinstance(topics, list):
        clean_topics = [str(t).strip() for t in topics if isinstance(t, str) and t.strip()]
        room.syllabus_topics = clean_topics
        prev: str | None = None
        for topic in clean_topics:
            room.glossary_trie.insert(topic)
            room.syllabus_dag.add_topic(topic, prerequisites=[prev] if prev else ())
            prev = topic


def _parse_canvas_shapes(raw_shapes: list[dict[str, Any]]) -> list[CanvasShape]:
    parsed: list[CanvasShape] = []
    for raw in raw_shapes:
        if not isinstance(raw, dict):
            continue
        parsed.append(
            CanvasShape(
                id=str(raw.get("id") or ""),
                kind=str(raw.get("kind") or "geo"),
                label=str(raw.get("label") or ""),
                x=float(raw.get("x") or 0.0),
                y=float(raw.get("y") or 0.0),
                w=float(raw.get("w") or 0.0),
                h=float(raw.get("h") or 0.0),
                from_id=str(raw["from_id"]) if raw.get("from_id") else None,
                to_id=str(raw["to_id"]) if raw.get("to_id") else None,
            )
        )
    return parsed


class SessionBusManager:
    """Manages active WebSocket classroom rooms and restart-safe state replay."""

    def __init__(self) -> None:
        self._rooms: dict[str, RoomRuntime] = {}
        self._global_lock = asyncio.Lock()

    async def get_or_load_room(
        self,
        db: AsyncSession,
        session_id: str,
        workspace_id: str,
        *,
        session: Session | None = None,
    ) -> RoomRuntime:
        async with self._global_lock:
            existing = self._rooms.get(session_id)
            if existing is not None:
                if session is not None and not existing.topic_title:
                    _seed_room_metadata(existing, session)
                return existing

            max_seq = await repository.get_max_event_seq_id(db, session_id)
            room = RoomRuntime(
                session_id=session_id,
                workspace_id=workspace_id,
                next_seq_id=max_seq + 1,
            )
            _seed_room_metadata(room, session)
            recent_events = await repository.list_events_since(
                db, session_id, max(0, max_seq - 200)
            )
            for ev in recent_events:
                envelope = {
                    "seq_id": ev.seq_id,
                    "session_id": ev.session_id,
                    "actor_type": ev.actor_type,
                    "actor_id": ev.actor_id,
                    "event_type": ev.event_type,
                    "payload": ev.payload,
                    "created_at": ev.created_at.isoformat(),
                }
                room.event_window.append(ev.seq_id, envelope)
                if ev.event_type == "transcript_chunk" and isinstance(ev.payload, dict):
                    verification = ev.payload.get("verification")
                    if isinstance(verification, dict):
                        room.transcript_window.append(ev.seq_id, dict(verification))
            latest_snap = await repository.get_latest_canvas_snapshot(db, session_id)
            if latest_snap is not None:
                if isinstance(latest_snap.semantic_graph, dict):
                    room.latest_semantic_summary = str(
                        latest_snap.semantic_graph.get("prompt_summary") or ""
                    )
                if latest_snap.image_storage_path:
                    room.latest_canvas_image_b64 = latest_snap.image_storage_path
            self._rooms[session_id] = room
            return room

    async def connect(
        self,
        db: AsyncSession,
        session_id: str,
        workspace_id: str,
        user_id: str,
        user_role: str,
        websocket: WebSocket,
        after_seq: int = 0,
        session: Session | None = None,
    ) -> RoomRuntime:
        await websocket.accept()
        room = await self.get_or_load_room(db, session_id, workspace_id, session=session)

        async with room.lock:
            room.connections[user_id] = websocket
            room.connected_roles[user_id] = user_role
            snapshot = await repository.get_latest_canvas_snapshot(db, session_id)
            if snapshot and isinstance(snapshot.semantic_graph, dict):
                summary = snapshot.semantic_graph.get("prompt_summary")
                if isinstance(summary, str):
                    room.latest_semantic_summary = summary

            missed = room.event_window.since(after_seq)
            if after_seq >= 0 and not missed and room.next_seq_id > 1:
                db_missed = await repository.list_events_since(db, session_id, after_seq)
                missed_payloads = [
                    {
                        "seq_id": ev.seq_id,
                        "session_id": ev.session_id,
                        "actor_type": ev.actor_type,
                        "actor_id": ev.actor_id,
                        "event_type": ev.event_type,
                        "payload": ev.payload,
                        "created_at": ev.created_at.isoformat(),
                    }
                    for ev in db_missed
                ]
            else:
                missed_payloads = [item for _, item in missed]

            sync_frame = {
                "seq_id": room.next_seq_id - 1,
                "session_id": session_id,
                "actor_type": "system",
                "actor_id": "session_bus",
                "event_type": "state_sync",
                "payload": {
                    "latest_snapshot": (
                        snapshot.tldraw_document
                        if (
                            snapshot
                            and isinstance(snapshot.tldraw_document, dict)
                            and snapshot.tldraw_document
                        )
                        else None
                    ),
                    "semantic_graph": snapshot.semantic_graph if snapshot else None,
                    "missed_events": missed_payloads,
                    "raised_hands": [
                        {
                            "actor_id": h.actor_id,
                            "actor_type": h.actor_type,
                            "urgency": h.urgency,
                            "question_preview": h.question_preview,
                            "seq_id": h.seq_id,
                        }
                        for h in room.hand_queue.ordered()
                    ],
                    "persona_states": room.persona_states_snapshot(),
                    "active_questions": dict(room.active_questions),
                    "connected_participants": room.connected_participants_list(),
                    "pending_baton_requests": sorted(room.pending_baton_requests),
                    "pacing_mode": room.pacing_mode,
                },
                "created_at": datetime.now(UTC).isoformat(),
            }
            await websocket.send_json(sync_frame)
            await self._fanout_presence(
                room,
                event_name="participant_joined",
                actor_id=user_id,
                exclude_user_id=user_id,
            )
        return room

    async def disconnect(self, session_id: str, user_id: str) -> None:
        room = self._rooms.get(session_id)
        if room is None:
            return
        async with room.lock:
            room.connections.pop(user_id, None)
            room.connected_roles.pop(user_id, None)
            room.pending_baton_requests.discard(user_id)
            await self._fanout_presence(
                room,
                event_name="participant_left",
                actor_id=user_id,
                exclude_user_id=user_id,
            )

    async def close_room(self, session_id: str) -> None:
        """Close open sockets and free the in-memory RoomRuntime for a completed session."""
        async with self._global_lock:
            room = self._rooms.pop(session_id, None)
        if room is None:
            return
        async with room.lock:
            sockets = list(room.connections.values())
            room.connections.clear()
            room.connected_roles.clear()
            room.pending_baton_requests.clear()
            room.active_questions.clear()
            room.latest_canvas_image_b64 = None
            room.hand_queue = HandRaiseQueue()

        notice = {
            "seq_id": 0,
            "session_id": session_id,
            "actor_type": "system",
            "actor_id": "system",
            "event_type": "session_completed",
            "payload": {"status": "completed"},
            "created_at": datetime.now(UTC).isoformat(),
        }
        for ws in sockets:
            try:
                await ws.send_json(notice)
            except Exception:
                pass
            try:
                await ws.close(code=4409, reason="Session completed")
            except Exception:
                pass

    async def _fanout_presence(
        self,
        room: RoomRuntime,
        *,
        event_name: str,
        actor_id: str,
        exclude_user_id: str | None = None,
    ) -> None:
        await self._fanout(
            room,
            {
                "seq_id": 0,
                "session_id": room.session_id,
                "actor_type": "system",
                "actor_id": actor_id,
                "event_type": event_name,
                "payload": {
                    "connected_participants": room.connected_participants_list(),
                    "pending_baton_requests": sorted(room.pending_baton_requests),
                    "pacing_mode": room.pacing_mode,
                },
                "created_at": datetime.now(UTC).isoformat(),
            },
            exclude_user_id=exclude_user_id,
        )

    async def evaluate_room_agents(
        self,
        db: AsyncSession,
        room: RoomRuntime,
        session: Session,
        settings: Settings,
        *,
        latest_text: str = "",
        current_topic: str = "",
        covered_topics: list[str] | None = None,
        manual_check: bool = False,
    ) -> list[dict[str, Any]]:
        """Run Two-Stage LangGraph Gatekeeper outside room.lock and emit hand_raise events."""
        if (
            isinstance(session.syllabus_dag, dict)
            and session.syllabus_dag.get("mode") == "interview"
        ):
            return []
        if not manual_check and settings.initial_listening_seconds > 0 and session.started_at:
            started = session.started_at
            if started.tzinfo is None:
                started = started.replace(tzinfo=UTC)
            elapsed = (datetime.now(UTC) - started).total_seconds()
            if elapsed < settings.initial_listening_seconds:
                return []

        async with room.lock:
            profile = PACING_PROFILES.get(room.pacing_mode, PACING_PROFILES["quiet"])
            if not manual_check:
                if room.pacing_mode == "manual":
                    return []
                if any(
                    fsm.state == PersonaState.SPEAKING for fsm in room.persona_fsms.values()
                ):
                    return []
                if len(room.hand_queue.ordered()) >= int(profile["max_raised_hands"]):
                    return []
                now_mono = time.monotonic()
                if (
                    room.last_auto_question_at > 0
                    and (now_mono - room.last_auto_question_at) < float(profile["min_gap_sec"])
                ):
                    return []

            if not room.gatekeeper_bucket.consume(1.0):
                if manual_check:
                    await self._fanout(
                        room,
                        {
                            "seq_id": 0,
                            "session_id": room.session_id,
                            "actor_type": "system",
                            "actor_id": "session_bus",
                            "event_type": "class_checked",
                            "payload": {
                                "raised_count": 0,
                                "persona_states": room.persona_states_snapshot(),
                                "note": "Slow down a moment before checking again.",
                            },
                            "created_at": datetime.now(UTC).isoformat(),
                        },
                    )
                return []
            if covered_topics:
                room.covered_topics.update(t.strip().lower() for t in covered_topics if t.strip())

            if manual_check:
                for fsm in room.persona_fsms.values():
                    if fsm.state == PersonaState.COOLDOWN:
                        fsm.transition(PersonaState.IDLE)

            transcript_lines = room.transcript_window.within_char_budget(
                1800,
                lambda item: str(item.get("full_text") or ""),
            )
            if latest_text.strip() and (
                not transcript_lines or transcript_lines[-1] != latest_text.strip()
            ):
                transcript_lines.append(latest_text.strip())

            combined_transcript = "\n".join(transcript_lines)
            total_words = len(combined_transcript.split())
            unexplained = room.glossary_trie.detect_unexplained_jargon(
                combined_transcript,
                room.explained_terms,
            )

            if (
                not manual_check
                and settings.app_env.lower() != "test"
                and not unexplained
                and (total_words - room.last_auto_eval_word_count) < int(profile["min_new_words"])
            ):
                return []

            target_topic = current_topic.strip() or (
                room.syllabus_topics[-1] if room.syllabus_topics else ""
            )
            if not target_topic:
                for topic in room.syllabus_topics:
                    if topic.lower() in combined_transcript.lower():
                        target_topic = topic
            else:
                for topic in room.syllabus_topics:
                    if topic.lower() in combined_transcript.lower():
                        target_topic = topic

            uncovered = (
                room.syllabus_dag.uncovered_prerequisites(target_topic, room.covered_topics)
                if target_topic
                else []
            )
            idle_personas = [
                pid for pid, fsm in room.persona_fsms.items() if fsm.state == PersonaState.IDLE
            ]
            snapshot_canvas = room.latest_semantic_summary
            snapshot_image = room.latest_canvas_image_b64
            recent_q = list(room.recent_questions[-20:])
            syllabus_list = list(room.syllabus_topics)
            current_states = room.persona_states_snapshot()

            has_canvas_content = bool(
                (snapshot_canvas.strip() and snapshot_canvas.strip() != "(Blank canvas)")
                or snapshot_image
            )
            if not idle_personas or (not combined_transcript.strip() and not has_canvas_content):
                if manual_check:
                    reason = (
                        "Teach on the whiteboard or send an explanation first."
                        if not combined_transcript.strip() and not has_canvas_content
                        else "All students are already engaged or muted."
                    )
                    await self._fanout(
                        room,
                        {
                            "seq_id": 0,
                            "session_id": room.session_id,
                            "actor_type": "system",
                            "actor_id": "session_bus",
                            "event_type": "class_checked",
                            "payload": {
                                "raised_count": 0,
                                "persona_states": current_states,
                                "note": reason,
                            },
                            "created_at": datetime.now(UTC).isoformat(),
                        },
                    )
                return []

            if manual_check:
                thinking_states = {
                    **current_states,
                    **{pid: PersonaState.DRAFTING.value for pid in idle_personas[:2]},
                }
                await self._fanout(
                    room,
                    {
                        "seq_id": 0,
                        "session_id": room.session_id,
                        "actor_type": "system",
                        "actor_id": "session_bus",
                        "event_type": "class_checking",
                        "payload": {"persona_states": thinking_states},
                        "created_at": datetime.now(UTC).isoformat(),
                    },
                )

        emitted: list[dict[str, Any]] = []
        try:
            memory_rows = await repository.get_persona_memories(
                db, session.workspace_id, session.host_user_id, session.title
            )
            memory_notes = {
                pid: "; ".join(mem.persistent_notes.get("entries", [])[-3:])
                for pid, mem in memory_rows.items()
            }
            grounded_chunks = await retrieve_grounded_chunks(
                db,
                settings,
                workspace_id=session.workspace_id,
                query_text=combined_transcript or session.title,
                session_id=session.id,
                top_k=4,
            )

            graph = build_classroom_graph(settings)
            initial_state: ClassroomAgentState = {
                "session_id": room.session_id,
                "topic": session.title,
                "target_level": session.target_level,
                "syllabus_topics": syllabus_list,
                "uncovered_prerequisites": uncovered,
                "recent_transcript": combined_transcript,
                "canvas_summary": snapshot_canvas,
                "unexplained_jargon": unexplained,
                "grounded_chunks": grounded_chunks,
                "persona_memories": memory_notes,
                "idle_personas": idle_personas,
                "recent_questions": recent_q,
                "canvas_image_b64": snapshot_image,
                "manual_check": manual_check,
                "max_select": 2 if manual_check else 1,
                "selected_personas": [],
                "decisions": {},
                "approved_raises": [],
            }

            result = await graph.ainvoke(initial_state)
            approved = result.get("approved_raises", [])

            for item in approved:
                pid = str(item["persona_id"])
                question_text = str(item["question_text"])
                envelope = await self.publish_event(
                    db=db,
                    room=room,
                    actor_type="ai_student",
                    actor_id=pid,
                    event_type="hand_raise",
                    payload={
                        "target_actor_id": pid,
                        "urgency": float(item["urgency"]),
                        "question_preview": question_text,
                        "question_text": question_text,
                        "trigger_reason": str(item["trigger_reason"]),
                        "citation_ids": list(item["citation_ids"]),
                        "tts_cue": item["tts_cue"],
                    },
                )
                emitted.append(envelope)
            if not manual_check and emitted:
                async with room.lock:
                    room.last_auto_question_at = time.monotonic()
                    room.last_auto_eval_word_count = total_words
            return emitted
        finally:
            if manual_check:
                async with room.lock:
                    note = (
                        f"{len(emitted)} student(s) raised a hand."
                        if emitted
                        else "Checked class — students are following along right now."
                    )
                    await self._fanout(
                        room,
                        {
                            "seq_id": 0,
                            "session_id": room.session_id,
                            "actor_type": "system",
                            "actor_id": "session_bus",
                            "event_type": "class_checked",
                            "payload": {
                                "raised_count": len(emitted),
                                "persona_states": room.persona_states_snapshot(),
                                "note": note,
                            },
                            "created_at": datetime.now(UTC).isoformat(),
                        },
                    )

    async def set_pacing_mode(self, room: RoomRuntime, mode: str) -> str:
        """Update classroom AI question pacing mode and fan out to connected clients."""
        normalized = mode.strip().lower()
        if normalized not in PACING_PROFILES:
            normalized = "quiet"
        profile = PACING_PROFILES[normalized]
        async with room.lock:
            room.pacing_mode = normalized
            cooldown = float(profile["cooldown_sec"])
            for fsm in room.persona_fsms.values():
                fsm.set_cooldown_seconds(cooldown)
            await self._fanout(
                room,
                {
                    "seq_id": 0,
                    "session_id": room.session_id,
                    "actor_type": "system",
                    "actor_id": "session_bus",
                    "event_type": "pacing_updated",
                    "payload": {"pacing_mode": normalized},
                    "created_at": datetime.now(UTC).isoformat(),
                },
            )
        return normalized

    async def publish_event(
        self,
        db: AsyncSession,
        room: RoomRuntime,
        actor_type: str,
        actor_id: str,
        event_type: str,
        payload: dict[str, Any],
        *,
        stt_threshold: float = 0.85,
    ) -> dict[str, Any]:
        """Assign monotonic seq_id, update DSA primitives, persist, and broadcast."""
        memory_update: tuple[str, str] | None = None

        async with room.lock:
            seq_id = room.allocate_seq_id()
            enriched_payload = dict(payload)

            if event_type in ("canvas_delta", "canvas_snapshot"):
                if enriched_payload.get("cleared"):
                    room.latest_canvas_image_b64 = None
                    room.latest_semantic_summary = "(Blank canvas)"
                raw_image = enriched_payload.pop("image_data_url", None)
                if (
                    isinstance(raw_image, str)
                    and raw_image.startswith("data:image/png;base64,")
                    and len(raw_image) <= 500_000
                ):
                    room.latest_canvas_image_b64 = raw_image
                raw_shapes = enriched_payload.get("shapes")
                if isinstance(raw_shapes, list):
                    summary = extract_canvas_graph(_parse_canvas_shapes(raw_shapes))
                    prompt_summary = summary.to_prompt_summary()
                    room.latest_semantic_summary = prompt_summary
                    enriched_payload["semantic_graph"] = {
                        "nodes": list(summary.nodes),
                        "edges": [list(edge) for edge in summary.edges],
                        "clusters": [list(group) for group in summary.clusters],
                        "prompt_summary": prompt_summary,
                    }
                if event_type == "canvas_snapshot":
                    tldraw_doc = enriched_payload.get("tldraw_document") or {}
                    await repository.save_canvas_snapshot(
                        db=db,
                        workspace_id=room.workspace_id,
                        session_id=room.session_id,
                        seq_id=seq_id,
                        semantic_graph=enriched_payload.get("semantic_graph") or {},
                        tldraw_document=tldraw_doc if isinstance(tldraw_doc, dict) else {},
                        image_storage_path=room.latest_canvas_image_b64,
                    )

            elif event_type == "transcript_chunk":
                raw_text = str(enriched_payload.get("text") or "")
                raw_words = enriched_payload.get("words")
                default_conf = float(enriched_payload.get("confidence", 1.0))
                verified = verify_transcript_segment(
                    room.glossary_trie,
                    room.explained_terms,
                    raw_text=raw_text,
                    words=raw_words if isinstance(raw_words, list) else None,
                    default_confidence=default_conf,
                    threshold=stt_threshold,
                )
                verification_dict = verified.to_payload()
                verification_dict["seq_id"] = seq_id
                enriched_payload["text"] = verified.full_text
                enriched_payload["verification"] = verification_dict
                room.transcript_window.append(seq_id, verification_dict)

            elif event_type == "transcript_correction":
                target_seq = int(enriched_payload.get("target_seq_id") or 0)
                token_index = int(enriched_payload.get("token_index") or 0)
                corrected_word = str(enriched_payload.get("corrected_word") or "")
                matches = [
                    item
                    for sid, item in room.transcript_window.since(target_seq - 1)
                    if sid == target_seq
                ]
                if matches and corrected_word.strip():
                    updated_tokens, rebuilt_text = apply_token_correction(
                        matches[0].get("tokens", []),
                        token_index,
                        corrected_word,
                    )
                    matches[0]["tokens"] = updated_tokens
                    matches[0]["full_text"] = rebuilt_text
                    matches[0]["uncertain_count"] = sum(
                        1 for t in updated_tokens if t.get("status") == "uncertain"
                    )
                    enriched_payload["tokens"] = updated_tokens
                    enriched_payload["full_text"] = rebuilt_text
                    enriched_payload["target_seq_id"] = target_seq

            elif event_type == "hand_raise":
                target_id = str(enriched_payload.get("target_actor_id") or actor_id)
                urgency = float(enriched_payload.get("urgency") or 0.7)
                preview = str(
                    enriched_payload.get("question_preview")
                    or enriched_payload.get("question_text")
                    or ""
                )
                citation_ids = tuple(
                    str(c) for c in (enriched_payload.get("citation_ids") or [])
                )
                priority = PERSONA_PRIORITIES_VAL(target_id)
                room.hand_queue.push(
                    HandRaiseItem(
                        actor_id=target_id,
                        actor_type=actor_type,
                        urgency=urgency,
                        persona_priority=priority,
                        seq_id=seq_id,
                        question_preview=preview,
                        citation_ids=citation_ids,
                    )
                )
                if preview:
                    room.recent_questions.append(preview)
                    room.recent_questions = room.recent_questions[-20:]
                    room.active_questions[target_id] = {
                        "question_text": preview,
                        "trigger_reason": str(enriched_payload.get("trigger_reason") or ""),
                        "citation_ids": list(citation_ids),
                        "tts_cue": enriched_payload.get("tts_cue")
                        or build_tts_cue(target_id, preview),
                    }

                if target_id in room.persona_fsms:
                    fsm = room.persona_fsms[target_id]
                    if fsm.state == PersonaState.IDLE:
                        fsm.transition(PersonaState.DRAFTING)
                    if fsm.state == PersonaState.DRAFTING:
                        fsm.transition(PersonaState.HAND_RAISED)

            elif event_type == "grant_floor":
                target_id = str(enriched_payload.get("target_actor_id") or "")
                for other_id, other_fsm in room.persona_fsms.items():
                    if other_id != target_id and other_fsm.state == PersonaState.SPEAKING:
                        other_fsm.transition(PersonaState.COOLDOWN)
                        room.active_questions.pop(other_id, None)
                stored = room.active_questions.get(target_id) or {}
                spoken_text = str(
                    enriched_payload.get("question_text") or stored.get("question_text") or ""
                )
                for h in room.hand_queue.ordered():
                    if h.actor_id == target_id and not spoken_text:
                        spoken_text = h.question_preview
                room.hand_queue.remove(target_id)
                if target_id in room.persona_fsms:
                    fsm = room.persona_fsms[target_id]
                    if fsm.state == PersonaState.HAND_RAISED:
                        fsm.transition(PersonaState.SPEAKING)
                if spoken_text:
                    enriched_payload["question_text"] = spoken_text
                    enriched_payload["trigger_reason"] = str(stored.get("trigger_reason") or "")
                    enriched_payload["citation_ids"] = list(stored.get("citation_ids") or [])
                    enriched_payload["tts_cue"] = stored.get("tts_cue") or build_tts_cue(
                        target_id, spoken_text
                    )

            elif event_type == "hand_lower":
                target_id = str(enriched_payload.get("target_actor_id") or actor_id)
                room.hand_queue.remove(target_id)
                stored_q: dict[str, Any] = room.active_questions.pop(target_id, {})
                if target_id in room.persona_fsms:
                    fsm = room.persona_fsms[target_id]
                    if fsm.state == PersonaState.SPEAKING:
                        fsm.transition(PersonaState.COOLDOWN)
                        if stored_q and room.host_user_id and room.topic_title:
                            memory_update = (
                                target_id,
                                f"Resolved: {stored_q.get('question_text', '')}",
                            )
                    elif fsm.state in (PersonaState.HAND_RAISED, PersonaState.DRAFTING):
                        fsm.transition(PersonaState.IDLE)

            elif event_type == "baton_request":
                room.pending_baton_requests.add(actor_id)
                enriched_payload["requester_id"] = actor_id

            elif event_type == "baton_transfer":
                new_presenter = str(enriched_payload.get("active_presenter_id") or "")
                if new_presenter:
                    room.active_presenter_id = new_presenter
                room.pending_baton_requests.discard(new_presenter)

            enriched_payload["raised_hands_count"] = len(room.hand_queue)
            enriched_payload["persona_states"] = room.persona_states_snapshot()
            enriched_payload["pending_baton_requests"] = sorted(room.pending_baton_requests)

            event_record = await repository.append_interaction_event(
                db=db,
                workspace_id=room.workspace_id,
                session_id=room.session_id,
                seq_id=seq_id,
                actor_type=actor_type,
                actor_id=actor_id,
                event_type=event_type,
                payload=enriched_payload,
            )

            envelope = {
                "seq_id": event_record.seq_id,
                "session_id": event_record.session_id,
                "actor_type": event_record.actor_type,
                "actor_id": event_record.actor_id,
                "event_type": event_record.event_type,
                "payload": event_record.payload,
                "created_at": event_record.created_at.isoformat(),
            }
            room.event_window.append(seq_id, envelope)
            if memory_update is not None:
                pid, note = memory_update
                await repository.upsert_persona_memory(
                    db=db,
                    workspace_id=room.workspace_id,
                    persona_id=pid,
                    user_id=room.host_user_id,
                    topic_name=room.topic_title,
                    comprehension_delta=0.15,
                    note=note,
                )
            await self._fanout(room, envelope)
        return envelope

    @staticmethod
    async def _fanout(
        room: RoomRuntime,
        message: dict[str, Any],
        *,
        exclude_user_id: str | None = None,
    ) -> None:
        stale_users: list[str] = []
        for uid, ws in room.connections.items():
            if exclude_user_id is not None and uid == exclude_user_id:
                continue
            try:
                await ws.send_json(message)
            except Exception:
                stale_users.append(uid)
        for uid in stale_users:
            room.connections.pop(uid, None)
            room.connected_roles.pop(uid, None)


def PERSONA_PRIORITIES_VAL(actor_id: str) -> int:
    spec = PERSONAS.get(actor_id)
    return spec.priority if spec is not None else 99
