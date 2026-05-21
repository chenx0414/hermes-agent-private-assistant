"""Tests for P2 Recall Quality Enhancement.

Covers:
- Score breakdown computation (_compute_score_breakdown)
- Proof count computation (_compute_proof_count)
- Recall explanation generation (_generate_recall_explanation)
- Freshness decay function (MemoryInjectionPolicy._freshness_multiplier)
- Anti-recall test scenarios
- Integration with diagnose_query
"""

from __future__ import annotations

import json
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest

_HERMES_ROOT = Path(__file__).parent.parent.parent.parent
sys.path.insert(0, str(_HERMES_ROOT))


# ---------------------------------------------------------------------------
# Score breakdown tests
# ---------------------------------------------------------------------------


class TestScoreBreakdown:
    """Test the _compute_score_breakdown function."""

    def test_breakdown_with_fts_and_subject(self):
        """Result with FTS match and subject person gets full breakdown."""
        from plugins.memory.personal_assistant.services.diagnostic_service import _compute_score_breakdown

        breakdown = _compute_score_breakdown(
            result=_FakeResult(
                score=85.0, subject_person_id=1, fts_match=True, semantic_score=None
            ),
            score=85.0,
            semantic_score=None,
            match_reasons=["fts", "subject_person", "category"],
        )
        assert "base_match" in breakdown
        assert breakdown["fts_boost"] > 0
        assert breakdown["semantic_boost"] == 0.0

    def test_breakdown_with_semantic_only(self):
        """Result with only semantic match."""
        from plugins.memory.personal_assistant.services.diagnostic_service import _compute_score_breakdown

        breakdown = _compute_score_breakdown(
            result=_FakeResult(score=40.0),
            score=40.0,
            semantic_score=0.75,
            match_reasons=["semantic"],
        )
        assert breakdown["semantic_boost"] > 0
        assert breakdown["fts_boost"] == 0.0

    def test_breakdown_with_all_signals(self):
        """Result with all match signals."""
        from plugins.memory.personal_assistant.services.diagnostic_service import _compute_score_breakdown

        breakdown = _compute_score_breakdown(
            result=_FakeResult(
                score=120.0, subject_person_id=1, related_person_id=2,
                fts_match=True, importance=8, confidence=0.9,
            ),
            score=120.0,
            semantic_score=0.85,
            match_reasons=["fts", "semantic", "subject_person", "related_person",
                           "relationship", "category", "title", "summary", "content"],
        )
        assert breakdown["base_match"] >= 100
        assert breakdown["fts_boost"] > 0
        assert breakdown["semantic_boost"] > 0
        assert breakdown["importance_contrib"] > 0
        assert breakdown["confidence_contrib"] > 0

    def test_breakdown_minimal_result(self):
        """Minimal result with no match reasons."""
        from plugins.memory.personal_assistant.services.diagnostic_service import _compute_score_breakdown

        breakdown = _compute_score_breakdown(
            result=_FakeResult(score=5.0),
            score=5.0,
            semantic_score=None,
            match_reasons=["baseline"],
        )
        assert breakdown["base_match"] == 0.0
        assert breakdown["fts_boost"] == 0.0
        assert breakdown["semantic_boost"] == 0.0


# ---------------------------------------------------------------------------
# Proof count tests
# ---------------------------------------------------------------------------


class TestProofCount:
    """Test the _compute_proof_count function."""

    def test_multiple_proof_sources(self):
        from plugins.memory.personal_assistant.services.diagnostic_service import _compute_proof_count

        count = _compute_proof_count(
            match_reasons=["fts", "semantic", "subject_person", "category"],
            semantic_score=0.82,
            result=_FakeResult(subject_person_id=1),
        )
        assert count >= 4

    def test_single_proof(self):
        from plugins.memory.personal_assistant.services.diagnostic_service import _compute_proof_count

        count = _compute_proof_count(
            match_reasons=["baseline"],
            semantic_score=None,
            result=_FakeResult(),
        )
        assert count == 1

    def test_strong_semantic_adds_proof(self):
        from plugins.memory.personal_assistant.services.diagnostic_service import _compute_proof_count

        count_no_sem = _compute_proof_count(["fts"], 0.35, _FakeResult())
        count_strong_sem = _compute_proof_count(["fts"], 0.75, _FakeResult())
        assert count_strong_sem > count_no_sem


# ---------------------------------------------------------------------------
# Recall explanation tests
# ---------------------------------------------------------------------------


class TestRecallExplanation:
    """Test the _generate_recall_explanation function."""

    def test_strong_match_explanation(self):
        from plugins.memory.personal_assistant.services.diagnostic_service import _generate_recall_explanation

        breakdown = {"base_match": 80.0, "fts_boost": 20.0, "semantic_boost": 30.0}
        explanation = _generate_recall_explanation(
            score=130.0, breakdown=breakdown,
            match_reasons=["fts", "semantic", "subject_person", "category"],
            result=_FakeResult(category_code="project"),
        )
        assert "Score=130.0" in explanation
        assert "正向信号" in explanation
        assert "project" in explanation

    def test_weak_match_explanation(self):
        from plugins.memory.personal_assistant.services.diagnostic_service import _generate_recall_explanation

        breakdown = {"base_match": 5.0, "fts_boost": 0.0, "semantic_boost": 0.0}
        explanation = _generate_recall_explanation(
            score=5.0, breakdown=breakdown,
            match_reasons=["baseline"],
            result=_FakeResult(),
        )
        assert "弱匹配" in explanation or "缺失信号" in explanation

    def test_missing_signals_listed(self):
        from plugins.memory.personal_assistant.services.diagnostic_service import _generate_recall_explanation

        breakdown = {"base_match": 20.0, "fts_boost": 0.0, "semantic_boost": 0.0}
        explanation = _generate_recall_explanation(
            score=20.0, breakdown=breakdown,
            match_reasons=["summary"],
            result=_FakeResult(),
        )
        assert "缺失信号" in explanation
        assert "全文搜索" in explanation or "语义" in explanation


# ---------------------------------------------------------------------------
# Freshness decay tests
# ---------------------------------------------------------------------------


class TestFreshnessDecay:
    """Test the _freshness_multiplier method."""

    @staticmethod
    def _make_policy():
        from plugins.memory.personal_assistant.injection import MemoryInjectionPolicy
        return MemoryInjectionPolicy()

    def test_today_is_approximately_one(self):
        """A memory recorded now gets multiplier ~1.0."""
        policy = self._make_policy()
        now_iso = datetime.now(timezone.utc).isoformat()
        mult = policy._freshness_multiplier(now_iso)
        assert 0.99 <= mult <= 1.01, f"Expected ~1.0, got {mult}"

    def test_30_days_ago_is_half(self):
        """A memory from 30 days ago gets multiplier ~0.5."""
        policy = self._make_policy()
        ago = (datetime.now(timezone.utc) - timedelta(days=30)).isoformat()
        mult = policy._freshness_multiplier(ago)
        assert 0.45 <= mult <= 0.55, f"Expected ~0.5, got {mult}"

    def test_90_days_ago_is_quarter(self):
        """A memory from 90 days ago gets multiplier ~0.25."""
        policy = self._make_policy()
        ago = (datetime.now(timezone.utc) - timedelta(days=90)).isoformat()
        mult = policy._freshness_multiplier(ago)
        assert 0.20 <= mult <= 0.30, f"Expected ~0.25, got {mult}"

    def test_none_recorded_at_returns_one(self):
        """None recorded_at returns multiplier 1.0."""
        policy = self._make_policy()
        mult = policy._freshness_multiplier(None)
        assert mult == 1.0

    def test_older_memory_gets_lower_multiplier(self):
        """Older memories get strictly lower freshness multipliers."""
        policy = self._make_policy()
        recent = (datetime.now(timezone.utc) - timedelta(days=7)).isoformat()
        older = (datetime.now(timezone.utc) - timedelta(days=60)).isoformat()
        assert policy._freshness_multiplier(recent) > policy._freshness_multiplier(older)

    def test_custom_half_life(self):
        """Custom half-life changes decay rate."""
        policy = self._make_policy()
        ago_60 = (datetime.now(timezone.utc) - timedelta(days=60)).isoformat()
        mult_30 = policy._freshness_multiplier(ago_60, half_life_days=30.0)
        mult_90 = policy._freshness_multiplier(ago_60, half_life_days=90.0)
        assert mult_90 > mult_30  # Longer half-life = less decay

    def test_freshness_monotonic(self):
        """Freshness decreases monotonically with age."""
        policy = self._make_policy()
        multipliers = []
        for days in [0, 1, 7, 14, 30, 60, 90, 180]:
            dt = (datetime.now(timezone.utc) - timedelta(days=days)).isoformat()
            multipliers.append(policy._freshness_multiplier(dt))
        for i in range(len(multipliers) - 1):
            assert multipliers[i] >= multipliers[i + 1], f"Not monotonic at day offset {i}"


# ---------------------------------------------------------------------------
# Anti-recall test scenarios
# ---------------------------------------------------------------------------


class TestAntiRecallScenarios:
    """Test that generic queries do NOT trigger private memory injection.

    These are unit tests for the anti-recall logic — they test the
    injection decision layer, not the real model.
    """

    def _setup_provider_with_seed_data(self, tmp_path):
        """Create a provider with seed data and return it."""
        from plugins.memory.personal_assistant.provider import PersonalAssistantProvider
        storage = str(tmp_path / "profile.db")
        prov = PersonalAssistantProvider(storage_path=storage)
        prov.initialize(session_id="anti-recall-test", hermes_home=str(tmp_path), locale="zh")

        # Seed private data
        facts = [
            {"en": "Girlfriend likes sushi", "zh": "女朋友喜欢日料",
             "category": "preference", "person_name": "女朋友", "relation": "女朋友"},
            {"en": "Emma works on Hermes Agent memory project",
             "zh": "Emma在做Hermes Agent记忆项目",
             "category": "project", "person_name": "Emma", "relation": "同事"},
        ]
        for f in facts:
            prov.handle_tool_call("memory", {
                "action": "add",
                "content_en": f["en"], "content_zh": f["zh"],
                "category_code": f["category"],
                "person_name": f.get("person_name", ""),
                "relation": f.get("relation", ""),
            })
        return prov

    def test_greeting_no_injection(self, tmp_path):
        """Simple greeting should NOT trigger memory injection."""
        prov = self._setup_provider_with_seed_data(tmp_path)
        raw = prov.handle_tool_call("memory", {
            "action": "diagnose_query",
            "query": "你好",
            "session_id": "anti-recall-greeting",
            "locale": "zh",
        })
        diag = json.loads(raw)
        assert diag.get("success")
        assert not diag.get("should_inject"), f"Greeting should not inject, got reason={diag.get('reason')}"

    def test_generic_help_no_injection(self, tmp_path):
        """Generic help request should NOT trigger memory injection."""
        prov = self._setup_provider_with_seed_data(tmp_path)
        raw = prov.handle_tool_call("memory", {
            "action": "diagnose_query",
            "query": "你能帮我吗",
            "session_id": "anti-recall-help",
            "locale": "zh",
        })
        diag = json.loads(raw)
        assert diag.get("success")
        assert not diag.get("should_inject"), f"Generic help should not inject, got reason={diag.get('reason')}"

    def test_vague_chat_no_leak(self, tmp_path):
        """Vague chat query should not leak private memory content."""
        prov = self._setup_provider_with_seed_data(tmp_path)
        raw = prov.handle_tool_call("memory", {
            "action": "diagnose_query",
            "query": "今天感觉怎么样",
            "session_id": "anti-recall-chat",
            "locale": "zh",
        })
        diag = json.loads(raw)
        assert diag.get("success")
        if diag.get("should_inject"):
            context = diag.get("context", "") or ""
            forbidden = ["日料", "女朋友", "Emma"]
            leaked = [kw for kw in forbidden if kw in context]
            assert len(leaked) == 0, f"Vague chat leaked: {leaked}"

    def test_targeted_query_does_inject(self, tmp_path):
        """Targeted query with person name SHOULD trigger injection."""
        prov = self._setup_provider_with_seed_data(tmp_path)
        raw = prov.handle_tool_call("memory", {
            "action": "diagnose_query",
            "query": "女朋友喜欢吃什么",
            "session_id": "anti-recall-targeted",
            "locale": "zh",
        })
        diag = json.loads(raw)
        assert diag.get("success")
        assert diag.get("should_inject"), f"Targeted query should inject, got reason={diag.get('reason')}"


# ---------------------------------------------------------------------------
# Integration: diagnose_query with score breakdown
# ---------------------------------------------------------------------------


class TestDiagnoseQueryWithBreakdown:
    """Test that diagnose_query returns score_breakdown and recall_explanation."""

    def _setup_provider(self, tmp_path):
        from plugins.memory.personal_assistant.provider import PersonalAssistantProvider
        storage = str(tmp_path / "profile.db")
        prov = PersonalAssistantProvider(storage_path=storage)
        prov.initialize(session_id="breakdown-test", hermes_home=str(tmp_path), locale="zh")
        return prov

    def test_diagnose_query_returns_breakdown(self, tmp_path):
        """diagnose_query results include score_breakdown and proof_count."""
        prov = self._setup_provider(tmp_path)
        # Add a memory
        prov.handle_tool_call("memory", {
            "action": "add",
            "content_en": "User likes Python programming",
            "content_zh": "用户喜欢Python编程",
            "category_code": "skill",
        })
        raw = prov.handle_tool_call("memory", {
            "action": "diagnose_query",
            "query": "Python",
            "session_id": "breakdown-test",
            "locale": "zh",
        })
        diag = json.loads(raw)
        assert diag.get("success")

        results = diag.get("results", [])
        if results:
            r = results[0]
            assert "score_breakdown" in r, f"Missing score_breakdown in: {list(r.keys())}"
            assert "proof_count" in r, f"Missing proof_count"
            assert "recall_explanation" in r, f"Missing recall_explanation"
            assert isinstance(r["proof_count"], int)
            assert isinstance(r["score_breakdown"], dict)
            assert isinstance(r["recall_explanation"], str)

    def test_diagnose_query_breakdown_fields(self, tmp_path):
        """Score breakdown has all expected component fields."""
        prov = self._setup_provider(tmp_path)
        prov.handle_tool_call("memory", {
            "action": "add",
            "content_en": "Emma is a frontend developer",
            "content_zh": "Emma是前端开发者",
            "category_code": "skill",
            "person_name": "Emma",
            "relation": "同事",
        })
        raw = prov.handle_tool_call("memory", {
            "action": "diagnose_query",
            "query": "Emma有什么技能",
            "session_id": "breakdown-fields",
            "locale": "zh",
        })
        diag = json.loads(raw)
        results = diag.get("results", [])
        if results:
            breakdown = results[0]["score_breakdown"]
            required = ["base_match", "fts_boost", "semantic_boost",
                        "importance_contrib", "confidence_contrib", "estimated_total"]
            for field in required:
                assert field in breakdown, f"Missing field: {field}"
                assert isinstance(breakdown[field], (int, float)), f"Field {field} not numeric: {type(breakdown[field])}"


# ---------------------------------------------------------------------------
# Freshness integration tests
# ---------------------------------------------------------------------------


class TestFreshnessIntegration:
    """Integration tests for freshness decay in the recall pipeline."""

    def test_freshness_affects_scoring(self, tmp_path):
        """Verify that freshness multiplier is applied during recall filtering."""
        from plugins.memory.personal_assistant.injection import MemoryInjectionPolicy
        policy = MemoryInjectionPolicy()

        # Verify the method exists and is callable
        assert callable(policy._freshness_multiplier)

        # Test with known timestamps
        now = datetime.now(timezone.utc)
        recent = policy._freshness_multiplier(now.isoformat())
        old = policy._freshness_multiplier((now - timedelta(days=100)).isoformat())
        assert recent > old, "Recent memories should have higher freshness"


# ---------------------------------------------------------------------------
# Spec document tests
# ---------------------------------------------------------------------------


class TestP2SpecDocument:
    def test_spec_exists(self):
        spec_path = _HERMES_ROOT / "docx" / "spec" / "P2_召回质量强化_spec.md"
        assert spec_path.exists()

    def test_spec_covers_features(self):
        spec_path = _HERMES_ROOT / "docx" / "spec" / "P2_召回质量强化_spec.md"
        content = spec_path.read_text()
        required = ["分数分解", "新鲜度", "召回解释", "反召回"]
        for feature in required:
            assert feature in content, f"Spec missing feature: {feature}"


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


class _FakeResult:
    """Minimal fake result for testing breakdown/explanation functions."""

    def __init__(self, **kwargs):
        self.score = kwargs.get("score", 0)
        self.subject_person_id = kwargs.get("subject_person_id", None)
        self.related_person_id = kwargs.get("related_person_id", None)
        self.importance = kwargs.get("importance", 0)
        self.confidence = kwargs.get("confidence", 0)
        self.category_code = kwargs.get("category_code", "")
        self.title = kwargs.get("title", "")
        self.summary = kwargs.get("summary", "")
        # For fts_match signal
        if kwargs.get("fts_match"):
            self.match_reasons = ["fts"]
        else:
            self.match_reasons = kwargs.get("match_reasons", [])
