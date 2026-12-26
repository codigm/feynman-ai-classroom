"""STT word confidence verification and GlossaryTrie-assisted jargon/correction service."""

import re
from dataclasses import asdict, dataclass
from typing import Any

from app.core.primitives import GlossaryTrie

_CLEAN_EDGE_RE = re.compile(r"^[^a-zA-Z0-9]+|[^a-zA-Z0-9]+$")


@dataclass(frozen=True, slots=True)
class WordToken:
    """Single word emitted by speech-to-text with confidence status."""

    index: int
    text: str
    confidence: float
    status: str  # "verified" | "uncertain" | "corrected"
    suggestion: str | None = None

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass(frozen=True, slots=True)
class VerifiedTranscript:
    """Verified transcript segment ready for the UI ticker and LangGraph memory."""

    tokens: tuple[WordToken, ...]
    full_text: str
    uncertain_count: int
    unexplained_jargon: tuple[str, ...]
    overall_confidence: float

    def to_payload(self) -> dict[str, Any]:
        return {
            "tokens": [tok.to_dict() for tok in self.tokens],
            "full_text": self.full_text,
            "uncertain_count": self.uncertain_count,
            "unexplained_jargon": list(self.unexplained_jargon),
            "overall_confidence": self.overall_confidence,
        }


def verify_transcript_segment(
    glossary: GlossaryTrie,
    explained_terms: set[str],
    *,
    raw_text: str = "",
    words: list[dict[str, Any]] | None = None,
    default_confidence: float = 1.0,
    threshold: float = 0.85,
) -> VerifiedTranscript:
    """Score STT tokens, suggest glossary fixes for low-confidence words, and spot jargon."""
    raw_items: list[tuple[str, float]] = []
    if words:
        for item in words:
            word_text = str(item.get("text") or "").strip()
            if not word_text:
                continue
            conf = max(0.0, min(1.0, float(item.get("confidence", default_confidence))))
            raw_items.append((word_text, conf))
    elif raw_text.strip():
        conf = max(0.0, min(1.0, float(default_confidence)))
        for token in raw_text.strip().split():
            raw_items.append((token, conf))

    tokens: list[WordToken] = []
    uncertain_count = 0
    total_conf = 0.0

    for idx, (word, conf) in enumerate(raw_items):
        total_conf += conf
        if conf >= threshold:
            tokens.append(
                WordToken(
                    index=idx,
                    text=word,
                    confidence=round(conf, 3),
                    status="verified",
                )
            )
            continue

        uncertain_count += 1
        stripped = _CLEAN_EDGE_RE.sub("", word)
        suggestion = glossary.suggest_near_match(stripped) if stripped else None
        if suggestion and suggestion.lower() == stripped.lower():
            suggestion = None
        tokens.append(
            WordToken(
                index=idx,
                text=word,
                confidence=round(conf, 3),
                status="uncertain",
                suggestion=suggestion,
            )
        )

    full_text = " ".join(tok.text for tok in tokens)
    jargon = tuple(glossary.detect_unexplained_jargon(full_text, explained_terms))
    overall = round(total_conf / len(tokens), 3) if tokens else 1.0

    return VerifiedTranscript(
        tokens=tuple(tokens),
        full_text=full_text,
        uncertain_count=uncertain_count,
        unexplained_jargon=jargon,
        overall_confidence=overall,
    )


def apply_token_correction(
    tokens: list[dict[str, Any]],
    token_index: int,
    corrected_word: str,
) -> tuple[list[dict[str, Any]], str]:
    """Update a low-confidence token inline and mark it verified at confidence 1.0."""
    clean_word = corrected_word.strip()
    if not clean_word:
        raise ValueError("corrected_word cannot be empty")
    if token_index < 0 or token_index >= len(tokens):
        raise IndexError("token_index out of range")

    updated: list[dict[str, Any]] = []
    for idx, tok in enumerate(tokens):
        copy = dict(tok)
        if idx == token_index:
            copy["text"] = clean_word
            copy["confidence"] = 1.0
            copy["status"] = "corrected"
            copy["suggestion"] = None
        updated.append(copy)

    full_text = " ".join(str(tok.get("text") or "") for tok in updated)
    return updated, full_text
