"""Opportunity Engine, Policy, and Formatter.

Per spec section 6: Core components for opportunity discovery system.
"""

from __future__ import annotations

import dataclasses
import hashlib
import re
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from typing import Any, Callable, Iterable, Mapping, Sequence

from .opportunity_models import (
    Opportunity,
    OpportunityCandidate,
    OpportunityContext,
)


# Per spec section 11.1: Scoring weights
SCORE_WEIGHTS = {
    "confidence": 0.35,
    "utility": 0.25,
    "urgency": 0.20,
    "tool_readiness": 0.10,
    "intrusiveness": 0.10,  # Negative weight
}

RISK_PENALTIES = {
    "low": 0.0,
    "medium": 0.15,
    "high": 0.35,
}

# Per spec section 11.2: Score thresholds by trigger
THRESHOLDS = {
    "explicit": 0.45,
    "prefetch": 0.70,
    "turn_start": 0.80,
}


def generate_opportunity_key(
    opportunity_type: str,
    subject_kind: str,
    subject_id: str | None,
    evidence: str,
    action: str,
) -> str:
    """Generate a stable opportunity_key per spec section 7.4.

    Format: <type>:<subject-kind>:<subject-id>:<hash>:<action>

    The evidence is hashed to create a stable but compact key.
    """
    # Hash the evidence for compactness
    evidence_hash = hashlib.sha1(evidence.encode()).hexdigest()[:12]

    subject_id_part = subject_id or "none"

    return f"{opportunity_type}:{subject_kind}:{subject_id_part}:{evidence_hash}:{action}"


class OpportunityPolicy:
    """Policy engine for opportunity filtering and scoring.

    Per spec section 11.
    """

    explicit_threshold: float = 0.45
    prefetch_threshold: float = 0.70
    turn_start_threshold: float = 0.80

    # Per spec section 11.3: Throttling rules
    shown_cooldown_hours: int = 24
    dismiss_throttle_count: int = 2

    def calculate_score(self, candidate: OpportunityCandidate) -> float:
        """Calculate opportunity score per spec section 11.1.

        score =
          confidence * 0.35
        + utility * 0.25
        + urgency * 0.20
        + tool_readiness * 0.10
        - intrusiveness * 0.10
        - risk_penalty
        """
        # Calculate tool_readiness
        if not candidate.required_capabilities:
            tool_readiness = 1.0
        elif not candidate.missing_capabilities:
            tool_readiness = 1.0
        elif all(c in candidate.available_capabilities for c in candidate.required_capabilities):
            tool_readiness = 1.0
        elif any(c in candidate.available_capabilities for c in candidate.required_capabilities):
            tool_readiness = 0.5
        else:
            tool_readiness = 0.2

        # Get risk penalty
        risk_penalty = RISK_PENALTIES.get(candidate.risk_level, 0.0)

        score = (
            candidate.confidence * SCORE_WEIGHTS["confidence"]
            + candidate.utility * SCORE_WEIGHTS["utility"]
            + candidate.urgency * SCORE_WEIGHTS["urgency"]
            + tool_readiness * SCORE_WEIGHTS["tool_readiness"]
            - candidate.intrusiveness * SCORE_WEIGHTS["intrusiveness"]
            - risk_penalty
        )

        return max(0.0, min(1.0, score))

    def pass_threshold(
        self,
        candidate: OpportunityCandidate | dict,
        trigger: str,
    ) -> bool:
        """Check if candidate passes the threshold for the given trigger.

        Per spec section 11.2 and 11.4.
        """
        # Get score from candidate
        if hasattr(candidate, "score"):
            score = candidate.score
        elif isinstance(candidate, dict):
            score = candidate.get("score", self.calculate_score_from_dict(candidate))
        else:
            # Fallback: calculate from attributes
            score = self.calculate_score(candidate)

        threshold = THRESHOLDS.get(trigger, self.explicit_threshold)

        # Per spec section 11.4: high risk only on explicit
        if hasattr(candidate, "risk_level"):
            risk_level = candidate.risk_level
        elif isinstance(candidate, dict):
            risk_level = candidate.get("risk_level", "low")
        else:
            risk_level = "low"

        if risk_level == "high" and trigger != "explicit":
            return False

        return score >= threshold

    def calculate_score_from_dict(self, data: dict) -> float:
        """Calculate score from a dictionary (for non-dataclass opportunities)."""
        required = data.get("required_capabilities", [])
        available = data.get("available_capabilities", [])
        missing = data.get("missing_capabilities", [])

        if not required:
            tool_readiness = 1.0
        elif not missing:
            tool_readiness = 1.0
        elif all(c in available for c in required):
            tool_readiness = 1.0
        elif any(c in available for c in required):
            tool_readiness = 0.5
        else:
            tool_readiness = 0.2

        risk_penalty = RISK_PENALTIES.get(data.get("risk_level", "low"), 0.0)

        return max(0.0, min(1.0,
            data.get("confidence", 0) * SCORE_WEIGHTS["confidence"]
            + data.get("utility", 0) * SCORE_WEIGHTS["utility"]
            + data.get("urgency", 0) * SCORE_WEIGHTS["urgency"]
            + tool_readiness * SCORE_WEIGHTS["tool_readiness"]
            - data.get("intrusiveness", 0) * SCORE_WEIGHTS["intrusiveness"]
            - risk_penalty
        ))

    def should_show_after_dismiss(self, dismissed_count: int) -> bool:
        """Per spec section 11.3: after 2 dismisses, don't show unless explicit ask."""
        return dismissed_count < self.dismiss_throttle_count

    def can_show_type_in_session(
        self,
        opportunity_type: str,
        shown_types: set[str],
    ) -> bool:
        """Per spec section 11.3: same type only once per session."""
        return opportunity_type not in shown_types

    def within_shown_cooldown(
        self,
        last_shown_at: datetime | str | None,
        now: datetime,
    ) -> bool:
        """Per spec section 11.3: 24h cooldown after shown."""
        if last_shown_at is None:
            return False

        if isinstance(last_shown_at, str):
            last_shown_at = datetime.fromisoformat(last_shown_at.replace("Z", "+00:00"))

        cooldown = timedelta(hours=self.shown_cooldown_hours)
        return now - last_shown_at < cooldown


class OpportunityFormatter:
    """Formats opportunities for different output contexts.

    Per spec section 6: OpportunityFormatter
    """

    # Persona-aware wording overrides per spec section 12
    _PERSONA_WORDING: dict[str, dict[str, dict[str, tuple[str, str]]]] = {
        "ai_companion": {
            "forgotten_intent": {
                "zh": ("你之前想做的事", "我记得你之前提到过想做这件事，现在还有兴趣吗？"),
                "en": ("Something you wanted to do", "You mentioned this before — still interested?"),
            },
            "progress_check": {
                "zh": ("关心你的进展", "你之前提过，想了解一下进展怎么样了"),
                "en": ("How's it going?", "You mentioned this earlier — how is it going?"),
            },
            "habit_automation": {
                "zh": ("让生活更轻松", "这个习惯可以帮你减少疲劳，要不要试试？"),
                "en": ("Make life easier", "This habit could help reduce stress. Want to try?"),
            },
            "capability_gap": {
                "zh": ("你感兴趣的事", "我注意到你提到过想学这个，要一起看看吗？"),
                ("en"): ("Something you are into", "I noticed you wanted to learn this — shall we explore?"),
            },
            "emotional_followup": {
                "zh": ("想关心你一下", "你之前提到一些情绪上的事，我在这里陪着你"),
                ("en"): ("Just checking in", "You shared some feelings earlier — I am here for you"),
            },
        },
        "life_manager": {
            "forgotten_intent": {
                "zh": ("待办提醒", "你之前设定了这个目标，需要帮你安排时间吗？"),
                "en": ("Task reminder", "You set this goal earlier — need help scheduling it?"),
            },
            "progress_check": {
                "zh": ("进度检查", "这个任务已经有一段时间没有推进了"),
                "en": ("Progress check", "This task has not moved forward in a while"),
            },
            "habit_automation": {
                "zh": ("习惯优化建议", "检测到重复行为，可以自动化的日常任务"),
                "en": ("Habit optimization", "Detected recurring task — could be automated"),
            },
            "capability_gap": {
                "zh": ("能力提升计划", "可以安排在日程中，花点时间学习新技能"),
                ("en"): ("Skill plan", "Could schedule time to learn this new skill"),
            },
            "emotional_followup": {
                "zh": ("情绪状态记录", "你的情绪状态变化值得留意，建议保持规律作息"),
                ("en"): ("Mood check", "Your mood trends are worth noting — consider a consistent routine"),
            },
        },
        "intern": {
            "forgotten_intent": {
                "zh": ("未完成任务", "之前发起过但还没有完成的任务项"),
                ("en"): ("Unfinished task", "Task was initiated but not completed"),
            },
            "progress_check": {
                "zh": ("任务跟进", "这个任务长期无更新，建议检查状态"),
                ("en"): ("Task follow-up", "No updates for a while — suggest checking status"),
            },
            "habit_automation": {
                "zh": ("操作模式检测", "检测到重复手工操作，可以进行自动化"),
                ("en"): ("Pattern detected", "Repetitive manual operation detected — could be automated"),
            },
            "capability_gap": {
                "zh": ("技术能力缺口", "当前工作流缺少这项能力，需要补充"),
                ("en"): ("Capability gap", "Current workflow lacks this capability — needs addressing"),
            },
            "emotional_followup": {
                "zh": ("工作状态相关", "注意工作压力对效率的影响"),
                ("en"): ("Work status", "Work stress may be affecting productivity"),
            },
        },
    }

    def _apply_persona_wording(
        self,
        data: dict,
        persona_key: str | None,
        opportunity_type: str,
        locale: str,
    ) -> dict:
        """Override opportunity wording based on persona.

        Returns the data dict with potentially modified title/suggestion.
        """
        if persona_key is None:
            return data
        persona_wording = self._PERSONA_WORDING.get(persona_key)
        if persona_wording is None:
            return data
        type_wording = persona_wording.get(opportunity_type)
        if type_wording is None:
            return data
        pair = type_wording.get(locale, type_wording.get("en"))
        if pair is None:
            return data
        # Copy so the original is not mutated
        result = dict(data)
        result["title"] = pair[0]
        result["suggestion"] = pair[1]
        return result

    def format_suggestion(
        self,
        opportunity: Opportunity | dict,
        locale: str = "zh",
        persona_key: str | None = None,
    ) -> dict:
        """Format a single opportunity for tool response.

        Per spec section 13.3. When persona_key is provided, wording
        is adjusted per persona style (spec section 12).
        """
        # Handle both dataclass and dict
        if hasattr(opportunity, "__dict__"):
            data = {
                "id": opportunity.id,
                "type": opportunity.opportunity_type,
                "title": opportunity.title,
                "reason": opportunity.reason,
                "suggestion": opportunity.suggestion,
                "score": opportunity.score,
                "confidence": opportunity.confidence,
                "urgency": opportunity.urgency,
                "risk_level": opportunity.risk_level,
                "suggested_action": opportunity.suggested_action,
                "action_level": opportunity.action_level,
                "required_capabilities": list(opportunity.required_capabilities),
                "missing_capabilities": list(opportunity.missing_capabilities),
                "source_stream_ids": list(opportunity.source_stream_ids),
            }
        else:
            data = {
                "id": opportunity.get("id"),
                "type": opportunity.get("opportunity_type"),
                "title": opportunity.get("title"),
                "reason": opportunity.get("reason"),
                "suggestion": opportunity.get("suggestion"),
                "score": opportunity.get("score"),
                "confidence": opportunity.get("confidence"),
                "urgency": opportunity.get("urgency"),
                "risk_level": opportunity.get("risk_level"),
                "suggested_action": opportunity.get("suggested_action"),
                "action_level": opportunity.get("action_level"),
                "required_capabilities": opportunity.get("required_capabilities", []),
                "missing_capabilities": opportunity.get("missing_capabilities", []),
                "source_stream_ids": opportunity.get("source_stream_ids", []),
            }

        # Per spec section 17.3: brief evidence snippet
        if hasattr(opportunity, "evidence"):
            evidence = opportunity.evidence
        else:
            evidence = opportunity.get("evidence", [])

        if evidence:
            first_evidence = evidence[0] if isinstance(evidence, (list, tuple)) else evidence
            if isinstance(first_evidence, dict):
                text = first_evidence.get("text", "")[:100]
                if text:
                    data["evidence_snippet"] = text

        # Persona-aware wording override (spec section 12)
        if persona_key is not None:
            opp_type = data.get("type", "")
            data = self._apply_persona_wording(data, persona_key, opp_type, locale)

        return data

    def format_suggestion_list(
        self,
        opportunities: list[Opportunity | dict],
        locale: str = "zh",
        count: int | None = None,
    ) -> dict:
        """Format multiple opportunities for tool response.

        Per spec section 13.3.
        """
        suggestions = [self.format_suggestion(o, locale) for o in opportunities]

        result = {
            "suggestions": suggestions,
            "count": count or len(suggestions),
        }

        # Per spec section 13.3: backward compatible suggestion field
        if suggestions:
            result["suggestion"] = suggestions[0].get("suggestion", "")

        return result

    def format_contextual_suggestion(
        self,
        opportunity: Opportunity | dict,
        locale: str = "zh",
        persona_key: str | None = None,
    ) -> dict:
        """Format for prefetch injection.

        Per spec section 15.2.
        """
        formatted = self.format_suggestion(opportunity, locale, persona_key=persona_key)

        # Make it concise for injection
        return {
            "title": formatted.get("title"),
            "suggestion": formatted.get("suggestion"),
            "type": formatted.get("type"),
            "score": formatted.get("score"),
        }

    def format_injection_text(
        self,
        opportunities: list[Opportunity | dict],
        locale: str = "zh",
        persona_key: str | None = None,
    ) -> str:
        """Format opportunities as text for injection into memory context.

        Per spec section 15.2.
        """
        if not opportunities:
            return ""

        lines = ["\n\nPossible suggestions:"]
        for opp in opportunities[:1]:  # Max 1 per spec section 15.2
            formatted = self.format_contextual_suggestion(opp, locale, persona_key=persona_key)
            lines.append(f"- {formatted['title']}")
            lines.append(f"  {formatted['suggestion']}")

        return "\n".join(lines)


class OpportunityEngine:
    """Orchestrates opportunity detection, filtering, and persistence.

    Per spec section 6: OpportunityEngine
    """

    def __init__(
        self,
        detectors: list[Any] | None = None,
        repository: Any | None = None,
        policy: OpportunityPolicy | None = None,
        formatter: OpportunityFormatter | None = None,
    ) -> None:
        """Initialize the engine with detectors and components."""
        self.detectors = detectors or []
        self.repository = repository
        self.policy = policy or OpportunityPolicy()
        self.formatter = formatter or OpportunityFormatter()

    def scan(
        self,
        context: OpportunityContext,
        memories: Sequence[Mapping[str, Any]],
    ) -> list[OpportunityCandidate]:
        """Scan memories with all detectors.

        Per spec section 6.3.
        """
        candidates = []

        for detector in self.detectors:
            try:
                detected = detector.detect(context, memories)
                candidates.extend(detected)
            except Exception:
                # Per spec: detector failure should not break scan
                import logging
                logging.getLogger(__name__).warning(
                    f"Detector {getattr(detector, 'name', 'unknown')} failed"
                )

        return candidates

    def scan_and_upsert(
        self,
        context: OpportunityContext,
        memories: Sequence[Mapping[str, Any]],
    ) -> list[Opportunity]:
        """Scan memories and persist candidates.

        Per spec section 6.3.
        """
        if self.repository is None:
            return []

        candidates = self.scan(context, memories)
        persisted = []

        for candidate in candidates:
            try:
                opp = self.repository.upsert_candidate(candidate, context.owner_user_id)
                persisted.append(opp)
            except Exception:
                import logging
                logging.getLogger(__name__).warning(
                    f"Failed to upsert candidate {candidate.opportunity_key}"
                )

        return persisted

    def list_suggestions(
        self,
        owner_user_id: int,
        trigger: str = "explicit",
        *,
        limit: int = 5,
        now: datetime | None = None,
        opportunity_type: str | None = None,
        persona_weights: dict[str, Any] | None = None,
    ) -> list[dict]:
        """List active opportunities for display.

        Per spec section 6.3: User explicit request flow.

        When persona_weights is provided, opportunity scores are boosted
        by persona opportunity_type_weights BEFORE threshold filtering
        and type-dedup ordering, so the persona can influence which
        opportunities are selected (spec section 12).
        """
        if self.repository is None:
            return []

        if now is None:
            now = datetime.now(timezone.utc)

        # Get active opportunities
        active = self.repository.list_active(
            owner_user_id,
            limit=limit * 2,  # Get more, filter below
            now=now,
            opportunity_type=opportunity_type,
        )

        # Extract persona_key from weights for persona-aware wording (spec section 12)
        persona_key: str | None = None
        if persona_weights is not None:
            persona_key = persona_weights.get("persona_key")
            active = self._apply_persona_scores(active, persona_weights)
            active.sort(key=lambda o: o.score, reverse=True)

        # Filter by threshold and risk
        shown_types: set[str] = set()
        filtered = []

        for opp in active:
            # Per spec 11.3: same type per session
            if not self.policy.can_show_type_in_session(opp.opportunity_type, shown_types):
                continue

            # Per spec 11.3: dismiss throttle
            if not self.policy.should_show_after_dismiss(opp.dismissed_count):
                continue

            # Per spec 11.3: shown cooldown
            if self.policy.within_shown_cooldown(opp.last_shown_at, now):
                continue

            # Per spec 11.2: threshold (uses boosted score)
            if not self.policy.pass_threshold(opp, trigger):
                continue

            filtered.append(self.formatter.format_suggestion(opp, persona_key=persona_key))
            shown_types.add(opp.opportunity_type)

            if len(filtered) >= limit:
                break

        return filtered

    @staticmethod
    def _apply_persona_scores(
        opportunities: list[Any],
        persona_weights: dict[str, Any],
    ) -> list[Any]:
        """Apply persona opportunity_type_weights to opportunity scores.

        Returns a new list with boosted/penalised copies since Opportunity
        is a frozen dataclass. Strongly aligned types (+0.15), medium (+0.08),
        penalises weakly aligned (-0.05).
        """
        type_weights = persona_weights.get("opportunity_type_weights", {})
        if not type_weights:
            return opportunities
        result = []
        for opp in opportunities:
            weight = type_weights.get(opp.opportunity_type, 0.0)
            if weight >= 0.8:
                result.append(dataclasses.replace(opp, score=min(1.0, opp.score + 0.15)))
            elif weight >= 0.5:
                result.append(dataclasses.replace(opp, score=min(1.0, opp.score + 0.08)))
            elif weight < 0.2:
                result.append(dataclasses.replace(opp, score=max(0.0, opp.score - 0.05)))
            else:
                result.append(opp)
        return result

    def get_contextual_suggestion(
        self,
        owner_user_id: int,
        query: str,
        *,
        now: datetime | None = None,
        persona_weights: dict[str, Any] | None = None,
    ) -> dict | None:
        """Get a single contextual suggestion for prefetch injection.

        Per spec section 6.3: Dynamic injection flow.
        Per spec section 15.1: only inject if opportunity is relevant to query.

        When persona_weights is provided, opportunity scores are boosted
        BEFORE threshold filtering so the persona can influence which
        opportunity matches (spec section 12).
        """
        if self.repository is None:
            return None

        if now is None:
            now = datetime.now(timezone.utc)

        # Per spec 15.1: generic queries should not trigger injection
        # Check if query is too generic before scanning opportunities
        if not query or self._is_generic_query(query):
            return None

        # Per spec 15.1: strict conditions for injection
        # Get top opportunities
        active = self.repository.list_active(
            owner_user_id,
            limit=5,  # Get more to filter by relevance
            now=now,
        )

        # Extract persona_key for persona-aware wording (spec section 12)
        persona_key: str | None = None
        if persona_weights is not None:
            persona_key = persona_weights.get("persona_key")
            active = self._apply_persona_scores(active, persona_weights)
            active.sort(key=lambda o: o.score, reverse=True)

        for opp in active:
            # Must pass prefetch threshold (uses boosted score)
            if not self.policy.pass_threshold(opp, trigger="prefetch"):
                continue

            # Per spec 11.4: no high risk in prefetch
            if opp.risk_level == "high":
                continue

            # Per spec 15.1: check query relevance
            # Only inject if opportunity is related to the query
            if not self._is_opportunity_relevant_to_query(opp, query):
                continue

            return self.formatter.format_contextual_suggestion(
                opp, persona_key=persona_key,
            )

        return None

    def _is_generic_query(self, query: str) -> bool:
        """Check if query is too generic for opportunity injection.

        Per spec section 15.1: generic queries like weather should not trigger.
        """
        generic_patterns = {
            "天气", "weather", "temperature", "温度",
            "你好", "hi", "hello", "hey",
            "什么", "what is", "what's",
            "时间", "time", "现在几点",
        }
        query_lower = query.lower()
        # If query is short and matches generic patterns only
        if len(query) < 10:
            for pattern in generic_patterns:
                if pattern in query_lower:
                    return True
        return False

    def _is_opportunity_relevant_to_query(
        self,
        opp: Opportunity,
        query: str,
    ) -> bool:
        """Check if opportunity is relevant to the query.

        Per spec section 15.1: opportunity subject/text should relate to query.
        Uses n-gram sliding window for Chinese to handle common question patterns.
        """
        # Extract opportunity text fields
        opp_text = " ".join([
            opp.title or "",
            opp.reason or "",
            opp.suggestion or "",
        ]).lower()

        query_lower = query.lower()

        # Extract Chinese keywords using n-gram sliding window (2-4 chars)
        # This handles queries like "论文进度怎么样" by extracting
        # "论文", "论文进", "论文进度", "进度", "进度怎", "进度怎么样", etc.
        chinese_keywords = set()
        # Remove question endings first
        query_clean = query_lower
        for suffix in ["怎么样", "如何", "吗", "呢", "好不好", "有没有"]:
            if query_clean.endswith(suffix):
                query_clean = query_clean[:-len(suffix)]

        # Extract n-grams (2-4 characters)
        for length in [2, 3, 4]:
            for i in range(len(query_clean) - length + 1):
                chunk = query_clean[i:i + length]
                # Only include if it contains Chinese characters
                if re.search(r"[一-鿿]", chunk):
                    chinese_keywords.add(chunk)

        # Tokenize English words (simple word splitting)
        english_words = set(w.strip() for w in query_lower.split() if len(w.strip()) >= 2)

        # Check for keyword overlap using substring matching
        significant_matches = 0
        for keyword in chinese_keywords:
            if keyword in opp_text:
                significant_matches += 1
        for word in english_words:
            # Skip common words
            if word in {"the", "a", "an", "is", "are", "to", "of", "for", "and", "in", "on"}:
                continue
            if word in opp_text:
                significant_matches += 1

        # Also check opportunity type relevance with expanded Chinese keywords
        opportunity_keywords = {
            "capability_gap": {
                "calendar", "email", "github", "tool", "功能", "工具", "日历", "邮件",
                "日程", "会议", "安排", "提醒",
            },
            "habit_automation": {
                "weekly", "daily", "recurring", "habit", "每周", "每天", "习惯", "自动化",
                "周记", "整理", "总结",
            },
            "forgotten_intent": {
                "plan", "goal", "intention", "计划", "目标", "打算", "想", "要",
                "准备", "开始",
            },
            "progress_check": {
                "project", "goal", "progress", "项目", "目标", "进度", "完成",
                "论文", "工作", "任务",
            },
        }

        opp_type_keywords = opportunity_keywords.get(opp.opportunity_type, set())

        # Check type match: either Chinese n-grams or English words
        type_match = False
        for keyword in chinese_keywords:
            if keyword in opp_type_keywords:
                type_match = True
                break
        if not type_match:
            for word in english_words:
                if word in opp_type_keywords:
                    type_match = True
                    break

        # Require either keyword overlap or type relevance
        return significant_matches >= 1 or type_match

    def _filter_by_threshold(
        self,
        candidates: list[OpportunityCandidate],
        trigger: str,
    ) -> list[OpportunityCandidate]:
        """Filter candidates by threshold."""
        return [c for c in candidates if self.policy.pass_threshold(c, trigger)]
