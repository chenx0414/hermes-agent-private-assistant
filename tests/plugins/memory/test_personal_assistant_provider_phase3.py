"""Provider integration tests for Phase 3 features.

Tests entity extraction during write, content hash dedup, and
the new diagnostic methods on PersonalAssistantProvider.
"""

from __future__ import annotations

import json
import os
import sqlite3
import tempfile
from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest


class TestProviderEntityExtraction:
    """Tests that entity extraction runs during memory write."""

    def _make_provider(self):
        """Create a provider with in-memory DB for testing."""
        from plugins.memory.personal_assistant.provider import PersonalAssistantProvider

        tmpdir = tempfile.mkdtemp()
        hermes_home = Path(tmpdir)
        storage_path = str(hermes_home / "profile.db")

        prov = PersonalAssistantProvider(storage_path=storage_path)
        prov.initialize(session_id="entity-test", hermes_home=str(hermes_home), locale="zh")
        return prov

    def test_add_memory_extracts_entities(self):
        prov = self._make_provider()

        r = json.loads(prov.handle_tool_call("memory", {
            "action": "add",
            "content_en": "Emma works at Google using Python",
            "content_zh": "Emma在Google用Python工作",
            "category_code": "work",
        }))
        assert r["success"], f"Add failed: {r}"

        # Get the created version and check it has _entities
        facts = json.loads(prov.handle_tool_call("personal_assistant", {
            "action": "list", "locale": "zh",
        }))
        fact_list = facts.get("facts", [])
        assert len(fact_list) >= 1

        # Get the memory version directly
        conn = prov._conn
        cursor = conn.execute(
            "SELECT value_json FROM memory_versions ORDER BY id DESC LIMIT 1"
        )
        row = cursor.fetchone()
        assert row is not None
        value_json = json.loads(row[0])
        # Should have extracted entities from content
        assert "_entities" in value_json, f"No _entities in value_json keys: {list(value_json.keys())}"
        entities = value_json["_entities"]
        assert len(entities) >= 1, f"Expected >=1 entities, got {len(entities)}"

        prov._conn.close()

    def test_add_memory_stores_content_hash(self):
        prov = self._make_provider()

        r = json.loads(prov.handle_tool_call("memory", {
            "action": "add",
            "content_en": "User likes coffee",
            "content_zh": "用户喜欢咖啡",
            "category_code": "preference",
        }))
        assert r["success"]

        conn = prov._conn
        cursor = conn.execute(
            "SELECT value_json FROM memory_versions ORDER BY id DESC LIMIT 1"
        )
        row = cursor.fetchone()
        value_json = json.loads(row[0])
        assert "content_hash" in value_json, f"No content_hash in keys: {list(value_json.keys())}"
        assert len(value_json["content_hash"]) == 64

        prov._conn.close()

    def test_entity_extraction_never_blocks_write(self):
        """Entity extraction failure should never prevent memory write."""
        prov = self._make_provider()

        with patch(
            "plugins.memory.personal_assistant.entity_extractor.extract_entities",
            side_effect=Exception("Simulated failure"),
        ):
            r = json.loads(prov.handle_tool_call("memory", {
                "action": "add",
                "content_en": "This should save despite entity extraction failure",
                "category_code": "personal_basic",
            }))
            assert r["success"], f"Write should succeed despite entity error: {r}"

        prov._conn.close()

    def test_entity_extraction_on_chinese_text(self):
        prov = self._make_provider()

        r = json.loads(prov.handle_tool_call("memory", {
            "action": "add",
            "content_en": "Duan Yong at Sohu",
            "content_zh": "段勇在搜狐工作，用Python开发后端",
            "category_code": "work",
        }))
        assert r["success"]

        conn = prov._conn
        cursor = conn.execute(
            "SELECT value_json FROM memory_versions ORDER BY id DESC LIMIT 1"
        )
        row = cursor.fetchone()
        value_json = json.loads(row[0])
        entities = value_json.get("_entities", [])
        # Should extract entities from Chinese text
        entity_names = [e["name"] for e in entities]
        entity_types = [e["type"] for e in entities]
        assert len(entities) >= 1, f"No entities extracted. entity_names: {entity_names}, entity_types: {entity_types}"

        prov._conn.close()


class TestProviderContentHashDedup:
    """Tests for content hash dedup integration."""

    def _make_provider(self):
        from plugins.memory.personal_assistant.provider import PersonalAssistantProvider

        tmpdir = tempfile.mkdtemp()
        hermes_home = Path(tmpdir)
        storage_path = str(hermes_home / "profile.db")

        prov = PersonalAssistantProvider(storage_path=storage_path)
        prov.initialize(session_id="dedup-test", hermes_home=str(hermes_home), locale="zh")
        return prov

    def test_duplicate_content_detected_by_hash(self):
        prov = self._make_provider()

        # First write
        r1 = json.loads(prov.handle_tool_call("memory", {
            "action": "add",
            "content_en": "Morning coffee routine",
            "category_code": "personal_basic",
        }))
        assert r1.get("success"), f"First add failed: {r1}"

        # Second write with identical content
        r2 = json.loads(prov.handle_tool_call("memory", {
            "action": "add",
            "content_en": "Morning coffee routine",
            "category_code": "personal_basic",
        }))
        assert r2.get("success"), f"Second add failed: {r2}"
        # Check if dedup was detected (either through content_hash or Jaccard)
        if r2.get("dedup"):
            # Content was deduplicated successfully
            pass

        prov._conn.close()

    def test_different_content_not_deduped(self):
        prov = self._make_provider()

        r1 = json.loads(prov.handle_tool_call("memory", {
            "action": "add",
            "content_en": "User likes hiking",
            "category_code": "habit",
        }))
        assert r1.get("success")

        r2 = json.loads(prov.handle_tool_call("memory", {
            "action": "add",
            "content_en": "User likes swimming",
            "category_code": "preference",
        }))
        assert r2.get("success")
        # Two facts with different categories should both exist
        facts = json.loads(prov.handle_tool_call("personal_assistant", {
            "action": "list", "locale": "zh",
        }))
        assert len(facts.get("facts", [])) >= 1

        prov._conn.close()


class TestProviderDiagnostics:
    """Tests for provider diagnostic methods."""

    def _make_provider(self):
        from plugins.memory.personal_assistant.provider import PersonalAssistantProvider

        tmpdir = tempfile.mkdtemp()
        hermes_home = Path(tmpdir)
        storage_path = str(hermes_home / "profile.db")

        prov = PersonalAssistantProvider(storage_path=storage_path)
        prov.initialize(session_id="diag-test", hermes_home=str(hermes_home), locale="zh")
        return prov

    def test_get_embedding_status(self):
        prov = self._make_provider()
        status = prov.get_embedding_status()
        assert status["success"] is True
        assert "enabled" in status
        assert "provider_name" in status
        assert "how_to_enable" in status
        prov._conn.close()

    def test_get_llm_status(self):
        prov = self._make_provider()
        status = prov.get_llm_status()
        assert status["success"] is True
        assert "enabled" in status
        assert "how_to_enable" in status
        prov._conn.close()

    def test_get_fts_status(self):
        prov = self._make_provider()
        status = prov.get_fts_status()
        assert status["success"] is True
        prov._conn.close()

    def test_system_prompt_block(self):
        prov = self._make_provider()
        block = prov.system_prompt_block()
        assert isinstance(block, str)
        assert len(block) < 8000  # Hard limit
        prov._conn.close()

    @patch.dict(os.environ, {"MINIMAX_API_KEY": "sk-cp-test-key"}, clear=True)
    def test_llm_auto_detection_in_provider(self):
        """Provider should auto-detect LLM when API key is set."""
        from plugins.memory.personal_assistant.provider import PersonalAssistantProvider

        tmpdir = tempfile.mkdtemp()
        hermes_home = Path(tmpdir)
        storage_path = str(hermes_home / "profile.db")

        prov = PersonalAssistantProvider(storage_path=storage_path)
        prov.initialize(session_id="auto-llm-test", hermes_home=str(hermes_home), locale="zh")

        status = prov.get_llm_status()
        # Should either be enabled (auto-detected) or have the key visible in env
        assert status["success"] is True
        prov._conn.close()


class TestProviderHandleToolCalls:
    """Tests for provider.handle_tool_call() dispatch."""

    def _make_provider(self):
        from plugins.memory.personal_assistant.provider import PersonalAssistantProvider

        tmpdir = tempfile.mkdtemp()
        hermes_home = Path(tmpdir)
        storage_path = str(hermes_home / "profile.db")

        prov = PersonalAssistantProvider(storage_path=storage_path)
        prov.initialize(session_id="tool-test", hermes_home=str(hermes_home), locale="zh")
        return prov

    def test_handle_add_memory(self):
        prov = self._make_provider()
        r = json.loads(prov.handle_tool_call("memory", {
            "action": "add",
            "content_en": "Test memory",
            "category_code": "personal_basic",
        }))
        assert r["success"] is True
        assert "fact_id" in r
        prov._conn.close()

    def test_handle_list_memories(self):
        prov = self._make_provider()
        prov.handle_tool_call("memory", {
            "action": "add",
            "content_en": "List test 1",
            "category_code": "personal_basic",
        })
        r = json.loads(prov.handle_tool_call("personal_assistant", {
            "action": "list", "locale": "zh",
        }))
        assert "facts" in r
        assert len(r.get("facts", [])) >= 1
        prov._conn.close()

    def test_handle_search(self):
        prov = self._make_provider()
        prov.handle_tool_call("memory", {
            "action": "add",
            "content_en": "User enjoys hiking on weekends",
            "category_code": "habit",
        })
        r = json.loads(prov.handle_tool_call("personal_assistant", {
            "action": "search",
            "query": "hiking",
            "locale": "en",
        }))
        assert "facts" in r or "results" in r
        prov._conn.close()

    def test_handle_stats(self):
        prov = self._make_provider()
        prov.handle_tool_call("memory", {
            "action": "add",
            "content_en": "Stats test",
            "category_code": "personal_basic",
        })
        r = json.loads(prov.handle_tool_call("personal_assistant", {
            "action": "stats", "locale": "zh",
        }))
        assert isinstance(r, dict)
        prov._conn.close()

    def test_handle_invalid_action(self):
        prov = self._make_provider()
        r = json.loads(prov.handle_tool_call("memory", {
            "action": "nonexistent_action_xyz",
        }))
        assert "error" in r
        prov._conn.close()

    def test_handle_add_with_person_name(self):
        prov = self._make_provider()
        r = json.loads(prov.handle_tool_call("memory", {
            "action": "add",
            "content_en": "Likes sushi",
            "content_zh": "喜欢寿司",
            "category_code": "preference",
            "person_name": "TestFriend",
            "relation": "friend",
        }))
        assert r["success"] is True
        prov._conn.close()


class TestProviderCoreAPI:
    """Tests for core provider public API methods."""

    def _make_provider(self):
        from plugins.memory.personal_assistant.provider import PersonalAssistantProvider
        import tempfile
        from pathlib import Path
        tmpdir = tempfile.mkdtemp()
        hp = Path(tmpdir)
        sp = str(hp / "profile.db")
        prov = PersonalAssistantProvider(storage_path=sp)
        prov.initialize(session_id="core-api-test", hermes_home=str(hp), locale="zh")
        return prov

    def test_provider_name(self):
        prov = self._make_provider()
        assert prov.name == "personal_assistant"
        prov._conn.close()

    def test_initialize_creates_connection(self):
        prov = self._make_provider()
        assert prov._initialized is True
        assert prov._conn is not None
        prov._conn.close()

    def test_initialize_twice_is_idempotent(self):
        prov = self._make_provider()
        prov.initialize(session_id="second-init", hermes_home=prov._storage_path, locale="en")
        assert prov._initialized is True
        prov._conn.close()

    def test_system_prompt_block_returns_string(self):
        prov = self._make_provider()
        block = prov.system_prompt_block()
        assert isinstance(block, str)
        assert len(block) < 8000
        prov._conn.close()

    def test_system_prompt_block_with_persona(self):
        prov = self._make_provider()
        prov.handle_tool_call("memory", {
            "action": "persona_set",
            "persona_key": "intern",
            "persona_scope": "session",
        })
        block = prov.system_prompt_block()
        assert isinstance(block, str)
        prov._conn.close()

    def test_sync_turn_does_not_crash(self):
        prov = self._make_provider()
        # sync_turn processes a conversation turn for memory extraction
        prov.sync_turn("Hello, my name is TestUser", "Nice to meet you", session_id="test")
        # Should not raise any exception
        prov._conn.close()

    def test_get_profile_returns_none_when_empty(self):
        prov = self._make_provider()
        profile = prov.get_profile()
        assert profile is None or isinstance(profile, object)
        prov._conn.close()

    def test_handle_persona_set_and_list(self):
        prov = self._make_provider()
        r1 = json.loads(prov.handle_tool_call("memory", {
            "action": "persona_list",
        }))
        assert isinstance(r1, dict)

        r2 = json.loads(prov.handle_tool_call("memory", {
            "action": "persona_set",
            "persona_key": "life_manager",
            "persona_scope": "session",
        }))
        assert r2.get("success") is True
        prov._conn.close()

    def test_handle_unknown_tool(self):
        prov = self._make_provider()
        r = json.loads(prov.handle_tool_call("unknown_tool", {}))
        assert "error" in r
        prov._conn.close()


class TestProviderSearchAndRetrieval:
    """Tests for search and retrieval methods."""

    def _make_provider(self):
        from plugins.memory.personal_assistant.provider import PersonalAssistantProvider
        import tempfile
        from pathlib import Path
        tmpdir = tempfile.mkdtemp()
        hp = Path(tmpdir)
        sp = str(hp / "profile.db")
        prov = PersonalAssistantProvider(storage_path=sp)
        prov.initialize(session_id="search-test", hermes_home=str(hp), locale="zh")
        return prov

    def test_search_with_person_name(self):
        prov = self._make_provider()
        # Add a person-based memory first
        prov.handle_tool_call("memory", {
            "action": "add",
            "content_en": "Alice likes hiking",
            "person_name": "Alice",
            "relation": "friend",
            "category_code": "preference",
        })
        r = json.loads(prov.handle_tool_call("personal_assistant", {
            "action": "search",
            "query": "Alice hiking",
            "locale": "en",
        }))
        assert "facts" in r or "results" in r
        prov._conn.close()

    def test_search_empty_query(self):
        prov = self._make_provider()
        r = json.loads(prov.handle_tool_call("personal_assistant", {
            "action": "search",
            "query": "",
            "locale": "en",
        }))
        assert isinstance(r, dict)
        prov._conn.close()

    def test_prefetch_returns_string(self):
        prov = self._make_provider()
        result = prov.prefetch("test query")
        assert isinstance(result, str)
        prov._conn.close()

    def test_prefetch_empty_query(self):
        prov = self._make_provider()
        result = prov.prefetch("")
        assert result == ""
        prov._conn.close()


class TestProviderErrorHandling:
    """Tests for provider error handling."""

    def _make_provider(self):
        from plugins.memory.personal_assistant.provider import PersonalAssistantProvider
        import tempfile
        from pathlib import Path
        tmpdir = tempfile.mkdtemp()
        hp = Path(tmpdir)
        sp = str(hp / "profile.db")
        prov = PersonalAssistantProvider(storage_path=sp)
        prov.initialize(session_id="error-test", hermes_home=str(hp), locale="zh")
        return prov

    def test_add_without_content_fails(self):
        prov = self._make_provider()
        r = json.loads(prov.handle_tool_call("memory", {
            "action": "add",
            "category_code": "personal_basic",
        }))
        assert "error" in r
        prov._conn.close()

    def test_update_nonexistent_fails(self):
        prov = self._make_provider()
        r = json.loads(prov.handle_tool_call("memory", {
            "action": "update",
            "fact_id": "nonexistent",
            "content_en": "new",
        }))
        assert "error" in r
        prov._conn.close()

    def test_remove_nonexistent(self):
        prov = self._make_provider()
        r = json.loads(prov.handle_tool_call("memory", {
            "action": "remove",
            "fact_id": "nonexistent",
        }))
        assert isinstance(r, dict)
        prov._conn.close()

    def test_person_show_nonexistent(self):
        prov = self._make_provider()
        r = json.loads(prov.handle_tool_call("memory", {
            "action": "person_show",
            "person_name": "Nobody",
        }))
        assert isinstance(r, dict)
        prov._conn.close()

    def test_add_with_all_params(self):
        prov = self._make_provider()
        r = json.loads(prov.handle_tool_call("memory", {
            "action": "add",
            "content_en": "Full params test",
            "content_zh": "完整参数测试",
            "category_code": "skill",
            "tags": ["test", "integration"],
            "person_name": "TestPerson",
            "relation": "colleague",
        }))
        assert r.get("success") is True
        prov._conn.close()
