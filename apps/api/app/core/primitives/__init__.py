"""Small, deterministic DSA primitives powering the Feynman AI Classroom."""

from app.core.primitives.canvas_graph import CanvasShape, CanvasSummary, extract_canvas_graph
from app.core.primitives.glossary_trie import GlossaryTrie
from app.core.primitives.hand_heap import HandRaiseItem, HandRaiseQueue
from app.core.primitives.hash_gate import diff_chunks, sha256_canonical, verify_approval_hash
from app.core.primitives.ring_buffer import BoundedEventWindow
from app.core.primitives.sre_dedupe import StackTraceDeduplicator, normalize_stack_trace
from app.core.primitives.state_fsm import (
    CircuitBreakerFSM,
    CircuitState,
    PersonaLifecycleFSM,
    PersonaState,
    TokenBucket,
)
from app.core.primitives.syllabus_dag import SyllabusDAG

__all__ = [
    "BoundedEventWindow",
    "CanvasShape",
    "CanvasSummary",
    "CircuitBreakerFSM",
    "CircuitState",
    "GlossaryTrie",
    "HandRaiseItem",
    "HandRaiseQueue",
    "PersonaLifecycleFSM",
    "PersonaState",
    "StackTraceDeduplicator",
    "SyllabusDAG",
    "TokenBucket",
    "diff_chunks",
    "extract_canvas_graph",
    "normalize_stack_trace",
    "sha256_canonical",
    "verify_approval_hash",
]
