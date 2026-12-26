"""Standalone FastMCP server exposing grounded document inspection and chunk diffing."""

import hashlib
from typing import Any

from mcp.server import MCPServer

from mcp_docs.chunker import discover_concepts, semantic_chunk_document

mcp = MCPServer("feynman-docs")


@mcp.tool()
def inspect_document(title: str, text_content: str) -> dict[str, Any]:
    """Parse document headings and discover key technical concepts before class."""
    chunks = semantic_chunk_document(text_content)
    discovery = discover_concepts(title, chunks)
    return {
        "title": title,
        "chunk_count": len(chunks),
        "section_titles": list(discovery.section_titles),
        "detected_concepts": list(discovery.detected_concepts),
        "prerequisite_edges": [list(edge) for edge in discovery.prerequisite_edges],
    }


@mcp.tool()
def chunk_and_diff(
    document_id: str,
    text_content: str,
    existing_hashes: dict[str, str] | None = None,
) -> dict[str, Any]:
    """Semantically chunk text and return only modified/new chunks via SHA-256 diffing."""
    known = existing_hashes or {}
    chunks = semantic_chunk_document(text_content)
    to_upsert: list[dict[str, Any]] = []
    unchanged_ids: list[str] = []

    for chunk in chunks:
        cid = f"{document_id}:{chunk.chunk_index}"
        if known.get(cid) == chunk.chunk_sha256:
            unchanged_ids.append(cid)
        else:
            to_upsert.append(
                {
                    "chunk_id": cid,
                    "chunk_index": chunk.chunk_index,
                    "section_title": chunk.section_title,
                    "content": chunk.content,
                    "chunk_sha256": chunk.chunk_sha256,
                }
            )

    file_sha256 = hashlib.sha256(text_content.encode("utf-8")).hexdigest()
    return {
        "file_sha256": file_sha256,
        "total_chunks": len(chunks),
        "to_upsert": to_upsert,
        "unchanged_ids": unchanged_ids,
    }


@mcp.tool()
def check_context_sufficiency(
    expected_topics: list[str],
    covered_topics: list[str],
) -> dict[str, Any]:
    """Compute deterministic [0.0, 1.0] context coverage score and missing concepts."""
    expected = [t.strip() for t in expected_topics if t.strip()]
    if not expected:
        return {"score": 1.0, "ready": True, "missing_topics": []}
    covered_norm = {t.strip().lower() for t in covered_topics if t.strip()}
    missing = [t for t in expected if t.lower() not in covered_norm]
    score = round((len(expected) - len(missing)) / len(expected), 4)
    return {
        "score": score,
        "ready": score >= 0.90,
        "missing_topics": missing,
    }


if __name__ == "__main__":
    mcp.run()
