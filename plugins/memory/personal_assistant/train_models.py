"""Immutable data objects for Train batch memory training system.

Per spec section 8.1:
- Pure data objects: no database access, no provider calls.
- All classes are frozen dataclasses (immutable).
- Can be unit tested independently.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

DEFAULT_EXCLUDE_PATTERNS: tuple[str, ...] = (
    ".git/objects",
    ".git",
    "node_modules",
    "venv",
    ".venv",
    "__pycache__",
    "dist",
    "build",
    ".next",
    ".cache",
    "coverage",
    "*.png",
    "*.jpg",
    "*.jpeg",
    "*.gif",
    "*.pdf",
    "*.zip",
    "*.db",
    "*.sqlite",
    "*.pem",
    "*.key",
    "*.env",
)

VALID_RUN_STATUSES = (
    "draft", "scanning", "planned", "partially_applied",
    "applied", "failed", "rolled_back", "cancelled",
)

VALID_MODES = ("auto", "diary", "notes", "project", "chat", "mixed")

VALID_CANDIDATE_TYPES = (
    "explicit_name", "relation_name", "relation_only", "pronoun",
    "alias", "project_actor", "organization", "unknown",
)

VALID_RESOLUTION_STATUSES = (
    "resolved", "new_candidate", "ambiguous", "insufficient", "skipped",
)

VALID_TEMPORAL_STATUSES = (
    "current_candidate", "historical", "stale_candidate",
    "superseded", "one_time_event", "uncertain",
)

VALID_WRITE_ACTIONS = (
    "create_stream", "update_current", "add_historical_version",
    "backfill_relationship", "create_person", "create_subject",
    "skip_duplicate", "skip_low_confidence", "needs_review",
    "reject_sensitive", "reject_thinking",
)


@dataclass(frozen=True)
class TrainRun:
    """Represents a single train run (memory_train_runs table record)."""
    run_id: str
    owner_user_id: int
    source_path: str
    source_type: str
    status: str = "draft"
    dry_run: bool = True
    config_json: dict[str, Any] = field(default_factory=dict)
    summary_json: dict[str, Any] = field(default_factory=dict)
    created_at: str = ""
    started_at: str = ""
    finished_at: str = ""
    error_message: str = ""


@dataclass(frozen=True)
class TrainConfig:
    """Configuration for a train scan operation (per spec section 6.2)."""
    path: str
    mode: str = "auto"
    since: str = ""
    until: str = ""
    git: bool = False
    max_files: int = 0
    max_bytes: int = 0
    include: tuple[str, ...] = ()
    exclude: tuple[str, ...] = ()
    dry_run: bool = True
    apply: bool = False
    review_threshold: float = 0.0
    locale: str = "auto"
    persona_scope: str = ""


@dataclass(frozen=True)
class TrainSource:
    """Represents a scanned source file/entry (memory_train_sources record)."""
    source_uri: str
    source_kind: str
    parser_type: str
    source_hash: str = ""
    source_mtime: str = ""
    source_time: str = ""
    metadata_json: dict[str, Any] = field(default_factory=dict)


@dataclass(frozen=True)
class EvidenceSpan:
    """A single evidence span extracted from a source (memory_train_evidence record)."""
    evidence_text: str
    source_uri: str
    occurred_at: str = ""
    observed_at: str = ""
    sensitivity: str = "normal"
    locator_json: dict[str, Any] = field(default_factory=dict)


@dataclass(frozen=True)
class PersonCandidate:
    """A person reference found in evidence (memory_train_person_candidates record)."""
    raw_reference: str
    normalized_reference: str
    relation_hint: str = ""
    name_hint: str = ""
    pronoun_hint: str = ""
    workplace_hint: str = ""
    role_hint: str = ""
    candidate_type: str = "explicit_name"
    resolution_status: str = "resolved"
    resolved_person_id: int = 0
    confidence: float = 0.0
    decision_reason: str = ""
    candidates_json: list[dict[str, Any]] = field(default_factory=list)


@dataclass(frozen=True)
class PersonResolution:
    """The resolution result for a person candidate."""
    person_candidate: PersonCandidate
    resolution_status: str
    resolved_person_id: int = 0
    confidence: float = 0.0
    decision_reason: str = ""


@dataclass(frozen=True)
class MemoryCandidate:
    """A candidate memory extracted from evidence (memory_train_memory_candidates record)."""
    category_code: str
    content_json: dict[str, Any]
    write_action: str
    evidence_text: str
    source_uri: str
    subject_kind: str = ""
    subject_key: str = ""
    subject_person_id: int = 0
    memory_subject_id: int = 0
    related_person_id: int = 0
    tags_json: list[str] = field(default_factory=list)
    occurred_at: str = ""
    valid_from: str = ""
    valid_to: str = ""
    confidence: float = 0.0
    temporal_status: str = "current_candidate"
    target_stream_id: int = 0
    decision_status: str = "planned"
    decision_reason: str = ""
    risk_flags_json: list[str] = field(default_factory=list)


@dataclass(frozen=True)
class MemoryWritePlan:
    """A plan for which memory candidates to write, skip, or review (per spec 12)."""
    candidates: list[MemoryCandidate]
    safe_to_apply: list[MemoryCandidate]
    needs_review: list[MemoryCandidate]
    skipped: list[MemoryCandidate]
    conflicts: list[MemoryCandidate]


@dataclass(frozen=True)
class TrainReport:
    """A train run report for CLI or JSON output (per spec section 5.3)."""
    run_id: str
    summary: dict[str, Any]
    person_decisions: list[dict[str, Any]] = field(default_factory=list)
    subject_decisions: list[dict[str, Any]] = field(default_factory=list)
    memory_candidates: list[dict[str, Any]] = field(default_factory=list)
    write_plan: list[dict[str, Any]] = field(default_factory=list)
    risk_flags: list[str] = field(default_factory=list)
    skipped_reasons: list[dict[str, str]] = field(default_factory=list)
    apply_result: dict[str, Any] = field(default_factory=dict)
    rollback_result: dict[str, Any] = field(default_factory=dict)
