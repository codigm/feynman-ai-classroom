"""Content-addressable SHA-256 hashing for MCP doc diffing and approval gates."""

import hashlib
import hmac
import json
from collections.abc import Sequence
from typing import Any


def sha256_canonical(payload: Any) -> str:
    """Compute a deterministic SHA-256 hex digest from arbitrary JSON-serializable data."""
    serialized = json.dumps(payload, sort_keys=True, separators=(",", ":"), default=str)
    return hashlib.sha256(serialized.encode("utf-8")).hexdigest()


def diff_chunks(
    existing_hashes: dict[str, str],
    incoming_chunks: Sequence[tuple[str, str]],
) -> tuple[list[tuple[str, str, str]], list[str]]:
    """Return (changed_or_new_chunks, unchanged_chunk_ids) to skip redundant embeddings."""
    to_upsert: list[tuple[str, str, str]] = []
    unchanged_ids: list[str] = []

    for chunk_id, text in incoming_chunks:
        digest = hashlib.sha256(text.encode("utf-8")).hexdigest()
        if existing_hashes.get(chunk_id) == digest:
            unchanged_ids.append(chunk_id)
        else:
            to_upsert.append((chunk_id, text, digest))

    return to_upsert, unchanged_ids


def verify_approval_hash(expected_hash: str, actual_payload: Any) -> bool:
    """Constant-time hash check ensuring approved mutations match current DB state."""
    actual_hash = sha256_canonical(actual_payload)
    return hmac.compare_digest(expected_hash, actual_hash)
