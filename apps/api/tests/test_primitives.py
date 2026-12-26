"""Unit tests for all 8 DSA primitives."""

import pytest

from app.core.primitives import (
    BoundedEventWindow,
    CanvasShape,
    CircuitBreakerFSM,
    CircuitState,
    GlossaryTrie,
    HandRaiseItem,
    HandRaiseQueue,
    PersonaLifecycleFSM,
    PersonaState,
    StackTraceDeduplicator,
    SyllabusDAG,
    TokenBucket,
    diff_chunks,
    extract_canvas_graph,
    sha256_canonical,
    verify_approval_hash,
)
from app.core.primitives.ring_buffer import take_tail_within_chars


def test_ring_buffer_eviction_and_budget() -> None:
    window: BoundedEventWindow[str] = BoundedEventWindow(capacity=3)
    window.append(1, "alpha")
    window.append(2, "beta")
    window.append(3, "gamma")
    window.append(4, "delta")

    assert len(window) == 3
    assert window.recent() == ["beta", "gamma", "delta"]
    assert window.since(2) == [(3, "gamma"), (4, "delta")]
    assert window.within_char_budget(10, lambda s: s) == ["gamma", "delta"]
    assert take_tail_within_chars(["hello", "world", "!"], 6) == ["world", "!"]


def test_hand_raise_heap_priority_and_updates() -> None:
    queue = HandRaiseQueue()
    queue.push(
        HandRaiseItem(
            "jamie", "ai_student", urgency=0.6, persona_priority=2, seq_id=1, question_preview="Q1"
        )
    )
    queue.push(
        HandRaiseItem(
            "priya", "ai_student", urgency=0.9, persona_priority=1, seq_id=2, question_preview="Q2"
        )
    )
    queue.push(
        HandRaiseItem(
            "jamie",
            "ai_student",
            urgency=0.95,
            persona_priority=2,
            seq_id=3,
            question_preview="Q1b",
        )
    )

    assert len(queue) == 2
    first = queue.pop()
    assert first is not None and first.actor_id == "jamie" and first.question_preview == "Q1b"
    assert queue.remove("priya") is True
    assert queue.pop() is None


def test_syllabus_dag_topological_gaps_and_cycle_detection() -> None:
    dag = SyllabusDAG()
    dag.add_topic("Variables")
    dag.add_topic("Recursion", prerequisites=["Variables"])
    dag.add_topic("Trees", prerequisites=["Recursion"])
    dag.add_topic("BST", prerequisites=["Trees"])

    assert dag.uncovered_prerequisites("BST", covered={"Variables"}) == ["recursion", "trees"]
    score = dag.context_sufficiency_score(
        {"Variables", "Recursion", "Trees"},
        {"Variables", "Trees"},
    )
    assert score == 0.6667

    cyclic = SyllabusDAG()
    cyclic.add_topic("A", prerequisites=["B"])
    cyclic.add_topic("B", prerequisites=["A"])
    with pytest.raises(ValueError, match="Cycle"):
        cyclic.topological_order()


def test_glossary_trie_jargon_and_stt_near_match() -> None:
    trie = GlossaryTrie()
    trie.insert("Heuristic", "Rule-of-thumb approximation")
    trie.insert("Binary Search Tree", "Ordered binary tree")

    found = trie.find_terms_in_text("We use a heuristic inside our binary search tree.")
    assert found == ["Heuristic", "Binary Search Tree"]
    assert trie.detect_unexplained_jargon("heuristic tree", explained_terms=set()) == ["Heuristic"]
    assert trie.detect_unexplained_jargon("heuristic", explained_terms={"heuristic"}) == []
    assert trie.suggest_near_match("hueristic") == "Heuristic"


def test_canvas_graph_extraction_and_spatial_clusters() -> None:
    shapes = [
        CanvasShape(id="s1", kind="geo", label="Client", x=0, y=0, w=100, h=60),
        CanvasShape(id="s2", kind="geo", label="FastAPI", x=120, y=0, w=100, h=60),
        CanvasShape(id="s3", kind="geo", label="Postgres", x=800, y=600, w=100, h=60),
        CanvasShape(id="a1", kind="arrow", label="HTTPS", x=0, y=0, from_id="s1", to_id="s2"),
    ]
    summary = extract_canvas_graph(shapes, cluster_distance=200.0)
    assert summary.nodes == ("Client", "FastAPI", "Postgres")
    assert summary.edges == (("Client", "HTTPS", "FastAPI"),)
    assert len(summary.clusters) == 2
    assert "Client" in summary.to_prompt_summary()


def test_fsm_token_bucket_and_circuit_breaker() -> None:
    now = 100.0

    def clock() -> float:
        return now

    fsm = PersonaLifecycleFSM(cooldown_seconds=15.0, clock=clock)
    assert fsm.transition(PersonaState.DRAFTING) == PersonaState.DRAFTING
    assert fsm.transition(PersonaState.HAND_RAISED) == PersonaState.HAND_RAISED
    assert fsm.transition(PersonaState.SPEAKING) == PersonaState.SPEAKING
    assert fsm.transition(PersonaState.COOLDOWN) == PersonaState.COOLDOWN
    with pytest.raises(ValueError, match="Illegal transition"):
        fsm.transition(PersonaState.DRAFTING)
    now += 15.0
    assert fsm.state == PersonaState.IDLE

    bucket = TokenBucket(capacity=2.0, refill_per_sec=1.0, clock=clock)
    assert bucket.consume(1.5) is True
    assert bucket.consume(1.0) is False
    now += 1.0
    assert bucket.consume(1.0) is True

    breaker = CircuitBreakerFSM(failure_threshold=2, recovery_timeout_sec=30.0, clock=clock)
    assert breaker.allow_request() is True
    breaker.record_failure()
    assert breaker.record_failure() == CircuitState.OPEN
    assert breaker.allow_request() is False
    now += 30.0
    assert breaker.state == CircuitState.HALF_OPEN
    breaker.record_success()
    assert breaker.state == CircuitState.CLOSED


def test_hash_gate_chunk_diff_and_toctou_verification() -> None:
    chunk_1_hash = sha256_canonical  # verify canonical approval separately
    _ = chunk_1_hash
    upserts, unchanged = diff_chunks(
        existing_hashes={},
        incoming_chunks=[("c1", "hello world"), ("c2", "second chunk")],
    )
    assert len(upserts) == 2 and unchanged == []

    existing = {cid: digest for cid, _, digest in upserts}
    upserts_2, unchanged_2 = diff_chunks(
        existing_hashes=existing,
        incoming_chunks=[("c1", "hello world"), ("c2", "edited chunk")],
    )
    assert unchanged_2 == ["c1"]
    assert len(upserts_2) == 1 and upserts_2[0][0] == "c2"

    payload = {"table": "sessions", "row_ids": ["1", "2"]}
    digest = sha256_canonical(payload)
    assert verify_approval_hash(digest, {"row_ids": ["1", "2"], "table": "sessions"}) is True
    assert verify_approval_hash(digest, {"table": "sessions", "row_ids": ["1", "3"]}) is False


def test_sre_stack_trace_dedupe() -> None:
    now = 10.0

    def clock() -> float:
        return now

    deduper = StackTraceDeduplicator(max_entries=2, ttl_seconds=60.0, clock=clock)
    t1 = "ValueError at 0x7f9a1c for req 123e4567-e89b-12d3-a456-426614174000"
    t2 = "ValueError at 0x111111 for req 999e4567-e89b-12d3-a456-426614174999"

    ok1, fp1 = deduper.should_process(t1)
    ok2, fp2 = deduper.should_process(t2)
    assert ok1 is True
    assert ok2 is False
    assert fp1 == fp2

    now += 61.0
    ok3, _ = deduper.should_process(t2)
    assert ok3 is True
