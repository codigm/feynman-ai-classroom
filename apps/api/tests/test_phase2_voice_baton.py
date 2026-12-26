"""Tests for Phase 2: LiveKit token minting, STT confidence verification, and baton requests."""

from collections.abc import Generator
from pathlib import Path

import jwt
import pytest
from fastapi.testclient import TestClient

from app.core.config import Settings, get_settings
from app.main import create_app


@pytest.fixture()
def client_with_livekit(tmp_path: Path) -> Generator[TestClient, None, None]:
    db_file = tmp_path / "test_phase2.db"
    test_settings = Settings(
        app_env="test",
        auth_dev_bypass=True,
        database_url=f"sqlite+aiosqlite:///{db_file}",
        livekit_url="wss://livekit.example.invalid",
        livekit_api_key="lk_test_key",
        livekit_api_secret="super_secret_livekit_signing_key_123456",
        stt_confidence_threshold=0.85,
    )
    get_settings.cache_clear()
    app = create_app(test_settings)
    with TestClient(app) as tc:
        yield tc
    get_settings.cache_clear()


@pytest.fixture()
def client_fallback(tmp_path: Path) -> Generator[TestClient, None, None]:
    db_file = tmp_path / "test_phase2_fallback.db"
    test_settings = Settings(
        app_env="test",
        auth_dev_bypass=True,
        database_url=f"sqlite+aiosqlite:///{db_file}",
        livekit_url="",
        livekit_api_key="",
        livekit_api_secret="",
    )
    get_settings.cache_clear()
    app = create_app(test_settings)
    with TestClient(app) as tc:
        yield tc
    get_settings.cache_clear()


def test_livekit_token_minting_and_fallback(
    client_with_livekit: TestClient,
    client_fallback: TestClient,
) -> None:
    teacher_hdr = {"x-dev-user-id": "alice", "x-dev-workspace-id": "ws-1", "x-dev-role": "teacher"}
    peer_hdr = {"x-dev-user-id": "bob", "x-dev-workspace-id": "ws-2", "x-dev-role": "peer_student"}

    res = client_with_livekit.post(
        "/api/v1/sessions",
        headers=teacher_hdr,
        json={"title": "Heuristics", "target_level": "beginner", "is_public": True},
    )
    session_id = res.json()["id"]

    # Teacher gets LiveKit publish grant
    lk_teacher = client_with_livekit.post(
        f"/api/v1/sessions/{session_id}/livekit-token",
        headers=teacher_hdr,
    )
    assert lk_teacher.status_code == 200
    body = lk_teacher.json()
    assert body["mode"] == "livekit"
    assert body["can_publish"] is True
    claims = jwt.decode(
        body["token"],
        "super_secret_livekit_signing_key_123456",
        algorithms=["HS256"],
    )
    assert claims["video"]["room"] == session_id
    assert claims["video"]["canPublish"] is True

    # Peer student receives subscribe-only LiveKit token until holding baton
    lk_peer = client_with_livekit.post(
        f"/api/v1/sessions/{session_id}/livekit-token",
        headers=peer_hdr,
    )
    assert lk_peer.status_code == 200
    assert lk_peer.json()["can_publish"] is False

    # Fallback mode when LiveKit keys are omitted
    res_fb = client_fallback.post(
        "/api/v1/sessions",
        headers=teacher_hdr,
        json={"title": "Heuristics", "target_level": "beginner", "is_public": False},
    )
    fb_tok = client_fallback.post(
        f"/api/v1/sessions/{res_fb.json()['id']}/livekit-token",
        headers=teacher_hdr,
    )
    assert fb_tok.status_code == 200
    assert fb_tok.json()["mode"] == "browser_fallback"
    assert fb_tok.json()["token"] is None


def test_stt_verification_ticker_correction_and_baton_request(
    client_fallback: TestClient,
) -> None:
    teacher_hdr = {"x-dev-user-id": "alice", "x-dev-workspace-id": "ws-1", "x-dev-role": "teacher"}

    res = client_fallback.post(
        "/api/v1/sessions",
        headers=teacher_hdr,
        json={
            "title": "Graph Search",
            "target_level": "beginner",
            "syllabus_topics": ["Heuristic", "Dijkstra"],
            "is_public": True,
        },
    )
    session_id = res.json()["id"]

    # Seed custom glossary term and mark Dijkstra already explained
    g_res = client_fallback.post(
        f"/api/v1/sessions/{session_id}/glossary",
        headers=teacher_hdr,
        json={"terms": ["Admissible"], "explained_terms": ["dijkstra"]},
    )
    assert g_res.status_code == 200
    assert g_res.json()["added_terms"] == 1

    with (
        client_fallback.websocket_connect(
            f"/ws/sessions/{session_id}?dev_user_id=alice&dev_workspace_id=ws-1&dev_role=teacher"
        ) as ws_alice,
        client_fallback.websocket_connect(
            f"/ws/sessions/{session_id}?dev_user_id=bob&dev_workspace_id=ws-2&dev_role=peer_student"
        ) as ws_bob,
    ):
        _sync_a = ws_alice.receive_json()
        _sync_b = ws_bob.receive_json()
        presence_a = ws_alice.receive_json()
        assert presence_a["event_type"] == "participant_joined"

        # Verify connected participants endpoint lists both alice and bob
        p_res = client_fallback.get(
            f"/api/v1/sessions/{session_id}/participants",
            headers=teacher_hdr,
        )
        assert p_res.status_code == 200
        connected_ids = {p["user_id"] for p in p_res.json()["connected"]}
        assert connected_ids == {"alice", "bob"}

        # Send STT chunk with low-confidence misspelling "hueristic"
        ws_alice.send_json(
            {
                "event_type": "transcript_chunk",
                "payload": {
                    "words": [
                        {"text": "A*", "confidence": 0.96},
                        {"text": "uses", "confidence": 0.99},
                        {"text": "a", "confidence": 0.98},
                        {"text": "hueristic", "confidence": 0.54},
                    ]
                },
            }
        )
        ev_a = ws_alice.receive_json()
        ev_b = ws_bob.receive_json()
        assert ev_a["event_type"] == "transcript_chunk"
        ver = ev_b["payload"]["verification"]
        assert ver["uncertain_count"] == 1
        assert ver["tokens"][3]["status"] == "uncertain"
        assert str(ver["tokens"][3]["suggestion"]).lower() == "heuristic"

        # Inline fix by presenter turns token 3 into corrected + confidence 1.0
        ws_alice.send_json(
            {
                "event_type": "transcript_correction",
                "payload": {
                    "target_seq_id": ev_a["seq_id"],
                    "token_index": 3,
                    "corrected_word": "Heuristic",
                },
            }
        )
        corr_a = ws_alice.receive_json()
        corr_b = ws_bob.receive_json()
        assert corr_a["event_type"] == "transcript_correction"
        assert corr_b["payload"]["full_text"] == "A* uses a Heuristic"
        assert corr_b["payload"]["tokens"][3]["status"] == "corrected"

        # Peer bob requests the Presenter Baton
        ws_bob.send_json({"event_type": "baton_request", "payload": {}})
        req_a = ws_alice.receive_json()
        _req_b = ws_bob.receive_json()
        assert req_a["event_type"] == "baton_request"
        assert "bob" in req_a["payload"]["pending_baton_requests"]

    # Voice transcription fallback endpoint validates audio & handles offline cleanly
    empty_audio = client_fallback.post(
        f"/api/v1/sessions/{session_id}/voice/transcribe",
        headers=teacher_hdr,
        files={"file": ("empty.webm", b"", "audio/webm")},
    )
    assert empty_audio.status_code == 400

    valid_audio = client_fallback.post(
        f"/api/v1/sessions/{session_id}/voice/transcribe",
        headers=teacher_hdr,
        files={"file": ("clip.webm", b"\x1a\x45\xdf\xa3stub-audio", "audio/webm")},
    )
    assert valid_audio.status_code == 200
    assert valid_audio.json()["available"] is False
    assert valid_audio.json()["text"] == ""
