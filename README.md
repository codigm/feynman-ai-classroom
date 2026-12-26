# Feynman AI Classroom

Master any concept by **teaching it live** to **5 distinct AI student personas** on a collaborative whiteboard—powered by **Gemini Vision & Audio**, **LiveKit WebRTC**, **LangGraph**, **FastMCP**, and **Supabase `pgvector`**.

> Built for **Cosmo Hacks 2026**.

---

## Why Feynman AI Classroom?

The **Feynman Technique** proves that the fastest way to expose gaps in your understanding is to explain a topic simply to someone else. **Feynman AI Classroom** turns your browser into an interactive teaching studio where:

- You **speak aloud** and **sketch diagrams** on a live `tldraw` whiteboard.
- **5 skeptical AI student personas** listen, inspect PNG snapshots of your board, raise their hands, and challenge weak reasoning in real time.
- Uploaded PDFs and Markdown notes ground every question via **MCP + RAG (`pgvector`)**.
- When you finish, a **multimodal evaluation report** scores syllabus coverage, strengths, gaps, and preserves whiteboard snapshots and replay PDFs.

---

## The 5 AI Student Personas

| Persona | Archetype | What They Probe |
| :--- | :--- | :--- |
| **Priya** | The Intellectual | Formal definitions, edge cases, and bounds |
| **Marcus** | The Creative | Real-world analogies and system-level framing |
| **Jamie** | The Learner | Undefined jargon and plain-English clarity |
| **Ash** | The Challenger | Trade-offs and skeptical counterexamples |
| **Sam** | The Observer | Skipped syllabus steps and overlooked links |

---

## Architecture

```mermaid
flowchart LR
    Web["Next.js 15 + React 19\ntldraw + LiveKit + Sentry"] -->|REST + WebSocket| API["FastAPI (Python 3.12)\nSession Bus + RBAC + Sentry"]
    API --> LG["LangGraph Coordinator\nGatekeeper → Parallel Personas → Grounding Filter"]
    API --> MCP["FastMCP Server\n(packages/mcp-docs)"]
    LG --> Gemini["Google Gemini API\n3.5 Flash-Lite / 3.1 Flash-Lite / Embedding-001"]
    API --> DB["Supabase PostgreSQL 17\npgvector HNSW + RLS"]
    API --> LK["LiveKit Cloud WebRTC"]
    Sentry["Sentry Webhooks"] -->|HMAC-SHA256| SRE["3-Agent SRE Triangle\nTriage → Fix → Critic"]
```

---

## Key Features

- **Real-Time Collaborative Whiteboard (`tldraw`)**: Semantic graph extraction + PNG vision snapshots sent to Gemini (with blank-canvas guards and adaptive downscaling).
- **Dual-Path Voice Pipeline**: LiveKit WebRTC multi-human voice rooms, instant browser Web Speech API captions, and a VAD-gated `MediaRecorder` → Gemini Audio STT fallback.
- **Speech Verifier Ticker**: Flags low-confidence words and suggests jargon corrections using a custom prefix **Trie**.
- **Pre-Flight MCP & RAG Grounding**: Upload PDF/Markdown notes; `feynman-mcp-docs` chunks and SHA-256-diffs documents, embeds chunks into `pgvector`, and asks clarifying questions until context sufficiency reaches ≥ 90%.
- **Presenter Baton & Session Lifecycle**: Single-speaker floor control, tenant-isolated rooms, completion locks (`409` / WS `4409`), and **removable class history** with cascade cleanup.
- **Post-Session Multimodal Reports**: Transcript + whiteboard snapshot replay, gap analysis, and downloadable PDF export.
- **Human-in-the-Loop Safety & AI SRE**: SHA-256 TOCTOU approval gates plus a Sentry-backed 3-agent SRE triage loop (`/sre`).

### Custom CS Primitives (`apps/api/app/core/primitives/`)
Ring Buffer (`BoundedEventWindow`), Min-Heap (`HandRaiseQueue`), Syllabus DAG (`SyllabusDAG` topological sort & cycle detection), Prefix Trie (`GlossaryTrie`), Union-Find Canvas Graph (`canvas_graph.py`), FSMs + Token Bucket + Circuit Breaker (`state_fsm.py`), SHA-256 canonical diff/approval gate (`hash_gate.py`), and TTL stack-trace deduplicator (`sre_dedupe.py`).

---

## Tech Stack

- **Frontend:** Next.js 15 (App Router), React 19, TypeScript, Tailwind CSS, `tldraw`, `livekit-client`, `@sentry/nextjs`, Playwright
- **Backend:** Python 3.12, FastAPI, Uvicorn, Pydantic v2, async SQLAlchemy 2.0, Alembic, WebSockets, `sentry-sdk`, `uv`
- **AI / Data:** Google Gemini API (`google-genai`), LangGraph, FastMCP (`mcp`), Supabase PostgreSQL 17, `pgvector` (HNSW), SQLite fallback for tests
- **Quality & CI:** `ruff`, `mypy --strict`, `pytest`, `eslint`, GitHub Actions (`.github/workflows/`)

---

## Repository Layout

```text
apps/
  api/              FastAPI backend, LangGraph agents, CS primitives, Alembic, pytest
  web/              Next.js 15 frontend, tldraw canvas, voice hooks, Playwright E2E
packages/
  mcp-docs/         Standalone FastMCP document chunking & sufficiency server
  shared-contracts/ Shared JSON Schema event contract & design tokens
.github/workflows/  CI checks, agentic PR review, and SRE triage workflows
```

---

## Local Setup

### Prerequisites
- Python **3.12** & [`uv`](https://docs.astral.sh/uv/)
- Node.js **20+** & `npm`

### 1. Configure Environment Variables
```bash
cp .env.example apps/api/.env
```
Fill in at least:
- `GEMINI_API_KEY` (required for live AI students, vision, audio STT, and embeddings)
- `DATABASE_URL` (defaults to local SQLite `sqlite+aiosqlite:///./feynman_dev.db`; or use Supabase PostgreSQL + `pgvector`)

Optional integrations (graceful fallbacks when omitted):
- `LIVEKIT_URL`, `LIVEKIT_API_KEY`, `LIVEKIT_API_SECRET` (multi-human WebRTC voice)
- `SENTRY_DSN`, `SENTRY_WEBHOOK_SECRET`, `NEXT_PUBLIC_SENTRY_DSN` (observability & AI SRE)
- `CLERK_JWKS_URL`, `CLERK_ISSUER`, `NEXT_PUBLIC_CLERK_PUBLISHABLE_KEY` (production auth; dev defaults to `AUTH_DEV_BYPASS=true`)

### 2. Start Backend API (`:8000`)
```bash
cd apps/api
uv sync
.venv/bin/uvicorn app.main:app --reload --host 0.0.0.0 --port 8000
```

### 3. Start Frontend (`:3000`)
```bash
cd apps/web
npm install
npm run dev -- --port 3000
```
Open **http://localhost:3000**.

---

## Verification & Checks

```bash
# Backend
cd apps/api
.venv/bin/ruff check app tests alembic
.venv/bin/mypy app
.venv/bin/pytest -q

# Frontend
cd apps/web
npm run lint
npm run build
```

---

## License

MIT
