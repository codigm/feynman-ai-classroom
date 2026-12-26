"""Tests for Phase 5: Two-Phase Granular Approval Gate, Evaluator, and PDF Export."""

from collections.abc import Generator
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.core.config import Settings, get_settings
from app.main import create_app


@pytest.fixture()
def client(tmp_path: Path) -> Generator[TestClient, None, None]:
    db_file = tmp_path / "test_phase5.db"
    test_settings = Settings(
        app_env="test",
        auth_dev_bypass=True,
        database_url=f"sqlite+aiosqlite:///{db_file}",
    )
    get_settings.cache_clear()
    app = create_app(test_settings)
    with TestClient(app) as tc:
        yield tc
    get_settings.cache_clear()


def test_granular_per_cell_approval_gate_and_toctou_rejection(client: TestClient) -> None:
    hdr = {"x-dev-user-id": "alice", "x-dev-workspace-id": "ws-1", "x-dev-role": "teacher"}
    s_res = client.post(
        "/api/v1/sessions",
        headers=hdr,
        json={"title": "Hashing", "target_level": "beginner", "is_public": False},
    )
    session_id = s_res.json()["id"]

    # Upload 2 documents in this session
    for title in ("Doc A", "Doc B"):
        up = client.post(
            f"/api/v1/sessions/{session_id}/context/upload",
            headers=hdr,
            data={"title": title, "text_content": f"# {title}\n\nSome content for {title}."},
        )
        assert up.status_code == 200

    # Phase 1: Prepare cleanup gate for documents
    prep = client.post(
        "/api/v1/gates/prepare",
        headers=hdr,
        json={
            "action_type": "cleanup_unused_rows",
            "target_table": "documents",
            "session_id": session_id,
        },
    )
    assert prep.status_code == 201
    gate = prep.json()
    items = gate["diff_preview"]["items"]
    assert len(items) == 2

    # Wrong hash must fail with 409 Conflict
    bad_approve = client.post(
        f"/api/v1/gates/{gate['id']}/approve",
        headers=hdr,
        json={
            "expected_payload_sha256": "0" * 64,
            "approved_item_ids": [items[0]["item_id"]],
        },
    )
    assert bad_approve.status_code == 409

    # Approve ONLY item 0 (keep Doc B untouched!)
    ok_approve = client.post(
        f"/api/v1/gates/{gate['id']}/approve",
        headers=hdr,
        json={
            "expected_payload_sha256": gate["payload_sha256"],
            "approved_item_ids": [items[0]["item_id"]],
        },
    )
    assert ok_approve.status_code == 200
    assert ok_approve.json()["status"] == "approved"
    assert ok_approve.json()["diff_preview"]["executed_item_ids"] == [items[0]["item_id"]]

    # Doc B must still remain in session context!
    ctx = client.get(f"/api/v1/sessions/{session_id}/context", headers=hdr)
    assert len(ctx.json()["documents"]) == 1

    # Prepare privacy toggle -> test rejection leaves room private
    priv_prep = client.post(
        "/api/v1/gates/prepare",
        headers=hdr,
        json={
            "action_type": "toggle_room_privacy",
            "target_table": "sessions",
            "session_id": session_id,
        },
    )
    assert priv_prep.status_code == 201
    rej = client.post(f"/api/v1/gates/{priv_prep.json()['id']}/reject", headers=hdr)
    assert rej.status_code == 200
    assert rej.json()["status"] == "rejected"
    assert client.get(f"/api/v1/sessions/{session_id}", headers=hdr).json()["is_public"] is False


def test_post_session_evaluator_replay_and_pdf_export(client: TestClient) -> None:
    hdr = {"x-dev-user-id": "alice", "x-dev-workspace-id": "ws-1", "x-dev-role": "teacher"}
    s_res = client.post(
        "/api/v1/sessions",
        headers=hdr,
        json={
            "title": "Binary Trees",
            "target_level": "beginner",
            "syllabus_topics": ["Nodes", "Recursion", "AVL Balancing"],
            "is_public": False,
        },
    )
    session_id = s_res.json()["id"]

    with client.websocket_connect(
        f"/ws/sessions/{session_id}?dev_user_id=alice&dev_workspace_id=ws-1&dev_role=teacher"
    ) as ws:
        _sync = ws.receive_json()
        ws.send_json(
            {
                "event_type": "transcript_chunk",
                "payload": {
                    "text": "Every tree has nodes connected via recursion.",
                    "confidence": 0.99,
                },
            }
        )
        _ = ws.receive_json()
        ws.send_json(
            {
                "event_type": "canvas_snapshot",
                "payload": {
                    "shapes": [
                        {
                            "id": "1",
                            "kind": "geo",
                            "label": "Root Node",
                            "x": 0,
                            "y": 0,
                            "w": 80,
                            "h": 40,
                        }
                    ],
                    "tldraw_document": {"store": {}},
                },
            }
        )
        _ = ws.receive_json()

    eval_res = client.post(f"/api/v1/sessions/{session_id}/evaluate", headers=hdr)
    assert eval_res.status_code == 200
    report = eval_res.json()
    assert report["overall_score"] > 0.0
    topics_status = {t["topic"]: t["status"] for t in report["syllabus_coverage"]["topics"]}
    assert topics_status["nodes"] == "covered"
    assert topics_status["avl balancing"] == "missed"
    assert any("avl balancing" in g.lower() for g in report["gaps_identified"])

    # Fetch JSON report + replay events + canvas snapshots
    rep_res = client.get(f"/api/v1/sessions/{session_id}/report", headers=hdr)
    assert rep_res.status_code == 200
    assert len(rep_res.json()["replay_events"]) == 2
    assert len(rep_res.json()["canvas_snapshots"]) == 1
    assert "Root Node" in rep_res.json()["canvas_snapshots"][0]["prompt_summary"]

    # Export valid PDF bytes
    pdf_res = client.get(f"/api/v1/sessions/{session_id}/report/pdf", headers=hdr)
    assert pdf_res.status_code == 200
    assert pdf_res.headers["content-type"] == "application/pdf"
    assert pdf_res.content.startswith(b"%PDF-1.4")
    assert b"%%EOF" in pdf_res.content

    # Upload audio replay and verify tenant-scoped streaming + cleanup
    up_audio = client.post(
        f"/api/v1/sessions/{session_id}/replay-audio",
        headers=hdr,
        files={"file": ("session.webm", b"OggS-fake-audio-bytes", "audio/webm")},
    )
    assert up_audio.status_code == 200
    assert up_audio.json()["replay_audio_url"] == f"/api/v1/sessions/{session_id}/replay-audio"

    got_audio = client.get(f"/api/v1/sessions/{session_id}/replay-audio", headers=hdr)
    assert got_audio.status_code == 200
    assert got_audio.content == b"OggS-fake-audio-bytes"

    cross_hdr = {"x-dev-user-id": "bob", "x-dev-workspace-id": "ws-other", "x-dev-role": "teacher"}
    denied_audio = client.get(f"/api/v1/sessions/{session_id}/replay-audio", headers=cross_hdr)
    assert denied_audio.status_code == 404

    replay_file = Path(__file__).resolve().parents[1] / ".replays" / f"{session_id}.webm"
    if replay_file.exists():
        replay_file.unlink()

    # Completed room runtime must be freed and locked against re-entry or live mutations
    assert session_id not in client.app.state.session_bus._rooms  # type: ignore[union-attr]
    locked_eval = client.post(
        f"/api/v1/sessions/{session_id}/agents/evaluate",
        headers=hdr,
        json={"latest_text": "Attempt post-completion run"},
    )
    assert locked_eval.status_code == 409
    locked_baton = client.post(
        f"/api/v1/sessions/{session_id}/baton",
        headers=hdr,
        json={"new_presenter_id": "bob"},
    )
    assert locked_baton.status_code == 409

    from starlette.websockets import WebSocketDisconnect

    with pytest.raises(WebSocketDisconnect) as ws_exc:
        with client.websocket_connect(
            f"/ws/sessions/{session_id}?dev_user_id=alice&dev_workspace_id=ws-1&dev_role=teacher"
        ) as ws_closed:
            ws_closed.receive_json()
    assert ws_exc.value.code == 4409


def test_public_room_guards_block_peer_canvas_and_evaluate(client: TestClient) -> None:
    host_hdr = {"x-dev-user-id": "alice", "x-dev-workspace-id": "ws-a", "x-dev-role": "teacher"}
    peer_hdr = {
        "x-dev-user-id": "bob",
        "x-dev-workspace-id": "ws-b",
        "x-dev-role": "peer_student",
    }
    res = client.post(
        "/api/v1/sessions",
        headers=host_hdr,
        json={"title": "Guarded Public Room", "target_level": "beginner", "is_public": True},
    )
    assert res.status_code == 201
    session_id = res.json()["id"]

    # Peer from another workspace cannot forcefully end & evaluate the host's public room
    denied_eval = client.post(f"/api/v1/sessions/{session_id}/evaluate", headers=peer_hdr)
    assert denied_eval.status_code == 403

    # Peer without Presenter Baton cannot overwrite whiteboard over WebSocket
    with client.websocket_connect(
        f"/ws/sessions/{session_id}?dev_user_id=bob&dev_workspace_id=ws-b&dev_role=peer_student"
    ) as ws_bob:
        _sync = ws_bob.receive_json()
        ws_bob.send_json({"event_type": "canvas_snapshot", "payload": {"shapes": []}})
        rej = ws_bob.receive_json()
        assert rej["event_type"] == "action_rejected"
