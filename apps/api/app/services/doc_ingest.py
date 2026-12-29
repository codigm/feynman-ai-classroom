"""MCP document ingestion, SHA-256 incremental embedding diffing, and RAG retrieval."""

import hashlib
import logging
import math
import re
from collections.abc import Sequence
from dataclasses import dataclass
from typing import Any

from mcp_docs.chunker import (
    discover_concepts,
    extract_text_from_bytes,
    semantic_chunk_document,
)
from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.ai_override import get_ai_override
from app.core.config import Settings
from app.core.llm import get_genai_client
from app.core.primitives import diff_chunks
from app.db.models import Document, DocumentChunk

logger = logging.getLogger(__name__)

_TOKEN_RE = re.compile(r"[a-z0-9]+")


@dataclass(frozen=True, slots=True)
class IngestionResult:
    """Summary of an incremental document ingestion pass."""

    document_id: str
    title: str
    total_chunks: int
    chunks_added: int
    chunks_reused: int
    detected_concepts: tuple[str, ...]
    prerequisite_edges: tuple[tuple[str, str], ...]


def deterministic_embedding(text: str, dimensions: int = 768) -> list[float]:
    """Deterministic unit-normalized hash embedding for zero-key offline testing."""
    vec = [0.0] * dimensions
    tokens = _TOKEN_RE.findall(text.lower())
    if not tokens:
        return vec

    features = list(tokens) + [f"{tokens[i]}_{tokens[i + 1]}" for i in range(len(tokens) - 1)]
    for feat in features:
        digest = hashlib.sha256(feat.encode("utf-8")).digest()
        idx = int.from_bytes(digest[:4], "little") % dimensions
        sign = 1.0 if (digest[4] & 1) == 0 else -1.0
        vec[idx] += sign

    norm = math.sqrt(sum(v * v for v in vec))
    if norm > 0.0:
        vec = [round(v / norm, 6) for v in vec]
    return vec


def _keyword_score(query: str, content: str) -> float:
    """Fast token-overlap fallback score (used when non-Gemini BYOK has no 768-dim embeddings)."""
    q_tokens = set(_TOKEN_RE.findall(query.lower()))
    if not q_tokens:
        return 0.0
    c_tokens = _TOKEN_RE.findall(content.lower())
    if not c_tokens:
        return 0.0
    counts: dict[str, int] = {}
    for tok in c_tokens:
        if tok in q_tokens:
            counts[tok] = counts.get(tok, 0) + 1
    # BM25-inspired saturation so repeated words boost cleanly without dominating
    score = sum((cnt * 2.2) / (cnt + 1.2) for cnt in counts.values())
    return score / math.sqrt(len(q_tokens))


async def compute_embedding(text: str, settings: Settings) -> list[float]:
    """Embed text using Gemini Embeddings if configured, else deterministic projection."""
    override = get_ai_override()
    if override is not None and override.provider != "gemini":
        return deterministic_embedding(text, dimensions=settings.embedding_dimensions)

    api_key = (
        override.api_key
        if (override is not None and override.provider == "gemini")
        else settings.gemini_api_key
    )
    if api_key:
        try:
            from google.genai import types

            client = get_genai_client(api_key, timeout_ms=15_000)
            resp = await client.aio.models.embed_content(
                model=settings.embedding_model,
                contents=text,
                config=types.EmbedContentConfig(
                    output_dimensionality=settings.embedding_dimensions
                ),
            )
            if resp.embeddings and resp.embeddings[0].values:
                return list(resp.embeddings[0].values)
        except Exception as exc:
            logger.warning(
                "Gemini embedding failed for model=%s (%s): %s",
                settings.embedding_model,
                type(exc).__name__,
                str(exc)[:200],
            )
    return deterministic_embedding(text, dimensions=settings.embedding_dimensions)


def cosine_similarity(a: Sequence[float], b: Sequence[float]) -> float:
    """Compute cosine similarity safely across equal-length vectors."""
    if len(a) == 0 or len(b) == 0 or len(a) != len(b):
        return 0.0
    dot = sum(x * y for x, y in zip(a, b, strict=True))
    na = math.sqrt(sum(x * x for x in a))
    nb = math.sqrt(sum(y * y for y in b))
    if na == 0.0 or nb == 0.0:
        return 0.0
    return dot / (na * nb)


async def ingest_document_for_session(
    db: AsyncSession,
    settings: Settings,
    *,
    workspace_id: str,
    session_id: str,
    title: str,
    filename: str,
    raw_bytes: bytes,
) -> IngestionResult:
    """Ingest PDF/Markdown bytes with SHA-256 incremental diffing and embeddings."""
    clean_title = title.strip() or filename.strip() or "Untitled Notes"
    text = extract_text_from_bytes(filename, raw_bytes)
    file_sha256 = hashlib.sha256(raw_bytes).hexdigest()

    stmt = select(Document).where(
        Document.workspace_id == workspace_id,
        Document.title == clean_title,
    )
    existing_docs = (await db.execute(stmt)).scalars().all()
    doc = next(
        (d for d in existing_docs if (d.metadata_json or {}).get("session_id") == session_id),
        None,
    )
    if doc is None:
        doc = Document(
            workspace_id=workspace_id,
            title=clean_title,
            storage_path=f"inline://{workspace_id}/{session_id}/{filename}",
            file_sha256=file_sha256,
            metadata_json={"session_id": session_id, "filename": filename},
        )
        db.add(doc)
        await db.flush()
    else:
        doc.file_sha256 = file_sha256
        doc.metadata_json = {
            **doc.metadata_json,
            "session_id": session_id,
            "filename": filename,
        }

    chunks = semantic_chunk_document(text)
    discovery = discover_concepts(clean_title, chunks)

    existing_stmt = select(DocumentChunk).where(DocumentChunk.document_id == doc.id)
    existing_rows = (await db.execute(existing_stmt)).scalars().all()
    existing_by_id = {row.id: row for row in existing_rows}
    existing_hashes = {row.id: row.chunk_sha256 for row in existing_rows}

    incoming_pairs = [(f"{doc.id}:{chunk.chunk_index}", chunk.content) for chunk in chunks]
    to_upsert, unchanged_ids = diff_chunks(existing_hashes, incoming_pairs)

    incoming_ids = {cid for cid, _ in incoming_pairs}
    stale_ids = [cid for cid in existing_by_id if cid not in incoming_ids]
    if stale_ids:
        await db.execute(delete(DocumentChunk).where(DocumentChunk.id.in_(stale_ids)))

    chunk_by_cid = {f"{doc.id}:{c.chunk_index}": c for c in chunks}
    for cid, content, digest in to_upsert:
        meta = chunk_by_cid[cid]
        vec = await compute_embedding(content, settings)
        existing_row = existing_by_id.get(cid)
        chunk_meta: dict[str, Any] = {
            "session_id": session_id,
            "document_title": clean_title,
            "section_title": meta.section_title,
            "chunk_index": meta.chunk_index,
        }
        if existing_row is not None:
            existing_row.content = content
            existing_row.chunk_sha256 = digest
            existing_row.embedding = vec
            existing_row.chunk_metadata = chunk_meta
        else:
            db.add(
                DocumentChunk(
                    id=cid,
                    workspace_id=workspace_id,
                    document_id=doc.id,
                    chunk_sha256=digest,
                    content=content,
                    embedding=vec,
                    chunk_metadata=chunk_meta,
                )
            )

    await db.commit()
    return IngestionResult(
        document_id=doc.id,
        title=clean_title,
        total_chunks=len(chunks),
        chunks_added=len(to_upsert),
        chunks_reused=len(unchanged_ids),
        detected_concepts=discovery.detected_concepts,
        prerequisite_edges=discovery.prerequisite_edges,
    )


async def retrieve_grounded_chunks(
    db: AsyncSession,
    settings: Settings,
    *,
    workspace_id: str,
    query_text: str,
    session_id: str | None = None,
    top_k: int = 4,
) -> list[tuple[str, str]]:
    """Retrieve top-K grounded chunks via native pgvector HNSW or SQLite cosine fallback."""
    has_any_stmt = (
        select(DocumentChunk.id)
        .where(DocumentChunk.workspace_id == workspace_id)
        .limit(1)
    )
    if (await db.execute(has_any_stmt)).first() is None:
        return []

    override = get_ai_override()
    if override is not None and override.provider != "gemini":
        kw_stmt = select(DocumentChunk).where(DocumentChunk.workspace_id == workspace_id)
        kw_rows = list((await db.execute(kw_stmt)).scalars().all())
        if session_id is not None:
            scoped_kw = [
                r for r in kw_rows if (r.chunk_metadata or {}).get("session_id") == session_id
            ]
            if scoped_kw:
                kw_rows = scoped_kw
        if not kw_rows:
            return []
        ranked = sorted(
            kw_rows,
            key=lambda row: _keyword_score(query_text or "", row.content),
            reverse=True,
        )
        return [(row.id, row.content) for row in ranked[:top_k]]

    query_vec = await compute_embedding(query_text or "overview", settings)

    bind = db.bind
    if bind is not None and bind.dialect.name == "postgresql":
        distance_expr = DocumentChunk.embedding.cosine_distance(query_vec)
        base_stmt = select(DocumentChunk.id, DocumentChunk.content).where(
            DocumentChunk.workspace_id == workspace_id,
            DocumentChunk.embedding.is_not(None),
        )
        if session_id is not None:
            scoped_stmt = (
                base_stmt.where(DocumentChunk.chunk_metadata.op("->>")("session_id") == session_id)
                .order_by(distance_expr.asc())
                .limit(top_k)
            )
            scoped_rows = (await db.execute(scoped_stmt)).all()
            if scoped_rows:
                return [(str(chunk_id), str(content)) for chunk_id, content in scoped_rows]
        fallback_stmt = base_stmt.order_by(distance_expr.asc()).limit(top_k)
        pg_rows = (await db.execute(fallback_stmt)).all()
        return [(str(chunk_id), str(content)) for chunk_id, content in pg_rows]

    stmt = select(DocumentChunk).where(DocumentChunk.workspace_id == workspace_id)
    rows = list((await db.execute(stmt)).scalars().all())
    if session_id is not None:
        scoped = [
            r for r in rows if (r.chunk_metadata or {}).get("session_id") == session_id
        ]
        if scoped:
            rows = scoped

    if not rows:
        return []

    scored: list[tuple[float, DocumentChunk]] = []
    for row in rows:
        vec = row.embedding
        if vec is None:
            continue
        sim = cosine_similarity(query_vec, [float(v) for v in vec])
        scored.append((sim, row))
    scored.sort(key=lambda pair: pair[0], reverse=True)

    return [(row.id, row.content) for _, row in scored[:top_k]]
