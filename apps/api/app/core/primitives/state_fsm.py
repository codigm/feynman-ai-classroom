"""Finite State Machines (Persona Lifecycle, Circuit Breaker) and Token Bucket limiter."""

import time
from collections.abc import Callable
from enum import StrEnum


class PersonaState(StrEnum):
    """Explicit lifecycle states synchronized with frontend StudentAvatar state contracts."""

    IDLE = "idle"
    LISTENING = "listening"
    DRAFTING = "drafting"
    HAND_RAISED = "hand_raised"
    SPEAKING = "speaking"
    COOLDOWN = "cooldown"
    DISABLED = "disabled"


_ALLOWED_PERSONA_TRANSITIONS: dict[PersonaState, set[PersonaState]] = {
    PersonaState.IDLE: {PersonaState.LISTENING, PersonaState.DRAFTING, PersonaState.DISABLED},
    PersonaState.LISTENING: {PersonaState.IDLE, PersonaState.DRAFTING, PersonaState.DISABLED},
    PersonaState.DRAFTING: {PersonaState.IDLE, PersonaState.HAND_RAISED, PersonaState.DISABLED},
    PersonaState.HAND_RAISED: {PersonaState.SPEAKING, PersonaState.IDLE, PersonaState.DISABLED},
    PersonaState.SPEAKING: {PersonaState.COOLDOWN, PersonaState.IDLE, PersonaState.DISABLED},
    PersonaState.COOLDOWN: {PersonaState.IDLE, PersonaState.DISABLED},
    PersonaState.DISABLED: {PersonaState.IDLE},
}


class PersonaLifecycleFSM:
    """Enforces deterministic state transitions and cooldown windows per AI student."""

    def __init__(
        self,
        cooldown_seconds: float = 20.0,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self._state = PersonaState.IDLE
        self._cooldown_seconds = max(0.0, cooldown_seconds)
        self._cooldown_until = 0.0
        self._clock = clock

    @property
    def state(self) -> PersonaState:
        if self._state == PersonaState.COOLDOWN and self._clock() >= self._cooldown_until:
            self._state = PersonaState.IDLE
        return self._state

    def set_cooldown_seconds(self, seconds: float) -> None:
        """Dynamically adjust future cooldown duration for pacing modes."""
        self._cooldown_seconds = max(0.0, seconds)

    def transition(self, target: PersonaState) -> PersonaState:
        """Move to target state or raise ValueError on illegal transition."""
        current = self.state
        if target == current:
            return current
        if target not in _ALLOWED_PERSONA_TRANSITIONS[current]:
            raise ValueError(f"Illegal transition: {current} -> {target}")
        self._state = target
        if target == PersonaState.COOLDOWN:
            self._cooldown_until = self._clock() + self._cooldown_seconds
        return self._state


class TokenBucket:
    """O(1) token bucket rate limiter for controlling LLM gatekeeper calls."""

    def __init__(
        self,
        capacity: float,
        refill_per_sec: float,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        if capacity <= 0 or refill_per_sec <= 0:
            raise ValueError("capacity and refill_per_sec must be positive")
        self._capacity = capacity
        self._tokens = capacity
        self._refill_per_sec = refill_per_sec
        self._clock = clock
        self._last_refill = clock()

    def _refill(self) -> None:
        now = self._clock()
        elapsed = max(0.0, now - self._last_refill)
        self._tokens = min(self._capacity, self._tokens + elapsed * self._refill_per_sec)
        self._last_refill = now

    def consume(self, tokens: float = 1.0) -> bool:
        """Try consuming tokens; returns True if permitted, False if throttled."""
        self._refill()
        if self._tokens < tokens:
            return False
        self._tokens -= tokens
        return True


class CircuitState(StrEnum):
    CLOSED = "closed"
    OPEN = "open"
    HALF_OPEN = "half_open"


class CircuitBreakerFSM:
    """Circuit breaker protecting the SRE loop and external LLM calls from cascading failures."""

    def __init__(
        self,
        failure_threshold: int = 3,
        recovery_timeout_sec: float = 60.0,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        if failure_threshold <= 0:
            raise ValueError("failure_threshold must be positive")
        self._threshold = failure_threshold
        self._recovery_timeout = max(0.0, recovery_timeout_sec)
        self._clock = clock
        self._state = CircuitState.CLOSED
        self._failures = 0
        self._opened_at = 0.0

    @property
    def state(self) -> CircuitState:
        expired = self._clock() - self._opened_at >= self._recovery_timeout
        if self._state == CircuitState.OPEN and expired:
            self._state = CircuitState.HALF_OPEN
        return self._state

    def allow_request(self) -> bool:
        return self.state != CircuitState.OPEN

    def record_success(self) -> None:
        self._failures = 0
        self._state = CircuitState.CLOSED

    def record_failure(self) -> CircuitState:
        self._failures += 1
        if self._state == CircuitState.HALF_OPEN or self._failures >= self._threshold:
            self._state = CircuitState.OPEN
            self._opened_at = self._clock()
        return self._state
