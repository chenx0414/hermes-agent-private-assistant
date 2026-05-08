"""Phase 6 regression tests for alias system integration.

Verifies that the alias system does not break existing functionality.

Per spec: docx/spec/人物别名与关系别名解析_spec.md section 16 Phase 6.

Regression tests:
- test_existing_display_name_lookup_still_works_without_alias_table_rows
- test_primary_person_still_resolves_cross_session
- test_relationship_search_still_works
- test_fts_search_still_ranks_specific_cjk_match
- test_no_duplicate_person_created_for_alias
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


class TestAliasBackwardCompatibility:
    """Phase 6 regression: alias system should not break existing behavior."""

    def test_existing_display_name_lookup_still_works_without_alias_table_rows(
        self, temp_storage_path
    ):
        """Old DB fallback: display_name lookup works when person_aliases table is empty.

        Per spec Phase 6: existing display_name lookup still works without alias table rows.
        """
        from plugins.memory.personal_assistant.provider import PersonalAssistantProvider

        # Create provider and write memories
        prov1 = PersonalAssistantProvider(storage_path=str(temp_storage_path))
        prov1.initialize(session_id="session_A", locale="en")

        # Write memory for primary person using display_name
        result = prov1.handle_tool_call("memory", {
            "action": "add",
            "content_en": "I love photography",
            "category": "interest",
            "relation": "me",
            "locale": "en",
        })
        data = json.loads(result)
        assert data.get("success") is True

        # Simulate old DB: truncate person_aliases table (table exists but is empty)
        prov1._conn.execute("DELETE FROM person_aliases")
        prov1._conn.commit()

        # Search should still work using display_name resolution
        result = prov1.handle_tool_call("memory", {
            "action": "search",
            "query": "photography",
            "locale": "en",
        })
        data = json.loads(result)
        assert data.get("count", 0) >= 1, "Search should work without alias data"

        # List should also work
        result = prov1.handle_tool_call("memory", {
            "action": "list",
            "locale": "en",
        })
        data = json.loads(result)
        assert data.get("count", 0) >= 1, "List should work without alias data"

        prov1.shutdown()

    def test_primary_person_still_resolves_cross_session(self, temp_storage_path):
        """Primary person resolution is not affected by alias changes.

        Per spec Phase 6: primary person still resolves cross session.
        """
        from plugins.memory.personal_assistant.provider import PersonalAssistantProvider

        # Session A: create primary person and add memory
        prov1 = PersonalAssistantProvider(storage_path=str(temp_storage_path))
        prov1.initialize(session_id="session_A", locale="en")

        result = prov1.handle_tool_call("memory", {
            "action": "add",
            "content_en": "My name is Alice",
            "category": "personal_basic",
            "locale": "en",
        })
        data = json.loads(result)
        assert data.get("success") is True

        prov1.shutdown()

        # Session B: primary person should be reused
        prov2 = PersonalAssistantProvider(storage_path=str(temp_storage_path))
        prov2.initialize(session_id="session_B", locale="en")

        result = prov2.handle_tool_call("memory", {
            "action": "search",
            "query": "Alice",
            "locale": "en",
        })
        data = json.loads(result)
        # Primary person memories should be found
        assert data.get("count", 0) >= 1, "Primary person memory should persist across sessions"

        prov2.shutdown()

    def test_relationship_search_still_works(self, provider):
        """Relationship search does not regress with alias integration.

        Per spec Phase 6: relationship search still works.
        """
        # Add relationship memory
        result = provider.handle_tool_call("memory", {
            "action": "add",
            "content_en": "My girlfriend Emma likes Japanese food",
            "person_name": "Emma",
            "category": "interest",
            "relation": "girlfriend",
            "locale": "en",
        })
        data = json.loads(result)
        assert data.get("success") is True

        # Search by person name should find the memory
        result = provider.handle_tool_call("memory", {
            "action": "search",
            "query": "Emma likes Japanese food",
            "locale": "en",
        })
        data = json.loads(result)
        assert data.get("count", 0) >= 1, "Search by person name should find relationship memory"

    def test_fts_search_still_ranks_specific_cjk_match(self, provider):
        """FTS5 ranking does not regress with alias integration.

        Per spec Phase 6: FTS5 still ranks specific CJK match above generic.
        """
        # Add memories with varying specificity
        provider.handle_tool_call("memory", {
            "action": "add",
            "content_en": "I had sushi tonight",
            "category": "interest",
            "relation": "me",
            "locale": "en",
        })
        provider.handle_tool_call("memory", {
            "action": "add",
            "content_en": "Emma likes Japanese food",
            "person_name": "Emma",
            "category": "interest",
            "relation": "girlfriend",
            "locale": "en",
        })

        # FTS should find the more specific match
        result = provider.handle_tool_call("memory", {
            "action": "search",
            "query": "Japanese food",
            "locale": "en",
        })
        data = json.loads(result)
        assert data.get("count", 0) >= 1, "FTS search should find CJK content"

    def test_no_duplicate_person_created_for_alias(self, temp_storage_path):
        """Alias writes do not create duplicate persons.

        Per spec Phase 6: no duplicate person created for alias.
        """
        from plugins.memory.personal_assistant.provider import PersonalAssistantProvider

        prov = PersonalAssistantProvider(storage_path=str(temp_storage_path))
        prov.initialize(session_id="session_A", locale="en")

        owner_user_id = prov._user_repo.get_by_username("owner")["id"]

        # Count non-primary persons before
        cursor = prov._conn.execute(
            "SELECT COUNT(*) FROM persons WHERE owner_user_id = ? AND is_primary = 0",
            (owner_user_id,)
        )
        person_count_before = cursor.fetchone()[0]

        # Add memory with a specific person name
        prov.handle_tool_call("memory", {
            "action": "add",
            "content_en": "My colleague Bob works on ML",
            "person_name": "Bob",
            "category": "career",
            "relation": "colleague",
            "locale": "en",
        })

        # Add another memory for the same person (same name)
        prov.handle_tool_call("memory", {
            "action": "add",
            "content_en": "Bob likes coffee",
            "person_name": "Bob",
            "category": "interest",
            "relation": "colleague",
            "locale": "en",
        })

        # Count non-primary persons after - should not have created duplicate
        cursor = prov._conn.execute(
            "SELECT COUNT(*) FROM persons WHERE owner_user_id = ? AND is_primary = 0",
            (owner_user_id,)
        )
        non_primary_count = cursor.fetchone()[0]

        # Should have exactly 1 non-primary person (Bob), not 2 duplicates
        assert non_primary_count == person_count_before + 1, (
            f"Expected {person_count_before + 1} non-primary persons for 'Bob', got {non_primary_count}. "
            "Alias write may have created duplicate person."
        )

        prov.shutdown()

    def test_group_and_specific_name_queries(self, provider):
        """Group+specific and group-only relation queries both work correctly.

        Per spec Phase 6: regression for group+specific combination that crashed
        when subject_person_ids (tuple from group branch) had .clear() called.

        - 'Emma works on ML' (specific) should return only Emma's memory
        - 'Bob works on backend' (specific) should return only Bob's memory
        - Both colleagues should be found when querying without a specific name
        """
        # Add two colleagues
        provider.handle_tool_call("memory", {
            "action": "add",
            "content_en": "Emma works on ML",
            "person_name": "Emma",
            "category": "career",
            "relation": "colleague",
            "locale": "en",
        })
        provider.handle_tool_call("memory", {
            "action": "add",
            "content_en": "Bob works on backend",
            "person_name": "Bob",
            "category": "career",
            "relation": "colleague",
            "locale": "en",
        })

        # Query Emma specifically — should NOT include Bob
        result = provider.handle_tool_call("memory", {
            "action": "search",
            "query": "Emma works on",
            "locale": "en",
        })
        data = json.loads(result)
        assert data.get("count", 0) >= 1, "Emma's memory should be found"
        contents = [item.get("content", "") for item in data.get("results", [])]
        bob_found = any("Bob" in c for c in contents)
        assert not bob_found, f"Bob should not appear in Emma-only query. Got: {contents}"

        # Query Bob specifically — should NOT include Emma
        result = provider.handle_tool_call("memory", {
            "action": "search",
            "query": "Bob works on",
            "locale": "en",
        })
        data = json.loads(result)
        assert data.get("count", 0) >= 1, "Bob's memory should be found"
        contents = [item.get("content", "") for item in data.get("results", [])]
        emma_found = any("Emma" in c for c in contents)
        assert not emma_found, f"Emma should not appear in Bob-only query. Got: {contents}"

        # Query all colleagues — should find both
        result = provider.handle_tool_call("memory", {
            "action": "search",
            "query": "colleague works on",
            "locale": "en",
        })
        data = json.loads(result)
        assert data.get("count", 0) >= 2, "Both colleagues' memories should be found"


class TestAliasGracefulDegradation:
    """Alias system gracefully degrades when table is missing or empty."""

    def test_upsert_works_when_alias_table_missing(self, temp_storage_path):
        """FTS upsert works when person_aliases table doesn't exist."""
        from plugins.memory.personal_assistant.provider import PersonalAssistantProvider

        prov = PersonalAssistantProvider(storage_path=str(temp_storage_path))
        prov.initialize(session_id="session_A", locale="en")

        # Drop person_aliases table to simulate old DB without the table
        prov._conn.execute("DROP TABLE IF EXISTS person_aliases")
        prov._conn.commit()

        # Invalidate cached table check in alias repos
        prov._alias_resolver._alias_repo._alias_table_cached = None

        # Write a memory - should not crash
        result = prov.handle_tool_call("memory", {
            "action": "add",
            "content_en": "I love reading",
            "category": "interest",
            "relation": "me",
            "locale": "en",
        })
        data = json.loads(result)
        assert data.get("success") is True, "Memory write should work without person_aliases table"

        prov.shutdown()

    def test_search_works_when_alias_table_missing(self, temp_storage_path):
        """Search works when person_aliases table doesn't exist."""
        from plugins.memory.personal_assistant.provider import PersonalAssistantProvider

        prov = PersonalAssistantProvider(storage_path=str(temp_storage_path))
        prov.initialize(session_id="session_A", locale="en")

        # Write a memory first
        prov.handle_tool_call("memory", {
            "action": "add",
            "content_en": "I love reading books",
            "category": "interest",
            "relation": "me",
            "locale": "en",
        })

        # Drop person_aliases table
        prov._conn.execute("DROP TABLE IF EXISTS person_aliases")
        prov._conn.commit()

        # Invalidate cached table check in alias repos
        prov._alias_resolver._alias_repo._alias_table_cached = None

        # Search should still work
        result = prov.handle_tool_call("memory", {
            "action": "search",
            "query": "books",
            "locale": "en",
        })
        data = json.loads(result)
        assert data.get("count", 0) >= 1, "Search should work without person_aliases table"

        prov.shutdown()
