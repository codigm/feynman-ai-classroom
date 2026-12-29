"""Post-Session Evaluator Agent: cross-checks syllabus, transcripts, canvas, and Q&A."""

from typing import Any

from pydantic import BaseModel, Field

from app.agents.personas import ORDERED_PERSONA_IDS, PERSONAS
from app.core.ai_override import has_active_ai
from app.core.config import Settings
from app.core.llm import decode_image_data_url, generate_structured_json


class TopicCoverageEntry(BaseModel):
    topic: str
    status: str  # "covered" | "partial" | "missed"
    evidence: str


class PersonaSummaryEntry(BaseModel):
    """Gemini-compatible key-value pair entry (avoids additionalProperties in Developer API)."""

    persona_id: str
    summary: str


class EvaluationOutput(BaseModel):
    """Structured JSON output contract produced by the Evaluator Agent."""

    overall_score: float = Field(ge=0.0, le=100.0)
    syllabus_coverage: list[TopicCoverageEntry] = Field(default_factory=list)
    strengths: list[str] = Field(default_factory=list)
    gaps_identified: list[str] = Field(default_factory=list)
    persona_summary: dict[str, str] = Field(default_factory=dict)


class _LLMEvaluationOutput(BaseModel):
    overall_score: float = Field(ge=0.0, le=100.0)
    syllabus_coverage: list[TopicCoverageEntry] = Field(default_factory=list)
    strengths: list[str] = Field(default_factory=list)
    gaps_identified: list[str] = Field(default_factory=list)
    persona_summaries: list[PersonaSummaryEntry] = Field(default_factory=list)


def _deterministic_evaluate(
    *,
    topic: str,
    target_level: str,
    syllabus_topics: list[str],
    transcript_texts: list[str],
    canvas_summary: str,
    questions_asked: list[str],
    questions_answered: int,
) -> EvaluationOutput:
    combined_lower = ("\n".join(transcript_texts) + "\n" + canvas_summary).lower()
    coverage: list[TopicCoverageEntry] = []
    covered_count = 0.0

    for item in syllabus_topics:
        words = [w for w in item.lower().split() if len(w) >= 3]
        hits = sum(1 for w in words if w in combined_lower)
        if words and hits == len(words):
            covered_count += 1.0
            coverage.append(
                TopicCoverageEntry(
                    topic=item,
                    status="covered",
                    evidence="Explained directly in lecture transcript or canvas graph.",
                )
            )
        elif hits > 0:
            covered_count += 0.5
            coverage.append(
                TopicCoverageEntry(
                    topic=item,
                    status="partial",
                    evidence="Mentioned partially; needs deeper intuition or boundary examples.",
                )
            )
        else:
            coverage.append(
                TopicCoverageEntry(
                    topic=item,
                    status="missed",
                    evidence="No matching explanation found on whiteboard or transcript.",
                )
            )

    strengths: list[str] = []
    if transcript_texts:
        strengths.append(
            f"Delivered {len(transcript_texts)} active explanation segment(s) on {topic}."
        )
    if canvas_summary and canvas_summary != "(Blank canvas)":
        strengths.append("Used visual diagrams on the tldraw board to structure ideas.")
    if questions_answered > 0:
        strengths.append(f"Addressed and resolved {questions_answered} AI student question(s).")
    if not strengths:
        strengths.append(f"Initialized {target_level} Feynman room structure for {topic}.")

    gaps: list[str] = [
        f"Missed or under-explained syllabus topic: '{entry.topic}'."
        for entry in coverage
        if entry.status != "covered"
    ]
    unanswered = max(0, len(questions_asked) - questions_answered)
    if unanswered > 0:
        gaps.append(f"{unanswered} raised student question(s) remained unanswered.")
    if not transcript_texts:
        gaps.append("No verbal or written explanation segments were captured yet.")

    if syllabus_topics:
        topic_ratio = covered_count / len(syllabus_topics)
    else:
        topic_ratio = 0.8 if transcript_texts else 0.3

    qa_bonus = 0.15 if questions_answered > 0 else 0.0
    canvas_bonus = 0.15 if (canvas_summary and canvas_summary != "(Blank canvas)") else 0.0
    score = round(min(100.0, (topic_ratio * 70.0) + (qa_bonus + canvas_bonus) * 100.0), 1)

    persona_summary = {
        pid: (
            f"{PERSONAS[pid].name} ({PERSONAS[pid].archetype}) "
            f"reviewed {topic} at {target_level} depth."
        )
        for pid in ORDERED_PERSONA_IDS
    }

    return EvaluationOutput(
        overall_score=score,
        syllabus_coverage=coverage,
        strengths=strengths,
        gaps_identified=gaps,
        persona_summary=persona_summary,
    )


async def evaluate_session(
    *,
    topic: str,
    target_level: str,
    syllabus_topics: list[str],
    transcript_texts: list[str],
    canvas_summary: str,
    questions_asked: list[str],
    questions_answered: int,
    grounded_chunks: list[tuple[str, str]],
    settings: Settings,
    canvas_image_b64: str | None = None,
) -> EvaluationOutput:
    """Evaluate complete teaching session via Gemini multimodal (4-part prompt) or fallback."""
    image_bytes = decode_image_data_url(canvas_image_b64)
    has_visual = bool(canvas_summary and canvas_summary != "(Blank canvas)") or bool(image_bytes)
    if has_active_ai(settings) and (transcript_texts or has_visual):
        chunks_text = "\n".join(f"[{cid}] {txt}" for cid, txt in grounded_chunks[:6])
        prompt = (
            "=== 1. CONTEXT ===\n"
            f"Topic: {topic} | Audience: {target_level}\n"
            f"Syllabus: {syllabus_topics}\n"
            f"Canvas Graph:\n{canvas_summary or '(none)'}\n"
            f"Transcript:\n{' '.join(transcript_texts)[:4000]}\n"
            f"Questions Raised ({len(questions_asked)}, Answered {questions_answered}): "
            f"{questions_asked}\n"
            f"Grounded Curriculum Chunks:\n{chunks_text or '(none)'}\n\n"
            "=== 2. TASK ===\n"
            "Assess what the teacher explained well, which syllabus topics were covered or "
            "missed, and concrete improvements for mastery.\n\n"
            "=== 3. CONSTRAINTS ===\n"
            "- Rely strictly on observed transcript, canvas, and chunks.\n"
            "- Cite exact missed topics in gaps_identified.\n"
            "- Populate persona_summaries for persona_id values: "
            "priya, marcus, jamie, ash, sam.\n\n"
            "=== 4. EXPECTED OUTPUT ===\n"
            "Respond ONLY with valid JSON matching the evaluation schema with "
            "persona_summaries for priya, marcus, jamie, ash, and sam."
        )
        llm_eval = await generate_structured_json(
            prompt=prompt,
            response_schema=_LLMEvaluationOutput,
            primary_model=settings.llm_eval_model,
            settings=settings,
            temperature=0.2,
            image_bytes=image_bytes,
        )
        if llm_eval is not None:
            persona_map = {
                entry.persona_id.strip().lower(): entry.summary
                for entry in llm_eval.persona_summaries
                if entry.persona_id.strip()
            }
            for pid in ORDERED_PERSONA_IDS:
                persona_map.setdefault(
                    pid,
                    f"{PERSONAS[pid].name} ({PERSONAS[pid].archetype}) "
                    f"reviewed {topic} at {target_level} depth.",
                )
            return EvaluationOutput(
                overall_score=llm_eval.overall_score,
                syllabus_coverage=llm_eval.syllabus_coverage,
                strengths=llm_eval.strengths,
                gaps_identified=llm_eval.gaps_identified,
                persona_summary=persona_map,
            )

    return _deterministic_evaluate(
        topic=topic,
        target_level=target_level,
        syllabus_topics=syllabus_topics,
        transcript_texts=transcript_texts,
        canvas_summary=canvas_summary,
        questions_asked=questions_asked,
        questions_answered=questions_answered,
    )


def coverage_list_to_dict(entries: list[TopicCoverageEntry]) -> dict[str, Any]:
    """Serialize coverage list cleanly for EvaluationReport.syllabus_coverage JSON column."""
    return {
        "topics": [entry.model_dump() for entry in entries],
    }
