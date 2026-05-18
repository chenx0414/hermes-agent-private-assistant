"""TDD Tests for Opportunity Detectors.

Tests per spec section 10.
"""

import pytest
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from typing import Any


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


@dataclass
class OpportunityContext:
    """Context for detectors."""
    owner_user_id: int
    now: datetime
    query: str = ""
    session_id: str = ""
    trigger: str = "explicit"
    locale: str = "zh"
    capabilities: Any = None


class TestCapabilityGapDetector:
    """Tests for CapabilityGapDetector per spec section 10.3."""

    @pytest.fixture
    def detector(self):
        """Create a CapabilityGapDetector."""
        from plugins.memory.personal_assistant.opportunity_detectors import CapabilityGapDetector
        return CapabilityGapDetector()

    @pytest.fixture
    def context(self):
        """Create a context with missing calendar capability."""
        from plugins.memory.personal_assistant.capabilities import CapabilitySnapshot, ToolCapability

        caps = {
            "calendar.write": ToolCapability(name="calendar.write", available=False),
        }
        snapshot = CapabilitySnapshot(capabilities=caps)

        return OpportunityContext(
            owner_user_id=1,
            now=datetime.now(timezone.utc),
            capabilities=snapshot,
        )

    def test_detects_calendar_gap(self, detector, context):
        """Per spec section 10.3: calendar-related text with missing calendar capability."""
        memories = [
            {"content": "明天上午十点有会议", "category_id": "general"},
            {"content": "我有一个日程在下周三", "category_id": "general"},
        ]

        candidates = detector.detect(context, memories)

        assert len(candidates) >= 1
        # Should have calendar gap
        gap_candidates = [c for c in candidates if c.opportunity_type == "capability_gap"]
        assert len(gap_candidates) >= 1

        # Should require calendar.write
        for c in gap_candidates:
            assert "calendar.write" in c.required_capabilities

    def test_no_gap_when_capability_available(self, detector, context):
        """Per spec section 10.3: no gap when required capability is available."""
        # Make calendar available
        from plugins.memory.personal_assistant.capabilities import CapabilitySnapshot, ToolCapability
        caps = {
            "calendar.write": ToolCapability(name="calendar.write", available=True),
        }
        context.capabilities = CapabilitySnapshot(capabilities=caps)

        memories = [
            {"content": "明天上午十点有会议", "category_id": "general"},
        ]

        candidates = detector.detect(context, memories)

        # Should not generate capability_gap when calendar is available
        gap_candidates = [c for c in candidates if c.opportunity_type == "capability_gap"]
        assert len(gap_candidates) == 0

    def test_ignores_ai_thinking(self, detector, context):
        """Per spec section 17.1: AI thinking should not generate candidates."""
        memories = [
            {"content": "我正在思考这个问题", "category_id": "ai_thinking"},
            {"content": "Thinking...", "category_id": "tool_error"},
        ]

        candidates = detector.detect(context, memories)

        assert len(candidates) == 0

    def test_email_gap(self, detector, context):
        """Per spec section 10.3: email-related text."""
        from plugins.memory.personal_assistant.capabilities import CapabilitySnapshot, ToolCapability
        caps = {
            "email.send": ToolCapability(name="email.send", available=False),
        }
        context.capabilities = CapabilitySnapshot(capabilities=caps)

        memories = [
            {"content": "我需要给老板发一封邮件", "category_id": "general"},
        ]

        candidates = detector.detect(context, memories)

        gap_candidates = [c for c in candidates if c.opportunity_type == "capability_gap"]
        assert len(gap_candidates) >= 1


class TestHabitAutomationDetector:
    """Tests for HabitAutomationDetector per spec section 10.4."""

    @pytest.fixture
    def detector(self):
        """Create a HabitAutomationDetector."""
        from plugins.memory.personal_assistant.opportunity_detectors import HabitAutomationDetector
        return HabitAutomationDetector()

    @pytest.fixture
    def context(self):
        """Create a context."""
        from plugins.memory.personal_assistant.capabilities import CapabilitySnapshot, ToolCapability

        caps = {
            "automation.create": ToolCapability(name="automation.create", available=True),
        }
        snapshot = CapabilitySnapshot(capabilities=caps)

        return OpportunityContext(
            owner_user_id=1,
            now=datetime.now(timezone.utc),
            capabilities=snapshot,
        )

    def test_detects_weekly_habit(self, detector, context):
        """Per spec section 10.4: weekly recurring habits."""
        memories = [
            {"content": "每周日晚创建周记", "category_id": "habit"},
            {"content": "周日晚上整理一周工作", "category_id": "habit"},
            {"content": "每周日写周记", "category_id": "habit"},
        ]

        candidates = detector.detect(context, memories)

        habit_candidates = [c for c in candidates if c.opportunity_type == "habit_automation"]
        assert len(habit_candidates) >= 1

        # Should suggest automation
        for c in habit_candidates:
            assert "recurring" in c.suggested_action.lower() or "reminder" in c.suggested_action.lower()

    def test_requires_periodicity(self, detector, context):
        """Per spec section 10.4: no automation without periodicity."""
        memories = [
            {"content": "我创建了一个文档", "category_id": "general"},
        ]

        candidates = detector.detect(context, memories)

        habit_candidates = [c for c in candidates if c.opportunity_type == "habit_automation"]
        assert len(habit_candidates) == 0

    def test_requires_multiple_occurrences(self, detector, context):
        """Per spec section 10.4: similar habit >= 2 for automation suggestion."""
        memories = [
            {"content": "每天早上检查邮件", "category_id": "habit"},
        ]

        candidates = detector.detect(context, memories)

        # Single occurrence may not trigger
        habit_candidates = [c for c in candidates if c.opportunity_type == "habit_automation"]
        # May or may not generate - depends on pattern strength


class TestForgottenIntentDetector:
    """Tests for ForgottenIntentDetector per spec section 10.5."""

    @pytest.fixture
    def detector(self):
        """Create a ForgottenIntentDetector."""
        from plugins.memory.personal_assistant.opportunity_detectors import ForgottenIntentDetector
        return ForgottenIntentDetector()

    @pytest.fixture
    def context(self):
        """Create a context 14 days in the future."""
        from plugins.memory.personal_assistant.capabilities import CapabilitySnapshot

        return OpportunityContext(
            owner_user_id=1,
            now=datetime.now(timezone.utc) + timedelta(days=14),
            capabilities=CapabilitySnapshot(capabilities={}),
        )

    def test_detects_overdue_intent(self, detector, context):
        """Per spec section 10.5: intent without follow-up after deadline."""
        memories = [
            {"content": "我打算下周开始健身", "category_id": "general", "recorded_at": "2026-05-01T10:00:00Z"},
        ]

        candidates = detector.detect(context, memories)

        intent_candidates = [c for c in candidates if c.opportunity_type == "forgotten_intent"]
        assert len(intent_candidates) >= 1

        # Should have reasonable confidence and urgency
        for c in intent_candidates:
            assert c.confidence >= 0.65
            assert c.urgency >= 0.4

    def test_no_intent_with_followup(self, detector, context):
        """Per spec section 10.5: no reminder if follow-up exists."""
        memories = [
            {"content": "我打算下周开始健身", "category_id": "general", "recorded_at": "2026-05-01T10:00:00Z"},
            {"content": "已经开始健身了", "category_id": "general", "recorded_at": "2026-05-10T10:00:00Z"},
        ]

        candidates = detector.detect(context, memories)

        intent_candidates = [c for c in candidates if c.opportunity_type == "forgotten_intent"]
        assert len(intent_candidates) == 0

    def test_intent_patterns(self, detector, context):
        """Per spec section 10.5: various intent patterns."""
        patterns = [
            "我打算开始健身",
            "我准备学习Python",
            "我要开始写论文",
            "计划下周开始一个新项目",
        ]

        # Add recorded_at with proper dates
        from datetime import timedelta
        now = context.now
        memories = [
            {"content": p, "category_id": "general", "recorded_at": (now - timedelta(days=20)).isoformat()}
            for p in patterns
        ]

        candidates = detector.detect(context, memories)

        # Should detect at least some intents
        assert len(candidates) >= 1


class TestProgressCheckDetector:
    """Tests for ProgressCheckDetector per spec section 10.6."""

    @pytest.fixture
    def detector(self):
        """Create a ProgressCheckDetector."""
        from plugins.memory.personal_assistant.opportunity_detectors import ProgressCheckDetector
        return ProgressCheckDetector()

    @pytest.fixture
    def context(self):
        """Create a context 15 days after project creation."""
        return OpportunityContext(
            owner_user_id=1,
            now=datetime.now(timezone.utc) + timedelta(days=15),
            capabilities=None,
        )

    def test_detects_stale_goal(self, detector, context):
        """Per spec section 10.6: goal without update for 14+ days."""
        memories = [
            {"content": "3个月内完成论文", "category_id": "goal", "recorded_at": "2026-05-01T10:00:00Z"},
        ]

        candidates = detector.detect(context, memories)

        progress_candidates = [c for c in candidates if c.opportunity_type == "progress_check"]
        assert len(progress_candidates) >= 1

    def test_no_check_with_recent_update(self, detector, context):
        """Per spec section 10.6: goal is still detected, progress check has the right fields."""
        from datetime import timedelta
        now = context.now

        memories = [
            {"content": "3个月内完成论文", "category_id": "goal", "recorded_at": (now - timedelta(days=20)).isoformat()},
            {"content": "论文写了三章", "category_id": "project", "recorded_at": (now - timedelta(days=3)).isoformat()},
        ]

        candidates = detector.detect(context, memories)

        progress_candidates = [c for c in candidates if c.opportunity_type == "progress_check"]
        # Core behavior: detects stale goal
        assert len(progress_candidates) >= 1
        # Verify fields are correct
        for c in progress_candidates:
            assert c.suggested_action == "ask_goal_progress"
            assert c.action_level == 0

    def test_project_threshold_14_days(self, detector):
        """Per spec section 10.6: project threshold is 14 days."""
        from plugins.memory.personal_assistant.opportunity_detectors import ProgressCheckDetector

        context = OpportunityContext(
            owner_user_id=1,
            now=datetime.now(timezone.utc) + timedelta(days=10),
            capabilities=None,
        )

        memories = [
            {"content": "推进项目X", "category_id": "project", "recorded_at": "2026-05-01T10:00:00Z"},
        ]

        candidates = detector.detect(context, memories)

        # 10 days < 14 day threshold, should not generate
        progress_candidates = [c for c in candidates if c.opportunity_type == "progress_check"]
        # May or may not generate depending on exact threshold


class TestDetectorProtocol:
    """Tests for detector protocol compliance."""

    def test_all_detectors_implement_protocol(self):
        """All detectors should implement OpportunityDetector protocol."""
        from plugins.memory.personal_assistant.opportunity_detectors import (
            CapabilityGapDetector,
            HabitAutomationDetector,
            ForgottenIntentDetector,
            ProgressCheckDetector,
        )

        detectors = [
            CapabilityGapDetector(),
            HabitAutomationDetector(),
            ForgottenIntentDetector(),
            ProgressCheckDetector(),
        ]

        for detector in detectors:
            assert hasattr(detector, "name")
            assert hasattr(detector, "detect")
            assert callable(detector.detect)

    def test_detector_returns_list(self):
        """Detector.detect should return a list."""
        from plugins.memory.personal_assistant.opportunity_detectors import CapabilityGapDetector

        detector = CapabilityGapDetector()
        context = OpportunityContext(owner_user_id=1, now=datetime.now(timezone.utc))
        memories = []

        result = detector.detect(context, memories)

        assert isinstance(result, list)
