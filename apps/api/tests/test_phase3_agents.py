"""Tests for Phase 3: 4-part structured prompts, LangGraph Two-Stage Gatekeeper, and memory."""

from collections.abc import Generator
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.agents.coordinator import (
    ClassroomAgentState,
    build_classroom_graph,
    gatekeeper_node,
)
from app.agents.personas import PERSONAS
from app.agents.prompts import PromptInputContext, build_structured_persona_prompt
from app.core.config import Settings, get_settings
from app.main import create_app


@pytest.fixture()
def client(tmp_path: Path) -> Generator[TestClient, None, None]:
    db_file = tmp_path / "test_phase3.db"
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


def test_structured_four_part_prompt_contract() -> None:
    ctx = PromptInputContext(
        topic="Binary Search Trees",
        target_level="beginner",
        syllabus_topics=("Variables", "Recursion", "Trees", "BST"),
        uncovered_prerequisites=("recursion",),
        persona_memory_notes="Struggled with base cases last session.",
        recent_transcript="A BST always finds keys fast using recursion.",
        canvas_summary="Nodes: Root, Left, Right",
        unexplained_jargon=("recursion",),
        grounded_chunks=(("chunk-42", "BST search is O(h) where h is tree height."),),
    )
    prompt = build_structured_persona_prompt(PERSONAS["priya"], ctx)
    assert "=== 1. CONTEXT ===" in prompt
    assert "=== 2. TASK ===" in prompt
    assert "=== 3. CONSTRAINTS ===" in prompt
    assert "=== 4. EXPECTED OUTPUT ===" in prompt
    assert "chunk-42" in prompt


def test_gatekeeper_and_grounding_filter_prevent_hallucinations() -> None:
    state: ClassroomAgentState = {
        "session_id": "s1",
        "topic": "BST",
        "target_level": "beginner",
        "syllabus_topics": ["Variables", "Recursion", "BST"],
        "uncovered_prerequisites": ["recursion"],
        "recent_transcript": "BST is always fastest with a closure.",
        "canvas_summary": "",
        "unexplained_jargon": ["closure"],
        "grounded_chunks": [("chunk-1", "BSTs depend on balance.")],
        "persona_memories": {},
        "idle_personas": ["jamie", "sam", "ash"],
        "recent_questions": [],
        "selected_personas": [],
        "decisions": {},
        "approved_raises": [],
    }
    routed = gatekeeper_node(state)
    assert 1 <= len(routed["selected_personas"]) <= 2
    assert "jamie" in routed["selected_personas"]

    # Custom fake LLM caller returning a hallucinated chunk ID to verify Grounding Filter strips it
    async def fake_llm(prompt: str, settings: Settings) -> object:
        from app.agents.prompts import PersonaCognitiveDecision

        return PersonaCognitiveDecision(
            raise_hand=True,
            urgency=0.88,
            trigger_reason="Undefined jargon",
            question_text="What is a closure here?",
            document_citation_ids=["chunk-1", "fake-hallucinated-id"],
            confidence_score=0.4,
        )

    graph = build_classroom_graph(Settings(), llm_caller=fake_llm)
    import asyncio

    result = asyncio.run(graph.ainvoke(state))
    approved = result["approved_raises"]
    assert len(approved) >= 1
    assert approved[0]["citation_ids"] == ["chunk-1"]
    assert approved[0]["tts_cue"]["persona_id"] == approved[0]["persona_id"]


def test_end_to_end_langgraph_hand_raise_grant_floor_and_memory(client: TestClient) -> None:
    hdr = {"x-dev-user-id": "alice", "x-dev-workspace-id": "ws-1", "x-dev-role": "teacher"}
    res = client.post(
        "/api/v1/sessions",
        headers=hdr,
        json={
            "title": "Binary Search Trees",
            "target_level": "beginner",
            "syllabus_topics": ["Variables", "Recursion", "BST"],
            "is_public": False,
        },
    )
    assert res.status_code == 201
    session_id = res.json()["id"]

    # Seed glossary jargon term
    client.post(
        f"/api/v1/sessions/{session_id}/glossary",
        headers=hdr,
        json={"terms": ["Invariant"]},
    )

    with client.websocket_connect(
        f"/ws/sessions/{session_id}?dev_user_id=alice&dev_workspace_id=ws-1&dev_role=teacher"
    ) as ws:
        _sync = ws.receive_json()

        # Explain using undefined jargon + strong claim + skipped prerequisite with evaluate_agents
        ws.send_json(
            {
                "event_type": "transcript_chunk",
                "payload": {
                    "text": "BST is always fastest because of the invariant property.",
                    "confidence": 0.99,
                    "evaluate_agents": True,
                },
            }
        )
        chunk_ev = ws.receive_json()
        assert chunk_ev["event_type"] == "transcript_chunk"

        raise_ev = ws.receive_json()
        assert raise_ev["event_type"] == "hand_raise"
        raised_actor = raise_ev["payload"]["target_actor_id"]
        assert raise_ev["payload"]["persona_states"][raised_actor] == "hand_raised"
        assert raise_ev["payload"]["tts_cue"]["text"] == raise_ev["payload"]["question_text"]

        # Drain any second hand raise emitted by stage-1 router (max 2)
        if raise_ev["payload"]["raised_hands_count"] < 2:
            # Optionally trigger mute on a remaining persona
            pass

        # Grant floor to raised actor
        ws.send_json(
            {
                "event_type": "grant_floor",
                "payload": {"target_actor_id": raised_actor},
            }
        )
        # Could be a second hand_raise right before grant_floor depending on gatekeeper selection
        ev = ws.receive_json()
        if ev["event_type"] == "hand_raise":
            ev = ws.receive_json()
        assert ev["event_type"] == "grant_floor"
        assert ev["payload"]["persona_states"][raised_actor] == "speaking"
        assert ev["payload"]["tts_cue"]["persona_id"] == raised_actor

        # Lower hand (Mark Answered) -> COOLDOWN + StudentPersonaMemory saved
        ws.send_json(
            {
                "event_type": "hand_lower",
                "payload": {"target_actor_id": raised_actor},
            }
        )
        lower_ev = ws.receive_json()
        assert lower_ev["event_type"] == "hand_lower"
        assert lower_ev["payload"]["persona_states"][raised_actor] == "cooldown"

    mem_res = client.get(f"/api/v1/sessions/{session_id}/personas/memories", headers=hdr)
    assert mem_res.status_code == 200
    memories = mem_res.json()["memories"]
    assert raised_actor in memories
    assert memories[raised_actor]["comprehension_score"] > 0.5

    # Mute / unmute another persona
    mute_res = client.post(
        f"/api/v1/sessions/{session_id}/personas/marcus/mute",
        headers=hdr,
        json={"muted": True},
    )
    assert mute_res.status_code == 200
    assert mute_res.json()["state"] == "disabled"

    # Manual Check Class wakes cooldown personas cleanly and emits class_checking / class_checked
    with client.websocket_connect(
        f"/ws/sessions/{session_id}?dev_user_id=alice&dev_workspace_id=ws-1&dev_role=teacher"
    ) as ws2:
        _sync2 = ws2.receive_json()
        ws2.send_json({"event_type": "evaluate_classroom", "payload": {}})

        seen_types: list[str] = []
        for _ in range(6):
            msg = ws2.receive_json()
            seen_types.append(msg["event_type"])
            if msg["event_type"] == "class_checked":
                break
        assert "class_checking" in seen_types
        assert seen_types[-1] == "class_checked"
