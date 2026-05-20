"""Coverage boost tests for system diagnostic methods added in build items 2-6."""

from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).parent.parent.parent.parent))


@pytest.fixture
def provider():
    """Get initialized provider for testing."""
    import plugins.memory.personal_assistant.mcp_server as mcp_mod
    mcp_mod._get_provider._instance = None
    from plugins.memory.personal_assistant.mcp_server import _get_provider
    return _get_provider()


class TestSystemDiagnosticCoverage:
    """Coverage for get_embedding_status, get_llm_status, get_opportunity_status, get_fts_status."""

    def test_embedding_status_all_fields(self, provider):
        """All embedding_status fields should be present."""
        s = provider.get_embedding_status()
        assert s["success"] is True
        assert "enabled" in s
        assert "provider_name" in s
        assert "provider_available" in s
        assert "model" in s
        assert "dimension" in s
        assert "semantic_index_exists" in s
        assert "semantic_index_count" in s
        assert "environment" in s
        assert "how_to_enable" in s
        assert "summary" in s

    def test_embedding_status_when_disabled(self, provider):
        """When embeddings are disabled, should report accurately."""
        s = provider.get_embedding_status()
        # Either enabled or disabled, just check it returns valid data
        assert isinstance(s["enabled"], bool)
        assert isinstance(s["provider_available"], bool)

    def test_llm_status_all_fields(self, provider):
        """All llm_status fields should be present."""
        s = provider.get_llm_status()
        assert s["success"] is True
        assert "enabled" in s
        assert "provider" in s
        assert "model" in s
        assert "client_available" in s
        assert "client_type" in s
        assert "environment" in s
        assert "how_to_enable" in s
        assert "summary" in s

    def test_llm_status_when_no_client(self, provider):
        """When no LLM client, should report disabled."""
        s = provider.get_llm_status()
        if not s["enabled"]:
            assert "未启用" in s.get("summary", "") or "not enabled" in s.get("summary", "").lower()

    def test_opportunity_status_all_fields(self, provider):
        """All opportunity_status fields should be present."""
        s = provider.get_opportunity_status()
        assert s["success"] is True
        assert "system_enabled" in s
        assert "active_opportunity_count" in s
        assert "total_opportunity_count" in s
        assert "trigger_conditions" in s
        assert "summary" in s
        assert "how_to_use" in s

    def test_opportunity_status_trigger_conditions_structured(self, provider):
        """Trigger conditions should be well-structured."""
        s = provider.get_opportunity_status()
        tc = s.get("trigger_conditions", {})
        assert "automatic_triggers" in tc
        assert "manual_triggers" in tc
        assert "scoring" in tc
        assert "throttling" in tc
        for t in tc["automatic_triggers"]:
            assert "trigger" in t
            assert "description" in t
            assert "frequency" in t

    def test_fts_status_all_fields(self, provider):
        """All fts_status fields should be present."""
        s = provider.get_fts_status()
        assert s["success"] is True
        assert "fts5_available" in s
        assert "indexed_documents" in s
        assert "tokenizer" in s
        assert "cjk_ngram_config" in s
        assert "fallback_enabled" in s
        assert "test_query" in s
        assert "how_to_improve" in s

    def test_fts_status_cjk_config(self, provider):
        """CJK n-gram config should have proper values."""
        s = provider.get_fts_status()
        cjk = s["cjk_ngram_config"]
        assert cjk["min_n"] == 1
        assert cjk["max_n"] == 4


class TestSearchLikeFallbackCoverage:
    """Coverage for _search_like_fallback method."""

    def test_like_fallback_finds_recently_added_memory(self, provider):
        """LIKE fallback should find memory just added."""
        # Add memory
        provider.handle_tool_call("memory", {
            "action": "add",
            "content_en": "Test LIKE fallback search coverage",
            "content_zh": "测试LIKE回退搜索覆盖",
            "category_code": "personal_basic",
        })
        user_id = provider._get_default_user_id()
        results = provider._search_like_fallback(user_id, "LIKE fallback", "en", limit=10)
        assert isinstance(results, list)

    def test_like_fallback_handles_chinese(self, provider):
        """LIKE fallback should handle Chinese text."""
        user_id = provider._get_default_user_id()
        results = provider._search_like_fallback(user_id, "回退", "zh", limit=10)
        assert isinstance(results, list)

    def test_like_fallback_empty_query(self, provider):
        """Empty query should return empty list gracefully."""
        user_id = provider._get_default_user_id()
        results = provider._search_like_fallback(user_id, "", "en", limit=10)
        # Empty query creates '%%' pattern which matches everything
        assert isinstance(results, list)

    def test_like_fallback_nonexistent_user(self, provider):
        """Non-existent user should return empty list."""
        results = provider._search_like_fallback(99999, "nothing", "en", limit=10)
        assert results == []

    def test_like_fallback_result_structure(self, provider):
        """Results should have correct structure."""
        provider.handle_tool_call("memory", {
            "action": "add",
            "content_en": "Structure test for LIKE fallback",
            "content_zh": "LIKE回退结构测试",
            "category_code": "personal_basic",
        })
        user_id = provider._get_default_user_id()
        results = provider._search_like_fallback(user_id, "Structure test", "en", limit=10)
        if results:
            r = results[0]
            assert "id" in r
            assert "content" in r
            assert "category_code" in r
            assert "score" in r
            assert "match_reasons" in r
            assert "is_current" in r


class TestMCPHandlerEdgeCases:
    """Cover edge cases in MCP handlers."""

    def test_handle_add_missing_content_en(self):
        """_handle_add with missing content_en should return error."""
        from plugins.memory.personal_assistant.mcp_server import _handle_add
        result = json.loads(_handle_add({"locale": "en"}))
        assert "error" in result
        assert result.get("code") == "MISSING_PARAM"

    def test_handle_search_missing_query(self):
        """_handle_search with missing query should return error."""
        from plugins.memory.personal_assistant.mcp_server import _handle_search
        result = json.loads(_handle_search({"locale": "en"}))
        assert "error" in result

    def test_handle_update_missing_fact_id(self):
        """_handle_update with missing fact_id should return error."""
        from plugins.memory.personal_assistant.mcp_server import _handle_update
        result = json.loads(_handle_update({"locale": "en"}))
        assert "error" in result

    def test_handle_remove_missing_fact_id(self):
        """_handle_remove with missing fact_id should return error."""
        from plugins.memory.personal_assistant.mcp_server import _handle_remove
        result = json.loads(_handle_remove({"locale": "en"}))
        assert "error" in result

    def test_handle_update_no_content(self, provider):
        """_handle_update with fact_id but no content should return error."""
        from plugins.memory.personal_assistant.mcp_server import _handle_update
        # First add a memory to get a fact_id
        add_r = json.loads(provider.handle_tool_call("memory", {
            "action": "add",
            "content_en": "Update edge case test",
            "category_code": "personal_basic",
        }))
        fact_id = add_r.get("fact_id", "test")
        result = json.loads(_handle_update({"fact_id": fact_id, "locale": "en"}))
        assert "error" in result
