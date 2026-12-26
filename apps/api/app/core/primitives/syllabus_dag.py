"""Directed Acyclic Graph (DAG) for syllabus prerequisites and context checks."""

from collections import defaultdict, deque
from collections.abc import Iterable


class SyllabusDAG:
    """Models topic prerequisites and computes deterministic coverage & gaps."""

    def __init__(self) -> None:
        self._dependents: dict[str, set[str]] = defaultdict(set)
        self._prerequisites: dict[str, set[str]] = defaultdict(set)
        self._nodes: set[str] = set()

    @staticmethod
    def _norm(topic: str) -> str:
        return topic.strip().lower()

    def add_topic(self, topic: str, prerequisites: Iterable[str] = ()) -> None:
        """Register a topic and directed edges from each prerequisite to topic."""
        node = self._norm(topic)
        if not node:
            raise ValueError("topic cannot be empty")
        self._nodes.add(node)
        self._dependents.setdefault(node, set())
        self._prerequisites.setdefault(node, set())
        for raw_prereq in prerequisites:
            prereq = self._norm(raw_prereq)
            if not prereq:
                continue
            if prereq == node:
                raise ValueError(f"Self-dependency detected for '{node}'")
            self._nodes.add(prereq)
            self._dependents[prereq].add(node)
            self._prerequisites[node].add(prereq)

    def topological_order(self) -> list[str]:
        """Return deterministic Kahn's topological order; raises ValueError on cycles."""
        in_degree: dict[str, int] = {n: len(self._prerequisites[n]) for n in self._nodes}
        queue: deque[str] = deque(sorted(n for n, deg in in_degree.items() if deg == 0))
        order: list[str] = []

        while queue:
            current = queue.popleft()
            order.append(current)
            for nxt in sorted(self._dependents[current]):
                in_degree[nxt] -= 1
                if in_degree[nxt] == 0:
                    queue.append(nxt)

        if len(order) != len(self._nodes):
            raise ValueError("Cycle detected in syllabus prerequisites")
        return order

    def uncovered_prerequisites(self, target_topic: str, covered: Iterable[str]) -> list[str]:
        """Return missing transitive prerequisites before target_topic in topological order."""
        target = self._norm(target_topic)
        if target not in self._nodes:
            return []

        covered_set = {self._norm(t) for t in covered}
        ancestors: set[str] = set()
        stack: list[str] = list(self._prerequisites[target])

        while stack:
            curr = stack.pop()
            if curr in ancestors:
                continue
            ancestors.add(curr)
            stack.extend(self._prerequisites[curr])

        topo = self.topological_order()
        return [topic for topic in topo if topic in ancestors and topic not in covered_set]

    @staticmethod
    def context_sufficiency_score(
        expected_topics: Iterable[str],
        covered_topics: Iterable[str],
    ) -> float:
        """Compute deterministic [0.0, 1.0] context coverage ratio."""
        expected = {SyllabusDAG._norm(t) for t in expected_topics if t.strip()}
        if not expected:
            return 1.0
        covered = {SyllabusDAG._norm(t) for t in covered_topics if t.strip()}
        return round(len(expected & covered) / len(expected), 4)
