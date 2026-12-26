"""Structure-aware semantic document chunker and concept extractor."""

import hashlib
import io
import re
from collections.abc import Sequence
from dataclasses import dataclass

from pypdf import PdfReader

_HEADING_RE = re.compile(r"^(#{1,4}\s+.+|\d+\.\s+[A-Z].+)$")
_CONCEPT_PHRASE_RE = re.compile(r"\b([A-Z][a-zA-Z0-9+-]*(?:\s+[A-Z][a-zA-Z0-9+-]*){0,2})\b")
_STOP_CONCEPTS = frozenset({
    "The",
    "This",
    "That",
    "These",
    "Those",
    "When",
    "Where",
    "While",
    "With",
    "From",
    "Into",
    "After",
    "Before",
    "Note",
    "Example",
    "Section",
    "Chapter",
    "Introduction",
    "Summary",
})


@dataclass(frozen=True, slots=True)
class SemanticChunk:
    """Single semantically coherent chunk derived from a source document."""

    chunk_index: int
    section_title: str
    content: str
    chunk_sha256: str


@dataclass(frozen=True, slots=True)
class ConceptDiscovery:
    """Pre-flight discovery report extracted from uploaded source material."""

    detected_concepts: tuple[str, ...]
    prerequisite_edges: tuple[tuple[str, str], ...]
    section_titles: tuple[str, ...]


def extract_text_from_bytes(filename: str, data: bytes) -> str:
    """Extract UTF-8 plain/Markdown text or PDF page text cleanly."""
    lower = filename.lower().strip()
    if lower.endswith(".pdf"):
        try:
            reader = PdfReader(io.BytesIO(data))
            if reader.is_encrypted:
                raise ValueError(
                    "Encrypted PDFs are not supported; upload an unencrypted PDF or Markdown note."
                )
            pages = [page.extract_text() or "" for page in reader.pages]
        except ValueError:
            raise
        except Exception as exc:
            raise ValueError(f"Could not parse PDF file: {exc}") from exc
        extracted = "\n\n".join(p.strip() for p in pages if p.strip())
        if not extracted:
            raise ValueError("Uploaded PDF contains no extractable text.")
        return extracted
    return data.decode("utf-8", errors="replace").strip()


def semantic_chunk_document(
    text: str,
    *,
    max_chars: int = 900,
    min_chars: int = 120,
) -> list[SemanticChunk]:
    """Split text by heading and paragraph boundaries without cutting mid-thought."""
    lines = [line.rstrip() for line in text.splitlines()]
    sections: list[tuple[str, list[str]]] = []
    current_title = "General"
    current_paras: list[str] = []
    para_buf: list[str] = []

    def _flush_para() -> None:
        if para_buf:
            joined = "\n".join(para_buf).strip()
            if joined:
                current_paras.append(joined)
            para_buf.clear()

    for line in lines:
        stripped = line.strip()
        if not stripped:
            _flush_para()
            continue
        if _HEADING_RE.match(stripped):
            _flush_para()
            if current_paras:
                sections.append((current_title, current_paras))
                current_paras = []
            current_title = stripped.lstrip("#").strip()
            continue
        para_buf.append(stripped)

    _flush_para()
    if current_paras:
        sections.append((current_title, current_paras))

    chunks: list[SemanticChunk] = []
    idx = 0

    for sec_title, paras in sections:
        acc: list[str] = []
        acc_len = 0
        for para in paras:
            if acc and acc_len + len(para) + 2 > max_chars and acc_len >= min_chars:
                body = f"[{sec_title}]\n" + "\n\n".join(acc)
                digest = hashlib.sha256(body.encode("utf-8")).hexdigest()
                chunks.append(SemanticChunk(idx, sec_title, body, digest))
                idx += 1
                acc = [para]
                acc_len = len(para)
            else:
                acc.append(para)
                acc_len += len(para) + 2

        if acc:
            body = f"[{sec_title}]\n" + "\n\n".join(acc)
            digest = hashlib.sha256(body.encode("utf-8")).hexdigest()
            chunks.append(SemanticChunk(idx, sec_title, body, digest))
            idx += 1

    return chunks


def discover_concepts(
    title: str,
    chunks: Sequence[SemanticChunk],
    *,
    max_concepts: int = 15,
) -> ConceptDiscovery:
    """Extract section titles, technical concepts, and sequential prerequisite edges."""
    concepts: list[str] = []
    seen_lower: set[str] = set()
    section_titles: list[str] = []

    def _add_concept(raw: str) -> None:
        clean = raw.strip(" .:;-")
        if len(clean) < 3 or clean in _STOP_CONCEPTS:
            return
        low = clean.lower()
        if low in seen_lower or len(concepts) >= max_concepts:
            return
        seen_lower.add(low)
        concepts.append(clean)

    for chunk in chunks:
        if chunk.section_title != "General" and chunk.section_title not in section_titles:
            section_titles.append(chunk.section_title)
            _add_concept(chunk.section_title)

    for chunk in chunks:
        for match in _CONCEPT_PHRASE_RE.findall(chunk.content):
            _add_concept(match)

    if not concepts and title.strip():
        _add_concept(title)

    edges: list[tuple[str, str]] = []
    for i in range(len(section_titles) - 1):
        edges.append((section_titles[i], section_titles[i + 1]))

    return ConceptDiscovery(
        detected_concepts=tuple(concepts),
        prerequisite_edges=tuple(edges),
        section_titles=tuple(section_titles),
    )
