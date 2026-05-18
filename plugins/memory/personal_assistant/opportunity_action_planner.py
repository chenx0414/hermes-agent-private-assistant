"""OpportunityActionPlanner - Plans actions from opportunities.

Per spec section 9: Converts Opportunity to OpportunityActionCandidate.
"""

from __future__ import annotations

import hashlib
from dataclasses import dataclass
from typing import Any

from .opportunity_actions import OpportunityActionCandidate
from .opportunity_models import Opportunity


# Score threshold for generating actions
ACTION_MIN_SCORE = 0.3

# Inactive statuses that should not generate actions
INACTIVE_STATUSES = frozenset({
    "completed",
    "expired",
    "invalidated",
    "dismissed",
})


class OpportunityActionPlanner:
    """Plans actions from opportunities.

    Per spec section 9: Responsible for:
    - Selecting action_type
    - Constructing arguments
    - Constructing confirmation_prompt
    - Computing required/missing capabilities
    - Setting execution_mode
    - Generating stable action_key
    """

    def plan(
        self,
        opportunity: Opportunity,
        capabilities: Any = None,
        locale: str = "zh",
    ) -> list[OpportunityActionCandidate]:
        """Plan actions from an opportunity.

        Per spec section 9.2.
        """
        # Skip inactive opportunities
        if opportunity.status in INACTIVE_STATUSES:
            return []

        # Skip low score opportunities
        if opportunity.score < ACTION_MIN_SCORE:
            return []

        # Route to appropriate planner based on opportunity_type
        if opportunity.opportunity_type == "capability_gap":
            return self._plan_capability_gap(opportunity, capabilities, locale)
        elif opportunity.opportunity_type == "habit_automation":
            return self._plan_habit_automation(opportunity, capabilities, locale)
        elif opportunity.opportunity_type == "forgotten_intent":
            return self._plan_forgotten_intent(opportunity, locale)
        elif opportunity.opportunity_type == "progress_check":
            return self._plan_progress_check(opportunity, locale)
        else:
            return []

    def _compute_capabilities(
        self,
        opportunity: Opportunity,
        capabilities: Any | None,
        fallback_to_missing: bool = False,
    ) -> tuple[tuple[str, ...], tuple[str, ...], tuple[str, ...]]:
        """Compute required, available, and missing capabilities.

        Per spec section 9.2.
        """
        # For capability_gap, missing_capabilities are the required ones
        if fallback_to_missing and not opportunity.required_capabilities:
            required = tuple(opportunity.missing_capabilities)
        else:
            required = tuple(opportunity.required_capabilities)

        if capabilities is None:
            # No capability snapshot provided, use opportunity's capabilities
            available = tuple(opportunity.available_capabilities)
            missing = tuple(opportunity.missing_capabilities)
            # If missing is empty, compute from required - available
            if not missing:
                missing = tuple(set(required) - set(available))
        else:
            # Use capability snapshot to get current availability
            available_list = capabilities.get_available() if hasattr(capabilities, 'get_available') else []
            available = tuple(available_list)
            # Compute missing
            missing_set = set(required) - set(available_list)
            missing = tuple(missing_set)

        return required, available, missing

    def _generate_action_key(
        self,
        opportunity: Opportunity,
        action_type: str,
        arguments: dict[str, Any],
        required_capabilities: tuple[str, ...],
    ) -> str:
        """Generate a stable action_key.

        Per spec section 7.2:
        Format: <opportunity_id>:<action_type>:<payload_hash>

        payload_hash is based on stable fields:
        - action_type
        - opportunity_key
        - normalized arguments
        - required_capabilities
        """
        # Build stable payload for hashing
        stable_parts = [
            action_type,
            opportunity.opportunity_key,
            str(sorted(arguments.items())),
            str(sorted(required_capabilities)),
        ]
        payload = "|".join(stable_parts).encode()
        payload_hash = hashlib.sha1(payload).hexdigest()[:8]

        return f"{opportunity.id}:{action_type}:sha1:{payload_hash}"

    def _plan_capability_gap(
        self,
        opportunity: Opportunity,
        capabilities: Any | None,
        locale: str,
    ) -> list[OpportunityActionCandidate]:
        """Plan for capability_gap opportunity.

        Per spec section 9.2 (capability_gap):
        - action_type = setup_capability
        - execution_mode = explain_only
        - required_capabilities = missing_capabilities
        """
        # For capability_gap, use missing_capabilities as required
        required, available, missing = self._compute_capabilities(
            opportunity, capabilities, fallback_to_missing=True
        )

        if not missing:
            return []

        # Determine action type based on suggested_action
        suggested = opportunity.suggested_action or "setup_capability"
        if suggested in ("explain_setup", "setup_capability"):
            action_type = "setup_capability"
        else:
            action_type = suggested

        # Build arguments
        setup_hints = {}
        for cap in missing:
            setup_hints[cap] = f"Configure {cap} capability"

        arguments = {
            "capabilities": list(missing),
            "setup_hints": setup_hints,
            "source_opportunity_type": "capability_gap",
        }

        action_key = self._generate_action_key(
            opportunity, action_type, arguments, required
        )

        # Build confirmation prompt
        if locale == "zh":
            if len(missing) == 1:
                prompt = f"需要配置 {missing[0]} 才能完成此操作。是否查看配置说明？"
            else:
                caps_str = "、".join(missing)
                prompt = f"需要配置 {caps_str} 才能完成此操作。是否查看配置说明？"
        else:
            if len(missing) == 1:
                prompt = f"Configuration for {missing[0]} is needed. View setup instructions?"
            else:
                prompt = f"Configuration for {', '.join(missing)} is needed. View setup instructions?"

        return [
            OpportunityActionCandidate(
                action_key=action_key,
                opportunity_id=opportunity.id,
                owner_user_id=opportunity.owner_user_id,
                action_type=action_type,
                title="配置缺失能力",
                description=f"需要配置: {', '.join(missing)}",
                confirmation_prompt=prompt,
                risk_level="low",
                action_level=1,
                execution_mode="explain_only",
                required_capabilities=required,
                available_capabilities=available,
                missing_capabilities=missing,
                arguments=arguments,
            )
        ]

    def _plan_habit_automation(
        self,
        opportunity: Opportunity,
        capabilities: Any | None,
        locale: str,
    ) -> list[OpportunityActionCandidate]:
        """Plan for habit_automation opportunity.

        Per spec section 9.2 (habit_automation):
        - action_type = create_automation
        - execution_mode = automation_create
        - required_capabilities = ["automation.create"]
        """
        required, available, missing = self._compute_capabilities(opportunity, capabilities)

        # Always require automation.create
        full_required = tuple(set(required + ("automation.create",)))
        full_missing = tuple(set(full_required) - set(available))

        suggested = opportunity.suggested_action or "create_automation"
        if suggested in ("create_recurring_automation", "create_recurring_reminder", "create_automation"):
            action_type = "create_automation"
        else:
            action_type = suggested

        # Build schedule hint from title/reason
        schedule_hint = self._extract_schedule_hint(opportunity, locale)

        # Build arguments
        arguments = {
            "automation_kind": "recurring_reminder",
            "title": opportunity.title,
            "prompt": opportunity.suggestion,
            "schedule_hint": schedule_hint,
            "source_stream_ids": list(opportunity.source_stream_ids),
            "source_opportunity_type": "habit_automation",
        }

        action_key = self._generate_action_key(
            opportunity, action_type, arguments, full_required
        )

        # Build confirmation prompt
        if locale == "zh":
            prompt = f"是否创建「{opportunity.title}」的自动化提醒？"
        else:
            prompt = f"Create automated reminder for '{opportunity.title}'?"

        # Determine risk level
        risk_level = "medium" if "automation.create" in full_missing else "low"

        return [
            OpportunityActionCandidate(
                action_key=action_key,
                opportunity_id=opportunity.id,
                owner_user_id=opportunity.owner_user_id,
                action_type=action_type,
                title=opportunity.title,
                description=opportunity.reason,
                confirmation_prompt=prompt,
                risk_level=risk_level,
                action_level=2,
                execution_mode="automation_create",
                required_capabilities=full_required,
                available_capabilities=available,
                missing_capabilities=full_missing,
                arguments=arguments,
            )
        ]

    def _plan_forgotten_intent(
        self,
        opportunity: Opportunity,
        locale: str,
    ) -> list[OpportunityActionCandidate]:
        """Plan for forgotten_intent opportunity.

        Per spec section 9.2 (forgotten_intent):
        - action_type = ask_followup
        - execution_mode = local_plan
        - required_capabilities = []
        """
        action_type = "ask_followup"

        # Build question from opportunity
        question = self._build_followup_question(opportunity, locale)

        arguments = {
            "question": question,
            "followup_actions": [
                "record_progress",
                "create_reminder_plan",
                "dismiss",
            ],
            "source_opportunity_type": "forgotten_intent",
        }

        action_key = self._generate_action_key(
            opportunity, action_type, arguments, ()
        )

        # Build confirmation prompt
        if locale == "zh":
            prompt = f"是否询问: 「{question}」"
        else:
            prompt = f"Ask follow-up: '{question}'"

        return [
            OpportunityActionCandidate(
                action_key=action_key,
                opportunity_id=opportunity.id,
                owner_user_id=opportunity.owner_user_id,
                action_type=action_type,
                title=opportunity.title,
                description=opportunity.reason,
                confirmation_prompt=prompt,
                risk_level="low",
                action_level=1,
                execution_mode="local_plan",
                required_capabilities=(),
                available_capabilities=(),
                missing_capabilities=(),
                arguments=arguments,
            )
        ]

    def _plan_progress_check(
        self,
        opportunity: Opportunity,
        locale: str,
    ) -> list[OpportunityActionCandidate]:
        """Plan for progress_check opportunity.

        Per spec section 9.2 (progress_check):
        - action_type = ask_progress
        - execution_mode = local_plan
        - required_capabilities = []
        """
        action_type = "ask_progress"

        # Build question from opportunity
        question = self._build_progress_question(opportunity, locale)

        arguments = {
            "question": question,
            "followup_options": [
                "record_progress",
                "break_down_next_step",
                "snooze",
            ],
            "source_opportunity_type": "progress_check",
        }

        action_key = self._generate_action_key(
            opportunity, action_type, arguments, ()
        )

        # Build confirmation prompt
        if locale == "zh":
            prompt = f"是否询问进度: 「{question}」"
        else:
            prompt = f"Check progress: '{question}'"

        return [
            OpportunityActionCandidate(
                action_key=action_key,
                opportunity_id=opportunity.id,
                owner_user_id=opportunity.owner_user_id,
                action_type=action_type,
                title=opportunity.title,
                description=opportunity.reason,
                confirmation_prompt=prompt,
                risk_level="low",
                action_level=1,
                execution_mode="local_plan",
                required_capabilities=(),
                available_capabilities=(),
                missing_capabilities=(),
                arguments=arguments,
            )
        ]

    def _extract_schedule_hint(
        self,
        opportunity: Opportunity,
        locale: str,
    ) -> dict[str, Any]:
        """Extract schedule hint from opportunity title/reason."""
        text = f"{opportunity.title} {opportunity.reason}".lower()

        hint: dict[str, Any] = {}

        # Detect frequency
        if "每天" in text or "daily" in text or "every day" in text:
            hint["frequency"] = "daily"
        elif "每周" in text or "weekly" in text or "every week" in text:
            hint["frequency"] = "weekly"
        elif "每月" in text or "monthly" in text or "every month" in text:
            hint["frequency"] = "monthly"
        else:
            hint["frequency"] = "recurring"

        # Detect day of week
        days = {
            "周日": "sunday", "周天": "sunday",
            "周一": "monday",
            "周二": "tuesday",
            "周三": "wednesday",
            "周四": "thursday",
            "周五": "friday",
            "周六": "saturday",
        }
        for day_zh, day_en in days.items():
            if day_zh in text:
                hint["day_of_week"] = day_en
                break

        # Detect time of day
        times = {
            "早上": "morning", "上午": "morning",
            "中午": "noon", "下午": "afternoon",
            "晚上": "evening", "傍晚": "evening",
        }
        for time_zh, time_en in times.items():
            if time_zh in text:
                hint["time_of_day"] = time_en
                break

        return hint

    def _build_followup_question(
        self,
        opportunity: Opportunity,
        locale: str,
    ) -> str:
        """Build a follow-up question from opportunity."""
        if locale == "zh":
            # Extract the intent from the title
            base = opportunity.title.strip()
            if base:
                return f"你之前提到「{base}」，现在还要继续这个计划吗？"
            else:
                return "你之前的计划，现在还要继续吗？"
        else:
            base = opportunity.title.strip()
            if base:
                return f"You mentioned '{base}' before. Still want to continue?"
            else:
                return "Still want to continue with your previous plan?"

    def _build_progress_question(
        self,
        opportunity: Opportunity,
        locale: str,
    ) -> str:
        """Build a progress check question from opportunity."""
        if locale == "zh":
            base = opportunity.title.strip()
            if base:
                return f"「{base}」的进度如何？"
            else:
                return "当前进度如何？"
        else:
            base = opportunity.title.strip()
            if base:
                return f"How is '{base}' progressing?"
            else:
                return "What's your current progress?"
