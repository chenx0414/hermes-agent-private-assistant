"""End-to-end smoke tests for semantic recall integration.

Per spec: Section 17 Phase 7 - Hermes Smoke + Validation
Tests the full flow from provider through retriever to verify semantic integration.
"""

import tempfile
import os
from pathlib import Path

import pytest


class TestSemanticE2E:
    """Phase 7: End-to-end semantic recall smoke tests."""

    @pytest.fixture
    def provider_path(self):
        """Provide a temporary provider path."""
        with tempfile.TemporaryDirectory() as tmpdir:
            yield Path(tmpdir) / "test_semantic_e2e.db"

    @pytest.fixture
    def provider_with_semantic(self, provider_path):
        """Create a provider with semantic index enabled."""
        os.environ["HERMES_EMBEDDING_ENABLED"] = "true"
        os.environ["HERMES_EMBEDDING_PROVIDER"] = "fake"

        from plugins.memory.personal_assistant.provider import PersonalAssistantProvider
        prov = PersonalAssistantProvider(storage_path=str(provider_path))
        prov.initialize(session_id="test_e2e_session")
        yield prov

        os.environ.pop("HERMES_EMBEDDING_ENABLED", None)
        os.environ.pop("HERMES_EMBEDDING_PROVIDER", None)

    @pytest.fixture
    def provider_without_semantic(self, provider_path):
        """Create a provider without semantic index."""
        from plugins.memory.personal_assistant.provider import PersonalAssistantProvider
        prov = PersonalAssistantProvider(storage_path=str(provider_path))
        prov.initialize(session_id="test_e2e_session_no_sem")
        return prov

    def test_search_with_semantic_returns_results(self, provider_with_semantic):
        """Full search flow returns results when semantic is enabled."""
        # Add memory
        provider_with_semantic.handle_tool_call(
            "personal_assistant",
            {"action": "add", "content_en": "Emma works on backend development", "category": "project"}
        )

        # Search should return results
        result = provider_with_semantic.handle_tool_call(
            "personal_assistant",
            {"action": "search", "query": "backend development", "locale": "en"}
        )
        import json
        data = json.loads(result)
        assert data.get("count", 0) >= 1

    def test_search_without_semantic_still_works(self, provider_without_semantic):
        """Search works when semantic is disabled (graceful degradation)."""
        # Add memory
        provider_without_semantic.handle_tool_call(
            "personal_assistant",
            {"action": "add", "content_en": "Emma works on backend development", "category": "project"}
        )

        # Search should still work
        result = provider_without_semantic.handle_tool_call(
            "personal_assistant",
            {"action": "search", "query": "backend development", "locale": "en"}
        )
        import json
        data = json.loads(result)
        assert "facts" in data

    def test_semantic_embedding_written_on_add(self, provider_with_semantic):
        """Verify semantic embedding is written to database on add action."""
        # Add memory
        result = provider_with_semantic.handle_tool_call(
            "personal_assistant",
            {"action": "add", "content_en": "Emma likes sushi", "category": "interest"}
        )
        import json
        data = json.loads(result)
        assert data.get("success") is True

        # Check semantic embeddings table
        conn = provider_with_semantic._conn
        cursor = conn.execute("SELECT COUNT(*) FROM memory_embeddings WHERE status = 'active'")
        count = cursor.fetchone()[0]
        assert count >= 1

    def test_semantic_embedding_updated_on_update(self, provider_with_semantic):
        """Verify semantic embedding is updated when memory is updated."""
        # Add memory
        result = provider_with_semantic.handle_tool_call(
            "personal_assistant",
            {"action": "add", "content_en": "Emma likes sushi", "category": "interest"}
        )
        import json
        data = json.loads(result)
        fact_id = data["fact_id"]

        # Update memory
        provider_with_semantic.handle_tool_call(
            "personal_assistant",
            {"action": "update", "fact_id": fact_id, "content_en": "Emma likes Japanese food"}
        )

        # Check embeddings - should still have 1 (updated)
        stats = provider_with_semantic._semantic_index.get_stats()
        assert stats["embedding_count"] == 1

    def test_semantic_embedding_deleted_on_remove(self, provider_with_semantic):
        """Verify semantic embedding is deleted when memory is removed."""
        # Add memory
        result = provider_with_semantic.handle_tool_call(
            "personal_assistant",
            {"action": "add", "content_en": "Emma likes sushi", "category": "interest"}
        )
        import json
        data = json.loads(result)
        fact_id = data["fact_id"]

        # Verify embedding exists
        stats_before = provider_with_semantic._semantic_index.get_stats()
        assert stats_before["embedding_count"] == 1

        # Remove memory
        provider_with_semantic.handle_tool_call(
            "personal_assistant",
            {"action": "remove", "fact_id": fact_id}
        )

        # Check embedding deleted
        stats_after = provider_with_semantic._semantic_index.get_stats()
        assert stats_after["embedding_count"] == 0

    def test_sync_turn_creates_semantic_embedding(self, provider_with_semantic):
        """Verify sync_turn creates semantic embeddings for extracted facts."""
        # Sync a turn
        provider_with_semantic.sync_turn(
            user_content="I really love Italian food and pizza",
            assistant_content="That's interesting! I'll remember your food preferences.",
        )

        # Check embeddings created
        stats = provider_with_semantic._semantic_index.get_stats()
        assert stats["embedding_count"] >= 1

    def test_prefetch_works_with_semantic_enabled(self, provider_with_semantic):
        """Verify prefetch() works when semantic is enabled."""
        # Add memory
        provider_with_semantic.handle_tool_call(
            "personal_assistant",
            {"action": "add", "content_en": "Emma likes sushi", "category": "interest"}
        )

        # Prefetch should work
        prefetch = provider_with_semantic.prefetch("What do I like to eat?", session_id="test")
        # Prefetch may return empty string if injection policy blocks it, but should not raise
        assert isinstance(prefetch, str)

    def test_list_works_with_semantic_enabled(self, provider_with_semantic):
        """Verify list action works when semantic is enabled."""
        # Add memories
        provider_with_semantic.handle_tool_call(
            "personal_assistant",
            {"action": "add", "content_en": "Emma likes sushi", "category": "interest"}
        )
        provider_with_semantic.handle_tool_call(
            "personal_assistant",
            {"action": "add", "content_en": "Emma works on backend", "category": "project"}
        )

        # List should work
        result = provider_with_semantic.handle_tool_call(
            "personal_assistant",
            {"action": "list", "locale": "en"}
        )
        import json
        data = json.loads(result)
        assert "facts" in data
        assert data.get("count", 0) >= 2


class TestSemanticGracefulDegradation:
    """Test that semantic failures don't break the provider."""

    def test_provider_initializes_without_embedding_env(self, tmp_path):
        """Provider initializes successfully even without embedding env vars."""
        old_enabled = os.environ.pop("HERMES_EMBEDDING_ENABLED", None)
        old_provider = os.environ.pop("HERMES_EMBEDDING_PROVIDER", None)
        # Explicitly disable for this test
        os.environ["HERMES_EMBEDDING_ENABLED"] = "false"

        try:
            from plugins.memory.personal_assistant.provider import PersonalAssistantProvider
            prov = PersonalAssistantProvider(storage_path=str(tmp_path / "test.db"))
            prov.initialize(session_id="test_no_env")

            # Provider should work
            assert prov._initialized is True

            # Semantic should be available=False
            assert prov._semantic_index.is_available() is False
        finally:
            # Restore env
            if old_enabled:
                os.environ["HERMES_EMBEDDING_ENABLED"] = old_enabled
            if old_provider:
                os.environ["HERMES_EMBEDDING_PROVIDER"] = old_provider

    def test_search_works_when_semantic_unavailable(self, tmp_path):
        """Search still works when semantic index is unavailable."""
        # Ensure semantic is not enabled
        os.environ.pop("HERMES_EMBEDDING_ENABLED", None)
        os.environ["HERMES_EMBEDDING_ENABLED"] = "false"

        from plugins.memory.personal_assistant.provider import PersonalAssistantProvider
        prov = PersonalAssistantProvider(storage_path=str(tmp_path / "test.db"))
        prov.initialize(session_id="test_search_no_sem")

        # Add memory
        prov.handle_tool_call(
            "personal_assistant",
            {"action": "add", "content_en": "Test memory", "category": "interest"}
        )

        # Search should work
        result = prov.handle_tool_call(
            "personal_assistant",
            {"action": "search", "query": "test", "locale": "en"}
        )
        import json
        data = json.loads(result)
        assert "facts" in data

    def test_multiple_providers_coexist(self, tmp_path):
        """Multiple providers with different configs can coexist."""
        # First provider with semantic
        os.environ["HERMES_EMBEDDING_ENABLED"] = "true"
        os.environ["HERMES_EMBEDDING_PROVIDER"] = "fake"

        from plugins.memory.personal_assistant.provider import PersonalAssistantProvider
        prov1 = PersonalAssistantProvider(storage_path=str(tmp_path / "prov1.db"))
        prov1.initialize(session_id="session1")

        # Second provider without semantic
        os.environ.pop("HERMES_EMBEDDING_ENABLED", None)
        os.environ["HERMES_EMBEDDING_ENABLED"] = "false"
        prov2 = PersonalAssistantProvider(storage_path=str(tmp_path / "prov2.db"))
        prov2.initialize(session_id="session2")

        # Both should work
        assert prov1._initialized is True
        assert prov2._initialized is True

        # Semantic should differ
        assert prov1._semantic_index.is_available() is True
        assert prov2._semantic_index.is_available() is False

        # Cleanup
        os.environ.pop("HERMES_EMBEDDING_ENABLED", None)
