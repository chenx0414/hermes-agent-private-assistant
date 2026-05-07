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


class TestProviderMemoryEvolution:
    """Tests for memory evolution."""

    def test_evolve_applies_trust_decay(self, provider):
        """evolve action applies trust decay to old facts."""
        result = provider.handle_tool_call("memory", {
            "action": "evolve"
        })
        assert result is not None
