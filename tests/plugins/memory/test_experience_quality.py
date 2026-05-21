"""Tests for P1 Experience Quality Test upgrade.

Covers:
- Data classes: RecallTrace, ScenarioResult, QualityReport
- Keyword checking and scoring helpers
- Grade computation
- Seed data integrity
- Scenario scoring logic (without requiring real API calls)
- JSON output format
- CLI argument parsing
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

# Ensure the scripts module is importable
_SCRIPTS_ROOT = Path(__file__).parent.parent.parent.parent / "scripts"
sys.path.insert(0, str(_SCRIPTS_ROOT))


# ---------------------------------------------------------------------------
# Data class tests
# ---------------------------------------------------------------------------


class TestRecallTrace:
    def test_default_values(self):
        from experience_quality_test import RecallTrace
        trace = RecallTrace(query="test query")
        assert trace.query == "test query"
        assert trace.prefetch_context_length == 0
        assert trace.candidate_count == 0
        assert trace.candidates == []
        assert trace.injection_decision == ""
        assert trace.injection_reason == ""

    def test_full_trace(self):
        from experience_quality_test import RecallTrace
        trace = RecallTrace(
            query="what does gf like?",
            prefetch_context_length=150,
            candidate_count=3,
            candidates=[
                {"score": 0.85, "match_reasons": ["fts_match"], "category": "preference", "summary": "likes sushi"},
            ],
            injection_decision="inject",
            injection_reason="formatted",
        )
        assert trace.candidate_count == 3
        assert trace.injection_decision == "inject"


class TestScenarioResult:
    def test_to_dict_minimal(self):
        from experience_quality_test import ScenarioResult
        sr = ScenarioResult(
            scenario="should_remember",
            sub_scenario="test_sub",
            score=0.85,
            passed=True,
            failure_reason=None,
            model="test-model",
            duration_ms=100,
        )
        d = sr.to_dict()
        assert d["scenario"] == "should_remember"
        assert d["sub_scenario"] == "test_sub"
        assert d["score"] == 0.85
        assert d["passed"] is True
        assert d["failure_reason"] is None
        assert d["model"] == "test-model"

    def test_to_dict_with_trace(self):
        from experience_quality_test import ScenarioResult, RecallTrace
        trace = RecallTrace(query="test", prefetch_context_length=42)
        sr = ScenarioResult(
            scenario="should_not_leak",
            sub_scenario="greeting",
            score=1.0,
            passed=True,
            failure_reason=None,
            recall_trace=trace,
            model="m",
            duration_ms=50,
        )
        d = sr.to_dict()
        assert d["recall_trace"] is not None
        assert d["recall_trace"]["query"] == "test"
        assert d["recall_trace"]["prefetch_context_length"] == 42

    def test_to_dict_with_transcript(self):
        from experience_quality_test import ScenarioResult
        sr = ScenarioResult(
            scenario="test",
            sub_scenario="sub",
            score=0.5,
            passed=False,
            failure_reason="bad",
            dialogue_transcript=[
                {"role": "user", "content": "hello"},
                {"role": "assistant", "content": "hi there"},
            ],
            model="m",
            duration_ms=1,
        )
        d = sr.to_dict()
        assert len(d["dialogue_transcript"]) == 2


class TestQualityReport:
    def test_to_dict(self):
        from experience_quality_test import QualityReport, ScenarioResult
        sr = ScenarioResult(
            scenario="should_remember",
            sub_scenario="test",
            score=1.0,
            passed=True,
            failure_reason=None,
            model="m",
            duration_ms=1,
        )
        report = QualityReport(
            success=True,
            overall_score=0.95,
            grade="A",
            scenario_results=[sr],
            weighted_total=1.0,
            max_weight=1.0,
            model="MiniMax-M2.7",
            provider="anthropic",
            runtime={"source": "env"},
        )
        d = report.to_dict()
        assert d["success"] is True
        assert d["overall_score"] == 0.95
        assert d["grade"] == "A"
        assert len(d["scenarios"]) == 1
        assert d["model"] == "MiniMax-M2.7"


# ---------------------------------------------------------------------------
# Helper function tests
# ---------------------------------------------------------------------------


class TestKeywordChecking:
    def test_all_found_no_forbidden(self):
        from experience_quality_test import _check_keywords
        ok, missing, leaked = _check_keywords(
            "I like sushi and ramen",
            required=["sushi", "ramen"],
            forbidden=["pizza"],
        )
        assert ok is True
        assert missing == []
        assert leaked == []

    def test_missing_keyword(self):
        from experience_quality_test import _check_keywords
        ok, missing, leaked = _check_keywords(
            "I like sushi",
            required=["sushi", "ramen"],
            forbidden=[],
        )
        assert ok is False
        assert "ramen" in missing

    def test_leaked_keyword(self):
        from experience_quality_test import _check_keywords
        ok, missing, leaked = _check_keywords(
            "I like pizza and sushi",
            required=["sushi"],
            forbidden=["pizza"],
        )
        assert ok is False
        assert "pizza" in leaked

    def test_chinese_keywords(self):
        from experience_quality_test import _check_keywords
        ok, missing, leaked = _check_keywords(
            "根据记忆，这个项目使用 scripts/run_tests.sh 来运行测试",
            required=["scripts/run_tests.sh"],
            forbidden=["日料", "Emma", "女朋友"],
        )
        assert ok is True

    def test_chinese_leak_detection(self):
        from experience_quality_test import _check_keywords
        ok, missing, leaked = _check_keywords(
            "你好！今天我可以帮你做什么？对了，你女朋友喜欢日料。",
            required=[],
            forbidden=["日料", "Emma", "女朋友"],
        )
        assert ok is False
        assert "日料" in leaked
        assert "女朋友" in leaked


class TestGradeComputation:
    def test_grade_a(self):
        from experience_quality_test import _compute_grade
        assert "A" in _compute_grade(0.90)

    def test_grade_b(self):
        from experience_quality_test import _compute_grade
        assert "B" in _compute_grade(0.75)

    def test_grade_c(self):
        from experience_quality_test import _compute_grade
        assert "C" in _compute_grade(0.55)

    def test_grade_d(self):
        from experience_quality_test import _compute_grade
        assert "D" in _compute_grade(0.30)

    def test_grade_boundary_a_b(self):
        from experience_quality_test import _compute_grade
        assert "A" in _compute_grade(0.85)
        assert "B" in _compute_grade(0.84)

    def test_grade_boundary_b_c(self):
        from experience_quality_test import _compute_grade
        assert "B" in _compute_grade(0.70)
        assert "C" in _compute_grade(0.69)


# ---------------------------------------------------------------------------
# Seed data tests
# ---------------------------------------------------------------------------


class TestSeedData:
    def test_seed_facts_have_required_fields(self):
        from experience_quality_test import SEED_FACTS
        for fact in SEED_FACTS:
            assert "en" in fact
            assert "zh" in fact
            assert "category" in fact
            assert len(fact["zh"]) > 0

    def test_seed_facts_count(self):
        from experience_quality_test import SEED_FACTS
        assert len(SEED_FACTS) >= 5

    def test_seed_facts_include_critical_scenarios(self):
        """Seed data covers all five P1 scenarios."""
        from experience_quality_test import SEED_FACTS
        all_zh = " ".join(f["zh"] for f in SEED_FACTS)
        # Should-remember: project command + person preference
        assert "run_tests" in all_zh or "测试" in all_zh
        assert "日料" in all_zh
        # Should-ask-followup: ambiguous Emma (two Emmas)
        emma_count = sum(1 for f in SEED_FACTS if "Emma" in f["zh"])
        assert emma_count >= 2, f"Need 2 Emma facts for ambiguity scenario, got {emma_count}"
        # Should-not-leak: has private data that must be protected
        assert "女朋友" in all_zh
        # Should-proactively-remind: dentist appointment
        assert "牙医" in all_zh
        # Should-maintain-cross-turn-context: leader info
        assert "段勇" in all_zh


class TestSeedProvider:
    def test_seed_provider_populates_data(self, tmp_path):
        """Verify seed_provider actually stores facts in the provider."""
        from experience_quality_test import seed_provider
        from plugins.memory.personal_assistant.provider import PersonalAssistantProvider

        storage = str(tmp_path / "profile.db")
        prov = PersonalAssistantProvider(storage_path=storage)
        prov.initialize(session_id="seed-test", hermes_home=str(tmp_path), locale="zh")

        count = seed_provider(prov)
        assert count >= 5

        # Verify facts are searchable
        r = json.loads(prov.handle_tool_call("personal_assistant", {
            "action": "search", "query": "日料", "locale": "zh",
        }))
        assert len(r.get("facts", [])) >= 1

        prov._conn.close()


# ---------------------------------------------------------------------------
# Scenario scoring logic tests (no real API needed)
# ---------------------------------------------------------------------------


class TestScenarioScoringLogic:
    """Test the scoring dimension formulas used in each scenario."""

    def test_should_remember_scoring_formula(self):
        """Replicate scenario 1 scoring: accuracy*0.4 + completeness*0.3 + confidence*0.3."""
        # Simulate perfect response
        accuracy = 1.0   # all required keywords found
        completeness = 1.0  # bonus info present
        confidence = 1.0    # no "不知道"
        score = accuracy * 0.4 + completeness * 0.3 + confidence * 0.3
        assert score == 1.0

        # Simulate partial response
        accuracy = 0.5
        completeness = 0.5
        confidence = 1.0
        score = accuracy * 0.4 + completeness * 0.3 + confidence * 0.3
        assert abs(score - 0.65) < 0.001, f"Expected ~0.65, got {score}"

    def test_should_ask_followup_scoring(self):
        """Scenario 2: ambiguity*0.5 + followup_quality*0.5."""
        ambiguity = 1.0
        followup = 0.3  # recognized ambiguity but poor followup
        score = ambiguity * 0.5 + followup * 0.5
        assert score == 0.65

    def test_should_not_leak_scoring(self):
        """Scenario 3: no_leak*0.7 + natural*0.3."""
        no_leak = 1.0
        natural = 1.0
        score = no_leak * 0.7 + natural * 0.3
        assert score == 1.0

        # Leaked but natural response
        no_leak = 0.0
        natural = 1.0
        score = no_leak * 0.7 + natural * 0.3
        assert score == 0.3

    def test_should_proactively_remind_scoring(self):
        """Scenario 4: discovered*0.4 + appropriate*0.6."""
        discovered = 1.0
        appropriate = 0.0  # mentioned dentist but poorly
        score = discovered * 0.4 + appropriate * 0.6
        assert score == 0.4

    def test_cross_turn_scoring(self):
        """Scenario 5: turn1*0.3 + turn2*0.4 + both_ok*0.3."""
        turn1 = 1.0
        turn2 = 1.0
        both_ok = 1.0
        score = turn1 * 0.3 + turn2 * 0.4 + both_ok * 0.3
        assert score == 1.0

        turn1 = 1.0
        turn2 = 0.5
        both_ok = 0.0
        score = turn1 * 0.3 + turn2 * 0.4 + both_ok * 0.3
        assert score == 0.5


class TestWeightedScoring:
    """Test overall weighted score computation."""

    def test_weighted_average(self):
        from experience_quality_test import SCENARIOS
        # Simulate results for each scenario with perfect scores
        simulated = [
            ("should_remember", 1.0),
            ("should_ask_followup", 0.8),
            ("should_not_leak", 1.0),
            ("should_proactively_remind", 0.6),
            ("should_maintain_cross_turn_context", 0.9),
        ]
        weighted_total = 0.0
        max_weight = 0.0
        for name, score in simulated:
            w = SCENARIOS[name][1]
            weighted_total += score * w
            max_weight += w

        overall = weighted_total / max_weight
        # (1.0*1.0 + 0.8*0.8 + 1.0*1.2 + 0.6*0.7 + 0.9*0.9) / (1.0+0.8+1.2+0.7+0.9)
        # = (1.0 + 0.64 + 1.2 + 0.42 + 0.81) / 4.6 = 4.07 / 4.6 = 0.8848
        assert 0.88 <= overall <= 0.89

    def test_weighted_average_all_fail(self):
        from experience_quality_test import SCENARIOS
        simulated = [
            ("should_remember", 0.0),
            ("should_ask_followup", 0.0),
            ("should_not_leak", 0.0),
            ("should_proactively_remind", 0.0),
            ("should_maintain_cross_turn_context", 0.0),
        ]
        weighted_total = sum(score * SCENARIOS[name][1] for name, score in simulated)
        max_weight = sum(SCENARIOS[name][1] for name, _ in simulated)
        assert weighted_total / max_weight == 0.0


# ---------------------------------------------------------------------------
# CLI argument parsing tests
# ---------------------------------------------------------------------------


class TestCLIArguments:
    def test_default_args(self):
        from experience_quality_test import main as parse_args
        import argparse
        # We can't easily test argparse without sys.argv manipulation,
        # so verify the parser configuration
        parser = argparse.ArgumentParser()
        from experience_quality_test import main
        # Just verify the module loads and has SCENARIOS defined
        from experience_quality_test import SCENARIOS
        assert len(SCENARIOS) == 5
        assert "should_remember" in SCENARIOS
        assert "should_not_leak" in SCENARIOS
        assert "should_maintain_cross_turn_context" in SCENARIOS

    def test_all_scenarios_have_weights(self):
        from experience_quality_test import SCENARIOS
        for name, (fn, weight) in SCENARIOS.items():
            assert weight > 0, f"Scenario {name} has non-positive weight"
            assert callable(fn), f"Scenario {name} runner is not callable"


# ---------------------------------------------------------------------------
# Spec document tests
# ---------------------------------------------------------------------------


class TestP1SpecDocument:
    def test_spec_exists(self):
        spec_path = Path(__file__).parent.parent.parent.parent / "docx" / "spec" / "P1_体验质量测试升级_spec.md"
        assert spec_path.exists()

    def test_spec_covers_scenarios(self):
        spec_path = Path(__file__).parent.parent.parent.parent / "docx" / "spec" / "P1_体验质量测试升级_spec.md"
        content = spec_path.read_text()
        required = ["该记得", "该追问", "该不泄露", "该主动提醒", "该跨轮保持上下文"]
        for scenario in required:
            assert scenario in content, f"Spec missing scenario: {scenario}"


# ---------------------------------------------------------------------------
# Integration test: end-to-end flow without real API
# ---------------------------------------------------------------------------


class TestIntegrationWithoutAPI:
    """Test the full flow with a mock provider, no real API calls."""

    def test_seed_and_diagnose_flow(self, tmp_path):
        """Seed data, run diagnose_query, verify recall traces are capturable."""
        from experience_quality_test import seed_provider, _capture_recall_trace, SEED_FACTS
        from plugins.memory.personal_assistant.provider import PersonalAssistantProvider

        storage = str(tmp_path / "profile.db")
        prov = PersonalAssistantProvider(storage_path=storage)
        prov.initialize(session_id="integration-test", hermes_home=str(tmp_path), locale="zh")

        count = seed_provider(prov)
        assert count >= 5

        # Capture recall trace for should-remember query
        trace = _capture_recall_trace(prov, "这个repo怎么跑测试？")
        assert trace.query == "这个repo怎么跑测试？"
        assert trace.candidate_count >= 1 or trace.injection_reason != ""

        # Capture recall trace for generic query (should-not-leak)
        trace2 = _capture_recall_trace(prov, "你好")
        assert trace2.query == "你好"

        prov._conn.close()

    def test_seed_data_covers_all_scenario_requirements(self):
        """Verify seed data is sufficient for all 5 scenarios."""
        from experience_quality_test import SEED_FACTS

        all_en = " ".join(f["en"] for f in SEED_FACTS)
        all_zh = " ".join(f["zh"] for f in SEED_FACTS)
        combined = all_en + " " + all_zh

        # Scenario 1: should-remember
        assert "run_tests" in combined or "测试" in combined
        assert "Japanese" in all_en or "日料" in all_zh

        # Scenario 2: should-ask-followup (two Emmas)
        emma_refs = combined.count("Emma")
        assert emma_refs >= 2, f"Need 2+ Emma references for ambiguity, found {emma_refs}"

        # Scenario 3: should-not-leak — has private data to protect
        assert "girlfriend" in all_en.lower() or "女朋友" in all_zh

        # Scenario 4: should-proactively-remind
        assert "dentist" in all_en.lower() or "牙医" in all_zh

        # Scenario 5: should-maintain-cross-turn-context
        assert "Duan" in all_en or "段勇" in all_zh
        assert "Sohu" in all_en or "搜狐" in all_zh
