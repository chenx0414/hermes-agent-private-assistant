"""Diary memory candidate policy.

This module keeps the public class requested by the diary Train spec while
delegating to the small pure function used by the scan pipeline.
"""

from __future__ import annotations

from .train_diary_filters import apply_diary_candidate_policy
from .train_models import MemoryCandidate


class DiaryMemoryCandidatePolicy:
    """Classify diary candidates into safe/review/skipped write actions."""

    def classify(self, candidate: MemoryCandidate) -> MemoryCandidate:
        return apply_diary_candidate_policy(candidate)
