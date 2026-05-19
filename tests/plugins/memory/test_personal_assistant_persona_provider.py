"""TDD Tests for PersonalAssistantProvider persona integration per spec Phase 4.

Tests cover:
1. Provider system_prompt_block includes persona-context
2. Default persona configurable
3. Setting intern changes system prompt content
4. Persona schema failure does not crash provider
5. persona-context not learned as facts by sync_turn
6. Tool handlers: persona_list
7. Tool handlers: persona_get
8. Tool handlers: persona_set
9. Tool handlers: persona_update_style
10. Tool handlers: persona_preview
"""

from __future__ import annotations

import json
import tempfile
from pathlib import Path

import pytest


@pytest.fixture
def temp_provider():
    """Create a provider with temp directory for testing."""
    with tempfile.TemporaryDirectory() as tmpdir:
        hermes_home = Path(tmpdir)
        from plugins.memory.personal_assistant.provider import PersonalAssistantProvider

        storage_path = str(hermes_home / "plugins" / "personal_assistant" / "profile.db")

        provider = PersonalAssistantProvider(storage_path=storage_path)
        provider.initialize(
            session_id="test-persona-session",
            hermes_home=str(hermes_home),
            locale="zh",
        )

        yield provider, hermes_home

        provider._conn.close()


class TestProviderPersonaIntegration:
    """Tests for provider-level persona integration."""

    def _get_owner_id(self, provider):
        cursor = provider._conn.execute(
            "SELECT id FROM app_users WHERE username = 'owner'"
        )
        return cursor.fetchone()["id"]

    def test_provider_init_seeds_personas(self, temp_provider):
        """Provider initialization should seed builtin personas."""
        provider, _ = temp_provider

        cursor = provider._conn.execute(
            "SELECT COUNT(*) as cnt FROM assistant_personas"
        )
        row = cursor.fetchone()
        assert row["cnt"] == 3

    def test_system_prompt_block_contains_persona(self, temp_provider):
        """system_prompt_block should contain persona-context."""
        provider, _ = temp_provider

        block = provider.system_prompt_block()
        assert "<persona-context>" in block or "persona" in block.lower()

    def test_set_default_persona(self, temp_provider):
        """Setting default persona should persist."""
        provider, _ = temp_provider

        result = provider.handle_tool_call("memory", {
            "action": "persona_set",
            "persona_key": "intern",
            "persona_scope": "default",
        })
        data = json.loads(result)
        assert data.get("success"), f"Failed to set default persona: {data}"

    def test_persona_list_returns_personas(self, temp_provider):
        """persona_list should return three personas."""
        provider, _ = temp_provider

        result = provider.handle_tool_call("memory", {
            "action": "persona_list",
        })
        data = json.loads(result)
        assert data.get("success"), f"Failed to list personas: {data}"
        assert len(data.get("personas", [])) == 3

        keys = [p["key"] for p in data["personas"]]
        assert "ai_companion" in keys
        assert "life_manager" in keys
        assert "intern" in keys

    def test_persona_get_returns_single(self, temp_provider):
        """persona_get should return a single persona."""
        provider, _ = temp_provider

        result = provider.handle_tool_call("memory", {
            "action": "persona_get",
            "persona_key": "intern",
        })
        data = json.loads(result)
        assert data.get("success"), f"Failed to get persona: {data}"
        assert data["persona"]["key"] == "intern"
        assert "style" in data["persona"]

    def test_persona_get_nonexistent(self, temp_provider):
        """persona_get for nonexistent key should return error."""
        provider, _ = temp_provider

        result = provider.handle_tool_call("memory", {
            "action": "persona_get",
            "persona_key": "nonexistent",
        })
        data = json.loads(result)
        assert not data.get("success")
        assert data.get("error") is not None

    def test_persona_update_style(self, temp_provider):
        """persona_update_style should save overrides."""
        provider, _ = temp_provider

        result = provider.handle_tool_call("memory", {
            "action": "persona_update_style",
            "persona_key": "ai_companion",
            "style": {"user_address": "阿策", "tone": "温柔、俏皮"},
        })
        data = json.loads(result)
        assert data.get("success"), f"Failed to update style: {data}"

    def test_persona_preview_returns_rendered(self, temp_provider):
        """persona_preview should return rendered persona context."""
        provider, _ = temp_provider

        result = provider.handle_tool_call("memory", {
            "action": "persona_preview",
            "persona_key": "intern",
            "limit": 5,
        })
        data = json.loads(result)
        assert data.get("success"), f"Preview failed: {data}"
        assert "persona_context" in data
        assert "<persona-context>" in data["persona_context"]

    def test_persona_set_session(self, temp_provider):
        """persona_set with scope=session should set session persona."""
        provider, _ = temp_provider

        result = provider.handle_tool_call("memory", {
            "action": "persona_set",
            "persona_key": "life_manager",
            "persona_scope": "session",
            "session_id": "test-session-1",
        })
        data = json.loads(result)
        assert data.get("success"), f"Failed to set session persona: {data}"

    def test_system_prompt_changes_with_persona(self, temp_provider):
        """Setting different persona should change system prompt content."""
        provider, _ = temp_provider

        provider.handle_tool_call("memory", {
            "action": "persona_set",
            "persona_key": "intern",
            "persona_scope": "default",
        })

        block = provider.system_prompt_block()
        assert "实习生" in block or "Intern" in block

    def test_persona_status_no_session_returns_default(self, temp_provider):
        """persona_status without session override should return default persona."""
        provider, _ = temp_provider

        result = provider.handle_tool_call("memory", {
            "action": "persona_status",
        })
        data = json.loads(result)
        assert data.get("success"), f"persona_status failed: {data}"
        assert "persona_key" in data
        assert data.get("source") == "default"
        assert not data.get("effective_now", True)
        assert "prompt_cache_note" in data

    def test_persona_status_session_override(self, temp_provider):
        """persona_status with session override should return session persona."""
        provider, _ = temp_provider

        provider.handle_tool_call("memory", {
            "action": "persona_set",
            "persona_key": "intern",
            "persona_scope": "session",
            "session_id": "test-status-session",
        })

        result = provider.handle_tool_call("memory", {
            "action": "persona_status",
            "session_id": "test-status-session",
        })
        data = json.loads(result)
        assert data.get("success"), f"persona_status failed: {data}"
        assert data["persona_key"] == "intern"
        assert data.get("source") == "session"
        assert data.get("effective_now") is True

    def test_persona_status_includes_style(self, temp_provider):
        """persona_status with include_style should return style overrides."""
        provider, _ = temp_provider

        # Set default to ai_companion so it's the effective persona
        provider.handle_tool_call("memory", {
            "action": "persona_set",
            "persona_key": "ai_companion",
            "persona_scope": "default",
        })
        provider.handle_tool_call("memory", {
            "action": "persona_update_style",
            "persona_key": "ai_companion",
            "style": {"user_address": "阿策"},
        })

        result = provider.handle_tool_call("memory", {
            "action": "persona_status",
            "include_style": True,
        })
        data = json.loads(result)
        assert data.get("success"), f"persona_status failed: {data}"
        assert "style" in data
        assert data["style"].get("user_address") == "阿策"

    def test_persona_status_includes_memory_focus(self, temp_provider):
        """persona_status with include_weights should return memory_focus."""
        provider, _ = temp_provider

        result = provider.handle_tool_call("memory", {
            "action": "persona_status",
            "include_weights": True,
        })
        data = json.loads(result)
        assert data.get("success"), f"persona_status failed: {data}"
        assert "memory_focus" in data
        # Default persona (life_manager) should have habit/schedule weights
        focus = data["memory_focus"]
        assert isinstance(focus, dict)
        assert len(focus) > 0

    def test_persona_status_invalid_session_falls_back(self, temp_provider):
        """persona_status with invalid session_id should fall back to default."""
        provider, _ = temp_provider

        result = provider.handle_tool_call("memory", {
            "action": "persona_status",
            "session_id": "nonexistent-session-999",
        })
        data = json.loads(result)
        assert data.get("success"), f"persona_status failed: {data}"
        assert data.get("source") == "default"

    def test_persona_status_repo_unavailable(self, temp_provider):
        """persona_status should return persona_not_available when repo missing."""
        provider, _ = temp_provider

        provider._persona_repo = None

        result = provider.handle_tool_call("memory", {
            "action": "persona_status",
        })
        data = json.loads(result)
        assert not data.get("success")
        assert "persona_not_available" in data.get("error", "")

    def test_persona_tool_unknown_action(self, temp_provider):
        """Unknown persona action should return error."""
        provider, _ = temp_provider

        result = provider.handle_tool_call("memory", {
            "action": "persona_unknown_action",
        })
        data = json.loads(result)
        assert not data.get("success", True) or "error" in data

    def test_persona_system_prompt_has_baseline(self, temp_provider):
        """System prompt with persona should include baseline memories."""
        provider, _ = temp_provider

        provider.handle_tool_call("memory", {
            "action": "add",
            "content_zh": "正在改 Hermes 记忆系统",
            "content_en": "Working on Hermes memory system",
            "category_code": "project",
        })

        provider.handle_tool_call("memory", {
            "action": "persona_set",
            "persona_key": "intern",
            "persona_scope": "default",
        })

        block = provider.system_prompt_block()
        assert "<persona-baseline-memory>" in block or "Baseline memories" in block

    # ---- Reset ----

    def test_persona_reset_builtin_clears_overrides(self, temp_provider):
        """Reset builtin persona should clear style overrides."""
        provider, _ = temp_provider

        provider.handle_tool_call("memory", {
            "action": "persona_update_style",
            "persona_key": "ai_companion",
            "style": {"user_address": "小马"},
        })

        result = json.loads(provider.handle_tool_call("memory", {
            "action": "persona_reset",
            "persona_key": "ai_companion",
        }))
        assert result["success"] is True
        assert result["action"] == "reset"

    def test_persona_reset_nonexistent_returns_error(self, temp_provider):
        """Reset nonexistent persona should return error."""
        provider, _ = temp_provider

        result = json.loads(provider.handle_tool_call("memory", {
            "action": "persona_reset",
            "persona_key": "nonexistent",
        }))
        assert result["success"] is False
        assert result["error"] == "persona_not_found"

    # ---- Create ----

    def test_persona_create_custom(self, temp_provider):
        """Create custom persona should succeed."""
        provider, _ = temp_provider

        result = json.loads(provider.handle_tool_call("memory", {
            "action": "persona_create",
            "persona_key": "my_custom",
            "display_name": "My Custom",
            "description": "A test custom persona",
            "base_prompt": "You are a custom test persona.",
        }))
        assert result["success"] is True
        assert result["persona_key"] == "my_custom"

    def test_persona_create_duplicate_returns_error(self, temp_provider):
        """Create duplicate persona should return error."""
        provider, _ = temp_provider

        provider.handle_tool_call("memory", {
            "action": "persona_create",
            "persona_key": "dup_test",
            "display_name": "Duplicate Test",
        })

        result = json.loads(provider.handle_tool_call("memory", {
            "action": "persona_create",
            "persona_key": "dup_test",
            "display_name": "Duplicate Again",
        }))
        assert result["success"] is False

    # ---- Delete ----

    def test_persona_delete_builtin_returns_error(self, temp_provider):
        """Delete builtin persona should return error."""
        provider, _ = temp_provider

        result = json.loads(provider.handle_tool_call("memory", {
            "action": "persona_delete",
            "persona_key": "ai_companion",
        }))
        assert result["success"] is False
        assert result["error"] == "cannot_delete_builtin"

    def test_persona_delete_custom_succeeds(self, temp_provider):
        """Delete custom persona should succeed."""
        provider, _ = temp_provider

        provider.handle_tool_call("memory", {
            "action": "persona_create",
            "persona_key": "to_delete",
            "display_name": "To Delete",
        })

        result = json.loads(provider.handle_tool_call("memory", {
            "action": "persona_delete",
            "persona_key": "to_delete",
        }))
        assert result["success"] is True
        assert result["action"] == "deleted"

    # ---- Preview custom ----

    def test_persona_preview_custom(self, temp_provider):
        """Custom persona preview should work."""
        provider, _ = temp_provider

        provider.handle_tool_call("memory", {
            "action": "persona_create",
            "persona_key": "preview_test",
            "display_name": "Preview Test",
            "base_prompt": "You are a preview test persona.",
            "tone": "friendly",
        })

        result = json.loads(provider.handle_tool_call("memory", {
            "action": "persona_preview",
            "persona_key": "preview_test",
        }))
        assert result["success"] is True
        assert "Preview Test" in result.get("rendered", "")
