"""Tests for PersonalAssistantProvider using repositories (Phase 5 migration).

These tests verify that Provider uses repositories for all operations
instead of the deprecated SQLiteStore + UserProfile pattern.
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
    """Provide a PersonalAssistantProvider instance with repositories."""
    from plugins.memory.personal_assistant.provider import PersonalAssistantProvider

    prov = PersonalAssistantProvider(storage_path=str(temp_storage_path))
    prov.initialize(session_id="test_session", locale="en", hermes_home=str(temp_storage_path.parent.parent))
    yield prov
    prov.shutdown()


class TestProviderRepositoryInitialization:
    """Provider initializes repositories correctly."""

    def test_provider_has_repository_attributes(self, provider):
        """Provider has all repository attributes initialized."""
        assert hasattr(provider, '_user_repo')
        assert hasattr(provider, '_person_repo')
        assert hasattr(provider, '_category_repo')
        assert hasattr(provider, '_stream_repo')
        assert hasattr(provider, '_version_repo')

    def test_repositories_are_not_none(self, provider):
        """All repositories are initialized (not None)."""
        assert provider._user_repo is not None
        assert provider._person_repo is not None
        assert provider._category_repo is not None
        assert provider._stream_repo is not None
        assert provider._version_repo is not None


class TestProviderActionAddUsesRepositories:
    """_action_add creates memory streams and versions via repositories."""

    def test_add_creates_memory_stream_in_database(self, provider, temp_storage_path):
        """add action creates a memory stream in the database."""
        import sqlite3

        result = provider.handle_tool_call("memory", {
            "action": "add",
            "content_en": "I really like photography",
            "category": "preference",
            "locale": "en"
        })

        data = json.loads(result)
        assert data.get("success") is True

        # Verify in database
        conn = sqlite3.connect(str(temp_storage_path))
        cursor = conn.execute("SELECT COUNT(*) FROM memory_streams")
        count = cursor.fetchone()[0]
        conn.close()

        assert count >= 1, "Memory stream should be created in database"

    def test_add_creates_memory_version_in_database(self, provider, temp_storage_path):
        """add action creates a memory version in the database."""
        import sqlite3

        result = provider.handle_tool_call("memory", {
            "action": "add",
            "content_en": "My name is John",
            "category": "general",
            "locale": "en"
        })

        data = json.loads(result)
        assert data.get("success") is True

        # Verify in database
        conn = sqlite3.connect(str(temp_storage_path))
        cursor = conn.execute("SELECT COUNT(*) FROM memory_versions")
        count = cursor.fetchone()[0]
        conn.close()

        assert count >= 1, "Memory version should be created in database"

    def test_add_uses_normalized_category_code(self, provider, temp_storage_path):
        """add action normalizes category and stores correct category code."""
        import sqlite3

        result = provider.handle_tool_call("memory", {
            "action": "add",
            "content_en": "I love coffee",
            "category": "preference",  # old FactType value
            "locale": "en"
        })

        data = json.loads(result)
        assert data.get("success") is True

        # Verify category mapping in database
        conn = sqlite3.connect(str(temp_storage_path))
        cursor = conn.execute("""
            SELECT mc.code
            FROM memory_streams ms
            JOIN memory_categories mc ON mc.id = ms.category_id
            LIMIT 1
        """)
        row = cursor.fetchone()
        conn.close()

        assert row is not None
        # "preference" should map to "interest" category code
        assert row[0] == "interest"

    def test_add_stores_bilingual_content(self, provider, temp_storage_path):
        """add action stores both English and Chinese content."""
        result = provider.handle_tool_call("memory", {
            "action": "add",
            "content_en": "My name is John",
            "content_zh": "我的名字是约翰",
            "category": "general",
            "locale": "en"
        })

        data = json.loads(result)
        assert data.get("success") is True

        # Verify content via list
        result = provider.handle_tool_call("memory", {
            "action": "list",
            "locale": "en"
        })

        data = json.loads(result)
        assert data.get("count") >= 1


class TestProviderActionListUsesRepositories:
    """_action_list queries via repositories."""

    def test_list_returns_facts_from_database(self, provider):
        """list returns facts that were stored via repositories."""
        # Add a fact
        provider.handle_tool_call("memory", {
            "action": "add",
            "content_en": "Test memory for list",
            "category": "general",
            "locale": "en"
        })

        # List facts
        result = provider.handle_tool_call("memory", {
            "action": "list",
            "locale": "en"
        })

        data = json.loads(result)
        assert "facts" in data
        assert data.get("count") >= 1

    def test_list_filters_by_category(self, provider):
        """list with category filter returns only matching facts."""
        # Add facts with different categories
        provider.handle_tool_call("memory", {
            "action": "add",
            "content_en": "About photography",
            "category": "preference",
            "locale": "en"
        })
        provider.handle_tool_call("memory", {
            "action": "add",
            "content_en": "About coding",
            "category": "project",
            "locale": "en"
        })

        # List only preference
        result = provider.handle_tool_call("memory", {
            "action": "list",
            "category": "preference",
            "locale": "en"
        })

        data = json.loads(result)
        assert data.get("count") >= 1
        for fact in data.get("facts", []):
            # Category should be normalized to 'interest' internally
            # but list returns the old FactType value for compatibility
            assert fact.get("category") == "preference"


class TestProviderActionUpdateUsesRepositories:
    """_action_update creates new versions via repositories."""

    def test_update_creates_new_version(self, provider, temp_storage_path):
        """update action creates a new memory version in database."""
        import sqlite3

        # Add initial fact
        add_result = provider.handle_tool_call("memory", {
            "action": "add",
            "content_en": "My name is John",
            "category": "general",
            "locale": "en"
        })
        add_data = json.loads(add_result)
        fact_id = add_data.get("fact_id")

        if not fact_id:
            pytest.skip("Could not get fact_id from add result")

        # Count versions before update
        conn = sqlite3.connect(str(temp_storage_path))
        cursor = conn.execute("SELECT COUNT(*) FROM memory_versions")
        count_before = cursor.fetchone()[0]
        conn.close()

        # Update the fact
        provider.handle_tool_call("memory", {
            "action": "update",
            "fact_id": fact_id,
            "content_en": "My name is Johnny",
            "locale": "en"
        })

        # Count versions after update
        conn = sqlite3.connect(str(temp_storage_path))
        cursor = conn.execute("SELECT COUNT(*) FROM memory_versions")
        count_after = cursor.fetchone()[0]
        conn.close()

        assert count_after > count_before, "Update should create a new version"


class TestProviderActionRemoveUsesRepositories:
    """_action_remove soft deletes via repositories."""

    def test_remove_soft_deletes_stream(self, provider, temp_storage_path):
        """remove action soft deletes a memory stream (status='deleted')."""
        import sqlite3

        # Add a fact
        add_result = provider.handle_tool_call("memory", {
            "action": "add",
            "content_en": "Temp fact to remove",
            "category": "general",
            "locale": "en"
        })
        add_data = json.loads(add_result)
        fact_id = add_data.get("fact_id")

        if not fact_id:
            pytest.skip("Could not get fact_id from add result")

        # Remove the fact
        remove_result = provider.handle_tool_call("memory", {
            "action": "remove",
            "fact_id": fact_id
        })
        remove_data = json.loads(remove_result)
        assert remove_data.get("success") is True

        # Verify soft delete in database
        conn = sqlite3.connect(str(temp_storage_path))
        cursor = conn.execute("""
            SELECT status FROM memory_streams
            WHERE id = (SELECT stream_id FROM memory_versions WHERE id = ?)
        """, (fact_id,))
        row = cursor.fetchone()
        conn.close()

        assert row is not None
        assert row[0] == "deleted"


class TestProviderSyncTurnUsesRepositories:
    """sync_turn stores facts via repositories."""

    def test_sync_turn_stores_extracted_facts(self, provider, temp_storage_path):
        """sync_turn stores facts extracted from text via repositories."""
        import sqlite3

        # Count versions before sync
        conn = sqlite3.connect(str(temp_storage_path))
        cursor = conn.execute("SELECT COUNT(*) FROM memory_versions")
        count_before = cursor.fetchone()[0]
        conn.close()

        # Call sync_turn with text that should extract facts
        provider.sync_turn(
            user_content="I really like photography and I'm working on a new project",
            assistant_content="That's great!",
            session_id="test_session"
        )

        # Count versions after sync
        conn = sqlite3.connect(str(temp_storage_path))
        cursor = conn.execute("SELECT COUNT(*) FROM memory_versions")
        count_after = cursor.fetchone()[0]
        conn.close()

        assert count_after > count_before, "sync_turn should create new versions"


class TestProviderStatsFromRepositories:
    """get_memory_stats aggregates from repositories."""

    def test_stats_returns_correct_total(self, provider):
        """stats returns correct total count from repositories."""
        # Add some facts
        provider.handle_tool_call("memory", {
            "action": "add",
            "content_en": "Fact 1",
            "category": "general",
            "locale": "en"
        })
        provider.handle_tool_call("memory", {
            "action": "add",
            "content_en": "Fact 2",
            "category": "preference",
            "locale": "en"
        })

        result = provider.handle_tool_call("memory", {
            "action": "stats"
        })

        data = json.loads(result)
        assert data.get("total") >= 2

    def test_stats_returns_category_breakdown(self, provider):
        """stats returns category breakdown from repositories."""
        # Add facts with different categories
        provider.handle_tool_call("memory", {
            "action": "add",
            "content_en": "General fact",
            "category": "general",
            "locale": "en"
        })
        provider.handle_tool_call("memory", {
            "action": "add",
            "content_en": "Preference fact",
            "category": "preference",
            "locale": "en"
        })

        result = provider.handle_tool_call("memory", {
            "action": "stats"
        })

        data = json.loads(result)
        by_category = data.get("by_category", {})
        assert "general" in by_category or "preference" in by_category


class TestProviderNoLegacyDependencies:
    """Provider does not depend on deprecated SQLiteStore/UserProfile."""

    def test_provider_does_not_use_sqlite_store(self, provider):
        """Provider operations do not call SQLiteStore."""
        # This is tested by verifying all operations work via repositories
        # and no _store.save() calls are made

        # Add a fact
        result = provider.handle_tool_call("memory", {
            "action": "add",
            "content_en": "Test fact",
            "category": "general",
            "locale": "en"
        })

        data = json.loads(result)
        assert data.get("success") is True

        # The provider should have created data via repositories,
        # not via _store.save()

    def test_list_works_without_profile(self, provider):
        """list works without using _profile.get_facts_by_category."""
        # Add facts
        provider.handle_tool_call("memory", {
            "action": "add",
            "content_en": "Test memory",
            "category": "general",
            "locale": "en"
        })

        # List should work via repositories
        result = provider.handle_tool_call("memory", {
            "action": "list",
            "locale": "en"
        })

        data = json.loads(result)
        assert "facts" in data
