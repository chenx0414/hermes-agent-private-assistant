"""TDD Tests for persona-aware opportunity weighting per spec Phase 6.

Tests cover:
1. Opportunity policy weights loaded from persona
2. Opportunity wording differs per persona
"""

from __future__ import annotations

import json
import tempfile
from datetime import datetime, timezone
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

    # ------------------------------------------------------------------
    # Sorting-order regression tests: persona weights must reorder
    # the same set of opportunities before threshold filtering.
    # ------------------------------------------------------------------

    def _seed_opportunities(self, provider, owner_id):
        """Seed test opportunities with different types via direct SQL.

        All base scores are set identically so the persona opportunity_type
        boost is the only differentiator in ordering.
        """
        conn = provider._conn
        now = datetime.now(timezone.utc).isoformat()
        types = ["habit_automation", "capability_gap", "emotional_followup", "forgotten_intent"]

        for i, opp_type in enumerate(types):
            key = f"{opp_type}:test:{i}:000000000000:test_action"
            conn.execute("""
                INSERT OR REPLACE INTO memory_opportunities
                    (opportunity_key, opportunity_type, owner_user_id, status,
                     title, reason, suggestion, score, confidence, urgency,
                     risk_level, source_stream_ids_json,
                     first_detected_at, last_detected_at,
                     created_at, updated_at)
                VALUES (?, ?, ?, 'active',
                        ?, ?, ?, 0.50, 0.7, 0.5,
                        'low', '[]',
                        ?, ?,
                        ?, ?)
            """, (key, opp_type, owner_id,
                  f"Test {opp_type}", "Reason", f"Try {opp_type}",
                  now, now,
                  now, now))
        conn.commit()

    def _list_suggestion_types(self, provider, owner_id, persona_key):
        """List suggestion types for a given persona."""
        from plugins.memory.personal_assistant.personas import get_builtin_profile

        profile = get_builtin_profile(persona_key)
        pw = {
            "opportunity_type_weights": dict(profile.policy.opportunity_type_weights),
        }
        suggestions = provider._opportunity_engine.list_suggestions(
            owner_id,
            trigger="explicit",
            limit=10,
            persona_weights=pw,
        )
        return [s.get("type", s.get("opportunity_type", "")) for s in suggestions]

    def test_life_manager_ranks_habit_automation_first(self, temp_provider):
        """life_manager must rank habit_automation first among equal-scored opportunities."""
        provider = temp_provider
        owner_id = provider._get_default_user_id()
        self._seed_opportunities(provider, owner_id)

        types = self._list_suggestion_types(provider, owner_id, "life_manager")

        assert "habit_automation" in types, (
            f"life_manager must include habit_automation; got {types}"
        )
        assert types.index("habit_automation") == 0, (
            f"life_manager must rank habit_automation first; order was {types}"
        )

    def test_intern_ranks_capability_gap_first(self, temp_provider):
        """intern must rank capability_gap first among equal-scored opportunities."""
        provider = temp_provider
        owner_id = provider._get_default_user_id()
        self._seed_opportunities(provider, owner_id)

        types = self._list_suggestion_types(provider, owner_id, "intern")

        assert "capability_gap" in types
        assert types.index("capability_gap") == 0, (
            f"intern must rank capability_gap first; order was {types}"
        )

    def test_ai_companion_ranks_emotional_followup_first(self, temp_provider):
        """ai_companion must rank emotional_followup first among equal-scored opportunities."""
        provider = temp_provider
        owner_id = provider._get_default_user_id()
        self._seed_opportunities(provider, owner_id)

        types = self._list_suggestion_types(provider, owner_id, "ai_companion")

        assert "emotional_followup" in types
        assert types.index("emotional_followup") == 0, (
            f"ai_companion must rank emotional_followup first; order was {types}"
        )

    # ------------------------------------------------------------------
    # Persona-aware wording regression tests
    # ------------------------------------------------------------------

    def _make_opportunity(self, opp_type: str, score: float = 0.5):
        """Create an in-memory Opportunity (not persisted) for formatter tests."""
        from plugins.memory.personal_assistant.opportunity_models import Opportunity
        from datetime import datetime, timezone
        now = datetime.now(timezone.utc).isoformat()
        return Opportunity(
            id=1, owner_user_id=1,
            opportunity_key=f"{opp_type}:test",
            opportunity_type=opp_type,
            status="active",
            title=f"Default {opp_type} title",
            reason="Default reason",
            suggestion=f"Default {opp_type} suggestion",
            score=score, confidence=0.7, urgency=0.5,
            risk_level="low",
            source_stream_ids=(),
            suggested_action=None, action_level=0, action_payload={},
            created_at=now, updated_at=now,
        )

    def test_wording_differs_by_persona(self, temp_provider):
        """Same opportunity type should produce different wording per persona."""
        from plugins.memory.personal_assistant.opportunities import OpportunityFormatter

        formatter = OpportunityFormatter()
        opp = self._make_opportunity("capability_gap")

        intern_result = formatter.format_suggestion(opp, locale="zh", persona_key="intern")
        ai_result = formatter.format_suggestion(opp, locale="zh", persona_key="ai_companion")
        lm_result = formatter.format_suggestion(opp, locale="zh", persona_key="life_manager")

        # All three should have different titles for capability_gap
        assert intern_result["title"] != ai_result["title"], "intern and ai_companion must differ"
        assert ai_result["title"] != lm_result["title"], "ai_companion and life_manager must differ"
        assert intern_result["title"] != lm_result["title"], "intern and life_manager must differ"

    def test_wording_no_persona_uses_default(self, temp_provider):
        """Without persona_key, formatter should keep original title/suggestion."""
        from plugins.memory.personal_assistant.opportunities import OpportunityFormatter

        formatter = OpportunityFormatter()
        opp = self._make_opportunity("habit_automation")

        result = formatter.format_suggestion(opp, locale="zh")
        assert result["title"] == "Default habit_automation title"
        assert result["suggestion"] == "Default habit_automation suggestion"

    def test_wording_persona_overrides_title_and_suggestion(self, temp_provider):
        """Persona wording should override both title and suggestion."""
        from plugins.memory.personal_assistant.opportunities import OpportunityFormatter

        formatter = OpportunityFormatter()
        opp = self._make_opportunity("habit_automation")

        result = formatter.format_suggestion(opp, locale="zh", persona_key="life_manager")
        assert result["title"] != "Default habit_automation title"
        assert "习惯" in result["title"] or "自动化" in result["title"]

    def test_wording_all_types_have_intern_wording(self, temp_provider):
        """All 4 opportunity types should have intern-specific wording."""
        from plugins.memory.personal_assistant.opportunities import OpportunityFormatter

        formatter = OpportunityFormatter()
        for opp_type in ["forgotten_intent", "progress_check", "habit_automation", "capability_gap", "emotional_followup"]:
            opp = self._make_opportunity(opp_type)
            result = formatter.format_suggestion(opp, locale="zh", persona_key="intern")
            assert result["title"] != f"Default {opp_type} title", (
                f"intern wording missing for {opp_type}"
            )

    def test_wording_all_types_have_ai_companion_wording(self, temp_provider):
        """All 4 opportunity types should have ai_companion-specific wording."""
        from plugins.memory.personal_assistant.opportunities import OpportunityFormatter

        formatter = OpportunityFormatter()
        for opp_type in ["forgotten_intent", "progress_check", "habit_automation", "capability_gap", "emotional_followup"]:
            opp = self._make_opportunity(opp_type)
            result = formatter.format_suggestion(opp, locale="zh", persona_key="ai_companion")
            assert result["title"] != f"Default {opp_type} title", (
                f"ai_companion wording missing for {opp_type}"
            )

    def test_wording_all_types_have_life_manager_wording(self, temp_provider):
        """All 4 opportunity types should have life_manager-specific wording."""
        from plugins.memory.personal_assistant.opportunities import OpportunityFormatter

        formatter = OpportunityFormatter()
        for opp_type in ["forgotten_intent", "progress_check", "habit_automation", "capability_gap", "emotional_followup"]:
            opp = self._make_opportunity(opp_type)
            result = formatter.format_suggestion(opp, locale="zh", persona_key="life_manager")
            assert result["title"] != f"Default {opp_type} title", (
                f"life_manager wording missing for {opp_type}"
            )

    def test_wording_english_fallback(self, temp_provider):
        """English locale should use english wording when available."""
        from plugins.memory.personal_assistant.opportunities import OpportunityFormatter

        formatter = OpportunityFormatter()
        opp = self._make_opportunity("capability_gap")

        result_en = formatter.format_suggestion(opp, locale="en", persona_key="ai_companion")
        assert "interested" in result_en["suggestion"].lower() or "explore" in result_en["suggestion"].lower()

        result_zh = formatter.format_suggestion(opp, locale="zh", persona_key="ai_companion")
        assert result_en["title"] != result_zh["title"]
