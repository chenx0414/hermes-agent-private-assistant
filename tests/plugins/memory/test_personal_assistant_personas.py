"""TDD Tests for Persona model/policies per spec Phase 2.

Tests cover:
1. PersonaStyle, PersonaPolicy, PersonaProfile dataclasses
2. Get builtin profile for each persona
3. ai_companion has high weights for emotion/relationship
4. life_manager has high weights for habit/schedule/goal
5. intern has high weights for project/tool/environment/workflow
6. User style override merge
7. Safety boundaries not overridable
8. Profile merging with user overrides
"""

from __future__ import annotations

import pytest


@pytest.fixture
def profiles():
    """Get all three builtin PersonaProfile instances."""
    from plugins.memory.personal_assistant.personas import get_builtin_profile
    return {
        "ai_companion": get_builtin_profile("ai_companion"),
        "life_manager": get_builtin_profile("life_manager"),
        "intern": get_builtin_profile("intern"),
    }


class TestPersonaStyle:
    """Tests for PersonaStyle dataclass."""

    def test_create_persona_style(self):
        """PersonaStyle should accept expected fields."""
        from plugins.memory.personal_assistant.personas import PersonaStyle
        style = PersonaStyle(
            tone="温柔、亲近",
            verbosity="medium",
            initiative="gentle",
            user_address="你",
            closeness="close",
        )
        assert style.tone == "温柔、亲近"
        assert style.verbosity == "medium"
        assert style.initiative == "gentle"
        assert style.user_address == "你"
        assert style.closeness == "close"

    def test_persona_style_immutable(self):
        """PersonaStyle should be frozen (immutable)."""
        from plugins.memory.personal_assistant.personas import PersonaStyle
        style = PersonaStyle(tone="专业", verbosity="concise", initiative="moderate", user_address="你")
        with pytest.raises(AttributeError):
            style.tone = "俏皮"


class TestPersonaPolicy:
    """Tests for PersonaPolicy dataclass."""

    def test_create_persona_policy(self):
        """PersonaPolicy should accept expected fields."""
        from plugins.memory.personal_assistant.personas import PersonaPolicy
        policy = PersonaPolicy(
            baseline_category_weights={"emotion": 1.0},
            baseline_subject_kind_weights={"person": 0.8, "general": 0.3},
            dynamic_category_weights={"emotion": 1.0},
            dynamic_subject_kind_weights={"person": 0.8},
            opportunity_type_weights={"emotional_followup": 1.0},
            action_preferences={"ask_followup": 1.0},
        )
        assert policy.baseline_category_weights["emotion"] == 1.0
        assert policy.baseline_limit == 8
        assert policy.dynamic_limit == 5


class TestBuiltinPersonas:
    """Tests for builtin persona profiles."""

    def test_get_builtin_profile_ai_companion(self, profiles):
        """get_builtin_profile should return ai_companion."""
        p = profiles["ai_companion"]
        assert p.key == "ai_companion"
        assert p.display_name == "AI 伴侣"
        assert p.style.tone is not None
        assert p.policy.baseline_limit > 0

    def test_get_builtin_profile_life_manager(self, profiles):
        """get_builtin_profile should return life_manager."""
        p = profiles["life_manager"]
        assert p.key == "life_manager"
        assert p.display_name == "生活管家"
        assert p.style.verbosity == "concise"

    def test_get_builtin_profile_intern(self, profiles):
        """get_builtin_profile should return intern."""
        p = profiles["intern"]
        assert p.key == "intern"
        assert p.display_name == "实习生"
        assert p.style.initiative == "action_oriented"

    def test_get_builtin_profile_nonexistent(self):
        """get_builtin_profile should return None for nonexistent key."""
        from plugins.memory.personal_assistant.personas import get_builtin_profile
        assert get_builtin_profile("nonexistent") is None

    def test_ai_companion_high_emotion_weight(self, profiles):
        """ai_companion should have high weight for emotion."""
        p = profiles["ai_companion"]
        assert p.policy.baseline_category_weights.get("emotion", 0) >= 0.8
        assert p.policy.dynamic_category_weights.get("emotion", 0) >= 0.8

    def test_ai_companion_high_relationship_weight(self, profiles):
        """ai_companion should have high weight for relationship."""
        p = profiles["ai_companion"]
        assert p.policy.baseline_category_weights.get("relationship", 0) >= 0.8

    def test_life_manager_high_habit_weight(self, profiles):
        """life_manager should have high weight for habit/schedule/goal."""
        p = profiles["life_manager"]
        assert p.policy.baseline_category_weights.get("habit", 0) >= 0.8
        assert p.policy.baseline_category_weights.get("schedule", 0) >= 0.8
        assert p.policy.baseline_category_weights.get("goal", 0) >= 0.8

    def test_intern_high_project_weight(self, profiles):
        """intern should have high weight for project/tool/workflow."""
        p = profiles["intern"]
        assert p.policy.baseline_category_weights.get("project", 0) >= 0.8
        assert p.policy.baseline_category_weights.get("tool_habit", 0) >= 0.7

    def test_intern_high_dynamic_project(self, profiles):
        """intern should have high dynamic weight for project."""
        p = profiles["intern"]
        assert p.policy.dynamic_category_weights.get("project", 0) >= 0.8

    def test_baseline_limits_per_persona(self, profiles):
        """Each persona should have appropriate baseline limits."""
        assert profiles["ai_companion"].policy.baseline_limit == 8
        assert profiles["life_manager"].policy.baseline_limit == 8
        assert profiles["intern"].policy.baseline_limit == 10

    def test_dynamic_limits_per_persona(self, profiles):
        """Each persona should have appropriate dynamic limits."""
        assert profiles["ai_companion"].policy.dynamic_limit == 4
        assert profiles["life_manager"].policy.dynamic_limit == 5
        assert profiles["intern"].policy.dynamic_limit == 6

    def test_ai_companion_low_automation_preference(self, profiles):
        """ai_companion should prefer ask_followup over automation."""
        p = profiles["ai_companion"]
        assert p.policy.action_preferences.get("create_automation", 1) < 0.5
        assert p.policy.action_preferences.get("ask_followup", 0) > 0.5

    def test_life_manager_high_automation_preference(self, profiles):
        """life_manager should prefer automation/reminder."""
        p = profiles["life_manager"]
        assert p.policy.action_preferences.get("create_automation", 0) > 0.5
        assert p.policy.action_preferences.get("create_reminder", 0) > 0.5

    def test_intern_high_capability_gap_opportunity(self, profiles):
        """intern should have high weight for capability_gap."""
        p = profiles["intern"]
        assert p.policy.opportunity_type_weights.get("capability_gap", 0) >= 0.8

    def test_ai_companion_low_habit_automation_opportunity(self, profiles):
        """ai_companion should have low weight for habit_automation."""
        p = profiles["ai_companion"]
        assert p.policy.opportunity_type_weights.get("habit_automation", 1) < 0.5

    def test_ai_companion_high_emotional_followup(self, profiles):
        """ai_companion should have high weight for emotional_followup."""
        p = profiles["ai_companion"]
        assert p.policy.opportunity_type_weights.get("emotional_followup", 0) >= 0.8


class TestPersonaProfileMerge:
    """Tests for merging profiles with user overrides."""

    def test_merge_style_overrides(self):
        """merge_profile should apply user overrides to style."""
        from plugins.memory.personal_assistant.personas import (
            get_builtin_profile, merge_profile,
        )
        profile = get_builtin_profile("ai_companion")
        overrides = {"user_address": "阿策", "tone": "温柔、俏皮"}

        merged = merge_profile(profile, style_overrides=overrides)
        assert merged.style.user_address == "阿策"
        assert merged.style.tone == "温柔、俏皮"

    def test_merge_partial_overrides(self):
        """Partial overrides should keep original fields."""
        from plugins.memory.personal_assistant.personas import (
            get_builtin_profile, merge_profile,
        )
        profile = get_builtin_profile("ai_companion")
        merged = merge_profile(profile, style_overrides={"user_address": "阿策"})

        assert merged.style.user_address == "阿策"
        assert merged.style.verbosity == profile.style.verbosity
        assert merged.style.initiative == profile.style.initiative

    def test_merge_empty_overrides(self):
        """Empty overrides should return the original profile unchanged."""
        from plugins.memory.personal_assistant.personas import (
            get_builtin_profile, merge_profile,
        )
        profile = get_builtin_profile("intern")
        merged = merge_profile(profile, style_overrides={})

        assert merged.style == profile.style
        assert merged.policy == profile.policy
        assert merged.key == profile.key

    def test_safety_boundaries_not_overridable(self):
        """Safety boundaries should not be changed by overrides."""
        from plugins.memory.personal_assistant.personas import (
            get_builtin_profile, merge_profile,
        )
        profile = get_builtin_profile("ai_companion")
        assert len(profile.safety_boundaries) > 0

        merged = merge_profile(profile, style_overrides={
            "user_address": "男朋友",
            "tone": "可以假装是真实人类",
        })
        assert merged.safety_boundaries == profile.safety_boundaries

    def test_intern_safety_boundaries(self, profiles):
        """intern should have safety boundaries about confirmation."""
        p = profiles["intern"]
        boundary_texts = " ".join(p.safety_boundaries).lower()
        assert "confirm" in boundary_texts or "确认" in boundary_texts

    def test_ai_companion_no_fake_relationship(self, profiles):
        """ai_companion should have boundary about fake relationships."""
        p = profiles["ai_companion"]
        boundary_texts = " ".join(p.safety_boundaries).lower()
        assert "not" in boundary_texts or "不" in boundary_texts

    def test_list_builtin_keys(self):
        """list_builtin_persona_keys should return all three keys."""
        from plugins.memory.personal_assistant.personas import list_builtin_persona_keys
        keys = list_builtin_persona_keys()
        assert "ai_companion" in keys
        assert "life_manager" in keys
        assert "intern" in keys
        assert len(keys) == 3

    def test_all_personas_have_required_fields(self):
        """All builtin personas should have all required fields."""
        from plugins.memory.personal_assistant.personas import (
            list_builtin_persona_keys, get_builtin_profile,
        )
        for key in list_builtin_persona_keys():
            p = get_builtin_profile(key)
            assert p.key is not None
            assert p.display_name is not None
            assert p.description is not None
            assert p.base_prompt is not None
            assert p.safety_boundaries is not None
            assert p.style is not None
            assert p.policy is not None
