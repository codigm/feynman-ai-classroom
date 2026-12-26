"""Integration tests for tenant isolation, Presenter Baton, and WebSocket sync bus."""

from collections.abc import Generator
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.core.config import Settings, get_settings
from app.main import create_app


@pytest.fixture()
def client(tmp_path: Path) -> Generator[TestClient, None, None]:
    db_file = tmp_path / "test_feynman.db"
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


def test_health_and_tenant_isolation(client: TestClient) -> None:
    assert client.get("/health").json()["status"] == "ok"

    ws_a_headers = {"x-dev-user-id": "alice", "x-dev-workspace-id": "ws-a", "x-dev-role": "teacher"}
    ws_b_headers = {"x-dev-user-id": "bob", "x-dev-workspace-id": "ws-b", "x-dev-role": "teacher"}

    res = client.post(
        "/api/v1/sessions",
        headers=ws_a_headers,
        json={
            "title": "Binary Search Trees",
            "target_level": "beginner",
            "syllabus_topics": ["Nodes", "BST Invariant", "Search Complexity"],
            "is_public": False,
        },
    )
    assert res.status_code == 201
    session = res.json()
    session_id = session["id"]
    assert session["workspace_id"] == "ws-a"
    assert session["active_presenter_id"] == "alice"

    # Cross-tenant private room access must fail with 404
    denied = client.get(f"/api/v1/sessions/{session_id}", headers=ws_b_headers)
    assert denied.status_code == 404

    # Join private room by invite from outside workspace must fail
    join_denied = client.post(
        f"/api/v1/sessions/join/{session['invite_code']}",
        headers=ws_b_headers,
    )
    assert join_denied.status_code == 404


def test_public_room_baton_handoff_and_ws_replay(client: TestClient) -> None:
    host_headers = {
        "x-dev-user-id": "alice",
        "x-dev-workspace-id": "ws-a",
        "x-dev-role": "teacher",
    }
    peer_headers = {
        "x-dev-user-id": "bob",
        "x-dev-workspace-id": "ws-b",
        "x-dev-role": "peer_student",
    }

    res = client.post(
        "/api/v1/sessions",
        headers=host_headers,
        json={"title": "Event Loop", "target_level": "undergraduate", "is_public": True},
    )
    assert res.status_code == 201
    session_id = res.json()["id"]
    invite = res.json()["invite_code"]

    # Public join succeeds for peer in another workspace
    joined = client.post(f"/api/v1/sessions/join/{invite}", headers=peer_headers)
    assert joined.status_code == 200

    # Connect two WebSockets and verify monotonic seq_id + semantic graph + hand raise
    with (
        client.websocket_connect(
            f"/ws/sessions/{session_id}?dev_user_id=alice&dev_workspace_id=ws-a&dev_role=teacher"
        ) as ws_alice,
        client.websocket_connect(
            f"/ws/sessions/{session_id}?dev_user_id=bob&dev_workspace_id=ws-b&dev_role=peer_student"
        ) as ws_bob,
    ):
        sync_a = ws_alice.receive_json()
        sync_b = ws_bob.receive_json()
        assert sync_a["event_type"] == "state_sync"
        assert sync_b["event_type"] == "state_sync"
        presence_a = ws_alice.receive_json()
        assert presence_a["event_type"] == "participant_joined"

        ws_alice.send_json(
            {
                "event_type": "canvas_snapshot",
                "payload": {
                    "shapes": [
                        {
                            "id": "1",
                            "kind": "geo",
                            "label": "Call Stack",
                            "x": 0,
                            "y": 0,
                            "w": 100,
                            "h": 50,
                        },
                        {
                            "id": "2",
                            "kind": "geo",
                            "label": "Event Queue",
                            "x": 150,
                            "y": 0,
                            "w": 100,
                            "h": 50,
                        },
                        {
                            "id": "3",
                            "kind": "arrow",
                            "label": "dispatches",
                            "x": 0,
                            "y": 0,
                            "from_id": "1",
                            "to_id": "2",
                        },
                    ],
                    "tldraw_document": {"store": {"shape:1": {"id": "shape:1"}}},
                },
            }
        )
        msg_a = ws_alice.receive_json()
        msg_b = ws_bob.receive_json()
        assert msg_a["seq_id"] == 1
        assert msg_b["seq_id"] == 1
        assert "Call Stack" in msg_b["payload"]["semantic_graph"]["prompt_summary"]

        # Transfer Presenter Baton from alice to bob
        baton_res = client.post(
            f"/api/v1/sessions/{session_id}/baton",
            headers=host_headers,
            json={"new_presenter_id": "bob"},
        )
        assert baton_res.status_code == 200
        assert baton_res.json()["active_presenter_id"] == "bob"

        baton_event = ws_bob.receive_json()
        assert baton_event["seq_id"] == 2
        assert baton_event["event_type"] == "baton_transfer"
        assert baton_event["payload"]["active_presenter_id"] == "bob"

    # Reconnect after_seq=1 replays only seq_id 2 + latest snapshot
    with client.websocket_connect(
        f"/ws/sessions/{session_id}?dev_user_id=alice&dev_workspace_id=ws-a&after_seq=1"
    ) as ws_reconnected:
        replay = ws_reconnected.receive_json()
        assert replay["event_type"] == "state_sync"
        assert replay["payload"]["latest_snapshot"] == {"store": {"shape:1": {"id": "shape:1"}}}
        assert [ev["seq_id"] for ev in replay["payload"]["missed_events"]] == [2]


def test_dev_lan_cors_allowed_only_outside_production(tmp_path: Path) -> None:
    dev_settings = Settings(
        app_env="development",
        auth_dev_bypass=True,
        database_url=f"sqlite+aiosqlite:///{tmp_path / 'dev_cors.db'}",
    )
    with TestClient(create_app(dev_settings)) as dev_tc:
        dev_res = dev_tc.options(
            "/api/v1/sessions",
            headers={
                "Origin": "http://10.254.19.175:3000",
                "Access-Control-Request-Method": "GET",
            },
        )
        assert dev_res.status_code == 200
        assert dev_res.headers.get("access-control-allow-origin") == "http://10.254.19.175:3000"

    prod_settings = Settings(
        app_env="production",
        auth_dev_bypass=False,
        database_url=f"sqlite+aiosqlite:///{tmp_path / 'prod_cors.db'}",
    )
    with TestClient(create_app(prod_settings)) as prod_tc:
        prod_res = prod_tc.options(
            "/api/v1/sessions",
            headers={
                "Origin": "http://10.254.19.175:3000",
                "Access-Control-Request-Method": "GET",
            },
        )
        assert "access-control-allow-origin" not in prod_res.headers


def test_delete_session_and_tenant_guard(client: TestClient) -> None:
    host_headers = {
        "x-dev-user-id": "alice",
        "x-dev-workspace-id": "ws-a",
        "x-dev-role": "teacher",
    }
    other_headers = {
        "x-dev-user-id": "bob",
        "x-dev-workspace-id": "ws-b",
        "x-dev-role": "teacher",
    }
    student_headers = {
        "x-dev-user-id": "sam",
        "x-dev-workspace-id": "ws-a",
        "x-dev-role": "student",
    }

    res = client.post(
        "/api/v1/sessions",
        headers=host_headers,
        json={"title": "Disposable Class", "target_level": "beginner", "is_public": True},
    )
    assert res.status_code == 201
    session_id = res.json()["id"]

    # Other workspace cannot delete public session
    assert client.delete(f"/api/v1/sessions/{session_id}", headers=other_headers).status_code == 403
    # Non-host student in same workspace cannot delete session
    assert (
        client.delete(f"/api/v1/sessions/{session_id}", headers=student_headers).status_code == 403
    )

    # Host deletes session cleanly
    deleted = client.delete(f"/api/v1/sessions/{session_id}", headers=host_headers)
    assert deleted.status_code == 204
    assert client.get(f"/api/v1/sessions/{session_id}", headers=host_headers).status_code == 404
    remaining = client.get("/api/v1/sessions", headers=host_headers).json()
    assert all(row["id"] != session_id for row in remaining)
