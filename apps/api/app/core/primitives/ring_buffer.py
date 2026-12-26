"""Bounded sliding-window ring buffer for live STT and canvas events."""

from collections import deque
from collections.abc import Callable, Sequence


class BoundedEventWindow[T]:
    """Fixed-capacity O(1) ring buffer indexed by monotonic sequence IDs."""

    def __init__(self, capacity: int) -> None:
        if capacity <= 0:
            raise ValueError("capacity must be positive")
        self._capacity = capacity
        self._buffer: deque[tuple[int, T]] = deque(maxlen=capacity)

    @property
    def capacity(self) -> int:
        return self._capacity

    def append(self, seq_id: int, item: T) -> None:
        """Append an event; automatically evicts oldest when full in O(1)."""
        if self._buffer and seq_id <= self._buffer[-1][0]:
            raise ValueError(f"seq_id must be strictly increasing (got {seq_id})")
        self._buffer.append((seq_id, item))

    def since(self, seq_id: int) -> list[tuple[int, T]]:
        """Return all buffered events with sequence ID greater than seq_id."""
        return [(sid, item) for sid, item in self._buffer if sid > seq_id]

    def recent(self, limit: int | None = None) -> list[T]:
        """Return recent items in chronological order."""
        if limit is None:
            return [item for _, item in self._buffer]
        if limit <= 0:
            return []
        return [item for _, item in list(self._buffer)[-limit:]]

    def within_char_budget(self, max_chars: int, formatter: Callable[[T], str]) -> list[str]:
        """Collect most recent formatted items staying strictly within max_chars."""
        if max_chars <= 0:
            return []
        selected: list[str] = []
        used = 0
        for _, item in reversed(self._buffer):
            text = formatter(item)
            if used + len(text) > max_chars:
                break
            selected.append(text)
            used += len(text)
        selected.reverse()
        return selected

    def clear(self) -> None:
        self._buffer.clear()

    def __len__(self) -> int:
        return len(self._buffer)


def take_tail_within_chars(items: Sequence[str], max_chars: int) -> list[str]:
    """Return newest strings from items without exceeding max_chars total."""
    if max_chars <= 0:
        return []
    out: list[str] = []
    used = 0
    for text in reversed(items):
        if used + len(text) > max_chars:
            break
        out.append(text)
        used += len(text)
    out.reverse()
    return out
