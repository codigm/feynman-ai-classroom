"""Real-time WebSocket endpoint synchronizing tldraw canvas, events, and hand queue."""

from fastapi import APIRouter, HTTPException, WebSocket, WebSocketDisconnect, status

from app.core.ai_override import (
    AIProviderOverride,
    build_ai_override,
    reset_ai_override,
    set_ai_override,
)
from app.core.auth import Role, get_ws_user
from app.core.config import Settings, get_settings
from app.db import repository
from app.db.session import get_session_factory
from app.services.session_bus import SessionBusManager

router = APIRouter(tags=["websocket"])


@router.websocket("/ws/sessions/{session_id}")
async def classroom_websocket(websocket: WebSocket, session_id: str) -> None:
    """Bidirectional event stream supporting reconnect replay via ?after_seq=N."""
    settings: Settings = getattr(websocket.app.state, "settings", None) or get_settings()
    try:
        user = await get_ws_user(websocket, settings)
    except HTTPException:
        await websocket.close(code=status.WS_1008_POLICY_VIOLATION)
        return

    after_seq_raw = websocket.query_params.get("after_seq", "0")
    after_seq = int(after_seq_raw) if after_seq_raw.isdigit() else 0

    factory = get_session_factory(settings.database_url)
    bus: SessionBusManager = websocket.app.state.session_bus

    async with factory() as db:
        session = await repository.get_session_for_access(db, session_id, user)
        if session is None:
            await websocket.close(code=status.WS_1008_POLICY_VIOLATION)
            return
        if session.status == "completed":
            await websocket.accept()
            await websocket.close(code=4409, reason="Session completed")
            return

        await repository.ensure_session_participant(db, session, user)
        room = await bus.connect(
            db=db,
            session_id=session.id,
            workspace_id=session.workspace_id,
            user_id=user.user_id,
            user_role=user.role.value,
            websocket=websocket,
            after_seq=after_seq,
            session=session,
        )

    connection_ai_override: AIProviderOverride | None = None
    try:
        while True:
            incoming = await websocket.receive_json()
            if not isinstance(incoming, dict):
                continue
            event_type = str(incoming.get("event_type") or "canvas_delta")
            payload = incoming.get("payload")
            if not isinstance(payload, dict):
                payload = {}

            if event_type == "configure_ai":
                try:
                    connection_ai_override = build_ai_override(
                        provider_raw=str(payload.get("provider") or ""),
                        api_key_raw=str(payload.get("api_key") or ""),
                        model_raw=str(payload.get("model") or ""),
                        base_url_raw=str(payload.get("base_url") or ""),
                        settings=settings,
                    )
                except ValueError as exc:
                    await websocket.send_json(
                        {
                            "seq_id": 0,
                            "session_id": session_id,
                            "actor_type": "system",
                            "actor_id": "session_bus",
                            "event_type": "action_rejected",
                            "payload": {"detail": str(exc)},
                        }
                    )
                continue

            live_presenter = room.active_presenter_id or session.active_presenter_id
            is_presenter_or_host = user.user_id in (live_presenter, session.host_user_id)
            is_moderator = is_presenter_or_host or (
                user.workspace_id == session.workspace_id and user.role == Role.TEACHER
            )

            if event_type in ("canvas_delta", "canvas_snapshot") and not is_presenter_or_host:
                await websocket.send_json(
                    {
                        "seq_id": 0,
                        "session_id": session_id,
                        "actor_type": "system",
                        "actor_id": "session_bus",
                        "event_type": "action_rejected",
                        "payload": {
                            "detail": "Whiteboard edits require the Presenter Baton.",
                        },
                    }
                )
                continue

            if (
                event_type
                in (
                    "grant_floor",
                    "hand_lower",
                    "transcript_correction",
                    "evaluate_classroom",
                    "set_pacing_mode",
                )
                and not is_moderator
            ):
                await websocket.send_json(
                    {
                        "seq_id": 0,
                        "session_id": session_id,
                        "actor_type": "system",
                        "actor_id": "session_bus",
                        "event_type": "action_rejected",
                        "payload": {
                            "detail": "Only the host, active presenter, or teacher can moderate.",
                        },
                    }
                )
                continue

            async with factory() as db:
                if event_type == "set_pacing_mode":
                    updated_mode = await bus.set_pacing_mode(
                        room, str(payload.get("pacing_mode") or "quiet")
                    )
                    if room.connections.get(user.user_id) is not websocket:
                        await websocket.send_json(
                            {
                                "seq_id": 0,
                                "session_id": session_id,
                                "actor_type": "system",
                                "actor_id": "session_bus",
                                "event_type": "pacing_updated",
                                "payload": {"pacing_mode": updated_mode},
                            }
                        )
                elif event_type == "evaluate_classroom":
                    token = set_ai_override(connection_ai_override)
                    try:
                        await bus.evaluate_room_agents(
                            db=db,
                            room=room,
                            session=session,
                            settings=settings,
                            latest_text=str(payload.get("latest_text") or ""),
                            current_topic=str(payload.get("current_topic") or ""),
                            manual_check=True,
                        )
                    finally:
                        reset_ai_override(token)
                else:
                    await bus.publish_event(
                        db=db,
                        room=room,
                        actor_type=user.role.value,
                        actor_id=user.user_id,
                        event_type=event_type,
                        payload=payload,
                        stt_threshold=settings.stt_confidence_threshold,
                    )
                    if event_type == "transcript_chunk" and payload.get("evaluate_agents") is True:
                        token = set_ai_override(connection_ai_override)
                        try:
                            await bus.evaluate_room_agents(
                                db=db,
                                room=room,
                                session=session,
                                settings=settings,
                            )
                        finally:
                            reset_ai_override(token)
    except (WebSocketDisconnect, RuntimeError):
        await bus.disconnect(session_id, user.user_id)
