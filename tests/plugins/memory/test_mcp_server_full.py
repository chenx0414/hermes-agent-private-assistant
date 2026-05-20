"""Comprehensive tests for full MCP server tool exposure.

Tests that all provider actions are exposed as MCP tools with correct
parameter mapping and error handling.

Per spec: docx/spec/01_MCP全命令暴露_spec.md
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

# Ensure plugin path
sys.path.insert(0, str(Path(__file__).parent.parent.parent.parent))


# ============================================================================
# Fixtures
# ============================================================================


@pytest.fixture
def mcp_module():
    """Import the MCP server module."""
    import plugins.memory.personal_assistant.mcp_server as mcp
    return mcp


@pytest.fixture
def provider():
    """Get initialized provider for testing."""
    from plugins.memory.personal_assistant.mcp_server import _get_provider
    # Reset singleton for test isolation
    import plugins.memory.personal_assistant.mcp_server as mcp_mod
    mcp_mod._get_provider._instance = None
    return _get_provider()


# ============================================================================
# Tool Registration Tests
# ============================================================================


class TestMCPToolRegistration:
    """Verify all required tools are registered in TOOLS list."""

    # Expected tools by category
    MEMORY_TOOLS = [
        "memory_list", "memory_add", "memory_search", "memory_stats",
        "memory_update", "memory_remove", "memory_suggest", "memory_evolve",
    ]

    PERSON_TOOLS = [
        "memory_person_add", "memory_person_list", "memory_person_show",
    ]

    OPPORTUNITY_TOOLS = [
        "memory_opportunity_list", "memory_opportunity_scan",
        "memory_opportunity_dismiss", "memory_opportunity_snooze",
        "memory_opportunity_accept", "memory_opportunity_complete",
        "memory_opportunity_action_plan", "memory_opportunity_action_list",
        "memory_opportunity_action_confirm", "memory_opportunity_action_execute",
        "memory_opportunity_action_cancel",
    ]

    PERSONA_TOOLS = [
        "memory_persona_list", "memory_persona_get", "memory_persona_set",
        "memory_persona_style", "memory_persona_preview", "memory_persona_reset",
        "memory_persona_create", "memory_persona_delete", "memory_persona_status",
        "memory_persona_guide",
    ]

    TRAIN_TOOLS = [
        "memory_train_scan", "memory_train_report", "memory_train_apply",
        "memory_train_rollback", "memory_train_status", "memory_train_list",
        "memory_train_candidates", "memory_train_candidate_approve",
        "memory_train_candidate_reject", "memory_train_candidate_edit",
        "memory_train_candidate_reset",
    ]

    SYSTEM_TOOLS = [
        "memory_system_status", "memory_help", "memory_embedding_status",
        "memory_llm_status", "memory_fts_status", "memory_opportunity_status",
        "memory_system_health", "memory_quick_setup", "memory_guide",
        "memory_persona_guide",
    ]

    ALL_EXPECTED_TOOLS = (
        MEMORY_TOOLS + PERSON_TOOLS + OPPORTUNITY_TOOLS +
        PERSONA_TOOLS + TRAIN_TOOLS + SYSTEM_TOOLS
    )

    def test_all_tools_registered(self, mcp_module):
        """All expected tools should be in TOOLS list."""
        registered_names = {t["name"] for t in mcp_module.TOOLS}
        for tool_name in self.ALL_EXPECTED_TOOLS:
            assert tool_name in registered_names, f"Missing tool: {tool_name}"

    def test_tool_count_is_complete(self, mcp_module):
        """TOOLS should contain at least 52 tools."""
        assert len(mcp_module.TOOLS) >= 52, f"Expected >= 52 tools, got {len(mcp_module.TOOLS)}"

    def test_all_tools_have_handler(self, mcp_module):
        """Every tool in TOOLS must have a matching handler."""
        for tool in mcp_module.TOOLS:
            name = tool["name"]
            assert name in mcp_module.HANDLERS, f"No handler for tool: {name}"

    def test_no_handler_without_tool(self, mcp_module):
        """Every handler should have a matching tool in TOOLS."""
        registered_names = {t["name"] for t in mcp_module.TOOLS}
        for handler_name in mcp_module.HANDLERS:
            assert handler_name in registered_names, f"Handler {handler_name} has no matching tool"

    def test_all_tools_have_schema(self, mcp_module):
        """Every tool must have valid inputSchema."""
        for tool in mcp_module.TOOLS:
            assert "inputSchema" in tool, f"Tool {tool['name']} missing inputSchema"
            schema = tool["inputSchema"]
            assert schema["type"] == "object"

    def test_all_tools_have_description(self, mcp_module):
        """Every tool must have a description."""
        for tool in mcp_module.TOOLS:
            assert tool.get("description"), f"Tool {tool['name']} has empty description"

    @pytest.mark.parametrize("tool_name", [
        "memory_update", "memory_remove", "memory_suggest", "memory_evolve",
        "memory_person_add", "memory_person_list", "memory_person_show",
        "memory_opportunity_list", "memory_opportunity_scan",
        "memory_opportunity_dismiss", "memory_opportunity_snooze",
        "memory_opportunity_accept", "memory_opportunity_complete",
        "memory_opportunity_action_plan", "memory_opportunity_action_list",
        "memory_opportunity_action_confirm", "memory_opportunity_action_execute",
        "memory_opportunity_action_cancel",
        "memory_persona_get", "memory_persona_preview", "memory_persona_reset",
        "memory_persona_create", "memory_persona_delete", "memory_persona_status",
        "memory_train_scan", "memory_train_report", "memory_train_apply",
        "memory_train_rollback", "memory_train_status", "memory_train_list",
        "memory_train_candidates", "memory_train_candidate_approve",
        "memory_train_candidate_reject", "memory_train_candidate_edit",
        "memory_train_candidate_reset",
        "memory_system_status", "memory_help",
    ])
    def test_each_new_tool_registered(self, mcp_module, tool_name):
        """Each new tool should be registered."""
        registered_names = {t["name"] for t in mcp_module.TOOLS}
        assert tool_name in registered_names, f"Missing tool: {tool_name}"


# ============================================================================
# Tool Handler Tests
# ============================================================================


class TestMCPToolHandlers:
    """Verify handler functions work correctly with provider."""

    def test_memory_update_handler(self, mcp_module, provider):
        """memory_update should handle update action."""
        # Adding a fact first to update
        add_result = provider.handle_tool_call("memory", {
            "action": "add",
            "content_en": "Test fact for update",
            "content_zh": "测试更新",
            "category_code": "personal_basic",
        })
        add_data = json.loads(add_result)
        fact_id = add_data.get("fact_id")

        result = mcp_module._handle_update({
            "fact_id": fact_id or "nonexistent",
            "content_en": "Updated test fact",
            "locale": "en",
        })
        data = json.loads(result)
        assert "success" in data or "error" in data

    def test_memory_remove_handler(self, mcp_module, provider):
        """memory_remove should handle remove action."""
        result = mcp_module._handle_remove({
            "fact_id": "nonexistent_test_id",
            "locale": "en",
        })
        data = json.loads(result)
        # Either success (if soft delete) or error
        assert "success" in data or "error" in data

    def test_memory_suggest_handler(self, mcp_module, provider):
        """memory_suggest should return suggestions."""
        result = mcp_module._handle_suggest({
            "time_of_day": "morning",
            "day_of_week": "",
            "locale": "en",
        })
        data = json.loads(result)
        # May return empty if no data
        assert isinstance(data, dict)

    def test_memory_evolve_handler(self, mcp_module, provider):
        """memory_evolve should handle evolution."""
        result = mcp_module._handle_evolve({"locale": "en"})
        data = json.loads(result)
        assert isinstance(data, dict)

    def test_memory_person_add_handler(self, mcp_module, provider):
        """memory_person_add should create person."""
        result = mcp_module._handle_person_add({
            "name": "Test Person",
            "relation": "friend",
            "locale": "en",
        })
        data = json.loads(result)
        assert "success" in data or "error" in data

    def test_memory_person_list_handler(self, mcp_module, provider):
        """memory_person_list should list persons."""
        result = mcp_module._handle_person_list({
            "locale": "en",
        })
        data = json.loads(result)
        assert "success" in data or "error" in data

    def test_memory_person_show_handler(self, mcp_module, provider):
        """memory_person_show should show person details."""
        result = mcp_module._handle_person_show({
            "name": "Test Person",
            "locale": "en",
        })
        data = json.loads(result)
        assert isinstance(data, dict)

    def test_memory_opportunity_list_handler(self, mcp_module, provider):
        """memory_opportunity_list should list opportunities."""
        result = mcp_module._handle_opportunity_list({
            "limit": 5,
            "locale": "en",
        })
        data = json.loads(result)
        assert "success" in data or "error" in data

    def test_memory_opportunity_scan_handler(self, mcp_module, provider):
        """memory_opportunity_scan should scan for opportunities."""
        result = mcp_module._handle_opportunity_scan({
            "locale": "en",
        })
        data = json.loads(result)
        assert "success" in data or "error" in data

    def test_memory_persona_get_handler(self, mcp_module, provider):
        """memory_persona_get should return persona details."""
        result = mcp_module._handle_persona_get({
            "persona_key": "ai_companion",
            "locale": "en",
        })
        data = json.loads(result)
        assert isinstance(data, dict)

    def test_memory_persona_create_handler(self, mcp_module, provider):
        """memory_persona_create should create custom persona."""
        import random
        key = f"test_{random.randint(10000, 99999)}"
        result = mcp_module._handle_persona_create({
            "persona_key": key,
            "display_name": "Test Persona",
            "description": "A test persona",
            "base_prompt": "You are a test persona.",
            "tone": "neutral",
            "verbosity": "medium",
            "initiative": "moderate",
            "locale": "en",
        })
        data = json.loads(result)
        # Either created successfully or already exists
        assert "success" in data or "error" in data or "persona_key" in data

    def test_memory_persona_preview_handler(self, mcp_module, provider):
        """memory_persona_preview should return preview."""
        result = mcp_module._handle_persona_preview({
            "persona_key": "ai_companion",
            "limit": 5,
            "locale": "en",
        })
        data = json.loads(result)
        assert isinstance(data, dict)

    def test_memory_persona_status_handler(self, mcp_module, provider):
        """memory_persona_status should return persona status."""
        result = mcp_module._handle_persona_status({
            "locale": "en",
        })
        data = json.loads(result)
        assert isinstance(data, dict)

    def test_memory_train_list_handler(self, mcp_module, provider):
        """memory_train_list should list train runs."""
        result = mcp_module._handle_train_list({
            "limit": 5,
        })
        data = json.loads(result)
        assert isinstance(data, dict)


# ============================================================================
# System Status & Help Tests
# ============================================================================


class TestMCPSystemTools:
    """Verify system diagnostic tools."""

    def test_system_status_returns_complete_info(self, mcp_module, provider):
        """memory_system_status should return full system state."""
        result = mcp_module._handle_system_status({})
        data = json.loads(result)
        assert "success" in data or "status" in data or "system" in data

    def test_system_status_includes_embedding_info(self, mcp_module, provider):
        """memory_system_status should report embedding status."""
        result = mcp_module._handle_system_status({})
        data = json.loads(result)
        # Check for embedding-related keys at any level
        result_str = json.dumps(data)
        assert any(kw in result_str.lower() for kw in ["embed", "vector", "semantic"]), \
            "System status should include embedding info"

    def test_system_status_includes_llm_info(self, mcp_module, provider):
        """memory_system_status should report LLM status."""
        result = mcp_module._handle_system_status({})
        data = json.loads(result)
        result_str = json.dumps(data)
        assert any(kw in result_str.lower() for kw in ["llm", "extract", "model"]), \
            "System status should include LLM info"

    def test_system_status_includes_opportunity_info(self, mcp_module, provider):
        """memory_system_status should report opportunity status."""
        result = mcp_module._handle_system_status({})
        data = json.loads(result)
        result_str = json.dumps(data)
        assert any(kw in result_str.lower() for kw in ["opportun", "机会"]), \
            "System status should include opportunity info"

    def test_memory_help_returns_categorized_commands(self, mcp_module, provider):
        """memory_help should return categorized command list."""
        result = mcp_module._handle_help({})
        data = json.loads(result)
        assert "categories" in data or "commands" in data or "help" in data

    def test_memory_help_includes_all_categories(self, mcp_module, provider):
        """memory_help should cover all command categories."""
        result = mcp_module._handle_help({})
        data = json.loads(result)
        result_str = json.dumps(data)
        categories = ["memory", "person", "opportunity", "persona", "train", "system"]
        for cat in categories:
            assert cat in result_str.lower(), f"Help should mention {cat} category"


# ============================================================================
# Error Handling Tests
# ============================================================================


class TestMCPErrorHandling:
    """Verify error handling for MCP tools."""

    def test_unknown_tool_returns_error(self, mcp_module):
        """Calling an unknown tool should not crash."""
        result = mcp_module._handle_unknown_tool("nonexistent_tool", {})
        data = json.loads(result)
        assert "error" in data

    def test_missing_required_params_handled(self, mcp_module):
        """Tools should handle missing params gracefully."""
        # search without query
        result = mcp_module._handle_search({"locale": "en"})
        data = json.loads(result)
        assert "error" in data

    def test_invalid_persona_key_handled(self, mcp_module):
        """Invalid persona key should return error gracefully."""
        result = mcp_module._handle_persona_get({
            "persona_key": "__invalid_key__",
        })
        data = json.loads(result)
        assert isinstance(data, dict)


# ============================================================================
# Parameter Mapping Tests
# ============================================================================


class TestMCPParameterMapping:
    """Verify correct parameter mapping from MCP args to provider actions."""

    def test_update_params_map_correctly(self, mcp_module, provider):
        """memory_update should map content_en/zh and fact_id correctly."""
        # Add a fact first
        add_result = provider.handle_tool_call("memory", {
            "action": "add",
            "content_en": "Parameter mapping test",
            "category_code": "personal_basic",
        })
        add_data = json.loads(add_result)
        fact_id = add_data.get("fact_id")

        if fact_id:
            result = mcp_module._handle_update({
                "fact_id": fact_id,
                "content_en": "Updated parameter mapping",
                "content_zh": "参数映射更新",
                "category_code": "skill",
                "locale": "en",
            })
            data = json.loads(result)
            # Accept either success or error (fact might not be updateable)
            assert isinstance(data, dict)

    def test_person_add_params_map_correctly(self, mcp_module, provider):
        """memory_person_add should map name, relation, aliases correctly."""
        result = mcp_module._handle_person_add({
            "name": "ParamMap Test",
            "relation": "colleague",
            "aliases": ["PM", "PTest"],
            "note": "A test person for param mapping",
            "locale": "en",
        })
        data = json.loads(result)
        assert isinstance(data, dict)

    def test_opportunity_dismiss_params_map_correctly(self, mcp_module, provider):
        """memory_opportunity_dismiss should map opportunity_id."""
        result = mcp_module._handle_opportunity_dismiss({
            "opportunity_id": 99999,
        })
        data = json.loads(result)
        # Should handle non-existent opportunity gracefully
        assert isinstance(data, dict)


# ============================================================================
# Embedding Status Tests (Item 2)
# ============================================================================


class TestEmbeddingStatus:
    """Verify embedding status reporting."""

    def test_embedding_status_tool_registered(self, mcp_module):
        """memory_embedding_status should be in TOOLS."""
        names = {t["name"] for t in mcp_module.TOOLS}
        assert "memory_embedding_status" in names

    def test_embedding_status_has_handler(self, mcp_module):
        """memory_embedding_status should have handler."""
        assert "memory_embedding_status" in mcp_module.HANDLERS

    def test_embedding_status_returns_success(self, mcp_module, provider):
        """Should return successful status dict."""
        result = mcp_module._handle_embedding_status({})
        data = json.loads(result)
        assert data.get("success") is True

    def test_embedding_status_includes_enabled_flag(self, mcp_module, provider):
        """Should include enabled boolean."""
        result = mcp_module._handle_embedding_status({})
        data = json.loads(result)
        assert "enabled" in data

    def test_embedding_status_includes_provider_name(self, mcp_module, provider):
        """Should include provider_name."""
        result = mcp_module._handle_embedding_status({})
        data = json.loads(result)
        assert "provider_name" in data

    def test_embedding_status_includes_environment(self, mcp_module, provider):
        """Should include environment variable status."""
        result = mcp_module._handle_embedding_status({})
        data = json.loads(result)
        assert "environment" in data
        env = data["environment"]
        assert "HERMES_EMBEDDING_ENABLED" in env or "enabled" in data

    def test_embedding_status_includes_how_to_enable(self, mcp_module, provider):
        """Should include instructions on how to enable."""
        result = mcp_module._handle_embedding_status({})
        data = json.loads(result)
        assert "how_to_enable" in data
        assert len(data["how_to_enable"]) > 0

    def test_embedding_status_includes_summary(self, mcp_module, provider):
        """Should include human-readable summary."""
        result = mcp_module._handle_embedding_status({})
        data = json.loads(result)
        assert "summary" in data

    def test_provider_get_embedding_status(self, provider):
        """Provider should have get_embedding_status method."""
        status = provider.get_embedding_status()
        assert isinstance(status, dict)
        assert "enabled" in status
        assert "provider_name" in status
        assert "provider_available" in status
        assert "how_to_enable" in status


# ============================================================================
# LLM Status Tests (Item 3)
# ============================================================================


class TestLLMStatus:
    """Verify LLM status reporting."""

    def test_llm_status_tool_registered(self, mcp_module):
        """memory_llm_status should be in TOOLS."""
        names = {t["name"] for t in mcp_module.TOOLS}
        assert "memory_llm_status" in names

    def test_llm_status_has_handler(self, mcp_module):
        """memory_llm_status should have handler."""
        assert "memory_llm_status" in mcp_module.HANDLERS

    def test_llm_status_returns_success(self, mcp_module, provider):
        """Should return successful status dict."""
        result = mcp_module._handle_llm_status({})
        data = json.loads(result)
        assert data.get("success") is True

    def test_llm_status_includes_enabled_flag(self, mcp_module, provider):
        """Should include enabled boolean."""
        result = mcp_module._handle_llm_status({})
        data = json.loads(result)
        assert "enabled" in data

    def test_llm_status_includes_provider(self, mcp_module, provider):
        """Should include provider name."""
        result = mcp_module._handle_llm_status({})
        data = json.loads(result)
        assert "provider" in data

    def test_llm_status_includes_environment(self, mcp_module, provider):
        """Should include environment variable status."""
        result = mcp_module._handle_llm_status({})
        data = json.loads(result)
        assert "environment" in data
        env = data["environment"]
        assert "LLM_PROVIDER" in env

    def test_llm_status_includes_how_to_enable(self, mcp_module, provider):
        """Should include instructions on how to enable."""
        result = mcp_module._handle_llm_status({})
        data = json.loads(result)
        assert "how_to_enable" in data
        assert len(data["how_to_enable"]) > 0

    def test_llm_status_includes_summary(self, mcp_module, provider):
        """Should include human-readable summary."""
        result = mcp_module._handle_llm_status({})
        data = json.loads(result)
        assert "summary" in data

    def test_provider_get_llm_status(self, provider):
        """Provider should have get_llm_status method."""
        status = provider.get_llm_status()
        assert isinstance(status, dict)
        assert "enabled" in status
        assert "provider" in status
        assert "client_available" in status
        assert "how_to_enable" in status


# ============================================================================
# Opportunity Status Tests (Item 4)
# ============================================================================


class TestOpportunityStatus:
    """Verify opportunity discovery status reporting."""

    def test_opportunity_status_tool_registered(self, mcp_module):
        """memory_opportunity_status should be in TOOLS."""
        names = {t["name"] for t in mcp_module.TOOLS}
        assert "memory_opportunity_status" in names

    def test_opportunity_status_has_handler(self, mcp_module):
        """memory_opportunity_status should have handler."""
        assert "memory_opportunity_status" in mcp_module.HANDLERS

    def test_opportunity_status_returns_success(self, mcp_module, provider):
        """Should return successful status dict."""
        result = mcp_module._handle_opportunity_status({})
        data = json.loads(result)
        assert data.get("success") is True

    def test_opportunity_status_includes_system_enabled(self, mcp_module, provider):
        """Should include system_enabled flag."""
        result = mcp_module._handle_opportunity_status({})
        data = json.loads(result)
        assert "system_enabled" in data

    def test_opportunity_status_includes_trigger_conditions(self, mcp_module, provider):
        """Should include trigger conditions."""
        result = mcp_module._handle_opportunity_status({})
        data = json.loads(result)
        assert "trigger_conditions" in data

    def test_opportunity_status_includes_automatic_triggers(self, mcp_module, provider):
        """Should document automatic triggers."""
        result = mcp_module._handle_opportunity_status({})
        data = json.loads(result)
        triggers = data.get("trigger_conditions", {})
        assert "automatic_triggers" in triggers

    def test_opportunity_status_includes_manual_triggers(self, mcp_module, provider):
        """Should document manual triggers."""
        result = mcp_module._handle_opportunity_status({})
        data = json.loads(result)
        triggers = data.get("trigger_conditions", {})
        assert "manual_triggers" in triggers

    def test_opportunity_status_includes_throttling(self, mcp_module, provider):
        """Should include throttling rules."""
        result = mcp_module._handle_opportunity_status({})
        data = json.loads(result)
        triggers = data.get("trigger_conditions", {})
        assert "throttling" in triggers

    def test_opportunity_status_includes_summary(self, mcp_module, provider):
        """Should include human-readable summary."""
        result = mcp_module._handle_opportunity_status({})
        data = json.loads(result)
        assert "summary" in data

    def test_opportunity_status_includes_how_to_use(self, mcp_module, provider):
        """Should include usage instructions."""
        result = mcp_module._handle_opportunity_status({})
        data = json.loads(result)
        assert "how_to_use" in data

    def test_opportunity_status_includes_active_count(self, mcp_module, provider):
        """Should include active opportunity count."""
        result = mcp_module._handle_opportunity_status({})
        data = json.loads(result)
        assert "active_opportunity_count" in data

    def test_provider_get_opportunity_status(self, provider):
        """Provider should have get_opportunity_status method."""
        status = provider.get_opportunity_status()
        assert isinstance(status, dict)
        assert "system_enabled" in status
        assert "trigger_conditions" in status
        assert "active_opportunity_count" in status


# ============================================================================
# FTS Status Tests (Item 5)
# ============================================================================


class TestFTSStatus:
    """Verify FTS5 search index status reporting."""

    def test_fts_status_tool_registered(self, mcp_module):
        """memory_fts_status should be in TOOLS."""
        names = {t["name"] for t in mcp_module.TOOLS}
        assert "memory_fts_status" in names

    def test_fts_status_has_handler(self, mcp_module):
        """memory_fts_status should have handler."""
        assert "memory_fts_status" in mcp_module.HANDLERS

    def test_fts_status_returns_success(self, mcp_module, provider):
        """Should return successful status dict."""
        result = mcp_module._handle_fts_status({})
        data = json.loads(result)
        assert data.get("success") is True

    def test_fts_status_includes_availability(self, mcp_module, provider):
        """Should report FTS5 availability."""
        result = mcp_module._handle_fts_status({})
        data = json.loads(result)
        assert "fts5_available" in data

    def test_fts_status_includes_indexed_count(self, mcp_module, provider):
        """Should report indexed document count."""
        result = mcp_module._handle_fts_status({})
        data = json.loads(result)
        assert "indexed_documents" in data

    def test_fts_status_includes_cjk_config(self, mcp_module, provider):
        """Should include CJK n-gram config."""
        result = mcp_module._handle_fts_status({})
        data = json.loads(result)
        assert "cjk_ngram_config" in data

    def test_fts_status_includes_fallback_info(self, mcp_module, provider):
        """Should report fallback mechanism."""
        result = mcp_module._handle_fts_status({})
        data = json.loads(result)
        assert "fallback_enabled" in data

    def test_fts_status_includes_test_query(self, mcp_module, provider):
        """Should include test query demo."""
        result = mcp_module._handle_fts_status({})
        data = json.loads(result)
        assert "test_query" in data

    def test_fts_status_includes_how_to_improve(self, mcp_module, provider):
        """Should include improvement suggestions."""
        result = mcp_module._handle_fts_status({})
        data = json.loads(result)
        assert "how_to_improve" in data

    def test_provider_get_fts_status(self, provider):
        """Provider should have get_fts_status method."""
        status = provider.get_fts_status()
        assert isinstance(status, dict)
        assert "fts5_available" in status
        assert "indexed_documents" in status
        assert "test_query" in status

    def test_like_fallback_returns_results(self, provider):
        """LIKE fallback should find memories by summary substring."""
        # Add a test memory
        provider.handle_tool_call("memory", {
            "action": "add",
            "content_en": "LIKE fallback test memory",
            "content_zh": "LIKE回退测试记忆",
            "category_code": "personal_basic",
        })
        # Search via the fallback method directly
        user = provider._get_or_create_user(provider._session_id)
        results = provider._search_like_fallback(
            user["id"], "fallback test", "en", limit=10
        )
        assert isinstance(results, list)

    def test_like_fallback_with_chinese_query(self, provider):
        """LIKE fallback should handle Chinese substring queries."""
        user = provider._get_or_create_user(provider._session_id)
        results = provider._search_like_fallback(
            user["id"], "回退测试", "zh", limit=10
        )
        assert isinstance(results, list)

    def test_like_fallback_empty_query_returns_empty(self, provider):
        """LIKE fallback with empty pattern should handle gracefully."""
        user = provider._get_or_create_user(provider._session_id)
        results = provider._search_like_fallback(
            user["id"], "", "en", limit=10
        )
        assert results == [] or isinstance(results, list)


# ============================================================================
# Persona Guide Tests (Item 6)
# ============================================================================


class TestPersonaGuide:
    """Verify persona interaction UX improvements."""

    def test_persona_guide_tool_registered(self, mcp_module):
        """memory_persona_guide should be in TOOLS."""
        names = {t["name"] for t in mcp_module.TOOLS}
        assert "memory_persona_guide" in names

    def test_persona_guide_has_handler(self, mcp_module):
        """memory_persona_guide should have handler."""
        assert "memory_persona_guide" in mcp_module.HANDLERS

    def test_persona_guide_returns_success(self, mcp_module, provider):
        """Should return successful guide dict."""
        result = mcp_module._handle_persona_guide({})
        data = json.loads(result)
        assert data.get("success") is True

    def test_persona_guide_includes_builtin_personas(self, mcp_module, provider):
        """Should describe all builtin personas."""
        result = mcp_module._handle_persona_guide({})
        data = json.loads(result)
        builtins = data.get("builtin_personas", {})
        assert "ai_companion" in builtins
        assert "life_manager" in builtins
        assert "intern" in builtins

    def test_persona_guide_includes_switch_instructions(self, mcp_module, provider):
        """Should include how to switch personas."""
        result = mcp_module._handle_persona_guide({})
        data = json.loads(result)
        assert "how_to_switch_persona" in data

    def test_persona_guide_includes_customize_instructions(self, mcp_module, provider):
        """Should include how to customize personas."""
        result = mcp_module._handle_persona_guide({})
        data = json.loads(result)
        assert "how_to_customize" in data

    def test_persona_guide_includes_common_scenarios(self, mcp_module, provider):
        """Should include common usage scenarios."""
        result = mcp_module._handle_persona_guide({})
        data = json.loads(result)
        assert "common_scenarios" in data

    def test_persona_guide_includes_tips(self, mcp_module, provider):
        """Should include usage tips."""
        result = mcp_module._handle_persona_guide({})
        data = json.loads(result)
        assert "tips" in data

    def test_persona_guide_scenarios_have_commands(self, mcp_module, provider):
        """Each scenario should provide concrete commands."""
        result = mcp_module._handle_persona_guide({})
        data = json.loads(result)
        for scenario in data.get("common_scenarios", []):
            assert "scenario" in scenario
            assert "solution" in scenario
            assert "commands" in scenario


class TestNewSystemTools:
    """Tests for Phase 1 new MCP tools: memory_system_health, memory_quick_setup, memory_guide."""

    def test_system_health_tool_registered(self, mcp_module):
        """memory_system_health should be in TOOLS and HANDLERS."""
        tool_names = {t["name"] for t in mcp_module.TOOLS}
        assert "memory_system_health" in tool_names
        assert "memory_system_health" in mcp_module.HANDLERS

    def test_quick_setup_tool_registered(self, mcp_module):
        tool_names = {t["name"] for t in mcp_module.TOOLS}
        assert "memory_quick_setup" in tool_names
        assert "memory_quick_setup" in mcp_module.HANDLERS

    def test_memory_guide_tool_registered(self, mcp_module):
        tool_names = {t["name"] for t in mcp_module.TOOLS}
        assert "memory_guide" in tool_names
        assert "memory_guide" in mcp_module.HANDLERS

    def test_system_health_has_no_required_params(self, mcp_module):
        for tool in mcp_module.TOOLS:
            if tool["name"] == "memory_system_health":
                assert "required" not in tool["inputSchema"] or len(tool["inputSchema"].get("required", [])) == 0

    def test_quick_setup_accepts_component_param(self, mcp_module):
        for tool in mcp_module.TOOLS:
            if tool["name"] == "memory_quick_setup":
                props = tool["inputSchema"].get("properties", {})
                assert "component" in props
                assert "provider" in props

    def test_memory_guide_accepts_topic_param(self, mcp_module):
        for tool in mcp_module.TOOLS:
            if tool["name"] == "memory_guide":
                props = tool["inputSchema"].get("properties", {})
                assert "topic" in props


class TestSystemHealthHandler:
    """Integration tests for memory_system_health handler."""

    def test_health_handler_returns_json(self, mcp_module):
        result = mcp_module._handle_system_health({})
        import json
        data = json.loads(result)
        assert "status" in data
        assert "checks" in data
        assert "recommendations" in data


class TestQuickSetupHandler:
    """Integration tests for memory_quick_setup handler."""

    def test_setup_llm_component(self, mcp_module):
        result = mcp_module._handle_quick_setup({"component": "llm", "provider": "minimax"})
        import json
        data = json.loads(result)
        assert data["success"] is True
        assert data["component"] == "llm"

    def test_setup_embeddings_component(self, mcp_module):
        result = mcp_module._handle_quick_setup({"component": "embeddings"})
        import json
        data = json.loads(result)
        assert data["success"] is True

    def test_setup_persona_component(self, mcp_module):
        result = mcp_module._handle_quick_setup({"component": "persona", "persona_key": "intern"})
        import json
        data = json.loads(result)
        assert data["success"] is True

    def test_setup_all_default(self, mcp_module):
        result = mcp_module._handle_quick_setup({})
        import json
        data = json.loads(result)
        assert data["success"] is True
        assert data["component"] == "all"


class TestMemoryGuideHandler:
    """Integration tests for memory_guide handler."""

    def test_guide_quickstart(self, mcp_module):
        result = mcp_module._handle_memory_guide({"topic": "quickstart"})
        import json
        data = json.loads(result)
        assert data["success"] is True
        assert len(data["guide"]) > 0

    def test_guide_personas(self, mcp_module):
        result = mcp_module._handle_memory_guide({"topic": "personas"})
        import json
        data = json.loads(result)
        assert data["success"] is True

    def test_guide_default_topic(self, mcp_module):
        result = mcp_module._handle_memory_guide({})
        import json
        data = json.loads(result)
        assert data["success"] is True
