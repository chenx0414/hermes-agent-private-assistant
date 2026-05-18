"""Opportunity Detectors per spec section 10.

Each detector identifies a specific type of opportunity from memory streams.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from typing import Any, Mapping, Sequence

from .capabilities import CapabilitySnapshot, CapabilityRegistry
from .opportunity_models import OpportunityCandidate
from .opportunities import generate_opportunity_key


# Categories to skip per spec section 17.1
SKIP_CATEGORIES = frozenset({
    "ai_thinking",
    "tool_error",
    "tool_output",
    "command_output",
})


class CapabilityGapDetector:
    """Detects opportunities where user has calendar/email/GitHub needs but lacks tools.

    Per spec section 10.3.
    """

    name = "capability_gap"

    # Text patterns that indicate capability needs
    CALENDAR_PATTERNS = [
        r"会议",
        r"日程",
        r"calendar",
        r"meeting",
        r"appointment",
        r"明天.*点",
        r"下.*周.*点",
        r"预约",
        r"提醒",
    ]

    EMAIL_PATTERNS = [
        r"邮件",
        r"email",
        r"发.*邮件",
        r"收件箱",
        r"回复.*邮件",
    ]

    GITHUB_PATTERNS = [
        r"git.*issue",
        r"pr",
        r"pull.*request",
        r"github",
        r"代码.*review",
    ]

    DOCUMENT_PATTERNS = [
        r"文档",
        r"document",
        r"报告",
        r"总结",
    ]

    def detect(
        self,
        context: Any,
        memories: Sequence[Mapping[str, Any]],
    ) -> list[OpportunityCandidate]:
        """Detect capability gaps from memories."""
        candidates = []

        # Get available capabilities
        capabilities: CapabilitySnapshot | None = None
        if hasattr(context, "capabilities") and context.capabilities:
            capabilities = context.capabilities

        for memory in memories:
            # Skip AI thinking and tool logs per spec section 17.1
            category = memory.get("category_id", "")
            if category in SKIP_CATEGORIES:
                continue

            content = memory.get("content", "")
            if not content:
                continue

            # Check for calendar needs
            if self._matches_any(content, self.CALENDAR_PATTERNS):
                candidate = self._check_calendar_gap(content, memory, capabilities)
                if candidate:
                    candidates.append(candidate)

            # Check for email needs
            elif self._matches_any(content, self.EMAIL_PATTERNS):
                candidate = self._check_email_gap(content, memory, capabilities)
                if candidate:
                    candidates.append(candidate)

            # Check for GitHub needs
            elif self._matches_any(content, self.GITHUB_PATTERNS):
                candidate = self._check_github_gap(content, memory, capabilities)
                if candidate:
                    candidates.append(candidate)

        return candidates

    def _check_calendar_gap(
        self,
        content: str,
        memory: Mapping[str, Any],
        capabilities: CapabilitySnapshot | None,
    ) -> OpportunityCandidate | None:
        """Check if calendar.write is missing."""
        if capabilities and capabilities.has("calendar.write"):
            return None  # Already available

        stream_id = memory.get("stream_id", memory.get("id", 0))

        return OpportunityCandidate(
            opportunity_key=generate_opportunity_key(
                opportunity_type="capability_gap",
                subject_kind="general",
                subject_id="calendar",
                evidence=content[:50],
                action="configure_calendar",
            ),
            opportunity_type="capability_gap",
            title="建议配置日历工具",
            reason="你记录了一个会议时间，但当前没有可用日历写入能力。",
            suggestion="配置日历工具后，我可以帮你创建会议提醒。",
            subject_kind="general",
            source_stream_ids=(stream_id,) if stream_id else (),
            evidence=({"text": content[:200], "stream_id": stream_id},),
            suggested_action="configure_calendar_tool",
            action_level=1,
            required_capabilities=("calendar.write",),
            missing_capabilities=("calendar.write",),
            confidence=0.85,
            utility=0.8,
            urgency=0.7,
            risk_level="medium",
        )

    def _check_email_gap(
        self,
        content: str,
        memory: Mapping[str, Any],
        capabilities: CapabilitySnapshot | None,
    ) -> OpportunityCandidate | None:
        """Check if email capability is missing."""
        if capabilities and capabilities.has("email.send"):
            return None

        stream_id = memory.get("stream_id", memory.get("id", 0))

        return OpportunityCandidate(
            opportunity_key=generate_opportunity_key(
                opportunity_type="capability_gap",
                subject_kind="general",
                subject_id="email",
                evidence=content[:50],
                action="configure_email",
            ),
            opportunity_type="capability_gap",
            title="建议配置邮件工具",
            reason="你提到了邮件相关需求，但当前没有可用邮件发送能力。",
            suggestion="配置邮件工具后，我可以帮你起草和发送邮件。",
            subject_kind="general",
            source_stream_ids=(stream_id,) if stream_id else (),
            evidence=({"text": content[:200], "stream_id": stream_id},),
            suggested_action="configure_email_tool",
            action_level=1,
            required_capabilities=("email.send",),
            missing_capabilities=("email.send",),
            confidence=0.7,
            utility=0.75,
            urgency=0.5,
            risk_level="medium",
        )

    def _check_github_gap(
        self,
        content: str,
        memory: Mapping[str, Any],
        capabilities: CapabilitySnapshot | None,
    ) -> OpportunityCandidate | None:
        """Check if GitHub capability is missing."""
        if capabilities and capabilities.has("github.issue.create"):
            return None

        stream_id = memory.get("stream_id", memory.get("id", 0))

        return OpportunityCandidate(
            opportunity_key=generate_opportunity_key(
                opportunity_type="capability_gap",
                subject_kind="general",
                subject_id="github",
                evidence=content[:50],
                action="configure_github",
            ),
            opportunity_type="capability_gap",
            title="建议配置GitHub工具",
            reason="你提到了GitHub相关需求，但当前没有可用GitHub集成。",
            suggestion="配置GitHub工具后，我可以帮你创建issue和review PR。",
            subject_kind="general",
            source_stream_ids=(stream_id,) if stream_id else (),
            evidence=({"text": content[:200], "stream_id": stream_id},),
            suggested_action="configure_github_tool",
            action_level=1,
            required_capabilities=("github.issue.create",),
            missing_capabilities=("github.issue.create",),
            confidence=0.65,
            utility=0.7,
            urgency=0.4,
            risk_level="medium",
        )

    def _matches_any(self, text: str, patterns: list[str]) -> bool:
        """Check if text matches any pattern."""
        for pattern in patterns:
            if re.search(pattern, text, re.IGNORECASE):
                return True
        return False


class HabitAutomationDetector:
    """Detects opportunities for automating recurring habits.

    Per spec section 10.4.
    """

    name = "habit_automation"

    # Periodicity patterns
    PERIODICITY_PATTERNS = [
        r"每天",
        r"每晚",
        r"每周",
        r"每周日",
        r"周日晚",
        r"每月",
        r"daily",
        r"every day",
        r"weekly",
        r"every.*sunday",
        r"monthly",
        r"every week",
    ]

    # Automation action verbs
    AUTOMATION_VERBS = [
        r"创建",
        r"整理",
        r"生成",
        r"检查",
        r"总结",
        r"提醒",
        r"write",
        r"create",
        r"generate",
        r"check",
        r"review",
        r"summarize",
        r"remind",
    ]

    def detect(
        self,
        context: Any,
        memories: Sequence[Mapping[str, Any]],
    ) -> list[OpportunityCandidate]:
        """Detect automatable habits from memories."""
        candidates = []

        # Get habit-related memories
        habit_memories = []
        for memory in memories:
            category = memory.get("category_id", "")
            content = memory.get("content", "")

            # Skip AI thinking
            if category in SKIP_CATEGORIES:
                continue

            if not content:
                continue

            # Check for periodicity patterns
            if self._has_periodicity(content):
                habit_memories.append(memory)

        if len(habit_memories) >= 1:
            # Note: with current stream model, habits may collapse into single current version.
            # So we trigger on >= 1 strong periodicity pattern instead of >= 2.
            # Confidence is adjusted based on count.
            candidate = self._create_automation_opportunity(habit_memories, context)
            if candidate:
                candidates.append(candidate)

        return candidates

    def _has_periodicity(self, content: str) -> bool:
        """Check if content has periodicity patterns."""
        for pattern in self.PERIODICITY_PATTERNS:
            if re.search(pattern, content, re.IGNORECASE):
                return True
        return False

    def _create_automation_opportunity(
        self,
        memories: list[Mapping[str, Any]],
        context: Any,
    ) -> OpportunityCandidate | None:
        """Create an automation opportunity from habit memories."""
        # Check if automation.create is available
        capabilities: CapabilitySnapshot | None = None
        available_caps: tuple[str, ...] = ()
        required_caps: tuple[str, ...] = ("automation.create",)
        missing_caps: tuple[str, ...] = ("automation.create",)

        if hasattr(context, "capabilities") and context.capabilities:
            capabilities = context.capabilities
            if capabilities.has("automation.create"):
                available_caps = ("automation.create",)
                missing_caps = ()

        # Always create opportunity - with missing_capabilities if not available
        stream_ids = tuple(m.get("stream_id", m.get("id", 0)) for m in memories)
        evidence = tuple(
            {"text": m.get("content", "")[:100], "stream_id": m.get("stream_id", 0)}
            for m in memories
        )

        # Detect periodicity type
        first_content = memories[0].get("content", "")
        if "周" in first_content or "week" in first_content.lower():
            periodicity = "weekly"
        elif "每天" in first_content or "daily" in first_content.lower():
            periodicity = "daily"
        else:
            periodicity = "periodic"

        # Adjust confidence based on habit count
        # With >= 1 requirement, single habits get lower confidence
        confidence = 0.75 if len(memories) >= 2 else 0.6

        # Adjust suggestion based on capability availability
        if missing_caps:
            suggestion = f"建议启用自动化能力来创建{periodicity}提醒，简化你的工作流程。"
        else:
            suggestion = f"我可以帮你创建一个{periodicity}自动化提醒，简化你的工作流程。"

        return OpportunityCandidate(
            opportunity_key=generate_opportunity_key(
                opportunity_type="habit_automation",
                subject_kind="workflow",
                subject_id=periodicity,
                evidence=memories[0].get("content", "")[:50],
                action="create_recurring_reminder",
            ),
            opportunity_type="habit_automation",
            title=f"建议创建{periodicity}自动化",
            reason=f"你表达了{periodicity}行为模式，这可能是自动化的好机会。",
            suggestion=suggestion,
            subject_kind="workflow",
            source_stream_ids=stream_ids,
            evidence=evidence,
            suggested_action="create_recurring_reminder",
            action_level=1,
            confidence=confidence,
            utility=0.8,
            urgency=0.5,
            intrusiveness=0.2,
            risk_level="low",
            required_capabilities=required_caps,
            available_capabilities=available_caps,
            missing_capabilities=missing_caps,
        )


class ForgottenIntentDetector:
    """Detects forgotten intents that need follow-up.

    Per spec section 10.5.
    """

    name = "forgotten_intent"

    # Intent patterns per spec section 10.5
    INTENT_PATTERNS = [
        r"打算",
        r"准备",
        r"要.*开始",
        r"计划.*开始",
        r"想开始",
        r"I plan to",
        r"I intend to",
        r"I want to start",
        r"plan to",
    ]

    # Follow-up indicators
    FOLLOWUP_PATTERNS = [
        r"已完成",
        r"done",
        r"完成了",
        r"已经.*开始",
        r"开始了",
        r"started",
        r"取消",
        r"不做了",
        r"算了",
        r"progress",
        r"进展",
    ]

    # Default follow-up days per spec section 10.5
    DEFAULT_FOLLOWUP_DAYS = 14

    def detect(
        self,
        context: Any,
        memories: Sequence[Mapping[str, Any]],
    ) -> list[OpportunityCandidate]:
        """Detect forgotten intents from memories."""
        candidates = []

        now = context.now if hasattr(context, "now") else datetime.now(timezone.utc)

        for memory in memories:
            category = memory.get("category_id", "")
            content = memory.get("content", "")

            # Skip AI thinking
            if category in SKIP_CATEGORIES:
                continue

            if not content:
                continue

            # Check for intent patterns
            if self._has_intent_pattern(content):
                # Check if past the follow-up threshold
                recorded_at = self._get_recorded_at(memory)
                if recorded_at:
                    days_since = (now - recorded_at).days
                    if days_since >= self.DEFAULT_FOLLOWUP_DAYS:
                        # Check if there's follow-up
                        if not self._has_followup(content, memories):
                            candidate = self._create_intent_opportunity(
                                memory, days_since, context
                            )
                            if candidate:
                                candidates.append(candidate)

        return candidates

    def _has_intent_pattern(self, content: str) -> bool:
        """Check if content has intent patterns."""
        for pattern in self.INTENT_PATTERNS:
            if re.search(pattern, content):
                return True
        return False

    def _has_followup(self, intent_content: str, memories: list[Mapping[str, Any]]) -> bool:
        """Check if there's follow-up to the intent."""
        for memory in memories:
            content = memory.get("content", "")
            if content == intent_content:
                continue

            # Check if follow-up pattern exists
            for pattern in self.FOLLOWUP_PATTERNS:
                if re.search(pattern, content, re.IGNORECASE):
                    return True

        return False

    def _get_recorded_at(self, memory: Mapping[str, Any]) -> datetime | None:
        """Get recorded_at datetime from memory."""
        recorded_str = memory.get("recorded_at")
        if not recorded_str:
            return None

        try:
            # Handle ISO format
            if "T" in recorded_str:
                dt = datetime.fromisoformat(recorded_str.replace("Z", "+00:00"))
            else:
                # Handle SQLite format "2026-05-18 04:09:50" -> add T and timezone
                dt = datetime.fromisoformat(recorded_str.replace(" ", "T") + "+00:00")

            # Ensure timezone-aware (compare with context.now which is UTC-aware)
            if dt.tzinfo is None:
                dt = dt.replace(tzinfo=timezone.utc)

            return dt
        except Exception:
            return None

    def _create_intent_opportunity(
        self,
        memory: Mapping[str, Any],
        days_since: int,
        context: Any,
    ) -> OpportunityCandidate | None:
        """Create an opportunity for forgotten intent."""
        content = memory.get("content", "")
        stream_id = memory.get("stream_id", memory.get("id", 0))

        return OpportunityCandidate(
            opportunity_key=generate_opportunity_key(
                opportunity_type="forgotten_intent",
                subject_kind="owner",
                subject_id="primary",
                evidence=content[:50],
                action="ask_progress_or_reminder",
            ),
            opportunity_type="forgotten_intent",
            title="提醒跟进计划",
            reason=f"你{self.DEFAULT_FOLLOWUP_DAYS}天前提到\"{content[:30]}...\"，最近还没有后续记录。",
            suggestion="是否还要继续？我可以帮你设一个轻量提醒，或者拆成本周第一步。",
            subject_kind="owner",
            source_stream_ids=(stream_id,) if stream_id else (),
            evidence=({"text": content[:200], "stream_id": stream_id},),
            suggested_action="ask_progress_or_reminder",
            action_level=0,
            confidence=0.75,
            utility=0.7,
            urgency=0.5,
            intrusiveness=0.1,
            risk_level="low",
        )


class ProgressCheckDetector:
    """Detects long-term goals that need progress checks.

    Per spec section 10.6.
    """

    name = "progress_check"

    # Category thresholds per spec section 10.6
    THRESHOLDS = {
        "project": 14,
        "goal": 14,
        "career": 30,
        "health": 14,
        "paper": 14,
        "thesis": 14,
    }

    # Progress-related categories
    PROGRESS_CATEGORIES = frozenset({
        "goal",
        "project",
        "career",
        "health",
    })

    def detect(
        self,
        context: Any,
        memories: Sequence[Mapping[str, Any]],
    ) -> list[OpportunityCandidate]:
        """Detect goals/projects that need progress checks."""
        candidates = []

        now = context.now if hasattr(context, "now") else datetime.now(timezone.utc)

        for memory in memories:
            category = memory.get("category_id", "")
            content = memory.get("content", "")

            # Skip AI thinking
            if category in SKIP_CATEGORIES:
                continue

            if not content:
                continue

            # Check if it's a progress-related category
            if category in self.PROGRESS_CATEGORIES:
                threshold = self._get_threshold(category, content)
                recorded_at = self._get_recorded_at(memory)

                if recorded_at:
                    days_since = (now - recorded_at).days
                    if days_since >= threshold:
                        # Check if there's recent progress
                        if not self._has_recent_progress(content, memories):
                            candidate = self._create_progress_opportunity(
                                memory, days_since, context
                            )
                            if candidate:
                                candidates.append(candidate)

        return candidates

    def _get_threshold(self, category: str, content: str) -> int:
        """Get threshold days for category."""
        # Check for paper/thesis
        if "paper" in content.lower() or "论文" in content or "thesis" in content.lower():
            return 14

        return self.THRESHOLDS.get(category, 14)

    def _has_recent_progress(
        self, goal_content: str, memories: list[Mapping[str, Any]]
    ) -> bool:
        """Check if there's recent progress on the goal."""
        # Extract key words from goal
        keywords = self._extract_keywords(goal_content)

        for memory in memories:
            content = memory.get("content", "")
            # Skip if same as goal
            if content == goal_content:
                continue

            # Check for progress indicators
            if any(kw in content for kw in keywords):
                recorded_at = self._get_recorded_at(memory)
                if recorded_at:
                    # Check if within last 7 days
                    now = datetime.now(timezone.utc)
                    if (now - recorded_at).days <= 7:
                        return True

        return False

    def _extract_keywords(self, content: str) -> list[str]:
        """Extract keywords from goal content."""
        # Simple keyword extraction - remove common words
        stop_words = {"的", "是", "在", "我", "要", "想", "会", "可以", "the", "a", "is", "to", "i", "want"}
        words = re.findall(r"[\w]+", content)
        return [w for w in words if len(w) > 2 and w not in stop_words][:5]

    def _get_recorded_at(self, memory: Mapping[str, Any]) -> datetime | None:
        """Get recorded_at datetime from memory."""
        recorded_str = memory.get("recorded_at")
        if not recorded_str:
            return None

        try:
            if "T" in recorded_str:
                dt = datetime.fromisoformat(recorded_str.replace("Z", "+00:00"))
            else:
                # Handle SQLite format "2026-05-18 04:09:50" -> add T and timezone
                dt = datetime.fromisoformat(recorded_str.replace(" ", "T") + "+00:00")

            # Ensure timezone-aware (compare with context.now which is UTC-aware)
            if dt.tzinfo is None:
                dt = dt.replace(tzinfo=timezone.utc)

            return dt
        except Exception:
            return None

    def _create_progress_opportunity(
        self,
        memory: Mapping[str, Any],
        days_since: int,
        context: Any,
    ) -> OpportunityCandidate | None:
        """Create a progress check opportunity."""
        content = memory.get("content", "")
        stream_id = memory.get("stream_id", memory.get("id", 0))

        return OpportunityCandidate(
            opportunity_key=generate_opportunity_key(
                opportunity_type="progress_check",
                subject_kind="project",
                subject_id=content[:20],
                evidence=content[:50],
                action="ask_goal_progress",
            ),
            opportunity_type="progress_check",
            title="目标进度询问",
            reason=f"你的\"{content[:30]}...\"目标已经有一段时间没有更新。",
            suggestion="当前进展如何？需要我帮你拆下一步任务吗？",
            subject_kind="project",
            source_stream_ids=(stream_id,) if stream_id else (),
            evidence=({"text": content[:200], "stream_id": stream_id},),
            suggested_action="ask_goal_progress",
            action_level=0,
            confidence=0.7,
            utility=0.75,
            urgency=0.4,
            intrusiveness=0.1,
            risk_level="low",
        )
