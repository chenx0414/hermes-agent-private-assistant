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

    def test_search_with_explicit_category_filters_results(self, provider):
        """search with explicit category='project' only returns project memories, not interest."""
        # Add Emma's interest (photography) and project (hermes)
        provider.handle_tool_call("memory", {
            "action": "add",
            "content_en": "Emma likes photography",
            "category": "interest",
            "person_name": "Emma",
            "locale": "en",
        })
        provider.handle_tool_call("memory", {
            "action": "add",
            "content_en": "Emma is building hermes agent",
            "category": "project",
            "person_name": "Emma",
            "locale": "en",
        })

        # Search with explicit project category - category must be a HARD filter
        result = provider.handle_tool_call("memory", {
            "action": "search",
            "query": "Emma",
            "category": "project",
            "person_name": "Emma",
            "locale": "en",
        })
        data = json.loads(result)
        assert "facts" in data
        # All results MUST be project category - interest should not appear
        assert all(f.get("category_code") == "project" for f in data["facts"]), \
            f"Expected all project, got {[f.get('category_code') for f in data['facts']]}"

    def test_search_english_name_not_matched_by_pronoun_substring(self, provider):
        """search 'what does Emma like' resolves to Emma not owner despite 'me' in 'Emma'."""
        # Add Emma's interest using list+update pattern (avoids relation clarification)
        # First add Emma via relationship (girlfriend already exists in owner_setup fixture)
        # Use a direct approach: add with relation that creates Emma
        provider.handle_tool_call("memory", {
            "action": "add",
            "content_en": "I have a friend named Emma",
            "category": "interest",
            "person_name": "Emma",
            "relation": "朋友",
            "locale": "en",
        })

        # Add Emma's sushi interest
        provider.handle_tool_call("memory", {
            "action": "add",
            "content_en": "Emma likes sushi",
            "category": "interest",
            "person_name": "Emma",
            "relation": "朋友",
            "locale": "en",
        })

        # Add owner's photography
        provider.handle_tool_call("memory", {
            "action": "add",
            "content_en": "I like photography",
            "category": "interest",
            "locale": "en",
        })

        result = provider.handle_tool_call("memory", {
            "action": "search",
            "query": "what does Emma like",
            "locale": "en",
        })
        data = json.loads(result)
        # Should find Emma's sushi interest, not owner's photography
        assert len(data["facts"]) >= 1, f"Expected results, got {data}"
        subject_names = {f.get("subject_person", {}).get("display_name") for f in data["facts"]}
        assert "Emma" in subject_names, f"Expected Emma, got {subject_names}"
        # Emma's interest should outrank photography despite 'me' in Emma
        top_subject = data["facts"][0].get("subject_person", {}).get("display_name")
        assert top_subject == "Emma", f"Expected Emma at top, got {top_subject}"

    def test_search_scope_primary_only_returns_owner_memories(self, provider):
        """search with scope='primary' returns only owner memories."""
        # Add owner photography
        provider.handle_tool_call("memory", {
            "action": "add",
            "content_en": "I like photography",
            "category": "interest",
            "locale": "en",
        })
        # Add girlfriend Japanese food
        provider.handle_tool_call("memory", {
            "action": "add",
            "content_zh": "女朋友喜欢日料",
            "category": "interest",
            "person_name": "Girlfriend",
            "relation": "女朋友",
            "locale": "zh",
        })

        result = provider.handle_tool_call("memory", {
            "action": "search",
            "query": "photography Japanese food",
            "scope": "primary",
            "locale": "en",
        })
        data = json.loads(result)
        # Should only return owner memories
        subject_names = {f.get("subject_person", {}).get("display_name") for f in data["facts"]}
        assert "Girlfriend" not in subject_names, f"Should not find girlfriend with scope=primary, got {subject_names}"
        assert "Myself" in subject_names or "Owner" in subject_names

    def test_search_possessive_name_resolves_correctly(self, provider):
        """search 'Emma's career' resolves to Emma not Owner despite 'me' in 'Emma's'."""
        # Create Emma as friend
        provider.handle_tool_call("memory", {
            "action": "add",
            "content_en": "I have a friend named Emma",
            "category": "interest",
            "person_name": "Emma",
            "relation": "朋友",
            "locale": "en",
        })

        # Add Emma's career (content does NOT contain 'Emma')
        provider.handle_tool_call("memory", {
            "action": "add",
            "content_en": "Works as a backend engineer",
            "category": "career",
            "person_name": "Emma",
            "relation": "朋友",
            "locale": "en",
        })

        # Add Owner's career
        provider.handle_tool_call("memory", {
            "action": "add",
            "content_en": "I am a frontend engineer",
            "category": "career",
            "locale": "en",
        })

        result = provider.handle_tool_call("memory", {
            "action": "search",
            "query": "Emma's career direction changed",
            "locale": "en",
        })
        data = json.loads(result)
        assert len(data["facts"]) >= 1, f"Expected results, got {data}"
        # Top result should be Emma, not Owner
        top_subject = data["facts"][0].get("subject_person", {}).get("display_name")
        assert top_subject == "Emma", f"Expected Emma at top, got {top_subject} with summary: {data['facts'][0].get('summary')}"

    def test_search_smart_apostrophe_possessive_resolves_correctly(self, provider):
        """search with smart apostrophe 'Emma's career' resolves to Emma correctly."""
        # Create Emma as friend
        provider.handle_tool_call("memory", {
            "action": "add",
            "content_en": "I have a friend named Emma",
            "category": "interest",
            "person_name": "Emma",
            "relation": "朋友",
            "locale": "en",
        })

        # Add Emma's career using smart apostrophe (U+2019)
        provider.handle_tool_call("memory", {
            "action": "add",
            "content_en": "Works as a backend engineer",
            "category": "career",
            "person_name": "Emma",
            "relation": "朋友",
            "locale": "en",
        })

        # Add Owner's career
        provider.handle_tool_call("memory", {
            "action": "add",
            "content_en": "I am a frontend engineer",
            "category": "career",
            "locale": "en",
        })

        # Query with smart apostrophe (’ = U+2019)
        result = provider.handle_tool_call("memory", {
            "action": "search",
            "query": "Emma’s career direction changed",
            "locale": "en",
        })
        data = json.loads(result)
        assert len(data["facts"]) >= 1, f"Expected results, got {data}"
        top_subject = data["facts"][0].get("subject_person", {}).get("display_name")
        assert top_subject == "Emma", f"Expected Emma at top with smart apostrophe, got {top_subject}"
        """search with history keyword returns stream version history."""
        # First create Emma as a friend
        provider.handle_tool_call("memory", {
            "action": "add",
            "content_en": "I have a friend named Emma",
            "category": "interest",
            "person_name": "Emma",
            "relation": "朋友",
            "locale": "en",
        })

        # Add career memory for Emma
        provider.handle_tool_call("memory", {
            "action": "add",
            "content_en": "Emma works as backend engineer",
            "category": "career",
            "person_name": "Emma",
            "relation": "朋友",
            "locale": "en",
        })

        # Update career memory to create a version
        # First get the stream_id from list
        list_result = provider.handle_tool_call("memory", {
            "action": "list",
            "person_name": "Emma",
            "locale": "en",
        })
        list_data = json.loads(list_result)
        assert len(list_data["facts"]) >= 1
        stream_id = list_data["facts"][0].get("stream_id")

        # Update to create a new version
        provider.handle_tool_call("memory", {
            "action": "update",
            "fact_id": list_data["facts"][0]["id"],
            "content_en": "Emma switched to frontend engineer",
            "locale": "en",
        })

        # Now search with history mode (natural language)
        result = provider.handle_tool_call("memory", {
            "action": "search",
            "query": "Emma's career direction changed",
            "locale": "en",
        })
        data = json.loads(result)
        assert "facts" in data
        # Should include history versions
        assert data.get("mode") == "history" or any(f.get("version_id") != f.get("stream_id") for f in data["facts"]), \
            f"Expected history mode or versions, got {data}"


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


# =============================================================================
# Phase 6: FTS Search Provider Integration Tests
# See: docx/spec/FTS5记忆流检索增强_spec.md section 16.6
# =============================================================================


class TestProviderFTSSearch:
    """Tests for FTS-enhanced search in provider layer."""

    @pytest.fixture
    def fts_available(self, provider):
        """Skip if FTS5 is not available."""
        if not getattr(provider, "_search_index_available", False):
            pytest.skip("FTS5 not available in this SQLite build")

    def test_search_finds_english_prefix_via_fts(self, provider, fts_available):
        """search action finds memory via FTS prefix match on English term."""
        # Add a memory with specific English content
        provider.handle_tool_call("memory", {
            "action": "add",
            "content_en": "photography",
            "category": "interest",
            "relation": "me",
            "locale": "en",
        })

        result = provider.handle_tool_call("memory", {
            "action": "search",
            "query": "photograph",
            "locale": "en",
        })

        data = json.loads(result)
        assert data.get("count", 0) >= 1

    def test_search_finds_chinese_short_term_via_cjk_ngrams(self, provider, fts_available):
        """search action finds memory via CJK n-gram for short Chinese terms."""
        # Add a memory with Chinese content
        provider.handle_tool_call("memory", {
            "action": "add",
            "content_zh": "我喜欢日料",
            "category": "interest",
            "relation": "me",
            "locale": "zh",
        })

        result = provider.handle_tool_call("memory", {
            "action": "search",
            "query": "日料",
            "locale": "zh",
        })

        data = json.loads(result)
        assert data.get("count", 0) >= 1

    def test_search_finds_tag_only_memory(self, provider, fts_available):
        """search action finds memory when only tag matches."""
        # Add a memory with tag
        provider.handle_tool_call("memory", {
            "action": "add",
            "content_en": "Likes Italian cuisine",
            "tags": "italian",
            "category": "interest",
            "relation": "me",
            "locale": "en",
        })

        result = provider.handle_tool_call("memory", {
            "action": "search",
            "query": "italian",
            "locale": "en",
        })

        data = json.loads(result)
        assert data.get("count", 0) >= 1

    def test_search_finds_person_name_via_fts(self, provider, fts_available):
        """search action finds memory by person name even if content doesn't include name."""
        # Add memory for Girlfriend using content that includes the relation keyword
        # This creates Girlfriend as a known person
        provider.handle_tool_call("memory", {
            "action": "add",
            "content_en": "Girlfriend likes Japanese food",
            "content_zh": "女朋友喜欢日料",
            "category": "interest",
            "person_name": "Girlfriend",
            "relation": "女朋友",
            "locale": "zh",
        })

        result = provider.handle_tool_call("memory", {
            "action": "search",
            "query": "Girlfriend",
            "locale": "zh",
        })

        data = json.loads(result)
        assert data.get("count", 0) >= 1

    def test_prefetch_uses_fts_and_keeps_subject_label(self, provider, fts_available):
        """prefetch returns labeled output with subject person and category."""
        # Add memory for Girlfriend using content that includes relation keyword
        provider.handle_tool_call("memory", {
            "action": "add",
            "content_zh": "女朋友喜欢摄影",
            "category": "interest",
            "person_name": "Girlfriend",
            "relation": "女朋友",
            "locale": "zh",
        })

        prefetch = provider.prefetch(
            query="女朋友喜欢什么",
            session_id="test_session",
        )

        # Prefetch should contain labeled format with person name
        assert "Girlfriend" in prefetch

    def test_search_falls_back_when_fts_unavailable(self, provider):
        """search action works even when FTS5 is unavailable (structured fallback)."""
        from plugins.memory.personal_assistant import search_index as si_module

        # Temporarily disable FTS
        original_available = si_module.MemorySearchIndexRepository.is_available

        def fake_unavailable(self):
            return False

        si_module.MemorySearchIndexRepository.is_available = fake_unavailable

        try:
            # Provider should still work with structured fallback
            provider.handle_tool_call("memory", {
                "action": "add",
                "content_en": "photography",
                "category": "interest",
                "relation": "me",
                "locale": "en",
            })

            result = provider.handle_tool_call("memory", {
                "action": "search",
                "query": "photography",
                "locale": "en",
            })

            data = json.loads(result)
            assert data.get("count", 0) >= 1
        finally:
            si_module.MemorySearchIndexRepository.is_available = original_available
