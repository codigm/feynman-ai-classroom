"""Company-calibrated FAANG & consulting interview playbooks, round-robin engine, and debrief."""

from dataclasses import dataclass
from typing import Any, Literal

from pydantic import BaseModel, Field

from app.core.config import Settings
from app.core.llm import decode_image_data_url, generate_structured_json
from app.services.tts_pregen import build_tts_cue

InterviewType = Literal["full_panel", "coding_dsa", "system_design", "behavioral"]
SeniorityLevel = Literal["intern", "mid", "senior"]
RoundLength = Literal["quick", "standard", "full"]
FeedbackStyle = Literal["realistic", "coach"]

MAX_FOLLOWUPS_BY_LENGTH: dict[str, int] = {
    "quick": 0,
    "standard": 1,
    "full": 2,
}


@dataclass(frozen=True, slots=True)
class InterviewRoundSpec:
    """Single numbered stage inside a company's sequential interview loop."""

    number: int
    title: str
    focus: str
    persona_id: str
    requires_project: bool = False


@dataclass(frozen=True, slots=True)
class CompanyPlaybook:
    """Real-world interview bar, cultural signals, and red flags per company."""

    id: str
    display_name: str
    hiring_bar: str
    focus_areas: tuple[str, ...]
    red_flags: tuple[str, ...]
    rubric_dimensions: tuple[str, ...]
    rounds: tuple[InterviewRoundSpec, ...] = ()


COMPANY_PLAYBOOKS: dict[str, CompanyPlaybook] = {
    "google": CompanyPlaybook(
        id="google",
        display_name="Google",
        hiring_bar=(
            "Googleyness & Leadership, General Cognitive Ability (GCA), Role-Related Knowledge"
        ),
        focus_areas=(
            "Clarifying ambiguous requirements before solving",
            "Optimal algorithms, Big-O time/space bounds, and edge cases",
            "Scaling cleanly from prototype to global traffic",
            "Structured thinking under open-ended prompts",
        ),
        red_flags=(
            "Jumping straight into a solution without stating assumptions or constraints",
            "Missing worst-case complexity or boundary/empty inputs",
            "Brittle one-off logic with no abstraction",
        ),
        rubric_dimensions=(
            "General Cognitive Ability",
            "Algorithms & Complexity",
            "System Scalability",
            "Communication Clarity",
            "Googleyness & Collaboration",
        ),
        rounds=(
            InterviewRoundSpec(
                1, "Recruiter & Scope Screen", "Background, constraints & role scope", "sam"
            ),
            InterviewRoundSpec(
                2, "Coding & Algorithms (DSA)", "Optimal DSA, Big-O & edge cases", "priya"
            ),
            InterviewRoundSpec(
                3,
                "Project & Code Review",
                "Architecture, code quality & testing from your real repo",
                "marcus",
                True,
            ),
            InterviewRoundSpec(
                4, "System Design & Scaling", "Distributed bottlenecks & trade-offs", "ash"
            ),
            InterviewRoundSpec(
                5, "Googleyness & Leadership", "Ambiguity, teamwork & failure recovery", "jamie"
            ),
        ),
    ),
    "meta": CompanyPlaybook(
        id="meta",
        display_name="Meta (Facebook)",
        hiring_bar="Move Fast, Focus on Impact, High-Speed Coding & Product-Aware Systems",
        focus_areas=(
            "Fast, bug-free coding with crisp invariants",
            "Product intuition and measurable impact metrics",
            "Direct, concise trade-off analysis under time pressure",
            "Data modeling and read/write hot-path optimization",
        ),
        red_flags=(
            "Slow rambling answers without clear signal",
            "Vague impact claims with zero numbers or metrics",
            "Over-engineering simple product flows",
        ),
        rubric_dimensions=(
            "Speed & Execution Signal",
            "Problem Solving",
            "Architecture & Trade-offs",
            "Impact & Metrics",
            "Communication Directness",
        ),
        rounds=(
            InterviewRoundSpec(
                1, "Phone Screen (Fast DSA)", "Tight coding logic without stalling", "priya"
            ),
            InterviewRoundSpec(
                2,
                "AI-Enabled Code Review",
                "Debug, vet logic, tests & security inside your actual repo",
                "ash",
                True,
            ),
            InterviewRoundSpec(
                3, "Product & System Design", "Real-time scale, hot paths & metrics", "marcus"
            ),
            InterviewRoundSpec(
                4, "Impact & Scope Alignment", "Past ownership & measurable outcomes", "sam"
            ),
            InterviewRoundSpec(
                5, "Behavioral (Jedi Round)", "Conflict, velocity & learning fast", "jamie"
            ),
        ),
    ),
    "amazon": CompanyPlaybook(
        id="amazon",
        display_name="Amazon",
        hiring_bar="16 Leadership Principles (LPs) & Bar Raiser Rigor (STAR Format)",
        focus_areas=(
            "Customer Obsession, Ownership, Dive Deep, Bias for Action, Disagree & Commit",
            "Strict STAR structure (Situation, Task, Action, Result) with quantifiable outcomes",
            "Individual contribution ('I') separated clearly from team efforts ('we')",
            "Operational excellence, failure recovery, and root-cause analysis",
        ),
        red_flags=(
            "Saying 'we' repeatedly without owning specific personal actions",
            "Missing measurable business or technical results",
            "Surface-level answers that dodge mistakes or conflict",
        ),
        rubric_dimensions=(
            "Ownership & 'I' Clarity",
            "Dive Deep & Root Cause",
            "Customer Obsession",
            "Technical Execution",
            "Measurable Results (STAR)",
        ),
        rounds=(
            InterviewRoundSpec(
                1, "OA / Coding & Dive Deep", "DSA problem solving + LP: Dive Deep", "priya"
            ),
            InterviewRoundSpec(
                2,
                "Project Review & Debugging",
                "Real codebase walkthrough, bugs & LP: Ownership",
                "sam",
                True,
            ),
            InterviewRoundSpec(
                3,
                "Low-Level / System Design",
                "Scalable design + LP: Customer Obsession",
                "marcus",
            ),
            InterviewRoundSpec(
                4,
                "STAR Behavioral Round",
                "Bias for Action, Disagree & Commit ('I' not 'we')",
                "jamie",
            ),
            InterviewRoundSpec(
                5,
                "Bar Raiser Round",
                "Independent stress test of edge cases & long-term bar",
                "ash",
            ),
        ),
    ),
    "netflix": CompanyPlaybook(
        id="netflix",
        display_name="Netflix",
        hiring_bar="Keeper Test, Freedom & Responsibility, Context not Control, Radical Candor",
        focus_areas=(
            "Senior judgment on high-ambiguity trade-offs without hand-holding",
            "Reliability, chaos resilience, and pragmatic simplicity",
            "Candid reflection on past mistakes and disagreeing respectfully",
            "Aligning technical choices directly with business context",
        ),
        red_flags=(
            "Waiting for rigid step-by-step instructions",
            "Defensive responses to skeptical pushback",
            "Hiding uncertainty instead of stating assumptions candidly",
        ),
        rubric_dimensions=(
            "Judgment Under Ambiguity",
            "Technical Depth",
            "Radical Candor",
            "Resilience & Pragmatism",
            "Context & Business Fit",
        ),
        rounds=(
            InterviewRoundSpec(
                1, "Hiring Manager Screen", "Production ownership & business context", "sam"
            ),
            InterviewRoundSpec(
                2,
                "Production-Flavored Coding",
                "Rate limiters, caching, concurrency & edge cases",
                "priya",
            ),
            InterviewRoundSpec(
                3,
                "Real Repo Architecture Audit",
                "Failure modes, simplicity & resilience in your project",
                "marcus",
                True,
            ),
            InterviewRoundSpec(
                4, "Bar Raising Trade-offs", "Challenging assumptions & avoiding hype", "ash"
            ),
            InterviewRoundSpec(
                5, "Culture Memo & Candor", "Freedom, responsibility & direct feedback", "jamie"
            ),
        ),
    ),
    "infosys": CompanyPlaybook(
        id="infosys",
        display_name="Infosys",
        hiring_bar="Strong CS/Core Fundamentals, Practical Delivery, Structured Communication",
        focus_areas=(
            "Clean OOP, DBMS/SQL, data structures, and language fundamentals",
            "Practical debugging, testing, and maintainable code structure",
            "Clear end-to-end walkthrough of resume projects and role responsibilities",
            "Adaptability, teamwork, and logical step-by-step reasoning",
        ),
        red_flags=(
            "Weak core CS definitions (OOP, SQL joins/indexes, complexity)",
            "Skipping explanation of how a resume project actually works",
            "Disorganized or rushed answers",
        ),
        rubric_dimensions=(
            "Core CS Fundamentals",
            "Practical Coding & Debugging",
            "Resume Project Mastery",
            "Logical Structure",
            "Communication & Adaptability",
        ),
        rounds=(
            InterviewRoundSpec(
                1,
                "Pseudocode & Logic Screen",
                "Output tracing, problem breakdown & clear reasoning",
                "jamie",
            ),
            InterviewRoundSpec(
                2,
                "Core CS & Basic DSA",
                "OOP, DBMS/SQL, OS fundamentals & array/string coding",
                "priya",
            ),
            InterviewRoundSpec(
                3,
                "Project Deep Dive",
                "End-to-end walkthrough of your actual GitHub/project code",
                "sam",
                True,
            ),
            InterviewRoundSpec(
                4, "Practical Trade-offs", "Debugging, testing & maintainability", "marcus"
            ),
            InterviewRoundSpec(
                5, "HR & Adaptability Fit", "Teamwork, deadlines & readiness to learn", "ash"
            ),
        ),
    ),
    "deloitte": CompanyPlaybook(
        id="deloitte",
        display_name="Deloitte",
        hiring_bar="Client Readiness, Structured Consulting Frameworks, Business + Tech Impact",
        focus_areas=(
            "Translating technical architecture decisions into business ROI and risk mitigation",
            "Structured MECE-style problem breakdown and clear executive summaries",
            "Stakeholder alignment, delivery timelines, and cross-functional collaboration",
            "Handling changing client requirements calmly",
        ),
        red_flags=(
            "Pure jargon with zero connection to client/business value",
            "Unstructured answers without clear recommendations",
            "Ignoring security, compliance, or rollout risks",
        ),
        rubric_dimensions=(
            "Structured Problem Framing",
            "Business & ROI Thinking",
            "Technical Soundness",
            "Risk & Delivery Rigor",
            "Client Communication",
        ),
        rounds=(
            InterviewRoundSpec(
                1, "NLA / Core Tech Screen", "Language internals, SQL joins & indexing", "priya"
            ),
            InterviewRoundSpec(
                2,
                "Project & API Architecture",
                "Real project design, REST/DB bottlenecks & delivery",
                "marcus",
                True,
            ),
            InterviewRoundSpec(
                3,
                "Troubleshooting & Risk Review",
                "Slow APIs, security risks & rollback trade-offs",
                "ash",
            ),
            InterviewRoundSpec(
                4, "Managerial & Business ROI", "Translating tech into client value", "sam"
            ),
            InterviewRoundSpec(
                5, "Partner / HR Fitment", "Stakeholder communication & deadlines", "jamie"
            ),
        ),
    ),
    "microsoft": CompanyPlaybook(
        id="microsoft",
        display_name="Microsoft",
        hiring_bar="Growth Mindset, Inclusive Collaboration, Maintainable Engineering at Scale",
        focus_areas=(
            "Clean, testable, maintainable designs built for long-term teams",
            "Growth mindset: learning from failures and feedback",
            "Cross-team collaboration and thoughtful API ergonomics",
            "Balanced fundamentals across coding, design, and empathy",
        ),
        red_flags=(
            "Blaming teammates or refusing feedback",
            "Ignoring readability, testing, or backward compatibility",
            "Dismissive attitude toward simpler solutions",
        ),
        rubric_dimensions=(
            "Growth Mindset",
            "Code & Design Maintainability",
            "Problem Solving",
            "Collaboration",
            "Communication Clarity",
        ),
    ),
    "apple": CompanyPlaybook(
        id="apple",
        display_name="Apple",
        hiring_bar="Craftsmanship, Deep Fundamentals, Privacy & End-to-End Polish",
        focus_areas=(
            "Deep understanding of how systems work under the hood",
            "User-centric polish, latency, memory efficiency, and privacy by design",
            "Thoughtful trade-offs across quality vs. complexity",
            "Attention to subtle edge cases and failure modes",
        ),
        red_flags=(
            "Hand-waving how underlying components behave",
            "Ignoring memory, performance, or privacy implications",
            "Accepting 'good enough' without considering user experience",
        ),
        rubric_dimensions=(
            "Deep Fundamentals",
            "Craftsmanship & Edge Cases",
            "Performance & Privacy",
            "System Coherence",
            "Clarity of Reasoning",
        ),
    ),
    "custom": CompanyPlaybook(
        id="custom",
        display_name="General Tech Bar",
        hiring_bar="High-bar problem solving, technical depth, communication, and role alignment",
        focus_areas=(
            "Alignment with the uploaded job description and resume projects",
            "Clear trade-offs, edge cases, and testable reasoning",
            "Concrete impact examples and honest ownership",
        ),
        red_flags=(
            "Vague buzzwords without concrete mechanics or numbers",
            "Skipping constraints or trade-offs",
        ),
        rubric_dimensions=(
            "Problem Solving",
            "Technical Depth",
            "System & Trade-off Thinking",
            "Communication Clarity",
            "Role Fit",
        ),
    ),
}


@dataclass(frozen=True, slots=True)
class InterviewerSpec:
    """Mapping of each existing AI persona into a realistic hiring panel role."""

    persona_id: str
    name: str
    panel_role: str
    owns_signal: str
    style_rule: str


INTERVIEW_PANEL: dict[str, InterviewerSpec] = {
    "sam": InterviewerSpec(
        persona_id="sam",
        name="Sam",
        panel_role="Hiring Manager",
        owns_signal="Resume <-> Job Description alignment, project scope, and ownership",
        style_rule="Probe exact role boundaries, business goals, and how past work fits this role.",
    ),
    "jamie": InterviewerSpec(
        persona_id="jamie",
        name="Jamie",
        panel_role="HR / Behavioral",
        owns_signal="STAR clarity, conflict resolution, teamwork, and measurable impact",
        style_rule="Insist on specific 'I' actions and concrete numbers/outcomes instead of 'we'.",
    ),
    "marcus": InterviewerSpec(
        persona_id="marcus",
        name="Marcus",
        panel_role="System Architect",
        owns_signal="Architecture, scaling bottlenecks, APIs, data modeling, whiteboard diagrams",
        style_rule=(
            "Reference the candidate's whiteboard or notes and stress-test bottlenecks at 10x."
        ),
    ),
    "priya": InterviewerSpec(
        persona_id="priya",
        name="Priya",
        panel_role="Tech Lead / DSA",
        owns_signal="Algorithmic correctness, Big-O time/space complexity, invariants, edge cases",
        style_rule="Demand exact complexity, boundary inputs, and crisp reasoning without hints.",
    ),
    "ash": InterviewerSpec(
        persona_id="ash",
        name="Ash",
        panel_role="Bar Raiser",
        owns_signal="Skeptical pushback, trade-offs, hidden assumptions, avoiding over-engineering",
        style_rule=(
            "Challenge the strongest claim with a realistic counterexample or simpler option."
        ),
    ),
}

PANEL_ORDER_BY_TYPE: dict[str, tuple[str, ...]] = {
    "full_panel": ("sam", "jamie", "marcus", "priya", "ash"),
    "coding_dsa": ("priya", "ash", "sam"),
    "system_design": ("marcus", "ash", "priya"),
    "behavioral": ("jamie", "sam", "ash"),
}


class InterviewTurnDecision(BaseModel):
    """Structured LLM output for a single round-robin interviewer step."""

    action: Literal["followup", "rotate"] = "rotate"
    question_text: str = Field(min_length=5, max_length=420)
    bridge_text: str = Field(default="", max_length=160)
    feedback_note: str = Field(default="", max_length=260)
    signal_tested: str = Field(default="Core problem solving", max_length=120)
    strength_observed: str = Field(default="", max_length=220)
    red_flag_detected: str = Field(default="", max_length=220)
    document_citation_ids: list[str] = Field(default_factory=list, max_length=3)


class InterviewHintOutput(BaseModel):
    hint_text: str = Field(min_length=5, max_length=320)


class PanelistDebrief(BaseModel):
    persona_id: str
    name: str
    panel_role: str
    vote: Literal["Yes", "Lean Yes", "Lean No", "No"]
    summary: str


class RubricBar(BaseModel):
    dimension: str
    score: int = Field(ge=0, le=100)
    note: str


class UpgradedAnswer(BaseModel):
    question_context: str
    what_was_weak: str
    strong_hire_example: str


class InterviewDebriefPacket(BaseModel):
    """Hiring Committee debrief stored inside EvaluationReport.syllabus_coverage."""

    report_type: Literal["interview"] = "interview"
    company_id: str
    company_name: str
    interview_type: str
    seniority: str
    verdict: Literal["Strong Hire", "Hire", "Lean No Hire", "No Hire"]
    overall_score: int = Field(ge=0, le=100)
    hints_used: int = 0
    dimensions: list[RubricBar]
    panel_debrief: list[PanelistDebrief]
    strengths: list[str]
    gaps_identified: list[str]
    jd_gaps: list[str]
    upgraded_answers: list[UpgradedAnswer]


def get_company_playbook(company_id: str) -> CompanyPlaybook:
    key = (company_id or "custom").strip().lower()
    return COMPANY_PLAYBOOKS.get(key, COMPANY_PLAYBOOKS["custom"])


def get_panel_order(interview_type: str) -> tuple[str, ...]:
    return PANEL_ORDER_BY_TYPE.get(interview_type, PANEL_ORDER_BY_TYPE["full_panel"])


def get_company_rounds(
    company_id: str,
    interview_type: str = "full_panel",
) -> tuple[InterviewRoundSpec, ...]:
    """Return the strict numbered round sequence for a company and interview track."""
    playbook = get_company_playbook(company_id)
    base_rounds = playbook.rounds or (
        InterviewRoundSpec(
            1, "Screen & Problem Framing", "Scope, constraints & role fit", "sam"
        ),
        InterviewRoundSpec(
            2, "Coding & Core CS (DSA)", "Algorithms, data structures & complexity", "priya"
        ),
        InterviewRoundSpec(
            3,
            "Project & Code Review",
            "Deep dive into your real repository, code quality & testing",
            "marcus",
            True,
        ),
        InterviewRoundSpec(
            4, "System Design & Trade-offs", "Scaling, bottlenecks & reliability", "ash"
        ),
        InterviewRoundSpec(
            5, "Behavioral & Culture Fit", "STAR stories, ownership & teamwork", "jamie"
        ),
    )
    if interview_type == "full_panel":
        return base_rounds
    allowed = set(get_panel_order(interview_type))
    filtered = [r for r in base_rounds if r.persona_id in allowed]
    if not filtered:
        filtered = list(base_rounds)
    return tuple(
        InterviewRoundSpec(
            number=idx + 1,
            title=r.title,
            focus=r.focus,
            persona_id=r.persona_id,
            requires_project=r.requires_project,
        )
        for idx, r in enumerate(filtered)
    )


def _seniority_expectation(seniority: str) -> str:
    if seniority == "intern":
        return "Intern / Fresher bar: clarity, fundamentals, coachability, and solid basics."
    if seniority == "senior":
        return (
            "Senior / Staff bar: ambiguity handling, architectural trade-offs, "
            "mentorship, blast-radius thinking, and business impact."
        )
    return "Mid-level (SDE-1/2) bar: independent execution, edge cases, clean design, and impact."


def _build_grounded_block(grounded_chunks: list[tuple[str, str]]) -> str:
    if not grounded_chunks:
        return "(No resume or job description chunks attached yet.)"
    return "\n".join(f"[{cid}] {text[:420]}" for cid, text in grounded_chunks[:5])


def _deterministic_opening_question(
    interviewer: InterviewerSpec,
    playbook: CompanyPlaybook,
    topic: str,
    seniority: str,
) -> tuple[str, str]:
    if interviewer.persona_id == "sam":
        return (
            f"Welcome to your {playbook.display_name} {seniority} interview for {topic}. "
            "Walk me through one project you personally owned that best fits this role.",
            f"{playbook.display_name} Role Fit & Ownership",
        )
    if interviewer.persona_id == "jamie":
        if playbook.id == "amazon":
            return (
                "Tell me about a time you disagreed strongly with a teammate or manager. "
                "Using STAR, what did you personally do and what was the measurable result?",
                "Amazon LP: Have Backbone; Disagree & Commit",
            )
        return (
            f"In a {playbook.display_name} setting, tell me about a high-pressure conflict "
            "or setback and how you personally navigated it to a measurable outcome.",
            "Behavioral STAR & Communication",
        )
    if interviewer.persona_id == "marcus":
        return (
            f"Let's design a production system for {topic} at {playbook.display_name} scale. "
            "Sketch the core components on the whiteboard and call out the first bottleneck.",
            "System Architecture & Bottlenecks",
        )
    if interviewer.persona_id == "priya":
        return (
            f"For {topic}, state your constraints and data structures before coding. "
            "What is your core approach and its worst-case time and space complexity?",
            "Algorithms, Complexity & Edge Cases",
        )
    return (
        f"Pick the riskiest technical assumption behind your approach to {topic}. "
        "Why shouldn't we replace it with something dramatically simpler?",
        "Bar Raiser Trade-off Stress Test",
    )


async def generate_opening_question(
    *,
    persona_id: str,
    company_id: str,
    topic: str,
    seniority: str,
    interview_type: str,
    grounded_chunks: list[tuple[str, str]],
    settings: Settings,
    round_spec: InterviewRoundSpec | None = None,
) -> dict[str, Any]:
    """Produce the focused opening question for a panelist in round-robin mode."""
    interviewer = INTERVIEW_PANEL.get(persona_id, INTERVIEW_PANEL["sam"])
    playbook = get_company_playbook(company_id)

    round_block = (
        f"Round {round_spec.number}: {round_spec.title} — Focus: {round_spec.focus}"
        if round_spec
        else f"Interview Type: {interview_type}"
    )
    project_directive = (
        "- PROJECT REVIEW ROUND: Reference a concrete file, module, API, architecture choice, "
        "or commit message from the Repo/Project excerpts above if available."
        if (round_spec and round_spec.requires_project)
        else "- Tailor strictly to this round's focus (do not skip ahead to later rounds)."
    )

    prompt = "\n".join(
        [
            "=== 1. CONTEXT ===",
            f"Company: {playbook.display_name} | Hiring Bar: {playbook.hiring_bar}",
            f"{round_block} | Seniority: {_seniority_expectation(seniority)}",
            f"Role Focus: {topic}",
            f"Interviewer: {interviewer.name} — {interviewer.panel_role}",
            f"Owns Signal: {interviewer.owns_signal}",
            f"Resume, Project/Repo & JD Excerpts:\n{_build_grounded_block(grounded_chunks)}",
            "=== 2. TASK ===",
            (
                "Ask ONE crisp, realistic opening interview question tailored to this exact "
                "numbered round, company bar, seniority, and the excerpts above."
            ),
            "=== 3. CONSTRAINTS ===",
            "- Zero fluff or sycophancy. Sound calm, sharp, and human.",
            "- Strictly 1 to 2 spoken sentences ending with ONE clear question.",
            f"- {interviewer.style_rule}",
            project_directive,
            "- Set action='followup' and bridge_text=''.",
            "=== 4. EXPECTED OUTPUT ===",
            "JSON matching InterviewTurnDecision.",
        ]
    )

    decision = await generate_structured_json(
        prompt=prompt,
        response_schema=InterviewTurnDecision,
        settings=settings,
        primary_model=settings.llm_fast_model,
    )
    if decision is None:
        q_text, sig = _deterministic_opening_question(interviewer, playbook, topic, seniority)
        decision = InterviewTurnDecision(
            action="followup",
            question_text=q_text,
            signal_tested=sig,
            document_citation_ids=[cid for cid, _ in grounded_chunks[:1]],
        )

    valid_ids = {cid for cid, _ in grounded_chunks}
    citations = [cid for cid in decision.document_citation_ids if cid in valid_ids]
    return {
        "persona_id": interviewer.persona_id,
        "question_text": decision.question_text.strip(),
        "signal_tested": decision.signal_tested.strip(),
        "citation_ids": citations,
        "tts_cue": build_tts_cue(interviewer.persona_id, decision.question_text.strip()),
    }


def _deterministic_turn_eval(
    *,
    current_interviewer: InterviewerSpec,
    next_interviewer: InterviewerSpec,
    playbook: CompanyPlaybook,
    answer_text: str,
    topic: str,
    seniority: str,
    followups_used: int,
    max_followups: int,
    grounded_chunks: list[tuple[str, str]],
) -> InterviewTurnDecision:
    words = answer_text.lower().split()
    word_count = len(words)
    has_numbers = any(ch.isdigit() for ch in answer_text)
    used_we_heavy = words.count("we") > words.count("i") and words.count("we") >= 2
    needs_probe = word_count < 28 or (
        playbook.id == "amazon" and current_interviewer.persona_id == "jamie" and used_we_heavy
    )
    chunk_ids = [cid for cid, _ in grounded_chunks[:1]]

    if followups_used < max_followups and needs_probe:
        if used_we_heavy:
            q = (
                "You mentioned what 'we' did several times—what exact decision did you "
                "personally own, and what metric moved because of it?"
            )
            red_flag = "Excessive 'we' framing without individual ownership or metrics."
        elif not has_numbers and current_interviewer.persona_id in ("marcus", "jamie", "sam"):
            q = (
                "Give me concrete scale or numbers there—latency, traffic, error rate, or "
                "measurable outcome—so I can calibrate the impact."
            )
            red_flag = "Missing concrete numbers or measurable impact."
        else:
            q = (
                "Tighten that up: what is the main edge case or failure mode where your "
                "approach breaks, and how would you detect or handle it?"
            )
            red_flag = "Answer was brief or skipped key edge cases / trade-offs."
        return InterviewTurnDecision(
            action="followup",
            question_text=q,
            feedback_note=(
                "Go deeper with concrete numbers, explicit constraints, and personal ownership."
            ),
            signal_tested=f"{playbook.display_name} Follow-up Probe",
            strength_observed="Clear starting direction." if word_count >= 12 else "",
            red_flag_detected=red_flag,
            document_citation_ids=chunk_ids,
        )

    next_q, next_sig = _deterministic_opening_question(
        next_interviewer, playbook, topic, seniority
    )
    return InterviewTurnDecision(
        action="rotate",
        bridge_text=f"Got it—handing it over to {next_interviewer.name}.",
        question_text=next_q,
        feedback_note=(
            "Solid structure—keep tying answers back to metrics and trade-offs."
            if word_count >= 28
            else "Try adding one concrete example or metric on the next round."
        ),
        signal_tested=next_sig,
        strength_observed=(
            "Provided a structured response." if word_count >= 20 else "Concise summary."
        ),
        red_flag_detected="" if has_numbers else "Could quantify results more concretely.",
        document_citation_ids=chunk_ids,
    )


async def evaluate_interview_turn(
    *,
    current_persona_id: str,
    next_persona_id: str,
    company_id: str,
    topic: str,
    seniority: str,
    interview_type: str,
    current_question: str,
    answer_text: str,
    notes_text: str,
    canvas_summary: str,
    canvas_image_b64: str | None,
    grounded_chunks: list[tuple[str, str]],
    followups_used: int,
    max_followups: int,
    settings: Settings,
    current_round: InterviewRoundSpec | None = None,
    next_round: InterviewRoundSpec | None = None,
) -> dict[str, Any]:
    """Decide whether to probe deeper or rotate round-robin to the next panelist."""
    current = INTERVIEW_PANEL.get(current_persona_id, INTERVIEW_PANEL["sam"])
    nxt = INTERVIEW_PANEL.get(next_persona_id, INTERVIEW_PANEL["jamie"])
    playbook = get_company_playbook(company_id)
    can_followup = followups_used < max_followups
    forced_action = "either 'followup' or 'rotate'" if can_followup else "STRICTLY 'rotate'"
    curr_round_label = (
        f"Round {current_round.number}: {current_round.title} ({current_round.focus})"
        if current_round
        else f"Type: {interview_type}"
    )
    next_round_label = (
        f"Round {next_round.number}: {next_round.title} ({next_round.focus})"
        if next_round
        else "Next panel round"
    )

    prompt = "\n".join(
        [
            "=== 1. CONTEXT ===",
            f"Company: {playbook.display_name} | Hiring Bar: {playbook.hiring_bar}",
            f"Red Flags to Watch: {', '.join(playbook.red_flags)}",
            f"Seniority: {_seniority_expectation(seniority)}",
            f"Current Round: {curr_round_label}",
            f"Next Round (if rotating): {next_round_label}",
            f"Current Interviewer: {current.name} ({current.panel_role}) — {current.owns_signal}",
            f"Next Interviewer (if rotating): {nxt.name} ({nxt.panel_role}) — {nxt.owns_signal}",
            f"Current Question: {current_question}",
            f"Candidate Spoken Answer: {answer_text or '(silent)'}",
            f"Candidate Notes / Pseudocode: {notes_text[:2000] or '(none)'}",
            f"Whiteboard Graph Summary: {canvas_summary or '(Blank canvas)'}",
            f"Resume, Project/Repo & JD Excerpts:\n{_build_grounded_block(grounded_chunks)}",
            f"Follow-ups already used on this panelist: {followups_used}/{max_followups}",
            "=== 2. TASK ===",
            (
                f"Evaluate the candidate's answer strictly. Choose action={forced_action}. "
                "If action='followup', stay as the current interviewer and probe the biggest gap "
                "or red flag referencing the candidate's exact words/notes/board/repo. "
                "If action='rotate', write a brief neutral bridge_text and ask the NEXT "
                "round's opening question matching Next Round's focus in question_text."
            ),
            "=== 3. CONSTRAINTS ===",
            "- Anti-sycophancy: NEVER say 'Great answer', 'Awesome', or give away solutions.",
            "- Strictly ONE focused question (1–2 natural spoken sentences).",
            (
                "- Provide a crisp feedback_note (1 sentence coaching tip) and detect "
                "red_flag_detected."
            ),
            "=== 4. EXPECTED OUTPUT ===",
            "JSON matching InterviewTurnDecision.",
        ]
    )

    image_bytes = decode_image_data_url(canvas_image_b64)
    decision = await generate_structured_json(
        prompt=prompt,
        response_schema=InterviewTurnDecision,
        settings=settings,
        primary_model=settings.llm_fast_model,
        image_bytes=image_bytes,
    )
    if decision is None:
        decision = _deterministic_turn_eval(
            current_interviewer=current,
            next_interviewer=nxt,
            playbook=playbook,
            answer_text=f"{answer_text}\n{notes_text}".strip(),
            topic=topic,
            seniority=seniority,
            followups_used=followups_used,
            max_followups=max_followups,
            grounded_chunks=grounded_chunks,
        )

    final_action: Literal["followup", "rotate"] = (
        "followup" if (decision.action == "followup" and can_followup) else "rotate"
    )
    target_interviewer = current if final_action == "followup" else nxt
    spoken_text = (
        f"{decision.bridge_text.strip()} {decision.question_text.strip()}".strip()
        if final_action == "rotate" and decision.bridge_text.strip()
        else decision.question_text.strip()
    )
    valid_ids = {cid for cid, _ in grounded_chunks}
    citations = [cid for cid in decision.document_citation_ids if cid in valid_ids]

    return {
        "action": final_action,
        "persona_id": target_interviewer.persona_id,
        "question_text": decision.question_text.strip(),
        "bridge_text": decision.bridge_text.strip() if final_action == "rotate" else "",
        "feedback_note": decision.feedback_note.strip(),
        "signal_tested": decision.signal_tested.strip(),
        "strength_observed": decision.strength_observed.strip(),
        "red_flag_detected": decision.red_flag_detected.strip(),
        "citation_ids": citations,
        "tts_cue": build_tts_cue(target_interviewer.persona_id, spoken_text),
    }


async def generate_interview_hint(
    *,
    persona_id: str,
    company_id: str,
    current_question: str,
    answer_so_far: str,
    settings: Settings,
) -> str:
    """Give a light interviewer nudge without spoiling the full solution."""
    interviewer = INTERVIEW_PANEL.get(persona_id, INTERVIEW_PANEL["priya"])
    playbook = get_company_playbook(company_id)
    prompt = "\n".join(
        [
            "=== 1. CONTEXT ===",
            f"Company: {playbook.display_name} | Interviewer: {interviewer.name}",
            f"Question: {current_question}",
            f"Candidate progress so far: {answer_so_far or '(stuck at start)'}",
            "=== 2. TASK ===",
            "Give ONE brief nudge (1 sentence) that points to the right angle without solving it.",
            "=== 3. CONSTRAINTS ===",
            "- Do NOT reveal the final solution or code.",
            "=== 4. EXPECTED OUTPUT ===",
            "JSON matching InterviewHintOutput.",
        ]
    )
    res = await generate_structured_json(
        prompt=prompt,
        response_schema=InterviewHintOutput,
        settings=settings,
        primary_model=settings.llm_fast_model,
    )
    if res is not None:
        return res.hint_text.strip()
    return (
        "Start by naming the core constraint or bottleneck first, then compare two "
        "concrete options with their trade-offs."
    )


async def evaluate_interview_session(
    *,
    topic: str,
    company_id: str,
    interview_type: str,
    seniority: str,
    transcript_text: str,
    canvas_summary: str,
    hints_used: int,
    grounded_chunks: list[tuple[str, str]],
    canvas_image_b64: str | None,
    settings: Settings,
) -> InterviewDebriefPacket:
    """Produce a realistic Hiring Committee Debrief scored against the company rubric."""
    playbook = get_company_playbook(company_id)
    panel_ids = get_panel_order(interview_type)

    prompt = "\n".join(
        [
            "=== 1. CONTEXT ===",
            f"Company: {playbook.display_name} | Hiring Bar: {playbook.hiring_bar}",
            f"Rubric Dimensions: {', '.join(playbook.rubric_dimensions)}",
            f"Role / Focus: {topic} | Type: {interview_type} | Seniority: {seniority}",
            f"Panelists to vote: {', '.join(INTERVIEW_PANEL[p].name for p in panel_ids)}",
            f"Hints used by candidate: {hints_used}",
            f"Full Interview Transcript:\n{transcript_text[:6000] or '(no transcript)'}",
            f"Whiteboard Summary: {canvas_summary or '(Blank canvas)'}",
            f"Resume & JD Context:\n{_build_grounded_block(grounded_chunks)}",
            "=== 2. TASK ===",
            (
                "Act as the hiring committee. Write an honest, calibrated debrief packet "
                "with verdict ('Strong Hire' | 'Hire' | 'Lean No Hire' | 'No Hire'), "
                "overall_score (0-100), one RubricBar per company dimension, one PanelistDebrief "
                "per panelist, concrete strengths, gaps_identified, jd_gaps, and 1-2 "
                "upgraded_answers showing what a Strong Hire response would include."
            ),
            "=== 3. CONSTRAINTS ===",
            "- Be candid and evidence-based; never inflate scores for short/vague transcripts.",
            f"- Factor hints_used ({hints_used}) realistically into independence scoring.",
            "- Set company_id, company_name, interview_type, seniority, report_type='interview'.",
            "=== 4. EXPECTED OUTPUT ===",
            "JSON matching InterviewDebriefPacket.",
        ]
    )

    image_bytes = decode_image_data_url(canvas_image_b64)
    debrief = await generate_structured_json(
        prompt=prompt,
        response_schema=InterviewDebriefPacket,
        settings=settings,
        primary_model=settings.llm_eval_model,
        image_bytes=image_bytes,
        thinking_minimal=False,
    )
    if debrief is not None:
        return debrief.model_copy(
            update={
                "report_type": "interview",
                "company_id": playbook.id,
                "company_name": playbook.display_name,
                "interview_type": interview_type,
                "seniority": seniority,
                "hints_used": hints_used,
            }
        )

    # Deterministic offline fallback debrief
    words = len(transcript_text.split())
    base_score = min(84, max(35, 38 + (words // 4) - (hints_used * 6)))
    verdict: Literal["Strong Hire", "Hire", "Lean No Hire", "No Hire"]
    if base_score >= 82:
        verdict = "Strong Hire"
    elif base_score >= 68:
        verdict = "Hire"
    elif base_score >= 52:
        verdict = "Lean No Hire"
    else:
        verdict = "No Hire"

    vote: Literal["Yes", "Lean Yes", "Lean No", "No"] = (
        "Yes"
        if base_score >= 80
        else "Lean Yes"
        if base_score >= 65
        else "Lean No"
        if base_score >= 50
        else "No"
    )
    return InterviewDebriefPacket(
        company_id=playbook.id,
        company_name=playbook.display_name,
        interview_type=interview_type,
        seniority=seniority,
        verdict=verdict,
        overall_score=base_score,
        hints_used=hints_used,
        dimensions=[
            RubricBar(
                dimension=dim,
                score=max(30, min(95, base_score + ((idx % 3) - 1) * 5)),
                note=f"Calibrated against {playbook.display_name}'s bar for {dim}.",
            )
            for idx, dim in enumerate(playbook.rubric_dimensions)
        ],
        panel_debrief=[
            PanelistDebrief(
                persona_id=pid,
                name=INTERVIEW_PANEL[pid].name,
                panel_role=INTERVIEW_PANEL[pid].panel_role,
                vote=vote,
                summary=(
                    f"Assessed {INTERVIEW_PANEL[pid].owns_signal}. "
                    "Add sharper metrics and explicit edge-case handling to move up one bar."
                ),
            )
            for pid in panel_ids
        ],
        strengths=[
            "Completed a structured round-robin panel session.",
            "Showed willingness to think through follow-up questions live.",
        ],
        gaps_identified=[
            "Quantify impact and system scale with concrete numbers.",
            "Explicitly state constraints and edge cases before proposing solutions.",
        ],
        jd_gaps=[
            f"Deepen alignment on {playbook.display_name} red flags: {playbook.red_flags[0]}",
        ],
        upgraded_answers=[
            UpgradedAnswer(
                question_context=f"{playbook.display_name} {interview_type} prompt on {topic}",
                what_was_weak=(
                    "Could be tighter on constraints, personal ownership, and trade-offs."
                ),
                strong_hire_example=(
                    "Open with 2 clarifying constraints, present a baseline + trade-off, "
                    "call out one real failure mode, and close with measurable impact."
                ),
            )
        ],
    )
