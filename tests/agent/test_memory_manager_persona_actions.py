"""Tests for MemoryManager persona action bridge per spec Phase 2.

Tests cover:
1. MemoryManager can call active personal_assistant persona action
2. Inactive provider returns clear error
3. Provider exception does not crash CLI handler
4. Result JSON is preserved
"""

from __future__ import annotations

import json
import tempfile
from pathlib import Path
from unittest.mock import MagicMock

import pytest

from agent.memory_manager import MemoryManager


@pytest.fixture
def memory_manager_with_pa():
    """Create a MemoryManager with PersonalAssistantProvider registered."""
    with tempfile.TemporaryDirectory() as tmpdir:
        hermes_home = Path(tmpdir)
        from plugins.memory.personal_assistant.provider import PersonalAssistantProvider

        provider = PersonalAssistantProvider(
            storage_path=str(hermes_home / "plugins" / "personal_assistant" / "profile.db"),
        )
        provider.initialize(
            session_id="test-mm-bridge",
            hermes_home=str(hermes_home),
            locale="zh",
        )

        mm = MemoryManager()
        mm.add_provider(provider)

        yield mm, hermes_home

        provider._conn.close()


@pytest.fixture
def empty_memory_manager():
    """Create a MemoryManager with no providers registered."""
    return MemoryManager()


class TestMemoryManagerPersonaActions:
    """Tests for MemoryManager persona action bridge."""

    def test_call_memory_action_persona_list(self, memory_manager_with_pa):
        """call_memory_action should return persona_list from personal_assistant."""
        mm, _ = memory_manager_with_pa

        result = mm.call_memory_action(
            provider_name="personal_assistant",
            action="persona_list",
            args={},
        )

        assert result.get("success"), f"persona_list failed: {result}"
        assert result.get("action") == "persona_list"
        assert "personas" in result
        keys = [p["key"] for p in result["personas"]]
        assert "life_manager" in keys

    def test_call_memory_action_persona_status(self, memory_manager_with_pa):
        """call_memory_action should return persona_status from personal_assistant."""
        mm, _ = memory_manager_with_pa

        result = mm.call_memory_action(
            provider_name="personal_assistant",
            action="persona_status",
            args={"include_weights": True},
        )

        assert result.get("success"), f"persona_status failed: {result}"
        assert result.get("action") == "persona_status"
        assert "persona_key" in result
        assert "source" in result

    def test_call_memory_action_provider_not_found(self, empty_memory_manager):
        """call_memory_action should return error for missing provider."""
        mm = empty_memory_manager

        result = mm.call_memory_action(
            provider_name="nonexistent_provider",
            action="persona_list",
            args={},
        )

        assert not result.get("success")
        assert "provider_not_found" in result.get("error", "")

    def test_call_memory_action_preserves_additional_args(self, memory_manager_with_pa):
        """call_memory_action should pass additional args to the provider."""
        mm, _ = memory_manager_with_pa

        result = mm.call_memory_action(
            provider_name="personal_assistant",
            action="persona_status",
            args={"include_style": True},
        )

        assert result.get("success"), f"persona_status failed: {result}"
        assert "style" in result

    def test_call_memory_action_provider_exception_handled(self, memory_manager_with_pa):
        """Provider exception should be caught, not crash."""
        mm, _ = memory_manager_with_pa

        # Replace provider with one that raises
        mock_provider = MagicMock()
        mock_provider.handle_tool_call.side_effect = RuntimeError("test error")
        mock_provider.name = "personal_assistant"
        mm._providers = [mock_provider]

        result = mm.call_memory_action(
            provider_name="personal_assistant",
            action="persona_status",
            args={},
        )

        assert not result.get("success")
        assert "provider_action_failed" in result.get("error", "")

    def test_call_memory_action_json_string_parsed(self, memory_manager_with_pa):
        """call_memory_action should parse JSON string responses into dicts."""
        mm, _ = memory_manager_with_pa

        result = mm.call_memory_action(
            provider_name="personal_assistant",
            action="persona_get",
            args={"persona_key": "intern"},
        )

        assert result.get("success"), f"persona_get failed: {result}"
        assert result.get("action") == "persona_get"
        assert result["persona"]["key"] == "intern"
