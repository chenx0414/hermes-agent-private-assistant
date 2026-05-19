"""TrainPlanner - memory write planning per spec sections 8.7 and 12."""

from __future__ import annotations

from .train_models import MemoryCandidate, MemoryWritePlan

_SAFE_WRITE_ACTIONS = frozenset({
    "create_stream", "update_current", "add_historical_version",
    "backfill_relationship", "create_person", "create_subject",
})

_SKIP_ACTIONS = frozenset({
    "skip_duplicate", "skip_low_confidence", "reject_sensitive", "reject_thinking",
})


class TrainPlanner:
    def plan(
        self,
        candidates: list[MemoryCandidate],
        safe_threshold: float = 0.5,
    ) -> MemoryWritePlan:
        safe_to_apply: list[MemoryCandidate] = []
        needs_review: list[MemoryCandidate] = []
        skipped: list[MemoryCandidate] = []
        conflicts: list[MemoryCandidate] = []

        for cand in candidates:
            if cand.write_action in _SKIP_ACTIONS:
                skipped.append(cand)
            elif cand.write_action == "needs_review":
                needs_review.append(cand)
            elif cand.write_action in _SAFE_WRITE_ACTIONS:
                if cand.confidence >= safe_threshold:
                    safe_to_apply.append(cand)
                else:
                    skipped.append(cand)
            else:
                needs_review.append(cand)

        return MemoryWritePlan(
            candidates=candidates, safe_to_apply=safe_to_apply,
            needs_review=needs_review, skipped=skipped, conflicts=conflicts,
        )
