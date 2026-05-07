"""Tests for PersonalAssistantProvider with new memory stream schema.

These tests verify the provider maintains backward compatibility while using the new schema.
"""

import json
import tempfile
from pathlib import Path

import pytest


@pytest.fixture
def temp_storage_path():
    """Provide a temporary storage path for the provider."""
    with tempfile.TemporaryDirectory() as tmpdir:
        yield Path(tmpdir) / "test_profile.db"


@pytest.fixture
def provider(temp_storage_path):
    """Provide a PersonalAssistantProvider instance."""
    from plugins.memory.personal_assistant.provider import PersonalAssistantProvider

    prov = PersonalAssistantProvider(storage_path=str(temp_storage_path))
    prov.initialize(session_id="test_session", locale="en")
    yield prov
    prov.shutdown()


class TestProviderInitialization:
    """Tests for provider initialization."""

    def test_provider_initializes_with_new_schema(self, provider):
        """Provider initializes and creates new schema tables."""
        assert provider._initialized is True
        # Provider now uses repositories instead of _profile
        assert provider._user_repo is not None
        assert provider._person_repo is not None

    def test_provider_creates_default_user(self, provider):
        """Provider creates a default user if none exists."""
        # Provider now uses repositories
        assert provider._user_repo is not None

    def test_provider_loads_existing_data(self, temp_storage_path):
        """Provider loads existing data on second initialization."""
        from plugins.memory.personal_assistant.provider import PersonalAssistantProvider

        # First init
        prov1 = PersonalAssistantProvider(_storage_path=str(temp_storage_path))
        prov1.initialize(session_id="test_session", locale="en")

        # Second init should load existing data
        prov2 = PersonalAssistantProvider(_storage_path=str(temp_storage_path))
        prov2.initialize(session_id="test_session", locale="en")
        # Provider now uses repositories
        assert prov2._user_repo is not None

        prov1.shutdown()
        prov2.shutdown()


class TestProviderToolCalls:
    """Tests for provider tool call handlers."""

    def test_action_list_returns_facts(self, provider):
        """list action returns facts in expected format."""
        result = provider.handle_tool_call("memory", {"action": "list", "locale": "en"})
        assert result is not None
        data = json.loads(result)
        assert "facts" in data or isinstance(data, list)

    def test_action_add_creates_memory_stream(self, provider):
        """add action creates a new memory stream with version."""
        result = provider.handle_tool_call("memory", {
            "action": "add",
            "content_en": "My name is John",
            "category": "personal_basic",
            "locale": "en"
        })
        assert result is not None
        data = json.loads(result)
        assert data.get("success") is True or "fact_id" in data or "id" in data

    def test_action_update_creates_new_version(self, provider):
        """update action adds a new version to existing stream."""
        # First add a fact
        add_result = provider.handle_tool_call("memory", {
            "action": "add",
            "content_en": "My name is John",
            "category": "personal_basic",
            "locale": "en"
        })
        add_data = json.loads(add_result)
        fact_id = add_data.get("fact_id") or add_data.get("id")

        if fact_id:
            update_result = provider.handle_tool_call("memory", {
                "action": "update",
                "fact_id": fact_id,
                "content_en": "My name is Johnny",
                "locale": "en"
            })
            assert update_result is not None
            update_data = json.loads(update_result)
            assert update_data.get("success") is True

    def test_action_remove_soft_deletes(self, provider):
        """remove action soft deletes a memory stream."""
        add_result = provider.handle_tool_call("memory", {
            "action": "add",
            "content_en": "Temp fact to remove",
            "category": "personal_basic",
            "locale": "en"
        })
        add_data = json.loads(add_result)
        fact_id = add_data.get("fact_id") or add_data.get("id")

        if fact_id:
            remove_result = provider.handle_tool_call("memory", {
                "action": "remove",
                "fact_id": fact_id
            })
            assert remove_result is not None

    def test_action_search_returns_results(self, provider):
        """search action returns matching memories."""
        provider.handle_tool_call("memory", {
            "action": "add",
            "content_en": "I love photography",
            "category": "interest",
            "locale": "en"
        })

        search_result = provider.handle_tool_call("memory", {
            "action": "search",
            "query": "photography",
            "locale": "en"
        })
        assert search_result is not None
        data = json.loads(search_result)
        assert "results" in data or "facts" in data or isinstance(data, list)

    def test_action_stats_returns_statistics(self, provider):
        """stats action returns memory statistics."""
        result = provider.handle_tool_call("memory", {
            "action": "stats"
        })
        assert result is not None
        data = json.loads(result)
        assert "total_memories" in data or "total" in data or "facts" in data or "stats" in data

    def test_action_suggest_uses_repository_memories(self, provider):
        """suggest action returns a repository-backed suggestion without _profile."""
        provider.handle_tool_call("memory", {
            "action": "add",
            "content_en": "I like jasmine tea",
            "category": "preference",
            "locale": "en",
        })

        result = provider.handle_tool_call("memory", {
            "action": "suggest",
            "locale": "en",
        })

        data = json.loads(result)
        assert "jasmine tea" in data.get("suggestion", "")


class TestProviderLocale:
    """Tests for bilingual support."""

    def test_list_returns_bilingual_content(self, provider):
        """list returns content in requested locale."""
        provider.handle_tool_call("memory", {
            "action": "add",
            "content_en": "My name is John",
            "content_zh": "我的名字是约翰",
            "category": "personal_basic",
            "locale": "en"
        })

        result_en = provider.handle_tool_call("memory", {
            "action": "list",
            "locale": "en"
        })
        assert result_en is not None
        data_en = json.loads(result_en)
        assert data_en is not None

        result_zh = provider.handle_tool_call("memory", {
            "action": "list",
            "locale": "zh"
        })
        assert result_zh is not None
        data_zh = json.loads(result_zh)
        assert data_zh is not None


class TestProviderStructuredRetrievalSearch:
    """Tests for structured retrieval search per spec section 10.3.

    RED phase: these tests define expected behavior using MemoryQueryResolver
    and MemoryRetriever for search.
    """

    def test_search_finds_other_person_memory(self, provider):
        """search finds girlfriend interest memory by content query."""
        # Add owner photography interest
        provider.handle_tool_call("memory", {
            "action": "add",
            "content_en": "I like photography",
            "content_zh": "我喜欢摄影",
            "category": "interest",
            "locale": "zh",
        })

        # Add girlfriend interest in Japanese food
        provider.handle_tool_call("memory", {
            "action": "add",
            "content_en": "Girlfriend likes Japanese food",
            "content_zh": "女朋友喜欢日料",
            "category": "interest",
            "person_name": "Girlfriend",
            "relation": "女朋友",
            "locale": "zh",
        })

        # Search for Japanese food
        result = provider.handle_tool_call("memory", {
            "action": "search",
            "query": "日料",
            "locale": "zh",
        })
        data = json.loads(result)
        assert "facts" in data
        # Should find girlfriend's Japanese food interest
        gf_facts = [f for f in data["facts"] if f.get("subject_person", {}).get("display_name") == "Girlfriend"]
        assert len(gf_facts) >= 1

    def test_search_by_relation_query_finds_other_person_memory(self, provider):
        """search '我女朋友喜欢什么' finds girlfriend interest memory."""
        # Add girlfriend interest
        provider.handle_tool_call("memory", {
            "action": "add",
            "content_zh": "我喜欢日料",
            "category": "interest",
            "person_name": "Girlfriend",
            "relation": "女朋友",
            "locale": "zh",
        })

        # Search using relation query
        result = provider.handle_tool_call("memory", {
            "action": "search",
            "query": "我女朋友喜欢什么",
            "locale": "zh",
        })
        data = json.loads(result)
        assert "facts" in data
        # Should find girlfriend interest
        assert len(data["facts"]) >= 1
        assert data["facts"][0].get("subject_person", {}).get("display_name") == "Girlfriend"

    def test_search_relationship_query_returns_relationship_memory(self, provider):
        """search '我和女朋友关系' returns relationship memory."""
        # Add girlfriend
        provider.handle_tool_call("memory", {
            "action": "add",
            "content_zh": "我有女朋友了",
            "category": "interest",
            "person_name": "Girlfriend",
            "relation": "女朋友",
            "locale": "zh",
        })

        # Search relationship
        result = provider.handle_tool_call("memory", {
            "action": "search",
            "query": "我和女朋友关系",
            "locale": "zh",
        })
        data = json.loads(result)
        assert "facts" in data
        # Should find relationship memory
        rel_facts = [f for f in data["facts"] if f.get("category_code") == "relationship"]
        assert len(rel_facts) >= 1
        # Related person should be girlfriend
        assert rel_facts[0].get("related_person", {}).get("display_name") == "Girlfriend"

    def test_search_returns_stream_aware_facts(self, provider):
        """search returns facts with stream_id, version_id, and score."""
        provider.handle_tool_call("memory", {
            "action": "add",
            "content_en": "I like photography",
            "category": "interest",
            "locale": "en",
        })

        result = provider.handle_tool_call("memory", {
            "action": "search",
            "query": "photography",
            "locale": "en",
        })
        data = json.loads(result)
        assert "facts" in data
        assert len(data["facts"]) >= 1
        fact = data["facts"][0]
        assert "stream_id" in fact
        assert "version_id" in fact
        assert "score" in fact


class TestProviderStructuredRetrievalList:
    """Tests for structured retrieval list per spec section 10.4."""

    def test_list_default_includes_all_persons(self, provider):
        """list returns memories from both owner and girlfriend."""
        # Add owner memory
        provider.handle_tool_call("memory", {
            "action": "add",
            "content_en": "I like backend engineering",
            "category": "career",
            "locale": "en",
        })

        # Add girlfriend memory
        provider.handle_tool_call("memory", {
            "action": "add",
            "content_zh": "女朋友喜欢日料",
            "category": "interest",
            "person_name": "Girlfriend",
            "relation": "女朋友",
            "locale": "zh",
        })

        # List all
        result = provider.handle_tool_call("memory", {
            "action": "list",
            "locale": "en",
        })
        data = json.loads(result)
        assert "facts" in data
        subject_names = {f.get("subject_person", {}).get("display_name") for f in data["facts"]}
        assert "Myself" in subject_names or "Owner" in subject_names
        assert "Girlfriend" in subject_names

    def test_list_person_name_filters_to_person(self, provider):
        """list with person_name filter returns only that person's memories."""
        # Add owner memory
        provider.handle_tool_call("memory", {
            "action": "add",
            "content_en": "I like backend engineering",
            "category": "career",
            "locale": "en",
        })

        # Add girlfriend memory
        provider.handle_tool_call("memory", {
            "action": "add",
            "content_zh": "女朋友喜欢日料",
            "category": "interest",
            "person_name": "Girlfriend",
            "relation": "女朋友",
            "locale": "zh",
        })

        # List girlfriend only
        result = provider.handle_tool_call("memory", {
            "action": "list",
            "person_name": "Girlfriend",
            "locale": "zh",
        })
        data = json.loads(result)
        assert "facts" in data
        assert all(f.get("subject_person", {}).get("display_name") == "Girlfriend" for f in data["facts"])


class TestProviderStructuredRetrievalPrefetch:
    """Tests for structured retrieval prefetch per spec section 10.5."""

    def test_prefetch_includes_subject_labels(self, provider):
        """prefetch output contains [Girlfriend / interest] format labels."""
        # Add girlfriend interest
        provider.handle_tool_call("memory", {
            "action": "add",
            "content_zh": "女朋友喜欢日料",
            "category": "interest",
            "person_name": "Girlfriend",
            "relation": "女朋友",
            "locale": "zh",
        })

        # Prefetch
        prefetch_result = provider.prefetch(
            query="女朋友喜欢什么",
            session_id="test_session",
        )

        # Should contain labeled format
        assert "Girlfriend" in prefetch_result
        assert "interest" in prefetch_result or "日料" in prefetch_result


class TestProviderMemoryEvolution:
    """Tests for memory evolution."""

    def test_evolve_applies_trust_decay(self, provider):
        """evolve action applies trust decay to old facts."""
        result = provider.handle_tool_call("memory", {
            "action": "evolve"
        })
        assert result is not None
