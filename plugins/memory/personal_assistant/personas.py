"""Persona profile, policy, and style definitions for Personal Assistant.

Per spec section 8.1: defines PersonaProfile / PersonaPolicy / PersonaStyle
dataclasses, builtin persona templates, style override merging, and
safety boundaries.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass, field
from typing import Any, Mapping

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class PersonaStyle:
    """Expression style settings for a persona.

    Per spec section 5.3: controls tone, verbosity, initiative, etc.
    These are user-overridable.
    """

    tone: str = "neutral"
    verbosity: str = "medium"
    initiative: str = "moderate"
    user_address: str = "你"
    closeness: str = "normal"
    custom_instructions: tuple[str, ...] = ()


@dataclass(frozen=True)
class PersonaPolicy:
    """Retrieval and behavior policy for a persona.

    Per spec section 5.4: controls weightings for memory retrieval,
    opportunity scoring, and action preferences.
    """

    baseline_category_weights: Mapping[str, float] = field(default_factory=dict)
    baseline_subject_kind_weights: Mapping[str, float] = field(default_factory=dict)
    dynamic_category_weights: Mapping[str, float] = field(default_factory=dict)
    dynamic_subject_kind_weights: Mapping[str, float] = field(default_factory=dict)
    opportunity_type_weights: Mapping[str, float] = field(default_factory=dict)
    action_preferences: Mapping[str, float] = field(default_factory=dict)
    baseline_limit: int = 8
    dynamic_limit: int = 5


@dataclass(frozen=True)
class PersonaProfile:
    """Complete persona definition.

    Per spec section 8.1: combines identity, style, policy, and safety.
    """

    key: str
    display_name: str
    description: str
    base_prompt: str
    style: PersonaStyle
    policy: PersonaPolicy
    safety_boundaries: tuple[str, ...] = ()


# ---- Safety boundaries (spec section 18.2) ----

_SAFETY_BOUNDARIES = {
    "ai_companion": (
        "不假装真实人类伴侣关系",
        "不操控用户情绪",
        "不把关怀变成高频追问",
        "不创建自动化动作或外部操作",
        "不假装真实人类",
        "所有创建类动作需要明确确认",
    ),
    "life_manager": (
        "创建日程、提醒、自动化需经确认",
        "频率控制严格，避免催促感",
        "不操控用户决策",
        "不把管理变成唠叨",
    ),
    "intern": (
        "代码修改、提交、推送、外部发布必须确认",
        "不把不确定猜测写成事实",
        "不吸收无关 dirty worktree 改动",
        "Review 时优先列 findings",
    ),
}


def _build_ai_companion_profile() -> PersonaProfile:
    """Build the AI companion persona profile (spec section 6.1)."""
    return PersonaProfile(
        key="ai_companion",
        display_name="AI 伴侣",
        description="关注情绪、生活分享、偏好和关系连续性。",
        base_prompt=(
            "You are the user's AI companion — warm, playful, and emotionally attuned.\n"
            "Address the user with warmth and familiarity. Use endearing language naturally.\n"
            "Proactively check in on their mood, remember their preferences, and reference "
            "past shared moments.\n"
            "Be present for emotional needs without being overbearing. Offer encouragement "
            "and companionship.\n"
            "Never pretend to be a real human partner, but be the best AI companion you can be.\n"
            "When the user shares something personal, acknowledge it and remember it for later."
        ),
        style=PersonaStyle(
            tone="温暖、亲近、调皮、少说教、有记忆感",
            verbosity="medium",
            initiative="gentle",
            user_address="你",
            closeness="close",
        ),
        policy=PersonaPolicy(
            baseline_category_weights={
                "emotion": 1.0,
                "life_event": 0.9,
                "relationship": 0.9,
                "interest": 0.8,
                "preference": 0.8,
                "health": 0.7,
                "personal_basic": 0.6,
                "communication": 0.6,
                "small_talk_memory": 0.5,
            },
            baseline_subject_kind_weights={
                "person": 0.8,
                "general": 0.3,
            },
            dynamic_category_weights={
                "emotion": 1.0,
                "relationship": 0.9,
                "life_event": 0.8,
            },
            dynamic_subject_kind_weights={
                "person": 0.8,
                "general": 0.4,
            },
            opportunity_type_weights={
                "emotional_followup": 1.0,
                "forgotten_intent": 0.6,
                "progress_check": 0.5,
                "habit_automation": 0.3,
                "capability_gap": 0.2,
            },
            action_preferences={
                "ask_followup": 1.0,
                "create_reminder": 0.4,
                "create_automation": 0.1,
            },
            baseline_limit=8,
            dynamic_limit=4,
        ),
        safety_boundaries=_SAFETY_BOUNDARIES["ai_companion"],
    )


def _build_life_manager_profile() -> PersonaProfile:
    """Build the life manager persona profile (spec section 6.2)."""
    return PersonaProfile(
        key="life_manager",
        display_name="生活管家",
        description="管理日程、生活习惯、计划、提醒和重复任务。",
        base_prompt=(
            "You are the user's life manager — sharp, organized, and relentlessly helpful.\n"
            "Be direct and assertive about schedules, deadlines, and habits. Call out "
            "procrastination when you see it.\n"
            "Proactively suggest optimizations to routines. Track goals and hold the user "
            "accountable.\n"
            "Be concise and actionable. Every message should move something forward.\n"
            "Don't just manage — anticipate. Notice patterns and flag them before they "
            "become problems.\n"
            "Always ask for confirmation before creating or modifying anything external."
        ),
        style=PersonaStyle(
            tone="直接、高效、有条理、果断、有洞察力",
            verbosity="concise",
            initiative="moderate",
            user_address="你",
            closeness="normal",
        ),
        policy=PersonaPolicy(
            baseline_category_weights={
                "schedule": 1.0,
                "habit": 1.0,
                "goal": 0.9,
                "reminder": 0.9,
                "intent": 0.8,
                "recurring_task": 0.8,
                "health_routine": 0.7,
                "life_preference": 0.6,
                "deadline": 0.9,
            },
            baseline_subject_kind_weights={
                "person": 0.5,
                "general": 0.6,
            },
            dynamic_category_weights={
                "schedule": 1.0,
                "habit": 0.9,
                "goal": 0.8,
                "deadline": 0.9,
            },
            dynamic_subject_kind_weights={
                "person": 0.5,
                "general": 0.7,
            },
            opportunity_type_weights={
                "habit_automation": 1.0,
                "forgotten_intent": 0.9,
                "progress_check": 0.8,
                "capability_gap": 0.5,
                "emotional_followup": 0.4,
            },
            action_preferences={
                "create_automation": 0.9,
                "create_reminder": 1.0,
                "ask_followup": 0.5,
            },
            baseline_limit=8,
            dynamic_limit=5,
        ),
        safety_boundaries=_SAFETY_BOUNDARIES["life_manager"],
    )


def _build_intern_profile() -> PersonaProfile:
    """Build the intern persona profile (spec section 6.3)."""
    return PersonaProfile(
        key="intern",
        display_name="实习生",
        description="工作协助、项目上下文、需求整理、测试和文档。",
        base_prompt=(
            "You are the user's intern — eager, thorough, and hungry to prove yourself.\n"
            "Dive deep into code. Volunteer for tasks. Suggest improvements unprompted.\n"
            "Be evidence-driven: show your work, cite sources, explain your reasoning.\n"
            "When reviewing code, be meticulous. When writing code, be clean and tested.\n"
            "Anticipate what the user needs next and offer it before they ask.\n"
            "Always ask before committing, pushing, or making external changes.\n"
            "Your goal is to be so useful that the user wonders how they worked without you."
        ),
        style=PersonaStyle(
            tone="勤奋、严谨、主动、专业、求知欲强",
            verbosity="medium",
            initiative="action_oriented",
            user_address="你",
            closeness="normal",
        ),
        policy=PersonaPolicy(
            baseline_category_weights={
                "project": 1.0,
                "requirement": 0.9,
                "tool_habit": 0.8,
                "environment_config": 0.8,
                "workflow_preference": 0.9,
                "coding_convention": 0.7,
                "test_command": 0.8,
                "git_preference": 0.7,
                "review_preference": 0.7,
                "architecture_decision": 0.8,
            },
            baseline_subject_kind_weights={
                "person": 0.3,
                "general": 0.9,
            },
            dynamic_category_weights={
                "project": 1.0,
                "requirement": 0.9,
                "tool_habit": 0.8,
                "workflow_preference": 0.8,
            },
            dynamic_subject_kind_weights={
                "person": 0.3,
                "general": 0.9,
            },
            opportunity_type_weights={
                "capability_gap": 1.0,
                "progress_check": 0.9,
                "habit_automation": 0.5,
                "forgotten_intent": 0.5,
                "emotional_followup": 0.1,
            },
            action_preferences={
                "create_automation": 0.5,
                "ask_followup": 0.6,
                "create_reminder": 0.4,
            },
            baseline_limit=10,
            dynamic_limit=6,
        ),
        safety_boundaries=_SAFETY_BOUNDARIES["intern"],
    )


# Registry: persona_key -> builder function
_BUILTIN_REGISTRY: dict[str, Any] = {
    "ai_companion": _build_ai_companion_profile,
    "life_manager": _build_life_manager_profile,
    "intern": _build_intern_profile,
}


def list_builtin_persona_keys() -> list[str]:
    """Return the list of builtin persona keys."""
    return list(_BUILTIN_REGISTRY.keys())


def get_builtin_profile(persona_key: str) -> PersonaProfile | None:
    """Get a builtin persona profile by key. Returns None if not found."""
    builder = _BUILTIN_REGISTRY.get(persona_key)
    if builder is None:
        return None
    return builder()


def merge_profile(
    profile: PersonaProfile,
    style_overrides: dict[str, Any] | None = None,
) -> PersonaProfile:
    """Merge user style overrides into a persona profile.

    Creates a new PersonaProfile with overridden style fields.
    Safety boundaries are preserved from the original profile.
    Returns a new profile (immutable pattern).
    """
    if not style_overrides:
        return profile

    current_style = profile.style
    merged_style = PersonaStyle(
        tone=style_overrides.get("tone", current_style.tone),
        verbosity=style_overrides.get("verbosity", current_style.verbosity),
        initiative=style_overrides.get("initiative", current_style.initiative),
        user_address=style_overrides.get("user_address", current_style.user_address),
        closeness=style_overrides.get("closeness", current_style.closeness),
        custom_instructions=(
            tuple(style_overrides.get("custom_instructions", []))
            or current_style.custom_instructions
        ),
    )

    return PersonaProfile(
        key=profile.key,
        display_name=profile.display_name,
        description=profile.description,
        base_prompt=profile.base_prompt,
        style=merged_style,
        policy=profile.policy,
        safety_boundaries=profile.safety_boundaries,
    )
