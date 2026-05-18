"""Opportunity data models per spec section 8.

Defines OpportunityCandidate, Opportunity, and OpportunityContext
as frozen dataclasses for immutability.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from typing import Any, Mapping


@dataclass(frozen=True)
class OpportunityCandidate:
    """Represents a potential opportunity before persistence.

    This is the output of detectors before repository upsert.
    Per spec section 8.1.
    """

    opportunity_key: str
    opportunity_type: str
    title: str
    reason: str
    suggestion: str

    subject_kind: str | None = None
    subject_id: str | None = None
    subject_name: str | None = None

    source_stream_ids: tuple[int, ...] = ()
    source_version_ids: tuple[int, ...] = ()
    evidence: tuple[dict[str, Any], ...] = ()

    suggested_action: str | None = None
    action_level: int = 0
    action_payload: Mapping[str, Any] = field(default_factory=dict)

    required_capabilities: tuple[str, ...] = ()
    available_capabilities: tuple[str, ...] = ()
    missing_capabilities: tuple[str, ...] = ()

    confidence: float = 0.0
    utility: float = 0.0
    urgency: float = 0.0
    intrusiveness: float = 0.0
    risk_level: str = "low"
    expires_at: str | None = None


@dataclass(frozen=True)
class Opportunity:
    """Represents a persisted opportunity.

    Per spec section 8.2.
    """

    id: int
    owner_user_id: int
    opportunity_key: str
    opportunity_type: str
    status: str
    title: str
    reason: str
    suggestion: str
    score: float
    confidence: float
    urgency: float
    risk_level: str
    source_stream_ids: tuple[int, ...]
    suggested_action: str | None
    action_level: int
    action_payload: Mapping[str, Any]
    created_at: str
    updated_at: str

    # Optional fields
    subject_kind: str | None = None
    subject_id: str | None = None
    subject_name: str | None = None
    source_version_ids: tuple[int, ...] = ()
    evidence: tuple[dict[str, Any], ...] = ()
    required_capabilities: tuple[str, ...] = ()
    available_capabilities: tuple[str, ...] = ()
    missing_capabilities: tuple[str, ...] = ()
    utility: float = 0.0
    intrusiveness: float = 0.0
    shown_count: int = 0
    accepted_count: int = 0
    dismissed_count: int = 0
    first_detected_at: str | None = None
    last_detected_at: str | None = None
    last_shown_at: str | None = None
    snooze_until: str | None = None
    expires_at: str | None = None
    completed_at: str | None = None
    invalidated_at: str | None = None


@dataclass(frozen=True)
class OpportunityContext:
    """Context passed to detectors for opportunity discovery.

    Per spec section 8.3.
    """

    owner_user_id: int
    now: datetime
    query: str = ""
    session_id: str = ""
    trigger: str = "explicit"
    locale: str = "zh"
    capabilities: Any = None  # CapabilitySnapshot | None


# Valid status values per spec section 7.5
VALID_STATUSES = frozenset({
    "pending",
    "shown",
    "accepted",
    "dismissed",
    "snoozed",
    "completed",
    "expired",
    "invalidated",
})

# Valid opportunity types per spec section 2
OPPORTUNITY_TYPES = frozenset({
    "capability_gap",
    "habit_automation",
    "forgotten_intent",
    "progress_check",
})

# Valid risk levels per spec section 11.4
RISK_LEVELS = frozenset({"low", "medium", "high"})

# Valid action levels per spec section 4.4
ACTION_LEVELS = frozenset({0, 1, 2, 3, 4})
