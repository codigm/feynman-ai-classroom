"""Stack-trace normalization and bounded LRU deduplication for AI SRE incidents."""

import hashlib
import re
import time
from collections import OrderedDict
from collections.abc import Callable

_HEX_ADDR_RE = re.compile(r"0x[0-9a-fA-F]+")
_UUID_RE = re.compile(
    r"[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}"
)
_DIGITS_RE = re.compile(r"\b\d{4,}\b")


def normalize_stack_trace(trace: str) -> str:
    """Strip ephemeral addresses, UUIDs, and timestamps so identical bugs share one key."""
    cleaned = _HEX_ADDR_RE.sub("<ADDR>", trace)
    cleaned = _UUID_RE.sub("<UUID>", cleaned)
    cleaned = _DIGITS_RE.sub("<NUM>", cleaned)
    return "\n".join(line.strip() for line in cleaned.strip().splitlines() if line.strip())


class StackTraceDeduplicator:
    """O(1) LRU + TTL fingerprint filter preventing duplicate SRE Fix PR storms."""

    def __init__(
        self,
        max_entries: int = 256,
        ttl_seconds: float = 3600.0,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        if max_entries <= 0:
            raise ValueError("max_entries must be positive")
        self._max_entries = max_entries
        self._ttl = max(0.0, ttl_seconds)
        self._clock = clock
        self._seen: OrderedDict[str, float] = OrderedDict()

    def should_process(self, trace: str) -> tuple[bool, str]:
        """Return (should_triage, fingerprint_sha256) in O(1) amortized time."""
        fingerprint = hashlib.sha256(normalize_stack_trace(trace).encode("utf-8")).hexdigest()
        now = self._clock()
        seen_at = self._seen.get(fingerprint)
        if seen_at is not None and (now - seen_at) < self._ttl:
            self._seen.move_to_end(fingerprint)
            return False, fingerprint

        self._seen[fingerprint] = now
        self._seen.move_to_end(fingerprint)
        while len(self._seen) > self._max_entries:
            self._seen.popitem(last=False)
        return True, fingerprint
