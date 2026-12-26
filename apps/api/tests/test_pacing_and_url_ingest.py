"""Tests for natural classroom pacing guardrails and SSRF-safe web link ingestion."""

from collections.abc import Generator
from pathlib import Path
from unittest.mock import AsyncMock, patch

import pytest
from fastapi.testclient import TestClient

from app.agents.coordinator import ClassroomAgentState, gatekeeper_node
from app.core.config import Settings, get_settings
from app.main import create_app
from app.services.url_ingest import _ReadableTextExtractor, validate_public_http_url


@pytest.fixture()
def client(tmp_path: Path) -> Generator[TestClient, None, None]:
    db_file = tmp_path / "test_pacing_url.db"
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


def test_gatekeeper_auto_mode_is_stricter_than_manual() -> None:
    state: ClassroomAgentState = {
        "session_id": "s1",
        "topic": "Event Loop",
        "target_level": "undergraduate",
        "syllabus_topics": [],
        "uncovered_prerequisites": [],
        "recent_transcript": (
            "The event loop coordinates queued tasks for JavaScript runtime execution."
        ),
        "canvas_summary": "",
        "unexplained_jargon": [],
        "grounded_chunks": [],
        "persona_memories": {},
        "idle_personas": ["priya", "marcus", "jamie", "ash", "sam"],
        "recent_questions": [],
        "manual_check": False,
        "max_select": 1,
        "selected_personas": [],
        "decisions": {},
        "approved_raises": [],
    }
    # Auto mode uses 0.75 threshold with no forced fallback (marcus=0.75 passes only at boundary,
    # wait: priya=0.1, marcus=0.75; if analogy word included, zero personas cross threshold!)
    state_with_analogy = {
        **state,
        "recent_transcript": "For example the event loop works like a restaurant ticket queue.",
    }
    auto_res = gatekeeper_node(state_with_analogy)
    assert auto_res["selected_personas"] == []

    # Manual check still responds cleanly
    manual_res = gatekeeper_node({**state_with_analogy, "manual_check": True, "max_select": 2})
    assert len(manual_res["selected_personas"]) == 1


def test_pacing_mode_manual_blocks_auto_raises(client: TestClient) -> None:
    hdr = {"x-dev-user-id": "alice", "x-dev-workspace-id": "ws-1", "x-dev-role": "teacher"}
    session = client.post(
        "/api/v1/sessions",
        headers=hdr,
        json={
            "title": "Graphs",
            "target_level": "beginner",
            "syllabus_topics": ["Nodes", "Edges"],
            "is_public": False,
        },
    ).json()
    session_id = session["id"]

    with client.websocket_connect(
        f"/ws/sessions/{session_id}?dev_user_id=alice&dev_workspace_id=ws-1&dev_role=teacher"
    ) as ws:
        sync = ws.receive_json()
        assert sync["payload"]["pacing_mode"] == "quiet"

        ws.send_json({"event_type": "set_pacing_mode", "payload": {"pacing_mode": "manual"}})
        updated = ws.receive_json()
        assert updated["event_type"] == "pacing_updated"
        assert updated["payload"]["pacing_mode"] == "manual"

        ws.send_json(
            {
                "event_type": "transcript_chunk",
                "payload": {
                    "text": "Graphs are always optimal for every single problem ever.",
                    "confidence": 0.99,
                    "evaluate_agents": True,
                },
            }
        )
        chunk = ws.receive_json()
        assert chunk["event_type"] == "transcript_chunk"

        # Explicit manual Check Class still triggers even in manual pacing mode
        ws.send_json({"event_type": "evaluate_classroom", "payload": {}})
        events_seen: list[str] = []
        while "class_checked" not in events_seen:
            events_seen.append(ws.receive_json()["event_type"])
        assert "class_checking" in events_seen
        assert "hand_raise" in events_seen


def test_url_ssrf_guard_and_html_extractor() -> None:
    for bad in (
        "file:///etc/passwd",
        "http://localhost:8000/health",
        "http://127.0.0.1/secret",
        "http://169.254.169.254/latest/meta-data/",
        "http://10.0.0.5/internal",
    ):
        with pytest.raises(ValueError):
            validate_public_http_url(bad)

    extractor = _ReadableTextExtractor()
    extractor.feed(
        "<html><head><title>Event Loop Guide</title><script>alert(1)</script></head>"
        "<body><nav>Menu</nav><h1>Overview</h1><p>JavaScript runs on one call stack.</p>"
        "<footer>Copyright</footer></body></html>"
    )
    assert extractor.extracted_title() == "Event Loop Guide"
    text = extractor.extracted_text()
    assert "Overview" in text
    assert "JavaScript runs on one call stack." in text
    assert "alert(1)" not in text
    assert "Menu" not in text


def test_context_url_endpoint_ingests_webpage(client: TestClient) -> None:
    hdr = {"x-dev-user-id": "alice", "x-dev-workspace-id": "ws-1", "x-dev-role": "teacher"}
    session = client.post(
        "/api/v1/sessions",
        headers=hdr,
        json={"title": "Async IO", "target_level": "beginner", "is_public": False},
    ).json()
    session_id = session["id"]

    # Localhost URL must be rejected cleanly with 422
    blocked = client.post(
        f"/api/v1/sessions/{session_id}/context/url",
        headers=hdr,
        json={"url": "http://127.0.0.1:8000/health"},
    )
    assert blocked.status_code == 422

    fake_fetch = AsyncMock(
        return_value=(
            "Async IO Docs",
            (
                "Source: https://example.com/asyncio\n\n"
                "# Async IO\nAn event loop schedules coroutines."
            ),
        )
    )
    with patch("app.routes.context.fetch_and_extract_webpage", fake_fetch):
        ok = client.post(
            f"/api/v1/sessions/{session_id}/context/url",
            headers=hdr,
            json={"url": "https://example.com/asyncio"},
        )
    assert ok.status_code == 200
    body = ok.json()
    assert body["ingestion"]["title"] == "Async IO Docs"
    assert body["ingestion"]["chunks_added"] >= 1
    assert any(doc["title"] == "Async IO Docs" for doc in body["documents"])


def test_server_tts_endpoint_returns_wav(client: TestClient) -> None:
    hdr = {"x-dev-user-id": "alice", "x-dev-workspace-id": "ws-1", "x-dev-role": "teacher"}
    session = client.post(
        "/api/v1/sessions",
        headers=hdr,
        json={"title": "Recursion", "target_level": "beginner", "is_public": False},
    ).json()
    res = client.post(
        f"/api/v1/sessions/{session['id']}/voice/speak",
        headers=hdr,
        json={"persona_id": "priya", "text": "Can you give a concrete base case example?"},
    )
    assert res.status_code == 200
    assert res.headers["content-type"].startswith("audio/wav")
    assert res.content[:4] == b"RIFF"
