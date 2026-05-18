"""Opportunity Actions data models per spec section 8.

Defines OpportunityActionCandidate, OpportunityAction, and OpportunityActionExecutionResult
as frozen dataclasses for immutability.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Mapping


@dataclass(frozen=True)
class OpportunityActionCandidate:
    """Represents a potential action before persistence.

    This is the output of the planner before repository upsert.
    Per spec section 8.1.
    """

    action_key: str
    opportunity_id: int
    owner_user_id: int

    action_type: str
    title: str
    description: str
    confirmation_prompt: str

    risk_level: str = "low"
    action_level: int = 1
    execution_mode: str = "local_plan"

    required_capabilities: tuple[str, ...] = ()
    available_capabilities: tuple[str, ...] = ()
    missing_capabilities: tuple[str, ...] = ()

    arguments: Mapping[str, Any] = field(default_factory=dict)


@dataclass(frozen=True)
class OpportunityAction:
    """Represents a persisted opportunity action.

    Per spec section 8.2.
    """

    id: int
    owner_user_id: int
    opportunity_id: int

    action_key: str
    action_type: str
    status: str

    title: str
    description: str
    confirmation_prompt: str

    risk_level: str
    action_level: int
    execution_mode: str

    required_capabilities: tuple[str, ...]
    available_capabilities: tuple[str, ...]
    missing_capabilities: tuple[str, ...]

    arguments: Mapping[str, Any]
    result: Mapping[str, Any]
    error: Mapping[str, Any]

    planned_at: str
    confirmed_at: str | None
    started_at: str | None
    completed_at: str | None
    failed_at: str | None
    cancelled_at: str | None

    created_at: str
    updated_at: str


@dataclass(frozen=True)
class OpportunityActionExecutionResult:
    """Result of executing an opportunity action.

    Per spec section 8.3.
    """

    success: bool
    status: str
    message: str

    action_id: int
    opportunity_id: int

    result: Mapping[str, Any] = field(default_factory=dict)
    error: Mapping[str, Any] = field(default_factory=dict)
    missing_capabilities: tuple[str, ...] = ()


# Valid action statuses per spec section 7.3
VALID_ACTION_STATUSES = frozenset({
    "planned",
    "confirmed",
    "running",
    "needs_setup",
    "blocked",
    "completed",
    "failed",
    "cancelled",
    "expired",
})

# Valid action types per spec section 2
ACTION_TYPES = frozenset({
    "setup_capability",
    "explain_setup",
    "create_automation",
    "create_automation_plan",
    "ask_followup",
    "create_reminder_plan",
    "ask_progress",
    "create_checkpoint_plan",
})

# Valid execution modes per spec section 7.4
EXECUTION_MODES = frozenset({
    "explain_only",
    "local_plan",
    "memory_write",
    "automation_create",
    "external_tool",
})

# Valid risk levels per spec section 17.1
RISK_LEVELS = frozenset({"low", "medium", "high"})


def validate_action_type(action_type: str) -> bool:
    """Validate that an action_type is valid."""
    return action_type in ACTION_TYPES


def validate_execution_mode(execution_mode: str) -> bool:
    """Validate that an execution_mode is valid."""
    return execution_mode in EXECUTION_MODES


def validate_status(status: str) -> bool:
    """Validate that a status is valid."""
    return status in VALID_ACTION_STATUSES


def is_terminal_status(status: str) -> bool:
    """Check if a status is terminal (no further transitions allowed)."""
    return status in frozenset({
        "completed",
        "cancelled",
        "expired",
        "blocked",
    })
