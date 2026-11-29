"""State transitions and simulated decisions; no trained or calibrated model."""

from __future__ import annotations

import math
from dataclasses import dataclass
from enum import StrEnum


class State(StrEnum):
    RECEIVED = "RECEIVED"
    QUARANTINED = "QUARANTINED"
    SCANNING = "SCANNING"
    APPROVED = "APPROVED"
    PUBLISHED = "PUBLISHED"
    REJECTED = "REJECTED"
    HELD = "HELD"
    APPEALED = "APPEALED"
    ESCALATED = "ESCALATED"
    REMOVED = "REMOVED"


TRANSITIONS: dict[State, set[State]] = {
    State.RECEIVED: {State.QUARANTINED, State.REJECTED},
    State.QUARANTINED: {State.SCANNING},
    State.SCANNING: {State.APPROVED, State.REJECTED, State.HELD, State.ESCALATED},
    State.APPROVED: {State.PUBLISHED},
    State.PUBLISHED: {State.REMOVED},
    State.REJECTED: {State.APPEALED},
    State.HELD: {State.APPROVED, State.REJECTED},
    State.APPEALED: {State.APPROVED, State.REJECTED},
    State.ESCALATED: set(),
    State.REMOVED: set(),
}


class WorkflowError(Exception):
    """A safe, media-free error code for the HTTP boundary."""

    def __init__(self, code: str, status: int = 409) -> None:
        super().__init__(code)
        self.code = code
        self.status = status


class Scenario(StrEnum):
    APPROVE = "approve"
    HOLD = "hold"
    REJECT = "reject"
    ERROR = "error"
    TIMEOUT = "timeout"
    ESCALATE = "escalate"


@dataclass(frozen=True)
class Outcome:
    state: State
    reason: str
    simulated_score: float | None = None
    evidence: dict | None = None


def mock_decision(score: object, approve_max: float, reject_min: float) -> Outcome:
    """Illustrative routing only. Scores are not violation probabilities."""
    if any(
        isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value)
        for value in (approve_max, reject_min)
    ):
        return Outcome(State.HELD, "CONFIG_ERROR")
    if not 0 <= approve_max < reject_min <= 1:
        return Outcome(State.HELD, "CONFIG_ERROR")
    if (
        isinstance(score, bool)
        or not isinstance(score, (float, int))
        or not math.isfinite(score)
        or not 0 <= score <= 1
    ):
        return Outcome(State.HELD, "DETECTOR_ERROR")
    if score <= approve_max:
        return Outcome(State.APPROVED, "MOCK_APPROVE", float(score))
    if score >= reject_min:
        return Outcome(State.REJECTED, "MOCK_REJECT", float(score))
    return Outcome(State.HELD, "MOCK_UNCERTAIN", float(score))
