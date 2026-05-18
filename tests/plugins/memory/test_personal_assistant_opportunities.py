"""TDD Tests for OpportunityEngine, Policy, and Formatter.

Tests define expected behavior per spec sections 6, 9, 10, 11.
"""

import json
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from typing import Any
import pytest


@dataclass(frozen=True)
class OpportunityCandidate:
    """Sample candidate for testing."""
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
    action_payload: dict = field(default_factory=dict)
    required_capabilities: tuple[str, ...] = ()
    available_capabilities: tuple[str, ...] = ()
    missing_capabilities: tuple[str, ...] = ()
    confidence: float = 0.0
    utility: float = 0.0
    urgency: float = 0.0
    intrusiveness: float = 0.0
    risk_level: str = "low"
    expires_at: str | None = None


class TestOpportunityPolicy:
    """Tests for OpportunityPolicy per spec section 11."""

    @pytest.fixture
    def policy(self):
        """Provide an OpportunityPolicy instance."""
        from plugins.memory.personal_assistant.opportunities import OpportunityPolicy
        return OpportunityPolicy()

    def test_score_calculation(self, policy):
        """Score formula per spec section 11.1."""
        candidate = OpportunityCandidate(
            opportunity_key="test:key",
            opportunity_type="capability_gap",
            title="Test",
            reason="Test reason",
            suggestion="Test suggestion",
            confidence=0.8,
            utility=0.7,
            urgency=0.6,
            intrusiveness=0.1,
            risk_level="low",
            required_capabilities=(),
            available_capabilities=(),
            missing_capabilities=(),
        )

        score = policy.calculate_score(candidate)

        # Expected: 0.8*0.35 + 0.7*0.25 + 0.6*0.20 + 1.0*0.10 - 0.1*0.10 - 0.0
        expected = 0.8 * 0.35 + 0.7 * 0.25 + 0.6 * 0.20 + 1.0 * 0.10 - 0.1 * 0.10 - 0.0
        assert abs(score - expected) < 0.01

    def test_score_with_tool_readiness_partial(self, policy):
        """Partial tool readiness affects score."""
        candidate = OpportunityCandidate(
            opportunity_key="test:key",
            opportunity_type="capability_gap",
            title="Test",
            reason="Test reason",
            suggestion="Test suggestion",
            confidence=0.8,
            utility=0.7,
            urgency=0.6,
            intrusiveness=0.1,
            risk_level="low",
            required_capabilities=("calendar.write",),
            available_capabilities=(),  # Missing required capability
            missing_capabilities=("calendar.write",),
        )

        score = policy.calculate_score(candidate)

        # Expected: tool_readiness = 0.2 (all missing)
        expected = 0.8 * 0.35 + 0.7 * 0.25 + 0.6 * 0.20 + 0.2 * 0.10 - 0.1 * 0.10 - 0.0
        assert abs(score - expected) < 0.01

    def test_score_risk_penalty(self, policy):
        """High risk reduces score."""
        low_risk = OpportunityCandidate(
            opportunity_key="test:low",
            opportunity_type="capability_gap",
            title="Test",
            reason="Test",
            suggestion="Test",
            confidence=0.8,
            utility=0.7,
            urgency=0.6,
            intrusiveness=0.1,
            risk_level="low",
        )

        high_risk = OpportunityCandidate(
            opportunity_key="test:high",
            opportunity_type="capability_gap",
            title="Test",
            reason="Test",
            suggestion="Test",
            confidence=0.8,
            utility=0.7,
            urgency=0.6,
            intrusiveness=0.1,
            risk_level="high",
        )

        score_low = policy.calculate_score(low_risk)
        score_high = policy.calculate_score(high_risk)

        assert score_low > score_high
        assert score_low - score_high == pytest.approx(0.35, 0.01)

    def test_explicit_threshold(self, policy):
        """Per spec section 11.2: explicit trigger threshold = 0.45."""
        assert policy.explicit_threshold == 0.45

    def test_prefetch_threshold(self, policy):
        """Per spec section 11.2: prefetch trigger threshold = 0.70."""
        assert policy.prefetch_threshold == 0.70

    def test_turn_start_threshold(self, policy):
        """Per spec section 11.2: turn_start trigger threshold = 0.80."""
        assert policy.turn_start_threshold == 0.80

    def test_pass_threshold_explicit(self, policy):
        """Explicit trigger passes if score >= explicit_threshold."""
        candidate = OpportunityCandidate(
            opportunity_key="test",
            opportunity_type="capability_gap",
            title="Test",
            reason="Test",
            suggestion="Test",
            confidence=0.8,
            utility=0.7,
            urgency=0.6,
            intrusiveness=0.1,
            risk_level="low",
        )

        assert policy.pass_threshold(candidate, trigger="explicit") is True

    def test_fail_threshold_explicit(self, policy):
        """Low score fails explicit threshold."""
        candidate = OpportunityCandidate(
            opportunity_key="test",
            opportunity_type="capability_gap",
            title="Test",
            reason="Test",
            suggestion="Test",
            confidence=0.3,
            utility=0.3,
            urgency=0.3,
            intrusiveness=0.1,
            risk_level="low",
        )

        assert policy.pass_threshold(candidate, trigger="explicit") is False

    def test_high_risk_requires_explicit_trigger(self, policy):
        """Per spec section 11.4: high risk only shown on explicit ask."""
        candidate = OpportunityCandidate(
            opportunity_key="test",
            opportunity_type="capability_gap",
            title="Test",
            reason="Test",
            suggestion="Test",
            confidence=0.9,
            utility=0.9,
            urgency=0.9,
            intrusiveness=0.1,
            risk_level="high",
        )

        assert policy.pass_threshold(candidate, trigger="explicit") is True
        assert policy.pass_threshold(candidate, trigger="prefetch") is False
        assert policy.pass_threshold(candidate, trigger="turn_start") is False

    def test_dismiss_throttle(self, policy):
        """Per spec section 11.3: dismissed patterns lower priority after 2 dismisses."""
        # First dismiss: still showable
        assert policy.should_show_after_dismiss(dismissed_count=1) is True
        # Second dismiss: don't show unless explicit
        assert policy.should_show_after_dismiss(dismissed_count=2) is False

    def test_same_type_per_session_limit(self, policy):
        """Per spec section 11.3: same type shown only once per session."""
        # First type in session
        assert policy.can_show_type_in_session("capability_gap", set()) is True
        # Same type already shown
        assert policy.can_show_type_in_session("capability_gap", {"capability_gap"}) is False
        # Different type OK
        assert policy.can_show_type_in_session("habit_automation", {"capability_gap"}) is True

    def test_shown_cooldown(self, policy):
        """Per spec section 11.3: 24h cooldown after shown."""
        now = datetime.now(timezone.utc)

        # Just shown - should be blocked
        last_shown = now - timedelta(hours=1)
        assert policy.within_shown_cooldown(last_shown, now) is True

        # 25 hours ago - OK
        last_shown = now - timedelta(hours=25)
        assert policy.within_shown_cooldown(last_shown, now) is False


class TestOpportunityFormatter:
    """Tests for OpportunityFormatter per spec section 6."""

    @pytest.fixture
    def formatter(self):
        """Provide an OpportunityFormatter instance."""
        from plugins.memory.personal_assistant.opportunities import OpportunityFormatter
        return OpportunityFormatter()

    @pytest.fixture
    def sample_opportunity_data(self):
        """Sample opportunity data for formatting."""
        return {
            "id": 1,
            "opportunity_type": "capability_gap",
            "title": "建议配置日历工具",
            "reason": "你记录了一个会议时间，但当前没有可用日历写入能力。",
            "suggestion": "配置日历工具后，我可以帮你创建会议提醒。",
            "score": 0.83,
            "confidence": 0.9,
            "urgency": 0.8,
            "risk_level": "medium",
            "suggested_action": "configure_calendar_tool",
            "action_level": 1,
            "required_capabilities": ["calendar.write"],
            "missing_capabilities": ["calendar.write"],
            "source_stream_ids": [1, 2],
        }

    def test_format_suggestion(self, formatter, sample_opportunity_data):
        """Format suggestion for tool response."""
        result = formatter.format_suggestion(sample_opportunity_data)

        assert "type" in result
        assert result["type"] == "capability_gap"
        assert "title" in result
        assert "reason" in result
        assert "suggestion" in result
        assert "score" in result
        assert "confidence" in result

    def test_format_suggestion_list(self, formatter, sample_opportunity_data):
        """Format multiple suggestions."""
        suggestions = [sample_opportunity_data, {**sample_opportunity_data, "id": 2}]

        result = formatter.format_suggestion_list(suggestions)

        assert "suggestions" in result
        assert len(result["suggestions"]) == 2
        assert "count" in result

    def test_format_contextual_suggestion(self, formatter, sample_opportunity_data):
        """Format for prefetch injection per spec section 15.2."""
        result = formatter.format_contextual_suggestion(sample_opportunity_data)

        # Should be suitable for injection into memory context
        assert "title" in result
        assert "suggestion" in result
        # Should be concise
        assert len(str(result)) < 500

    def test_locale_support(self, formatter, sample_opportunity_data):
        """Support both zh and en locales."""
        result_zh = formatter.format_suggestion(sample_opportunity_data, locale="zh")
        result_en = formatter.format_suggestion(sample_opportunity_data, locale="en")

        assert result_zh is not None
        assert result_en is not None

    def test_brief_evidence(self, formatter):
        """Per spec section 17.3: evidence should be brief in suggestions."""
        data = {
            "id": 1,
            "opportunity_type": "capability_gap",
            "title": "Test",
            "reason": "Test",
            "suggestion": "Test",
            "evidence": [
                {"text": "明天上午十点有会议", "stream_id": 1},
            ],
            "source_stream_ids": [1],
        }

        result = formatter.format_suggestion(data)

        # Evidence snippets should be short
        if "evidence_snippet" in result:
            assert len(result.get("evidence_snippet", "")) < 200


class TestOpportunityEngine:
    """Tests for OpportunityEngine orchestration."""

    @pytest.fixture
    def mock_detector(self):
        """Create a mock detector."""
        from typing import Protocol

        class MockDetector:
            name = "mock"

            def detect(self, context, memories):
                return []

        return MockDetector()

    def test_engine_requires_detectors(self):
        """Engine should accept detector list."""
        from plugins.memory.personal_assistant.opportunities import OpportunityEngine

        engine = OpportunityEngine(detectors=[])
        assert engine.detectors == []

    def test_engine_scan_calls_detectors(self, mock_detector):
        """scan() should call all detectors."""
        from plugins.memory.personal_assistant.opportunities import OpportunityEngine

        called = []

        def mock_detect(context, memories):
            called.append(True)
            return []

        mock_detector.detect = mock_detect

        engine = OpportunityEngine(detectors=[mock_detector])
        engine.scan(None, [])

        assert len(called) == 1

    def test_engine_score_filters(self):
        """Engine should filter by score threshold."""
        from plugins.memory.personal_assistant.opportunities import OpportunityEngine

        engine = OpportunityEngine(detectors=[])

        candidates = [
            OpportunityCandidate(
                opportunity_key="low",
                opportunity_type="test",
                title="Low",
                reason="Low",
                suggestion="Low",
                confidence=0.1,
            ),
            OpportunityCandidate(
                opportunity_key="high",
                opportunity_type="test",
                title="High",
                reason="High",
                suggestion="High",
                confidence=0.9,
                utility=0.9,
                urgency=0.9,
            ),
        ]

        filtered = engine._filter_by_threshold(candidates, trigger="explicit")
        assert len(filtered) == 1
        assert filtered[0].opportunity_key == "high"


class TestOpportunityKeyGeneration:
    """Tests for opportunity_key generation per spec section 7.4."""

    def test_key_format(self):
        """Key format: <type>:<subject-kind>:<subject-id>:<evidence-hash>:<action>"""
        from plugins.memory.personal_assistant.opportunities import generate_opportunity_key

        key = generate_opportunity_key(
            opportunity_type="capability_gap",
            subject_kind="general",
            subject_id="none",
            evidence="calendar-event-text",
            action="configure_calendar",
        )

        parts = key.split(":")
        assert len(parts) >= 4
        assert parts[0] == "capability_gap"

    def test_key_stability(self):
        """Same inputs should produce same key."""
        from plugins.memory.personal_assistant.opportunities import generate_opportunity_key

        key1 = generate_opportunity_key(
            opportunity_type="habit_automation",
            subject_kind="workflow",
            subject_id="weekly-journal",
            evidence="pattern",
            action="create_recurring_reminder",
        )

        key2 = generate_opportunity_key(
            opportunity_type="habit_automation",
            subject_kind="workflow",
            subject_id="weekly-journal",
            evidence="pattern",
            action="create_recurring_reminder",
        )

        assert key1 == key2

    def test_key_uniqueness(self):
        """Different inputs should produce different keys."""
        from plugins.memory.personal_assistant.opportunities import generate_opportunity_key

        key1 = generate_opportunity_key(
            opportunity_type="capability_gap",
            subject_kind="general",
            subject_id="none",
            evidence="text1",
            action="action1",
        )

        key2 = generate_opportunity_key(
            opportunity_type="capability_gap",
            subject_kind="general",
            subject_id="none",
            evidence="text2",
            action="action1",
        )

        assert key1 != key2
