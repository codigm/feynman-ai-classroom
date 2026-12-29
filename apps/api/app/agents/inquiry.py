"""Iterative Context Clarification Agent ('Ask Questions Until Enough Context >= 0.90')."""

from pydantic import BaseModel, Field

from app.core.ai_override import has_active_ai
from app.core.config import Settings
from app.core.llm import generate_structured_json
from app.core.primitives import SyllabusDAG


class ClarificationQuestion(BaseModel):
    """Targeted pre-flight question generated when context sufficiency < 0.90."""

    id: str
    concept: str
    question: str


class ClarificationAssessment(BaseModel):
    """Structured output returned by the Inquiry Agent."""

    sufficiency_score: float = Field(ge=0.0, le=1.0)
    ready: bool
    missing_concepts: list[str] = Field(default_factory=list)
    questions: list[ClarificationQuestion] = Field(default_factory=list)


class _LLMQuestionsEnvelope(BaseModel):
    questions: list[ClarificationQuestion] = Field(default_factory=list, max_length=3)


def _deterministic_questions(
    topic: str,
    target_level: str,
    missing: list[str],
    has_docs: bool,
) -> list[ClarificationQuestion]:
    questions: list[ClarificationQuestion] = []
    for idx, concept in enumerate(missing[:3], start=1):
        questions.append(
            ClarificationQuestion(
                id=f"q_{idx}",
                concept=concept,
                question=(
                    f"What key definition or scope should the {target_level} class "
                    f"expect for '{concept}' within {topic}?"
                ),
            )
        )
    if not questions and not has_docs:
        questions.append(
            ClarificationQuestion(
                id="q_1",
                concept=topic,
                question=(
                    f"No notes or syllabus topics are grounded yet for '{topic}'. "
                    "What are the 2–3 core subtopics you plan to explain?"
                ),
            )
        )
    return questions[:3]


async def assess_context_sufficiency(
    *,
    topic: str,
    target_level: str,
    expected_concepts: list[str],
    approved_concepts: list[str],
    has_docs: bool,
    settings: Settings,
) -> ClarificationAssessment:
    """Compute Context Sufficiency Score and generate targeted questions if < 0.90."""
    clean_expected = [c.strip() for c in expected_concepts if c.strip()]
    clean_approved = [c.strip() for c in approved_concepts if c.strip()]

    if not clean_expected and not has_docs and not clean_approved:
        return ClarificationAssessment(
            sufficiency_score=0.0,
            ready=False,
            missing_concepts=[topic],
            questions=_deterministic_questions(topic, target_level, [], has_docs=False),
        )

    universe = clean_expected if clean_expected else clean_approved
    score = SyllabusDAG.context_sufficiency_score(universe, clean_approved)
    approved_lower = {c.lower() for c in clean_approved}
    missing = [c for c in universe if c.lower() not in approved_lower]
    ready = score >= 0.90

    if ready:
        return ClarificationAssessment(
            sufficiency_score=score,
            ready=True,
            missing_concepts=[],
            questions=[],
        )

    questions: list[ClarificationQuestion] = []
    if has_active_ai(settings):
        prompt = (
            f"1. CONTEXT: Topic='{topic}', Level='{target_level}', "
            f"MissingConcepts={missing[:5]}.\n"
            "2. TASK: Ask up to 3 concise clarifying questions so the AI students "
            "understand the exact lesson boundaries before starting.\n"
            "3. CONSTRAINTS: Max 1 sentence per question. Do not assume omitted topics.\n"
            "4. EXPECTED OUTPUT: JSON matching the _LLMQuestionsEnvelope response schema."
        )
        parsed = await generate_structured_json(
            prompt=prompt,
            response_schema=_LLMQuestionsEnvelope,
            primary_model=settings.llm_fast_model,
            settings=settings,
            temperature=0.3,
        )
        if parsed is not None:
            questions = parsed.questions[:3]

    if not questions:
        questions = _deterministic_questions(topic, target_level, missing, has_docs=has_docs)

    return ClarificationAssessment(
        sufficiency_score=score,
        ready=False,
        missing_concepts=missing,
        questions=questions,
    )
