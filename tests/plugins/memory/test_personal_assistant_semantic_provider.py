"""Tests for semantic index integration in PersonalAssistantProvider.

Per spec: Section 17 Phase 4 - Provider Write Sync
"""

import tempfile
from pathlib import Path

import pytest


class TestSemanticProviderWriteSync:
    """Phase 4: Provider write sync tests per spec Section 9.3."""

    @pytest.fixture
    def provider_path(self):
        """Provide a temporary provider path."""
        with tempfile.TemporaryDirectory() as tmpdir:
            yield Path(tmpdir) / "test_semantic.db"

    @pytest.fixture
    def provider(self, provider_path):
        """Create a provider with semantic index enabled via fake provider."""
        import os
        os.environ["HERMES_EMBEDDING_ENABLED"] = "true"
        os.environ["HERMES_EMBEDDING_PROVIDER"] = "fake"

        from plugins.memory.personal_assistant.provider import PersonalAssistantProvider
        prov = PersonalAssistantProvider(storage_path=str(provider_path))
        prov.initialize(session_id="test_session")
        yield prov

        # Cleanup env
        os.environ.pop("HERMES_EMBEDDING_ENABLED", None)
        os.environ.pop("HERMES_EMBEDDING_PROVIDER", None)

    @pytest.fixture
    def provider_disabled(self, provider_path):
        """Create a provider with semantic index explicitly disabled."""
        import os
        os.environ["HERMES_EMBEDDING_ENABLED"] = "false"
        from plugins.memory.personal_assistant.provider import PersonalAssistantProvider
        prov = PersonalAssistantProvider(storage_path=str(provider_path))
        prov.initialize(session_id="test_session_disabled")
        return prov

    def test_semantic_index_initialized_when_enabled(self, provider):
        """Provider initializes semantic index when enabled."""
        assert provider._semantic_index is not None
        assert provider._semantic_index_available is True

    def test_semantic_index_can_be_disabled(self, provider_disabled):
        """Semantic index is not available when disabled."""
        assert provider_disabled._semantic_index is not None
        # Provider still creates the index object, but it's not available
        assert provider_disabled._semantic_index.is_available() is False

    def test_add_creates_semantic_embedding(self, provider):
        """add action creates semantic embedding for the stream."""
        # Add a memory
        result = provider.handle_tool_call(
            "personal_assistant",
            {"action": "add", "content_en": "Emma likes sushi", "category": "interest"}
        )
        import json
        data = json.loads(result)
        assert data.get("success") is True

        # Check semantic index has the embedding
        stats = provider._semantic_index.get_stats()
        assert stats["embedding_count"] == 1

    def test_add_chinese_content_creates_embedding(self, provider):
        """add with Chinese content creates semantic embedding."""
        result = provider.handle_tool_call(
            "personal_assistant",
            {"action": "add", "content_zh": "小明喜欢日料", "category": "interest"}
        )
        import json
        data = json.loads(result)
        assert data.get("success") is True

        # Check semantic index has the embedding
        stats = provider._semantic_index.get_stats()
        assert stats["embedding_count"] == 1

    def test_update_creates_new_embedding(self, provider):
        """update action creates new semantic embedding for updated content."""
        # Add initial memory
        result = provider.handle_tool_call(
            "personal_assistant",
            {"action": "add", "content_en": "Emma likes sushi", "category": "interest"}
        )
        import json
        data = json.loads(result)
        fact_id = data["fact_id"]

        # Update the memory
        update_result = provider.handle_tool_call(
            "personal_assistant",
            {"action": "update", "fact_id": fact_id, "content_en": "Emma likes Japanese food"}
        )
        update_data = json.loads(update_result)
        assert update_data.get("success") is True

        # Should still have 1 embedding (updated, not duplicated)
        stats = provider._semantic_index.get_stats()
        assert stats["embedding_count"] == 1

    def test_remove_deletes_embedding(self, provider):
        """remove action deletes semantic embedding."""
        # Add initial memory
        result = provider.handle_tool_call(
            "personal_assistant",
            {"action": "add", "content_en": "Emma likes sushi", "category": "interest"}
        )
        import json
        data = json.loads(result)
        fact_id = data["fact_id"]

        # Verify embedding exists
        stats_before = provider._semantic_index.get_stats()
        assert stats_before["embedding_count"] == 1

        # Remove the memory
        remove_result = provider.handle_tool_call(
            "personal_assistant",
            {"action": "remove", "fact_id": fact_id}
        )
        remove_data = json.loads(remove_result)
        assert remove_data.get("success") is True

        # Embedding should be deleted
        stats_after = provider._semantic_index.get_stats()
        assert stats_after["embedding_count"] == 0

    def test_sync_turn_creates_embedding(self, provider):
        """sync_turn creates semantic embeddings for extracted facts."""
        # Sync a turn with fact
        provider.sync_turn(
            user_content="I really like Italian food",
            assistant_content="Great, I'll remember that you like Italian food",
        )

        # Check semantic index has the embedding
        stats = provider._semantic_index.get_stats()
        assert stats["embedding_count"] >= 1

    def test_multiple_adds_same_category_creates_one_embedding(self, provider):
        """Multiple adds with same category create embeddings for same stream."""
        # Add multiple memories with same category (same person)
        # They go to the same stream, so only 1 embedding
        for i in range(3):
            result = provider.handle_tool_call(
                "personal_assistant",
                {"action": "add", "content_en": f"Memory {i}", "category": "interest"}
            )

        # Same stream = 1 embedding (only latest version)
        stats = provider._semantic_index.get_stats()
        assert stats["embedding_count"] == 1

    def test_multiple_adds_different_categories_create_embeddings(self, provider):
        """Multiple adds with different categories create separate embeddings."""
        # Add memories with different categories
        provider.handle_tool_call(
            "personal_assistant",
            {"action": "add", "content_en": "Emma works on backend", "category": "project"}
        )
        provider.handle_tool_call(
            "personal_assistant",
            {"action": "add", "content_en": "Emma likes sushi", "category": "interest"}
        )
        provider.handle_tool_call(
            "personal_assistant",
            {"action": "add", "content_en": "Emma is learning Python", "category": "skill"}
        )

        # Different categories = different streams = 3 embeddings
        stats = provider._semantic_index.get_stats()
        assert stats["embedding_count"] == 3

    def test_relationship_memory_creates_embedding(self, provider):
        """Relationship memory creation also creates semantic embedding."""
        # Add a relationship memory
        result = provider.handle_tool_call(
            "personal_assistant",
            {
                "action": "add",
                "content_en": "My girlfriend likes sushi",
                "category": "relationship",
                "person_name": "girlfriend",
                "relation": "女朋友",
            }
        )
        import json
        data = json.loads(result)

        # Should have embeddings for the relationship memory
        # (Relationship memory creates 2 streams: relationship + the person's personal stream)
        stats = provider._semantic_index.get_stats()
        assert stats["embedding_count"] >= 1


class TestSemanticProviderSearch:
    """Test semantic search integration with provider."""

    @pytest.fixture
    def provider_path(self):
        """Provide a temporary provider path."""
        with tempfile.TemporaryDirectory() as tmpdir:
            yield Path(tmpdir) / "test_semantic_search.db"

    @pytest.fixture
    def provider(self, provider_path):
        """Create a provider with semantic index enabled."""
        import os
        os.environ["HERMES_EMBEDDING_ENABLED"] = "true"
        os.environ["HERMES_EMBEDDING_PROVIDER"] = "fake"

        from plugins.memory.personal_assistant.provider import PersonalAssistantProvider
        prov = PersonalAssistantProvider(storage_path=str(provider_path))
        prov.initialize(session_id="test_search_session")

        # Add some memories with distinct semantic content
        prov.handle_tool_call(
            "personal_assistant",
            {"action": "add", "content_en": "Emma works on backend development", "category": "project"}
        )
        prov.handle_tool_call(
            "personal_assistant",
            {"action": "add", "content_en": "Emma likes sushi and Japanese food", "category": "interest"}
        )
        prov.handle_tool_call(
            "personal_assistant",
            {"action": "add", "content_en": "Emma is learning Python", "category": "skill"}
        )

        yield prov

        os.environ.pop("HERMES_EMBEDDING_ENABLED", None)
        os.environ.pop("HERMES_EMBEDDING_PROVIDER", None)

    def test_search_uses_semantic_when_available(self, provider):
        """Search action uses semantic index when available."""
        # The search action currently uses structured retrieval
        # Semantic search would be integrated in Phase 5 (Retriever Fusion)
        # This test verifies the semantic index is populated
        stats = provider._semantic_index.get_stats()
        assert stats["embedding_count"] == 3

    def test_semantic_search_method_works(self, provider):
        """Semantic search method returns results."""
        # Test the semantic search directly
        # Use "sushi" which is a keyword in FakeEmbeddingProvider
        results = provider._semantic_index.search(
            owner_user_id=1,
            query="sushi",
        )

        # Should find the sushi/Japanese food memory
        assert len(results) >= 1

    def test_semantic_search_with_subject_filter(self, provider):
        """Semantic search respects subject_person_id filter."""
        # Search with subject filter
        results = provider._semantic_index.search(
            owner_user_id=1,
            query="development",
            subject_person_id=1,
        )

        # All results should be for subject person 1
        for r in results:
            assert r["subject_person_id"] == 1
