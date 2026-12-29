"""Tests for FAANG/consulting company playbooks, round-robin interview panel, and debrief."""

from collections.abc import Generator
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.agents.interviewer import COMPANY_PLAYBOOKS, get_panel_order
from app.core.config import Settings, get_settings
from app.main import create_app


@pytest.fixture()
def client(tmp_path: Path) -> Generator[TestClient, None, None]:
    db_file = tmp_path / "test_interview.db"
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


def test_company_playbooks_include_all_target_companies() -> None:
    expected = {"google", "meta", "amazon", "netflix", "infosys", "deloitte", "microsoft", "apple"}
    assert expected.issubset(set(COMPANY_PLAYBOOKS.keys()))
    assert get_panel_order("full_panel") == ("sam", "jamie", "marcus", "priya", "ash")
    assert get_panel_order("coding_dsa")[0] == "priya"
    assert get_panel_order("system_design")[0] == "marcus"
    assert get_panel_order("behavioral")[0] == "jamie"


def test_round_robin_interview_flow_and_committee_debrief(client: TestClient) -> None:
    hdr = {"x-dev-user-id": "alice", "x-dev-workspace-id": "ws-1", "x-dev-role": "teacher"}

    # Companies endpoint works
    companies = client.get("/api/v1/interview/companies")
    assert companies.status_code == 200
    company_ids = {row["id"] for row in companies.json()}
    assert {"google", "amazon", "meta", "netflix", "infosys", "deloitte"}.issubset(company_ids)

    # Create Amazon Full Panel interview session
    created = client.post(
        "/api/v1/sessions",
        headers=hdr,
        json={
            "title": "SDE-1 Backend Engineer",
            "mode": "interview",
            "target_company": "amazon",
            "interview_type": "full_panel",
            "seniority": "mid",
            "round_length": "quick",
            "feedback_style": "coach",
        },
    )
    assert created.status_code == 201
    session = created.json()
    session_id = session["id"]
    assert session["mode"] == "interview"
    assert session["interview_config"]["target_company"] == "amazon"
    assert session["interview_state"]["active_interviewer_id"] == "priya"
    assert session["interview_state"]["round_number"] == 1

    # Classroom auto-evaluate must NOT interrupt interview mode
    blocked_auto = client.post(
        f"/api/v1/sessions/{session_id}/agents/evaluate",
        headers=hdr,
        json={"latest_text": "We always scale fast with microservices."},
    )
    assert blocked_auto.status_code == 200
    assert blocked_auto.json()["raised"] == []

    # Start interview -> Priya asks Round 1 opening question with TTS cue
    started = client.post(
        f"/api/v1/sessions/{session_id}/interview/turn",
        headers=hdr,
        json={"action": "start"},
    )
    assert started.status_code == 200
    st = started.json()["interview_state"]
    assert st["started"] is True
    assert st["active_interviewer_id"] == "priya"
    assert st["round_number"] == 1
    assert started.json()["tts_cue"]["persona_id"] == "priya"

    # Hint increments hints_used cleanly
    hint = client.post(
        f"/api/v1/sessions/{session_id}/interview/turn",
        headers=hdr,
        json={"action": "hint", "answer_text": "I built an API service."},
    )
    assert hint.status_code == 200
    assert hint.json()["interview_state"]["hints_used"] == 1
    assert hint.json()["hint_text"]

    # Done answering in 'quick' length (max_followups=0) advances strictly Round 1 -> Round 2 (sam)
    turned = client.post(
        f"/api/v1/sessions/{session_id}/interview/turn",
        headers=hdr,
        json={
            "action": "done_answering",
            "answer_text": (
                "I owned migrating our billing queue from synchronous retries to idempotent "
                "workers, reducing duplicate charges by 92 percent across 40k daily invoices."
            ),
            "notes_text": "STAR: Situation=retries, Action=idempotency keys, Result=-92% dupes",
        },
    )
    assert turned.status_code == 200
    assert turned.json()["action"] == "rotate"
    assert turned.json()["interview_state"]["active_interviewer_id"] == "sam"
    assert turned.json()["interview_state"]["round_number"] == 2
    assert turned.json()["interview_state"]["last_feedback"] != ""

    # End & Evaluate produces Hiring Committee Debrief stored in evaluation report
    eval_res = client.post(f"/api/v1/sessions/{session_id}/evaluate", headers=hdr)
    assert eval_res.status_code == 200
    cov = eval_res.json()["syllabus_coverage"]
    assert cov["report_type"] == "interview"
    assert cov["company_name"] == "Amazon"
    assert cov["verdict"] in ("Strong Hire", "Hire", "Lean No Hire", "No Hire")
    assert cov["hints_used"] == 1
    assert len(cov["dimensions"]) == 5
    assert len(cov["panel_debrief"]) == 5
