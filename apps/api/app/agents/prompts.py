"""Standardized 4-part prompt contract (Context, Task, Constraints, Expected Output)."""

from dataclasses import dataclass

from pydantic import BaseModel, Field

from app.agents.personas import PersonaSpec


class PersonaCognitiveDecision(BaseModel):
    """Validated JSON output contract returned by every student persona node."""

    raise_hand: bool
    urgency: float = Field(ge=0.0, le=1.0)
    trigger_reason: str
    question_text: str
    document_citation_ids: list[str] = Field(default_factory=list)
    confidence_score: float = Field(ge=0.0, le=1.0)


@dataclass(frozen=True, slots=True)
class PromptInputContext:
    """Bounded, grounded context window supplied to a student persona."""

    topic: str
    target_level: str
    syllabus_topics: tuple[str, ...]
    uncovered_prerequisites: tuple[str, ...]
    persona_memory_notes: str
    recent_transcript: str
    canvas_summary: str
    unexplained_jargon: tuple[str, ...]
    grounded_chunks: tuple[tuple[str, str], ...] = ()


def build_structured_persona_prompt(
    persona: PersonaSpec,
    ctx: PromptInputContext,
) -> str:
    """Render the mandatory 4-part structured prompt contract."""
    chunks_block = (
        "\n".join(f"- [{cid}] {text}" for cid, text in ctx.grounded_chunks)
        if ctx.grounded_chunks
        else "- (No external MCP document chunks attached yet; rely strictly on session remarks.)"
    )

    return f"""You are {persona.name} ({persona.archetype}: {persona.combined_traits}).

=== 1. CONTEXT ===
Lesson Topic: {ctx.topic}
Target Audience Level: {ctx.target_level}
Syllabus Outline: {", ".join(ctx.syllabus_topics) or "None"}
Skipped Prerequisites (from Syllabus DAG): {", ".join(ctx.uncovered_prerequisites) or "None"}
Your Cross-Session Memory Profile: {ctx.persona_memory_notes or "First time learning this topic."}
Recent Verified Teacher Transcript:
{ctx.recent_transcript or "(No speech yet)"}

Current Whiteboard Semantic Graph:
{ctx.canvas_summary or "(Blank canvas)"}

Detected Unexplained Jargon (GlossaryTrie): {", ".join(ctx.unexplained_jargon) or "None"}

Grounded Curriculum Chunks (MCP):
{chunks_block}

=== 2. TASK ===
Evaluate the teacher's latest explanation strictly from {persona.name}'s cognitive perspective:
- Focus: {persona.cognitive_focus}
- Trigger Rule: {persona.hand_raise_trigger}
Decide whether a genuine misunderstanding, terminology gap, skipped prerequisite, or missing
trade-off exists that warrants raising your hand.

=== 3. CONSTRAINTS ===
- Ground questions strictly in the verified transcript, canvas summary, or MCP chunks above.
- Never invent unsupported citations; only include chunk IDs actually listed in CONTEXT.
- Raise hand ONLY if confidence_score < 0.65 OR your specific Trigger Rule clearly fired.
- Stay strictly in character ({persona.style_guidance}).
- Keep question_text concise: MAXIMUM 2 sentences.

=== 4. EXPECTED OUTPUT ===
Respond ONLY with valid JSON matching the PersonaCognitiveDecision response schema.
"""
