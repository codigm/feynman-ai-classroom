"""Tests for strict numbered company rounds and GitHub/ZIP/screenshot project ingestion."""

import io
import zipfile
from collections.abc import Generator
from pathlib import Path
from unittest.mock import AsyncMock, patch

import pytest
from fastapi.testclient import TestClient

from app.agents.interviewer import get_company_rounds
from app.core.config import Settings, get_settings
from app.main import create_app
from app.services.project_ingest import extract_zip_project_context, parse_github_repo_url


@pytest.fixture()
def client(tmp_path: Path) -> Generator[TestClient, None, None]:
    db_file = tmp_path / "test_project_rounds.db"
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


def test_strict_numbered_rounds_per_company() -> None:
    for cid in ("google", "meta", "amazon", "netflix", "infosys", "deloitte"):
        rounds = get_company_rounds(cid, "full_panel")
        assert [r.number for r in rounds] == [1, 2, 3, 4, 5]
        assert any(r.requires_project for r in rounds)

    # Infosys starts with Pseudocode/Logic -> Core CS & DSA -> Project Deep Dive
    inf_rounds = get_company_rounds("infosys", "full_panel")
    assert "Pseudocode" in inf_rounds[0].title
    assert "DSA" in inf_rounds[1].title
    assert inf_rounds[2].requires_project is True


def test_github_url_parser_and_zip_secret_filter() -> None:
    assert parse_github_repo_url("https://github.com/codigm/feynman-ai-classroom") == (
        "codigm",
        "feynman-ai-classroom",
    )
    for bad in (
        "https://evil.example/codigm/repo",
        "file:///etc/passwd",
        "https://github.com/only-owner",
    ):
        with pytest.raises(ValueError):
            parse_github_repo_url(bad)

    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as zf:
        zf.writestr("README.md", "# My App\nFastAPI backend for student learning.")
        zf.writestr("app/main.py", "from fastapi import FastAPI\napp = FastAPI()\n")
        zf.writestr(".env", "GEMINI_API_KEY=super-secret-value")
        zf.writestr("node_modules/pkg/index.js", "ignored")
        zf.writestr("../escape.py", "blocked")

    title, md = extract_zip_project_context("demo.zip", buf.getvalue())
    assert "demo.zip" in title
    assert "app/main.py" in md
    assert "super-secret-value" not in md
    assert "node_modules" not in md
    assert "escape.py" not in md


def test_github_zip_screenshot_endpoints_and_numbered_progression(client: TestClient) -> None:
    hdr = {"x-dev-user-id": "alice", "x-dev-workspace-id": "ws-1", "x-dev-role": "teacher"}
    created = client.post(
        "/api/v1/sessions",
        headers=hdr,
        json={
            "title": "Backend Engineer",
            "mode": "interview",
            "target_company": "google",
            "interview_type": "full_panel",
            "round_length": "quick",
        },
    )
    assert created.status_code == 201
    session = created.json()
    sid = session["id"]
    assert session["interview_state"]["round_number"] == 1
    assert len(session["interview_state"]["rounds_pipeline"]) == 5

    # GitHub endpoint (mocked remote fetch)
    fake_gh = AsyncMock(
        return_value=(
            "GitHub: codigm/feynman-ai-classroom",
            "# GitHub Project Review\n### File: `app/main.py`\nFastAPI app with LangGraph.",
        )
    )
    with patch("app.routes.context.fetch_github_repo_context", fake_gh):
        gh_res = client.post(
            f"/api/v1/sessions/{sid}/context/github",
            headers=hdr,
            json={"repo_url": "https://github.com/codigm/feynman-ai-classroom"},
        )
    assert gh_res.status_code == 200
    assert gh_res.json()["ingestion"]["title"] == "GitHub: codigm/feynman-ai-classroom"

    # ZIP endpoint
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as zf:
        zf.writestr("src/service.py", "def compute(x: int) -> int:\n    return x * 2\n")
    zip_res = client.post(
        f"/api/v1/sessions/{sid}/context/zip",
        headers=hdr,
        files={"file": ("my_project.zip", buf.getvalue(), "application/zip")},
    )
    assert zip_res.status_code == 200
    assert "ZIP Project: my_project.zip" in zip_res.json()["ingestion"]["title"]

    # Screenshot endpoint (offline deterministic fallback)
    shot_res = client.post(
        f"/api/v1/sessions/{sid}/context/screenshot",
        headers=hdr,
        files={"file": ("arch.png", b"\x89PNG\r\n\x1a\nfake", "image/png")},
    )
    assert shot_res.status_code == 200
    assert "Screenshot: arch.png" in shot_res.json()["ingestion"]["title"]

    # Numbered round progression: Start (Round 1) -> Done Answering -> Round 2 -> Skip -> Round 3
    st1 = client.post(
        f"/api/v1/sessions/{sid}/interview/turn",
        headers=hdr,
        json={"action": "start"},
    ).json()["interview_state"]
    assert st1["round_number"] == 1
    assert st1["round_title"] == "Recruiter & Scope Screen"

    st2 = client.post(
        f"/api/v1/sessions/{sid}/interview/turn",
        headers=hdr,
        json={"action": "done_answering", "answer_text": "I owned the API architecture."},
    ).json()["interview_state"]
    assert st2["round_number"] == 2
    assert st2["round_title"] == "Coding & Algorithms (DSA)"

    st3 = client.post(
        f"/api/v1/sessions/{sid}/interview/turn",
        headers=hdr,
        json={"action": "skip"},
    ).json()["interview_state"]
    assert st3["round_number"] == 3
    assert st3["requires_project"] is True
