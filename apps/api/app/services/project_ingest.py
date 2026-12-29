"""Safe project/codebase ingestion: public GitHub repos, .zip archives, and UI screenshots."""

import io
import re
import zipfile
from pathlib import PurePosixPath
from urllib.parse import urlparse

import httpx
from pydantic import BaseModel

from app.core.config import Settings
from app.core.llm import generate_structured_json

_GITHUB_REPO_RE = re.compile(r"^/([A-Za-z0-9_.-]+)/([A-Za-z0-9_.-]+?)(?:\.git)?/?$")
_MAX_ZIP_BYTES = 15 * 1024 * 1024
_MAX_EXTRACTED_CHARS = 42_000
_MAX_SOURCE_FILES = 6
_MAX_FILE_CHARS = 4_500
_MAX_IMAGE_BYTES = 5 * 1024 * 1024

_IGNORED_DIRS = {
    ".git",
    "node_modules",
    ".venv",
    "venv",
    "__pycache__",
    ".next",
    "dist",
    "build",
    "coverage",
    ".mypy_cache",
    ".ruff_cache",
    ".pytest_cache",
}
_SECRET_FILENAMES = {
    ".env",
    ".env.local",
    ".env.production",
    ".env.development",
    "id_rsa",
    "credentials.json",
}
_PRIORITY_FILES = (
    "readme.md",
    "pyproject.toml",
    "package.json",
    "requirements.txt",
    "go.mod",
    "cargo.toml",
    "dockerfile",
)
_SOURCE_EXTS = {
    ".py",
    ".ts",
    ".tsx",
    ".js",
    ".jsx",
    ".go",
    ".rs",
    ".java",
    ".cpp",
    ".c",
    ".sql",
    ".md",
}


def parse_github_repo_url(url: str) -> tuple[str, str]:
    """Strictly parse a public https://github.com/<owner>/<repo> URL (SSRF-safe)."""
    parsed = urlparse(url.strip())
    if parsed.scheme not in ("http", "https"):
        raise ValueError("GitHub repository URL must start with https://github.com/...")
    if (parsed.hostname or "").lower() not in ("github.com", "www.github.com"):
        raise ValueError("Only public github.com repository URLs are supported.")
    match = _GITHUB_REPO_RE.match(parsed.path)
    if not match:
        raise ValueError("Expected format: https://github.com/<owner>/<repo>")
    owner, repo = match.group(1), match.group(2)
    return owner, repo


def _is_safe_project_path(rel_path: str) -> bool:
    pure = PurePosixPath(rel_path.replace("\\", "/"))
    if pure.is_absolute() or ".." in pure.parts:
        return False
    lower_parts = [p.lower() for p in pure.parts]
    if any(part in _IGNORED_DIRS for part in lower_parts):
        return False
    name = lower_parts[-1] if lower_parts else ""
    if name in _SECRET_FILENAMES or name.startswith(".env.") or name.endswith((".pem", ".key")):
        return False
    if name.endswith(("-lock.json", ".lock")):
        return False
    return True


def _file_priority(rel_path: str) -> tuple[int, int]:
    lower = rel_path.lower()
    name = PurePosixPath(lower).name
    if name == "readme.md":
        return (0, len(rel_path))
    if name in _PRIORITY_FILES:
        return (1, len(rel_path))
    if any(seg in lower for seg in ("main.py", "app.py", "server.py", "index.ts", "page.tsx")):
        return (2, len(rel_path))
    if "/routes/" in lower or "/services/" in lower or "/agents/" in lower or "/src/" in lower:
        return (3, len(rel_path))
    return (4, len(rel_path))


async def fetch_github_repo_context(url: str) -> tuple[str, str]:
    """Fetch repo metadata, tree, commits, README, and key source files via GitHub REST API."""
    owner, repo = parse_github_repo_url(url)
    api_base = f"https://api.github.com/repos/{owner}/{repo}"
    headers = {
        "Accept": "application/vnd.github+json",
        "User-Agent": "FeynmanAIClassroom/1.0 (+project-review)",
    }

    async with httpx.AsyncClient(timeout=12.0, headers=headers) as client:
        meta_resp = await client.get(api_base)
        if meta_resp.status_code == 404:
            raise ValueError(
                f"GitHub repository '{owner}/{repo}' not found or is private. "
                "Upload a .zip instead for private repos."
            )
        if meta_resp.status_code == 403:
            raise ValueError("GitHub API rate limit reached. Try again shortly or upload a .zip.")
        meta_resp.raise_for_status()
        meta = meta_resp.json()
        default_branch = str(meta.get("default_branch") or "main")

        tree_resp = await client.get(f"{api_base}/git/trees/{default_branch}?recursive=1")
        tree_paths: list[str] = []
        if tree_resp.status_code == 200:
            for item in tree_resp.json().get("tree", []):
                if item.get("type") == "blob":
                    path = str(item.get("path") or "")
                    if path and _is_safe_project_path(path):
                        tree_paths.append(path)

        commits_resp = await client.get(f"{api_base}/commits?per_page=10")
        commit_lines: list[str] = []
        if commits_resp.status_code == 200:
            for commit_row in commits_resp.json()[:10]:
                msg = str((commit_row.get("commit") or {}).get("message") or "").splitlines()[0]
                sha = str(commit_row.get("sha") or "")[:7]
                if msg:
                    commit_lines.append(f"- `{sha}` {msg}")

        selected = sorted(
            [p for p in tree_paths if PurePosixPath(p).suffix.lower() in _SOURCE_EXTS],
            key=_file_priority,
        )[:_MAX_SOURCE_FILES]

        file_sections: list[str] = []
        used_chars = 0
        for rel in selected:
            if used_chars >= _MAX_EXTRACTED_CHARS - 3000:
                break
            raw_url = f"https://raw.githubusercontent.com/{owner}/{repo}/{default_branch}/{rel}"
            f_resp = await client.get(raw_url)
            if f_resp.status_code != 200:
                continue
            snippet = f_resp.text[:_MAX_FILE_CHARS].strip()
            if snippet:
                file_sections.append(f"### File: `{rel}`\n```\n{snippet}\n```")
                used_chars += len(snippet)

    summary = [
        f"# GitHub Project Review: {owner}/{repo}",
        f"URL: https://github.com/{owner}/{repo}",
        f"Description: {meta.get('description') or '(none)'}",
        f"Primary Language: {meta.get('language') or 'unknown'}",
        f"Stars: {meta.get('stargazers_count', 0)} | Default Branch: {default_branch}",
        "",
        "## Recent Commits",
        *(commit_lines or ["(no commits fetched)"]),
        "",
        "## Repository Structure (up to 120 files)",
        *(f"- `{p}`" for p in tree_paths[:120]),
        "",
        "## Key Files & Code Excerpts",
        *(file_sections or ["(no readable text source files found)"]),
    ]
    return f"GitHub: {owner}/{repo}", "\n".join(summary)[:_MAX_EXTRACTED_CHARS]


def extract_zip_project_context(filename: str, raw_bytes: bytes) -> tuple[str, str]:
    """Safely inspect an uploaded .zip codebase (zip-slip and secret filtered)."""
    if not raw_bytes or len(raw_bytes) > _MAX_ZIP_BYTES:
        raise ValueError("ZIP file is empty or exceeds the 15 MB limit.")

    try:
        zf = zipfile.ZipFile(io.BytesIO(raw_bytes))
    except zipfile.BadZipFile as exc:
        raise ValueError("Uploaded file is not a valid .zip archive.") from exc

    with zf:
        valid_members: list[zipfile.ZipInfo] = []
        for info in zf.infolist():
            if info.is_dir():
                continue
            if not _is_safe_project_path(info.filename):
                continue
            if info.file_size > 250_000:
                continue
            valid_members.append(info)

        if not valid_members:
            raise ValueError("ZIP archive contained no readable source files.")

        tree_lines = [f"- `{m.filename}`" for m in valid_members[:120]]
        chosen = sorted(
            [m for m in valid_members if PurePosixPath(m.filename).suffix.lower() in _SOURCE_EXTS],
            key=lambda m: _file_priority(m.filename),
        )[:_MAX_SOURCE_FILES]

        file_sections: list[str] = []
        used = 0
        for info in chosen:
            if used >= _MAX_EXTRACTED_CHARS - 3000:
                break
            data = zf.read(info).decode("utf-8", errors="replace")[:_MAX_FILE_CHARS].strip()
            if data:
                file_sections.append(f"### File: `{info.filename}`\n```\n{data}\n```")
                used += len(data)

    title = f"ZIP Project: {filename}"
    doc = "\n".join(
        [
            f"# {title}",
            "## Files Included (up to 120)",
            *tree_lines,
            "",
            "## Key Files & Code Excerpts",
            *(file_sections or ["(no text source files extracted)"]),
        ]
    )
    return title[:180], doc[:_MAX_EXTRACTED_CHARS]


class _ScreenshotAnalysis(BaseModel):
    title: str
    summary_markdown: str


async def analyze_project_screenshot(
    *,
    filename: str,
    image_bytes: bytes,
    mime_type: str,
    settings: Settings,
) -> tuple[str, str]:
    """Use Gemini Vision to turn a UI or architecture screenshot into searchable context."""
    if not image_bytes or len(image_bytes) > _MAX_IMAGE_BYTES:
        raise ValueError("Image is empty or exceeds the 5 MB limit.")
    if mime_type not in ("image/png", "image/jpeg", "image/webp"):
        raise ValueError("Upload a PNG, JPEG, or WebP screenshot.")

    prompt = (
        "Analyze this software project screenshot or architecture diagram for a technical "
        "interview panel. Describe the visible components, data flow, UI layout, technologies, "
        "and 3 sharp potential bottlenecks or engineering trade-offs an interviewer should ask."
    )
    parsed = await generate_structured_json(
        prompt=prompt,
        response_schema=_ScreenshotAnalysis,
        primary_model=settings.llm_fast_model,
        settings=settings,
        image_bytes=image_bytes,
        image_mime_type=mime_type,
        thinking_minimal=True,
    )
    if parsed is not None:
        return (
            f"Screenshot: {parsed.title[:120] or filename}",
            f"# Project Screenshot Analysis ({filename})\n\n{parsed.summary_markdown}",
        )
    return (
        f"Screenshot: {filename}",
        (
            f"# Project Screenshot Uploaded ({filename})\n\n"
            "Architecture/UI screenshot attached for interview panel review."
        ),
    )
