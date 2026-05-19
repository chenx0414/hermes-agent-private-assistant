"""Tests for train_planner.py - memory write planning."""

from __future__ import annotations

from plugins.memory.personal_assistant.train_models import MemoryCandidate, MemoryWritePlan
from plugins.memory.personal_assistant.train_planner import TrainPlanner


class TestTrainPlanner:
    def test_plan_empty(self):
        plan = TrainPlanner().plan([])
        assert len(plan.candidates) == 0 and len(plan.safe_to_apply) == 0

    def test_high_confidence_safe(self):
        cand = MemoryCandidate(category_code="personal_basic", content_json={"zh": "test"}, write_action="create_stream", evidence_text="t", source_uri="/tmp/a.md", confidence=0.8)
        plan = TrainPlanner().plan([cand], safe_threshold=0.5)
        assert len(plan.safe_to_apply) == 1

    def test_low_confidence_skipped(self):
        cand = MemoryCandidate(category_code="personal_basic", content_json={"zh": "test"}, write_action="create_stream", evidence_text="t", source_uri="/tmp/a.md", confidence=0.1)
        plan = TrainPlanner().plan([cand], safe_threshold=0.5)
        assert len(plan.skipped) == 1

    def test_reject_sensitive_skipped(self):
        cand = MemoryCandidate(category_code="personal_basic", content_json={"zh": "test"}, write_action="reject_sensitive", evidence_text="t", source_uri="/tmp/a.md")
        plan = TrainPlanner().plan([cand])
        assert len(plan.skipped) == 1

    def test_needs_review(self):
        cand = MemoryCandidate(category_code="personal_basic", content_json={"zh": "test"}, write_action="needs_review", evidence_text="t", source_uri="/tmp/a.md")
        plan = TrainPlanner().plan([cand])
        assert len(plan.needs_review) == 1

    def test_mixed(self):
        planner = TrainPlanner()
        s = MemoryCandidate(category_code="personal_basic", content_json={"zh": "s"}, write_action="create_stream", evidence_text="t", source_uri="/tmp/a.md", confidence=0.9)
        r = MemoryCandidate(category_code="personal_basic", content_json={"zh": "r"}, write_action="needs_review", evidence_text="t", source_uri="/tmp/b.md")
        plan = planner.plan([s, r])
        assert len(plan.safe_to_apply) == 1 and len(plan.needs_review) == 1
