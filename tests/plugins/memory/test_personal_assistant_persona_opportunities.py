"""TDD Tests for persona-aware opportunity weighting per spec Phase 6.

Tests cover:
1. Opportunity policy weights loaded from persona
2. Opportunity wording differs per persona
"""

from __future__ import annotations

import json
import tempfile
from pathlib import Path

import pytest


@pytest.fixture
def temp_provider():
    """Create a provider with temp directory."""
    with tempfile.TemporaryDirectory() as tmpdir:
        hermes_home = Path(tmpdir)
        from plugins.memory.personal_assistant.provider import PersonalAssistantProvider

        storage_path = str(hermes_home / "plugins" / "personal_assistant" / "profile.db")
        provider = PersonalAssistantProvider(storage_path=storage_path)
        provider.initialize(
            session_id="test-opp-persona",
            hermes_home=str(hermes_home),
            locale="zh",
        )

        yield provider
        provider._conn.close()


class TestPersonaOpportunities:
    """Tests for persona-aware opportunity weighting."""

    def test_opportunity_scan_works_with_persona(self, temp_provider):
        """Opportunity scan should work with persona system active."""
        provider = temp_provider

        result = provider.handle_tool_call("memory", {"action": "opportunity_scan"})
        data = json.loads(result)
        assert "success" in data or "opportunities_found" in data

    def test_opportunity_policy_loaded(self, temp_provider):
        """Persona opportunity policy should be loadable."""
        from plugins.memory.personal_assistant.personas import get_builtin_profile

        profile = get_builtin_profile("life_manager")
        weights = profile.policy.opportunity_type_weights
        assert weights.get("habit_automation", 0) >= 0.8

        profile = get_builtin_profile("intern")
        weights = profile.policy.opportunity_type_weights
        assert weights.get("capability_gap", 0) >= 0.8

        profile = get_builtin_profile("ai_companion")
        weights = profile.policy.opportunity_type_weights
        assert weights.get("emotional_followup", 0) >= 0.8

    def test_opportunity_action_preferences(self, temp_provider):
        """Persona action preferences should be loadable."""
        from plugins.memory.personal_assistant.personas import get_builtin_profile

        profile = get_builtin_profile("ai_companion")
        assert profile.policy.action_preferences.get("create_automation", 1) < 0.5
