"""Agentic PR Reviewer checking tenant isolation, gate integrity, and secret hygiene."""

import re
import subprocess
import sys
from pathlib import Path

_SECRET_PATTERN = re.compile(
    r"(GEMINI_API_KEY|CLERK_SECRET_KEY|LIVEKIT_API_SECRET)\s*=\s*['\"][^'\"]{12,}['\"]"
)
_PROTECTED_FILES = {
    "apps/api/app/core/auth.py",
    "apps/api/app/services/approval_gate.py",
}


def review_diff_text(diff_text: str, changed_files: list[str]) -> list[str]:
    """Return high-severity architectural or security violations found in a PR diff."""
    findings: list[str] = []

    if _SECRET_PATTERN.search(diff_text):
        findings.append("HIGH: Possible hardcoded API/secret credential detected in diff.")

    if "auth_dev_bypass = True" in diff_text and "production" not in diff_text.lower():
        findings.append("HIGH: Potential unsafe auth_dev_bypass modification.")

    for file_path in changed_files:
        norm = file_path.strip()
        if norm in _PROTECTED_FILES and "sre" in diff_text.lower():
            findings.append(f"HIGH: Automated SRE change attempted to touch protected file {norm}.")
        if norm == "apps/api/app/db/models.py" and "+class " in diff_text:
            if "workspace_id" not in diff_text:
                findings.append(
                    "HIGH: New SQLAlchemy model added in models.py without workspace_id isolation."
                )

    return findings


def main() -> int:
    diff_proc = subprocess.run(
        ["git", "diff", "origin/main...HEAD"],
        capture_output=True,
        text=True,
        check=False,
    )
    files_proc = subprocess.run(
        ["git", "diff", "--name-only", "origin/main...HEAD"],
        capture_output=True,
        text=True,
        check=False,
    )
    diff_text = diff_proc.stdout
    changed_files = [line for line in files_proc.stdout.splitlines() if line.strip()]
    findings = review_diff_text(diff_text, changed_files)

    report = {
        "changed_files": changed_files,
        "findings": findings,
        "passed": len(findings) == 0,
    }
    Path("pr-agentic-review.json").write_text(str(report), encoding="utf-8")
    if findings:
        for item in findings:
            print(item, file=sys.stderr)
        return 1
    print(f"Agentic PR review passed ({len(changed_files)} changed files checked).")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
