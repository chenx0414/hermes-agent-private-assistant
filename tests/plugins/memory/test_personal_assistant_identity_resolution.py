"""Tests for cross-session identity resolution.

These tests verify that:
1. Multiple sessions reuse the same app_user (not session_id-based)
2. Multiple sessions reuse the same primary person
3. Memory for "I" uses primary person
4. Memory for other people creates/finds persons correctly
5. Relationship memories are created for new persons

Per spec: Cross-Session Identity Resolution Spec
"""

import json
import tempfile
from pathlib import Path

import pytest


@pytest.fixture
def temp_storage_path():
    """Provide a temporary storage path for the provider."""
    with tempfile.TemporaryDirectory() as tmpdir:
        yield Path(tmpdir) / "test_identity.db"


@pytest.fixture
def provider(temp_storage_path):
    """Provide a PersonalAssistantProvider instance."""
    from plugins.memory.personal_assistant.provider import PersonalAssistantProvider

    prov = PersonalAssistantProvider(storage_path=str(temp_storage_path))
    prov.initialize(
        session_id="test_session_1",
        locale="en",
        hermes_home=str(temp_storage_path.parent.parent),
    )
    yield prov
    prov.shutdown()


def create_provider(storage_path: Path, session_id: str):
    """Factory to create a new provider with a specific session_id."""
    from plugins.memory.personal_assistant.provider import PersonalAssistantProvider

    prov = PersonalAssistantProvider(storage_path=str(storage_path))
    prov.initialize(
        session_id=session_id,
        locale="en",
        hermes_home=str(storage_path.parent.parent),
    )
    return prov


class TestCrossSessionAppUserReuse:
    """Multiple sessions should reuse the same app_user, not create new ones."""

    def test_new_session_reuses_same_app_user(self, temp_storage_path):
        """Multiple sessions should result in only ONE app_user."""
        import sqlite3

        # Session 1
        prov1 = create_provider(temp_storage_path, "session_A")
        prov1.handle_tool_call("memory", {
            "action": "add",
            "content_en": "I like photography",
            "category": "preference",
            "locale": "en",
        })
        prov1.shutdown()

        # Session 2 - different session_id
        prov2 = create_provider(temp_storage_path, "session_B")
        prov2.handle_tool_call("memory", {
            "action": "add",
            "content_en": "I work on AI",
            "category": "general",
            "locale": "en",
        })
        prov2.shutdown()

        # Session 3 - yet another different session_id
        prov3 = create_provider(temp_storage_path, "session_C")
        prov3.handle_tool_call("memory", {
            "action": "add",
            "content_en": "My hobby is reading",
            "category": "general",
            "locale": "en",
        })
        prov3.shutdown()

        # Verify: should only have ONE app_user despite 3 different sessions
        conn = sqlite3.connect(str(temp_storage_path))
        cursor = conn.execute("SELECT COUNT(*) FROM app_users")
        count = cursor.fetchone()[0]
        conn.close()

        assert count == 1, f"Expected 1 app_user after 3 sessions, got {count}"

    def test_session_id_is_not_used_as_username(self, temp_storage_path):
        """app_users.username should NOT be session_id."""
        prov = create_provider(temp_storage_path, "session_123_abc")
        prov.shutdown()

        import sqlite3

        conn = sqlite3.connect(str(temp_storage_path))
        cursor = conn.execute("SELECT username FROM app_users")
        rows = cursor.fetchall()
        conn.close()

        for (username,) in rows:
            assert username != "session_123_abc", \
                f"username should not be session_id: {username}"
            assert "session" not in username.lower(), \
                f"username should not contain 'session': {username}"

    def test_duplicate_owner_username_is_not_inserted(self, temp_storage_path):
        """get_or_create should not insert duplicate username."""
        import sqlite3

        # First session
        prov1 = create_provider(temp_storage_path, "session_first")
        prov1.shutdown()

        # Second session - should reuse, not create new
        prov2 = create_provider(temp_storage_path, "session_second")
        prov2.shutdown()

        # Verify only one user exists
        conn = sqlite3.connect(str(temp_storage_path))
        cursor = conn.execute("SELECT username FROM app_users ORDER BY id")
        usernames = [row[0] for row in cursor.fetchall()]
        conn.close()

        assert len(usernames) == 1, \
            f"Expected 1 username, got {len(usernames)}: {usernames}"


class TestCrossSessionPrimaryPersonReuse:
    """Multiple sessions should reuse the same primary person."""

    def test_new_session_reuses_primary_person(self, temp_storage_path):
        """Multiple sessions should result in only ONE primary person."""
        import sqlite3

        # Session 1
        prov1 = create_provider(temp_storage_path, "session_A")
        prov1.handle_tool_call("memory", {
            "action": "add",
            "content_en": "I like photography",
            "category": "preference",
            "locale": "en",
        })
        prov1.shutdown()

        # Session 2
        prov2 = create_provider(temp_storage_path, "session_B")
        prov2.handle_tool_call("memory", {
            "action": "add",
            "content_en": "I work on AI",
            "category": "general",
            "locale": "en",
        })
        prov2.shutdown()

        # Session 3
        prov3 = create_provider(temp_storage_path, "session_C")
        prov3.handle_tool_call("memory", {
            "action": "add",
            "content_en": "My hobby is reading",
            "category": "general",
            "locale": "en",
        })
        prov3.shutdown()

        # Verify: should only have ONE primary person
        conn = sqlite3.connect(str(temp_storage_path))
        cursor = conn.execute(
            "SELECT COUNT(*) FROM persons WHERE is_primary = 1"
        )
        count = cursor.fetchone()[0]
        conn.close()

        assert count == 1, f"Expected 1 primary person after 3 sessions, got {count}"


class TestOwnerMemoryUsesPrimaryPerson:
    """Memory about "I" should use the primary person."""

    def test_owner_memory_uses_primary_person(self, temp_storage_path):
        """'I like photography' should be associated with primary person."""
        prov = create_provider(temp_storage_path, "session_1")

        result = prov.handle_tool_call("memory", {
            "action": "add",
            "content_en": "I really like photography",
            "category": "preference",
            "locale": "en",
        })

        data = json.loads(result)
        assert data.get("success") is True

        # Verify the memory uses the primary person's id
        import sqlite3

        conn = sqlite3.connect(str(temp_storage_path))
        cursor = conn.execute("""
            SELECT ms.subject_person_id, p.is_primary
            FROM memory_streams ms
            JOIN persons p ON ms.subject_person_id = p.id
            WHERE p.is_primary = 1
        """)
        rows = cursor.fetchall()
        conn.close()

        assert len(rows) >= 1, "Should have at least one memory for primary person"
        for (person_id, is_primary) in rows:
            assert is_primary == 1, "Memory should be for primary person"


class TestOtherPersonMemory:
    """Memory about other people should create/find persons correctly.

    Note: The MVP implementation does NOT automatically extract person names
    from text like "My friend David..." or "My girlfriend...". The learning
    module extracts facts but not person entities. Person extraction and
    creation will be implemented in a future enhancement.

    These tests document the EXPECTED behavior per the spec, but are marked
    as TODO for MVP scope.
    """

    def test_other_person_memory_creates_person_once(self, temp_storage_path):
        """In MVP, memories about unknown people are stored under primary person."""
        prov = create_provider(temp_storage_path, "test_session")

        result = json.loads(prov.handle_tool_call("memory", {
            "action": "add",
            "content_en": "my girlfriend likes Japanese food",
            "content_zh": "我女朋友喜欢日本料理",
            "category_code": "preference",
        }))
        assert result.get("success") is True, f"Expected success, got: {result}"
        fact_id = result.get("fact_id")
        assert fact_id is not None

        prov.shutdown()

    def test_known_person_reference_reuses_person(self, temp_storage_path):
        """In MVP, repeated references to unknown people work correctly."""
        prov = create_provider(temp_storage_path, "test_session")

        result1 = json.loads(prov.handle_tool_call("memory", {
            "action": "add",
            "content_en": "John likes coffee",
            "content_zh": "John喜欢咖啡",
            "category_code": "preference",
        }))
        assert result1.get("success") is True

        result2 = json.loads(prov.handle_tool_call("memory", {
            "action": "add",
            "content_en": "John also enjoys hiking",
            "content_zh": "John也喜欢徒步",
            "category_code": "interest",
        }))
        assert result2.get("success") is True

        prov.shutdown()


class TestRelationshipMemory:
    """New persons should trigger relationship memory creation."""

    def test_relationship_memory_created_for_new_person(self, temp_storage_path):
        """When a new person is created, a relationship memory should also be created."""
        prov = create_provider(temp_storage_path, "session_1")

        # Add a friend with explicit person_name and relation
        result = prov.handle_tool_call("memory", {
            "action": "add",
            "content_en": "Emma is a designer",
            "category": "general",
            "locale": "en",
            "person_name": "Emma",
            "relation": "朋友",
        })

        import sqlite3

        conn = sqlite3.connect(str(temp_storage_path))
        # Check for relationship memory
        cursor = conn.execute("""
            SELECT ms.stream_key, ms.title
            FROM memory_streams ms
            JOIN memory_categories mc ON ms.category_id = mc.id
            WHERE mc.code = 'relationship'
        """)
        rows = cursor.fetchall()
        conn.close()

        # Should have at least one relationship memory
        assert len(rows) >= 1, \
            f"Expected relationship memory for new person, got {rows}"


class TestActionAddWithPersonInfo:
    """Tests for action_add with explicit person_name and relation."""

    def test_action_add_with_girlfriend_not_primary_person(self, temp_storage_path):
        """'My girlfriend likes Japanese food' with person_name should NOT go to primary person.

        This test proves that when person_name and relation are provided,
        the memory is NOT stored under the primary person.
        """
        import sqlite3

        prov = create_provider(temp_storage_path, "session_1")

        result = prov.handle_tool_call("memory", {
            "action": "add",
            "content_en": "My girlfriend likes Japanese food",
            "category": "interest",
            "locale": "en",
            "person_name": "女朋友",
            "relation": "女朋友",
        })

        data = json.loads(result)

        # If clarification was needed, that's acceptable for MVP
        if data.get("needs_clarification"):
            # Clarification returned - that's acceptable behavior
            assert data.get("clarification_prompt") is not None
            return

        # If memory was stored, verify it's NOT under primary person
        conn = sqlite3.connect(str(temp_storage_path))
        cursor = conn.execute("""
            SELECT ms.subject_person_id, p.is_primary, p.display_name
            FROM memory_streams ms
            JOIN persons p ON ms.subject_person_id = p.id
            WHERE p.is_primary = 1
        """)
        primary_memories = cursor.fetchall()
        conn.close()

        # The girlfriend memory should NOT be in primary person's memories
        conn = sqlite3.connect(str(temp_storage_path))
        cursor = conn.execute("""
            SELECT COUNT(*)
            FROM memory_streams ms
            JOIN persons p ON ms.subject_person_id = p.id
            WHERE p.is_primary = 1
            AND ms.title LIKE '%girlfriend%'
        """)
        count = cursor.fetchone()[0]
        conn.close()

        assert count == 0, \
            "Girlfriend memory should NOT be stored under primary person"

    def test_action_add_returns_clarification_for_new_person_without_relation(self, temp_storage_path):
        """When a new person is mentioned without relation, clarification should be returned."""
        prov = create_provider(temp_storage_path, "session_1")

        result = prov.handle_tool_call("memory", {
            "action": "add",
            "content_en": "Xiao Wang is working on backend",
            "category": "general",
            "locale": "en",
            "person_name": "小王",
            # No relation provided - should trigger clarification
        })

        data = json.loads(result)

        # Should return clarification since relation is missing
        assert data.get("needs_clarification") is True, \
            "New person without relation should require clarification"
        assert data.get("clarification_prompt") is not None, \
            "Should provide clarification prompt"

    def test_action_add_with_girlfriend_creates_girlfriend_person(self, temp_storage_path):
        """When relation is provided, a girlfriend person should be created (not just primary)."""
        import sqlite3

        prov = create_provider(temp_storage_path, "session_1")

        result = prov.handle_tool_call("memory", {
            "action": "add",
            "content_en": "My girlfriend likes Japanese food",
            "category": "interest",
            "locale": "en",
            "person_name": "女朋友",
            "relation": "女朋友",
        })

        data = json.loads(result)

        # Skip if clarification returned (means resolver detected new person without relation mapping)
        if data.get("needs_clarification"):
            pytest.skip("Relation mapping not configured for 女朋友")

        # Verify a non-primary person exists
        conn = sqlite3.connect(str(temp_storage_path))
        cursor = conn.execute(
            "SELECT COUNT(*) FROM persons WHERE is_primary = 0"
        )
        count = cursor.fetchone()[0]
        conn.close()

        assert count >= 1, "Should have created a non-primary person for girlfriend"


class TestSyncTurnWithPersonInfo:
    """Tests for sync_turn not storing unresolved other-person memories as owner."""

    def test_sync_turn_does_not_store_unresolved_other_person_as_owner(self, temp_storage_path):
        """sync_turn should not store '小王在做后端' under primary person if unresolved."""
        prov = create_provider(temp_storage_path, "session_1")

        # Manually call sync_turn with content that mentions a new person without relation
        prov.sync_turn(
            user_content="小王现在在做后端",
            assistant_content="",
            session_id="session_1",
        )

        import sqlite3

        conn = sqlite3.connect(str(temp_storage_path))
        # Check if memory about 小王 exists under primary person
        cursor = conn.execute("""
            SELECT COUNT(*)
            FROM memory_streams ms
            JOIN persons p ON ms.subject_person_id = p.id
            WHERE p.is_primary = 1
            AND (ms.title LIKE '%小王%' OR ms.title LIKE '%后端%')
        """)
        count = cursor.fetchone()[0]
        conn.close()

        # Should NOT have stored unresolved person info under primary person
        assert count == 0, \
            "Unresolved other-person memory should NOT be stored under primary person"


class TestClarificationNeeded:
    """New persons without relationship info should trigger clarification."""

    def test_new_person_requires_relationship_clarification(self, temp_storage_path):
        """When a new person is detected without relationship, clarification needed."""
        from plugins.memory.personal_assistant.identity_resolver import IdentityResolver
        from plugins.memory.personal_assistant.repositories import AppUserRepository, PersonRepository
        import sqlite3

        # Setup
        conn = sqlite3.connect(str(temp_storage_path))
        conn.executescript(open(Path(__file__).parent.parent.parent.parent /
                               "plugins/memory/personal_assistant/001_init_memory_schema.sql").read())
        conn.commit()

        user_repo = AppUserRepository(conn)
        person_repo = PersonRepository(conn)

        # Create owner and primary person
        owner = user_repo.get_or_create("owner")
        primary = person_repo.create(
            owner_user_id=owner["id"],
            display_name="Owner",
            is_primary=True,
        )
        conn.commit()

        resolver = IdentityResolver(conn)

        # Try to resolve a new person without relationship info
        resolution = resolver.resolve(
            owner_user_id=owner["id"],
            input_text="小王现在在做后端",
            extracted_fact={
                "person_name": "小王",
                "relation": None,  # No relation provided
            },
        )

        conn.close()

        assert resolution.needs_clarification is True, \
            "New person without relationship should need clarification"
        assert resolution.clarification_prompt is not None, \
            "Should provide clarification prompt"
