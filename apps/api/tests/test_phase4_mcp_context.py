"""Tests for Phase 4: FastMCP chunking, SHA-256 diff, Inquiry Loop, and RAG citations."""

from collections.abc import Generator
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from mcp_docs.server import check_context_sufficiency, chunk_and_diff, inspect_document

from app.core.config import Settings, get_settings
from app.main import create_app


@pytest.fixture()
def client(tmp_path: Path) -> Generator[TestClient, None, None]:
    db_file = tmp_path / "test_phase4.db"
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


def test_fastmcp_tools_inspect_diff_and_sufficiency() -> None:
    doc_v1 = (
        "# Event Loop\n\n"
        "The Call Stack tracks synchronous execution frames cleanly.\n"
        "Functions push and pop in strict LIFO order.\n\n"
        "# Microtask Queue\n\n"
        "Promise callbacks execute inside the Microtask Queue right after the stack empties."
    )
    inspected = inspect_document("Event Loop Notes", doc_v1)
    assert inspected["chunk_count"] == 2
    assert "Event Loop" in inspected["section_titles"]
    assert "Microtask Queue" in inspected["section_titles"]

    first_pass = chunk_and_diff("doc-1", doc_v1)
    assert len(first_pass["to_upsert"]) == 2
    hashes = {c["chunk_id"]: c["chunk_sha256"] for c in first_pass["to_upsert"]}

    # Edit only the second section -> first section must be reused without re-embedding!
    doc_v2 = doc_v1.replace("right after the stack empties.", "before the next render frame.")
    second_pass = chunk_and_diff("doc-1", doc_v2, existing_hashes=hashes)
    assert second_pass["unchanged_ids"] == ["doc-1:0"]
    assert len(second_pass["to_upsert"]) == 1
    assert second_pass["to_upsert"][0]["chunk_index"] == 1

    suff = check_context_sufficiency(["Call Stack", "Microtask Queue"], ["Call Stack"])
    assert suff["score"] == 0.5
    assert suff["ready"] is False
    assert suff["missing_topics"] == ["Microtask Queue"]


def test_upload_incremental_diff_preflight_clarification_and_rag_citations(
    client: TestClient,
) -> None:
    hdr = {"x-dev-user-id": "alice", "x-dev-workspace-id": "ws-1", "x-dev-role": "teacher"}
    res = client.post(
        "/api/v1/sessions",
        headers=hdr,
        json={
            "title": "Async Concurrency",
            "target_level": "beginner",
            "syllabus_topics": ["Call Stack", "Microtask Queue"],
            "is_public": False,
        },
    )
    assert res.status_code == 201
    session_id = res.json()["id"]

    # Initial sufficiency score is 0.0 -> Inquiry Agent asks clarifying questions
    init_ctx = client.get(f"/api/v1/sessions/{session_id}/context", headers=hdr)
    assert init_ctx.status_code == 200
    assert init_ctx.json()["assessment"]["ready"] is False
    assert len(init_ctx.json()["assessment"]["questions"]) >= 1

    # Upload initial Markdown notes
    md_v1 = (
        "# Call Stack\n\n"
        "The Call Stack tracks synchronous execution frames using LIFO semantics "
        "so every function returns cleanly.\n\n"
        "# Microtask Queue\n\n"
        "Promises schedule continuations inside the Microtask Queue before timers."
    )
    up1 = client.post(
        f"/api/v1/sessions/{session_id}/context/upload",
        headers=hdr,
        files={"file": ("concurrency.md", md_v1.encode("utf-8"), "text/markdown")},
        data={"title": "Concurrency Guide"},
    )
    assert up1.status_code == 200
    assert up1.json()["ingestion"]["chunks_added"] == 2
    assert up1.json()["ingestion"]["chunks_reused"] == 0

    # Re-upload modified notes -> 1 chunk reused via SHA-256 diff, 1 updated
    md_v2 = md_v1.replace("before timers.", "ahead of macrotask timers.")
    up2 = client.post(
        f"/api/v1/sessions/{session_id}/context/upload",
        headers=hdr,
        files={"file": ("concurrency.md", md_v2.encode("utf-8"), "text/markdown")},
        data={"title": "Concurrency Guide"},
    )
    assert up2.status_code == 200
    assert up2.json()["ingestion"]["chunks_reused"] == 1
    assert up2.json()["ingestion"]["chunks_added"] == 1

    # Approve concepts + answer clarifying question via Pre-Flight Checklist until >= 0.90
    all_expected = up2.json()["expected_concepts"] + up2.json()["detected_concepts"]
    pre = client.post(
        f"/api/v1/sessions/{session_id}/context/preflight",
        headers=hdr,
        json={
            "approved_concepts": all_expected,
            "rejected_concepts": [],
            "clarifications": [
                {
                    "concept": "Microtask Queue",
                    "question": "Should Promises be contrasted with setTimeout?",
                    "answer": "Yes, microtasks always drain before setTimeout macrotasks.",
                }
            ],
        },
    )
    assert pre.status_code == 200
    assert pre.json()["assessment"]["ready"] is True
    assert pre.json()["assessment"]["sufficiency_score"] >= 0.90

    # Mid-session note drop broadcasts context_updated over WebSocket
    with client.websocket_connect(
        f"/ws/sessions/{session_id}?dev_user_id=alice&dev_workspace_id=ws-1&dev_role=teacher"
    ) as ws:
        _sync = ws.receive_json()
        drop = client.post(
            f"/api/v1/sessions/{session_id}/context/note",
            headers=hdr,
            json={
                "title": "Starvation Caveat",
                "text_content": (
                    "# Starvation\n\nRecursive microtasks can starve rendering indefinitely."
                ),
            },
        )
        assert drop.status_code == 200
        ev = ws.receive_json()
        assert ev["event_type"] == "context_updated"
        assert ev["payload"]["title"] == "Starvation Caveat"

    # Trigger LangGraph evaluation -> raised hand cites a real persisted chunk ID!
    eval_res = client.post(
        f"/api/v1/sessions/{session_id}/agents/evaluate",
        headers=hdr,
        json={"latest_text": "Promises always run before macrotasks via microtask queues."},
    )
    assert eval_res.status_code == 200
    raised = eval_res.json()["raised"]
    assert len(raised) >= 1
    assert len(raised[0]["payload"]["citation_ids"]) >= 1

    # Uploading same document title in another room in same workspace does not overwrite Room A
    other = client.post(
        "/api/v1/sessions",
        headers=hdr,
        json={"title": "Second Room", "target_level": "beginner", "is_public": False},
    )
    other_id = other.json()["id"]
    up_other = client.post(
        f"/api/v1/sessions/{other_id}/context/upload",
        headers=hdr,
        files={"file": ("concurrency.md", b"# Second\n\nSeparate content.", "text/markdown")},
        data={"title": "Concurrency Guide"},
    )
    assert up_other.status_code == 200
    ctx_first = client.get(f"/api/v1/sessions/{session_id}/context", headers=hdr)
    assert any(d["title"] == "Concurrency Guide" for d in ctx_first.json()["documents"])

    # Corrupt PDF returns 422 cleanly instead of crashing 500
    bad_pdf = client.post(
        f"/api/v1/sessions/{session_id}/context/upload",
        headers=hdr,
        files={"file": ("broken.pdf", b"%PDF-1.4-corrupt-bytes", "application/pdf")},
    )
    assert bad_pdf.status_code == 422
