"""Two-Stage LangGraph Cognitive Gatekeeper, Persona Drafting, and Grounding Filter."""

import asyncio
from collections.abc import Callable
from typing import Any, NotRequired, TypedDict

from langgraph.graph import END, START, StateGraph

from app.agents.personas import PERSONAS
from app.agents.prompts import (
    PersonaCognitiveDecision,
    PromptInputContext,
    build_structured_persona_prompt,
)
from app.core.config import Settings
from app.core.llm import decode_image_data_url, generate_structured_json
from app.services.tts_pregen import build_tts_cue

_CHALLENGE_MARKERS = (
    "always",
    "never",
    "best",
    "only",
    "obviously",
    "faster",
    "better",
    "optimal",
    "guaranteed",
)
_ANALOGY_MARKERS = ("like", "imagine", "analogy", "metaphor", "example", "suppose")
_THEORY_MARKERS = ("o(", "complexity", "all", "every", "proof", "invariant", "bound")


class ClassroomAgentState(TypedDict):
    """Typed state passed across the LangGraph Two-Stage Coordinator nodes."""

    session_id: str
    topic: str
    target_level: str
    syllabus_topics: list[str]
    uncovered_prerequisites: list[str]
    recent_transcript: str
    canvas_summary: str
    unexplained_jargon: list[str]
    grounded_chunks: list[tuple[str, str]]
    persona_memories: dict[str, str]
    idle_personas: list[str]
    recent_questions: list[str]
    canvas_image_b64: NotRequired[str | None]
    manual_check: NotRequired[bool]
    max_select: NotRequired[int]
    selected_personas: list[str]
    decisions: dict[str, PersonaCognitiveDecision]
    approved_raises: list[dict[str, Any]]


def _has_visual_canvas(state: ClassroomAgentState) -> bool:
    canvas_txt = state["canvas_summary"].strip()
    return bool(canvas_txt and canvas_txt != "(Blank canvas)") or bool(
        state.get("canvas_image_b64")
    )


def _score_persona_relevance(persona_id: str, state: ClassroomAgentState) -> float:
    text = state["recent_transcript"].lower()
    score = 0.1
    if persona_id == "jamie":
        if state["unexplained_jargon"]:
            score += 0.85
        elif len(text.split()) >= 8 and state["target_level"] == "beginner":
            score += 0.45
    elif persona_id == "sam":
        if state["uncovered_prerequisites"]:
            score += 0.80
    elif persona_id == "ash":
        if any(marker in text for marker in _CHALLENGE_MARKERS):
            score += 0.82
    elif persona_id == "priya":
        if any(marker in text for marker in _THEORY_MARKERS) or _has_visual_canvas(state):
            score += 0.72
    elif persona_id == "marcus":
        if len(text.split()) >= 6 and not any(m in text for m in _ANALOGY_MARKERS):
            score += 0.65
    return score


def gatekeeper_node(state: ClassroomAgentState) -> dict[str, Any]:
    """Stage 1: Select IDLE personas matching classroom signals with pacing guardrails."""
    if not state["recent_transcript"].strip() and not _has_visual_canvas(state):
        return {"selected_personas": []}

    eligible = [pid for pid in state["idle_personas"] if pid in PERSONAS]
    if not eligible:
        return {"selected_personas": []}

    is_manual = state.get("manual_check", True)
    threshold = 0.5 if is_manual else 0.75
    max_select = max(1, state.get("max_select", 2 if is_manual else 1))

    ranked = sorted(
        eligible,
        key=lambda pid: (-_score_persona_relevance(pid, state), PERSONAS[pid].priority),
    )
    selected = [pid for pid in ranked if _score_persona_relevance(pid, state) >= threshold][
        :max_select
    ]
    if is_manual and not selected and len(state["recent_transcript"].split()) >= 6:
        selected = ranked[:1]
    return {"selected_personas": selected}


def _deterministic_persona_eval(
    persona_id: str,
    state: ClassroomAgentState,
) -> PersonaCognitiveDecision:
    """Deterministic grounded cognitive fallback when GEMINI_API_KEY is unset."""
    topic = state["topic"]
    jargon = state["unexplained_jargon"]
    missing_prereqs = state["uncovered_prerequisites"]
    text = state["recent_transcript"].strip()
    lower = text.lower()
    chunk_ids = [cid for cid, _ in state["grounded_chunks"][:1]]

    if persona_id == "jamie":
        if jargon:
            term = jargon[0]
            return PersonaCognitiveDecision(
                raise_hand=True,
                urgency=0.92,
                trigger_reason=f"Undefined glossary jargon detected: {term}",
                question_text=(
                    f"Wait, you just used '{term}', what does that actually mean in plain English?"
                ),
                document_citation_ids=chunk_ids,
                confidence_score=0.42,
            )
        return PersonaCognitiveDecision(
            raise_hand=True,
            urgency=0.75,
            trigger_reason="Beginner intuition check on core concept",
            question_text=(
                f"Can you walk through one small concrete example of {topic} step by step?"
            ),
            document_citation_ids=chunk_ids,
            confidence_score=0.55,
        )

    if persona_id == "sam" and missing_prereqs:
        skipped = missing_prereqs[0]
        return PersonaCognitiveDecision(
            raise_hand=True,
            urgency=0.80,
            trigger_reason=f"Skipped prerequisite in SyllabusDAG: {skipped}",
            question_text=(
                f"Before we move deeper into {topic}, didn't our outline list '{skipped}' first? "
                f"How does {skipped} connect here?"
            ),
            document_citation_ids=chunk_ids,
            confidence_score=0.52,
        )

    if persona_id == "ash" and any(m in lower for m in _CHALLENGE_MARKERS):
        return PersonaCognitiveDecision(
            raise_hand=True,
            urgency=0.86,
            trigger_reason="Strong unqualified claim detected without trade-offs",
            question_text=(
                f"Hold on—when does that approach to {topic} break down, "
                "and what is the main trade-off?"
            ),
            document_citation_ids=chunk_ids,
            confidence_score=0.48,
        )

    if persona_id == "priya":
        return PersonaCognitiveDecision(
            raise_hand=True,
            urgency=0.81,
            trigger_reason="Boundary constraint & formality check",
            question_text=(
                f"What boundary conditions or edge cases apply to {topic} here, "
                "and how does that affect complexity?"
            ),
            document_citation_ids=chunk_ids,
            confidence_score=0.54,
        )

    if persona_id == "marcus":
        return PersonaCognitiveDecision(
            raise_hand=True,
            urgency=0.69,
            trigger_reason="Real-world analogy request",
            question_text=(
                f"If we pictured {topic} as a real-world system outside code, "
                "what would be a good analogy?"
            ),
            document_citation_ids=chunk_ids,
            confidence_score=0.58,
        )

    return PersonaCognitiveDecision(
        raise_hand=False,
        urgency=0.1,
        trigger_reason="No trigger threshold crossed",
        question_text="",
        document_citation_ids=[],
        confidence_score=0.90,
    )


async def _call_gemini_decision(
    prompt: str,
    settings: Settings,
    image_bytes: bytes | None = None,
) -> PersonaCognitiveDecision | None:
    return await generate_structured_json(
        prompt=prompt,
        response_schema=PersonaCognitiveDecision,
        primary_model=settings.llm_fast_model,
        settings=settings,
        temperature=0.4,
        image_bytes=image_bytes,
    )


def build_classroom_graph(
    settings: Settings,
    llm_caller: Callable[[str, Settings], Any] | None = None,
) -> Any:
    """Compile the Two-Stage Gatekeeper -> Persona Draft -> Grounding Filter LangGraph."""

    async def draft_personas_node(state: ClassroomAgentState) -> dict[str, Any]:
        selected = state["selected_personas"]
        if not selected:
            return {"decisions": {}}
        image_bytes = decode_image_data_url(state.get("canvas_image_b64"))

        async def _eval_one(pid: str) -> tuple[str, PersonaCognitiveDecision]:
            persona = PERSONAS[pid]
            ctx = PromptInputContext(
                topic=state["topic"],
                target_level=state["target_level"],
                syllabus_topics=tuple(state["syllabus_topics"]),
                uncovered_prerequisites=tuple(state["uncovered_prerequisites"]),
                persona_memory_notes=state["persona_memories"].get(pid, ""),
                recent_transcript=state["recent_transcript"],
                canvas_summary=state["canvas_summary"],
                unexplained_jargon=tuple(state["unexplained_jargon"]),
                grounded_chunks=tuple(state["grounded_chunks"]),
            )
            prompt = build_structured_persona_prompt(persona, ctx)
            if llm_caller is not None:
                decision = await llm_caller(prompt, settings)
            else:
                decision = await _call_gemini_decision(prompt, settings, image_bytes=image_bytes)
            if decision is None:
                decision = _deterministic_persona_eval(pid, state)
            return pid, decision

        pairs = await asyncio.gather(*(_eval_one(pid) for pid in selected))
        return {"decisions": dict(pairs)}

    def grounding_filter_node(state: ClassroomAgentState) -> dict[str, Any]:
        valid_chunk_ids = {cid for cid, _ in state["grounded_chunks"]}
        recent_norm = {q.strip().lower() for q in state["recent_questions"]}
        approved: list[dict[str, Any]] = []

        for pid, decision in state["decisions"].items():
            question = decision.question_text.strip()
            if not decision.raise_hand or not question:
                continue
            if question.lower() in recent_norm:
                continue
            if decision.confidence_score >= 0.65 and not decision.trigger_reason.strip():
                continue

            grounded_cids = [
                cid for cid in decision.document_citation_ids if cid in valid_chunk_ids
            ]
            persona = PERSONAS[pid]
            approved.append(
                {
                    "persona_id": pid,
                    "persona_priority": persona.priority,
                    "urgency": decision.urgency,
                    "trigger_reason": decision.trigger_reason,
                    "question_text": question,
                    "citation_ids": grounded_cids,
                    "confidence_score": decision.confidence_score,
                    "tts_cue": build_tts_cue(pid, question),
                }
            )
        return {"approved_raises": approved}

    builder: StateGraph[ClassroomAgentState] = StateGraph(ClassroomAgentState)
    builder.add_node("gatekeeper", gatekeeper_node)
    builder.add_node("draft_personas", draft_personas_node)
    builder.add_node("grounding_filter", grounding_filter_node)

    builder.add_edge(START, "gatekeeper")
    builder.add_edge("gatekeeper", "draft_personas")
    builder.add_edge("draft_personas", "grounding_filter")
    builder.add_edge("grounding_filter", END)
    return builder.compile()
