"""Priority-ordered min-heap for managing raised hands without collisions."""

import heapq
from dataclasses import dataclass


@dataclass(frozen=True, slots=True)
class HandRaiseItem:
    """Single raised hand entry waiting for the presenter's attention."""

    actor_id: str
    actor_type: str
    urgency: float
    persona_priority: int
    seq_id: int
    question_preview: str
    citation_ids: tuple[str, ...] = ()


class HandRaiseQueue:
    """O(log k) priority queue with O(1) active-actor deduplication and lazy tombstones."""

    def __init__(self) -> None:
        self._heap: list[tuple[float, int, int, int, str]] = []
        self._active: dict[str, tuple[int, HandRaiseItem]] = {}
        self._version = 0

    def push(self, item: HandRaiseItem) -> None:
        """Enqueue or refresh an actor's raised hand cleanly."""
        urgency = max(0.0, min(1.0, item.urgency))
        normalized = HandRaiseItem(
            actor_id=item.actor_id,
            actor_type=item.actor_type,
            urgency=urgency,
            persona_priority=item.persona_priority,
            seq_id=item.seq_id,
            question_preview=item.question_preview,
            citation_ids=item.citation_ids,
        )
        self._version += 1
        version = self._version
        self._active[item.actor_id] = (version, normalized)
        heapq.heappush(
            self._heap,
            (-urgency, item.persona_priority, item.seq_id, version, item.actor_id),
        )

    def _discard_stale_top(self) -> None:
        while self._heap:
            _, _, _, version, actor_id = self._heap[0]
            current = self._active.get(actor_id)
            if current is not None and current[0] == version:
                return
            heapq.heappop(self._heap)

    def peek(self) -> HandRaiseItem | None:
        """Inspect highest-priority raised hand without removing it."""
        self._discard_stale_top()
        if not self._heap:
            return None
        actor_id = self._heap[0][4]
        return self._active[actor_id][1]

    def pop(self) -> HandRaiseItem | None:
        """Pop and return the highest-priority raised hand."""
        self._discard_stale_top()
        if not self._heap:
            return None
        _, _, _, _, actor_id = heapq.heappop(self._heap)
        _, item = self._active.pop(actor_id)
        return item

    def remove(self, actor_id: str) -> bool:
        """Lower a specific actor's hand in O(1) via tombstone removal."""
        return self._active.pop(actor_id, None) is not None

    def ordered(self) -> list[HandRaiseItem]:
        """Return all active hands sorted by display/speaking priority."""
        items = [pair[1] for pair in self._active.values()]
        items.sort(key=lambda x: (-x.urgency, x.persona_priority, x.seq_id))
        return items

    def __len__(self) -> int:
        return len(self._active)
