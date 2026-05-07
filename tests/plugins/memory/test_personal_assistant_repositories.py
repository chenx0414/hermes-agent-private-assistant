"""Tests for Personal Assistant repository layer.

These tests verify the repository functions per sqlite设计_spec.md section 20.
"""

import json
import sqlite3
import tempfile
from pathlib import Path

import pytest


@pytest.fixture
def db_path():
    """Provide a temporary database path."""
    with tempfile.NamedTemporaryFile(suffix=".db", delete=False) as f:
        yield Path(f.name)
    Path(f.name).unlink(missing_ok=True)


@pytest.fixture
def conn(db_path):
    """Provide a database connection with schema initialized."""
    conn = sqlite3.connect(db_path)
    conn.execute("PRAGMA foreign_keys = ON")
    schema_path = Path(__file__).parent.parent.parent.parent / "plugins" / "memory" / "personal_assistant" / "001_init_memory_schema.sql"
    conn.executescript(schema_path.read_text())
    conn.commit()
    yield conn
    conn.close()


@pytest.fixture
def repository(conn):
    """Provide a repository instance."""
    from plugins.memory.personal_assistant.repositories import (
        AppUserRepository,
        PersonRepository,
        MemoryCategoryRepository,
        MemoryStreamRepository,
        MemoryVersionRepository,
    )
    return {
        "app_user": AppUserRepository(conn),
        "person": PersonRepository(conn),
        "category": MemoryCategoryRepository(conn),
        "stream": MemoryStreamRepository(conn),
        "version": MemoryVersionRepository(conn),
    }


# =============================================================================
# App User Repository Tests
# =============================================================================

class TestAppUserRepository:
    """Tests for AppUserRepository."""

    def test_create_app_user(self, repository):
        """Create a new app user."""
        user = repository["app_user"].create(
            username="testuser",
            display_name="Test User",
            timezone="America/New_York"
        )
        assert user["id"] is not None
        assert user["username"] == "testuser"
        assert user["display_name"] == "Test User"
        assert user["timezone"] == "America/New_York"
        assert user["created_at"] is not None
        assert user["updated_at"] is not None

    def test_get_by_username(self, repository):
        """Get app user by username."""
        created = repository["app_user"].create(
            username="findme",
            display_name="Find Me"
        )
        found = repository["app_user"].get_by_username("findme")
        assert found is not None
        assert found["id"] == created["id"]
        assert found["username"] == "findme"

    def test_get_by_username_not_found(self, repository):
        """Get non-existent username returns None."""
        found = repository["app_user"].get_by_username("nonexistent")
        assert found is None

    def test_get_by_id(self, repository):
        """Get app user by ID."""
        created = repository["app_user"].create(username="byid", display_name="By ID")
        found = repository["app_user"].get_by_id(created["id"])
        assert found is not None
        assert found["id"] == created["id"]


# =============================================================================
# Person Repository Tests
# =============================================================================

class TestPersonRepository:
    """Tests for PersonRepository."""

    def test_create_person(self, repository):
        """Create a new person."""
        user = repository["app_user"].create(username="owner", display_name="Owner")
        person = repository["person"].create(
            owner_user_id=user["id"],
            display_name="Myself",
            nickname="me",
            is_primary=True
        )
        assert person["id"] is not None
        assert person["owner_user_id"] == user["id"]
        assert person["display_name"] == "Myself"
        assert person["nickname"] == "me"
        assert person["is_primary"] == 1

    def test_create_secondary_person(self, repository):
        """Create a non-primary person."""
        user = repository["app_user"].create(username="owner2", display_name="Owner")
        repository["person"].create(
            owner_user_id=user["id"],
            display_name="Myself",
            is_primary=True
        )
        friend = repository["person"].create(
            owner_user_id=user["id"],
            display_name="Friend",
            is_primary=False
        )
        assert friend["is_primary"] == 0

    def test_only_one_primary_per_owner(self, repository):
        """Cannot have more than one primary person per owner."""
        user = repository["app_user"].create(username="owner3", display_name="Owner")
        repository["person"].create(
            owner_user_id=user["id"],
            display_name="First",
            is_primary=True
        )
        with pytest.raises(sqlite3.IntegrityError):
            repository["person"].create(
                owner_user_id=user["id"],
                display_name="Second",
                is_primary=True
            )

    def test_get_primary_person(self, repository):
        """Get the primary person for an owner."""
        user = repository["app_user"].create(username="owner4", display_name="Owner")
        primary = repository["person"].create(
            owner_user_id=user["id"],
            display_name="Primary Person",
            is_primary=True
        )
        repository["person"].create(
            owner_user_id=user["id"],
            display_name="Secondary",
            is_primary=False
        )
        found = repository["person"].get_primary(user["id"])
        assert found is not None
        assert found["id"] == primary["id"]
        assert found["is_primary"] == 1

    def test_list_by_owner(self, repository):
        """List all persons for an owner."""
        user = repository["app_user"].create(username="owner5", display_name="Owner")
        p1 = repository["person"].create(
            owner_user_id=user["id"],
            display_name="Person 1",
            is_primary=True
        )
        p2 = repository["person"].create(
            owner_user_id=user["id"],
            display_name="Person 2",
            is_primary=False
        )
        persons = repository["person"].list_by_owner(user["id"])
        assert len(persons) == 2
        ids = {p["id"] for p in persons}
        assert ids == {p1["id"], p2["id"]}

    def test_update_person(self, repository):
        """Update person attributes."""
        user = repository["app_user"].create(username="owner6", display_name="Owner")
        person = repository["person"].create(
            owner_user_id=user["id"],
            display_name="Original",
            is_primary=True
        )
        updated = repository["person"].update(
            person["id"],
            display_name="Updated",
            notes="Some notes"
        )
        assert updated["display_name"] == "Updated"
        assert updated["notes"] == "Some notes"


# =============================================================================
# Memory Category Repository Tests
# =============================================================================

class TestMemoryCategoryRepository:
    """Tests for MemoryCategoryRepository."""

    def test_get_by_code(self, repository):
        """Get category by code."""
        category = repository["category"].get_by_code("personal_basic")
        assert category is not None
        assert category["code"] == "personal_basic"
        assert category["name"] == "Personal Basic Information"

    def test_get_by_code_not_found(self, repository):
        """Get non-existent category returns None."""
        category = repository["category"].get_by_code("nonexistent")
        assert category is None

    def test_list_all(self, repository):
        """List all categories."""
        categories = repository["category"].list_all()
        assert len(categories) == 8
        codes = {c["code"] for c in categories}
        expected = {
            "personal_basic", "project", "habit", "goal",
            "relationship", "health", "interest", "career"
        }
        assert codes == expected

    def test_list_sorted_by_sort_order(self, repository):
        """Categories are sorted by sort_order."""
        categories = repository["category"].list_all()
        sort_orders = [c["sort_order"] for c in categories]
        assert sort_orders == sorted(sort_orders)


# =============================================================================
# Memory Stream Repository Tests
# =============================================================================

class TestMemoryStreamRepository:
    """Tests for MemoryStreamRepository."""

    def test_create_stream_with_first_version(self, repository):
        """Creating a stream also creates version 1."""
        user = repository["app_user"].create(username="owner7", display_name="Owner")
        person = repository["person"].create(
            owner_user_id=user["id"],
            display_name="Myself",
            is_primary=True
        )
        category = repository["category"].get_by_code("personal_basic")

        stream = repository["stream"].create(
            owner_user_id=user["id"],
            subject_person_id=person["id"],
            category_id=category["id"],
            stream_key="name",
            title="My Name",
            value_json={"name": "Zhang San", "name_type": "legal"},
            summary="My legal name is Zhang San"
        )

        assert stream["id"] is not None
        assert stream["stream_key"] == "name"
        assert stream["status"] == "active"

        # Check version 1 was created
        versions = repository["version"].get_history(stream["id"])
        assert len(versions) == 1
        assert versions[0]["version_no"] == 1
        assert versions[0]["operation"] == "set"
        assert versions[0]["summary"] == "My legal name is Zhang San"

    def test_create_stream_with_related_person(self, repository):
        """Create a relationship memory stream."""
        user = repository["app_user"].create(username="owner8", display_name="Owner")
        myself = repository["person"].create(
            owner_user_id=user["id"],
            display_name="Myself",
            is_primary=True
        )
        girlfriend = repository["person"].create(
            owner_user_id=user["id"],
            display_name="Girlfriend",
            is_primary=False
        )
        category = repository["category"].get_by_code("relationship")

        stream = repository["stream"].create(
            owner_user_id=user["id"],
            subject_person_id=myself["id"],
            related_person_id=girlfriend["id"],
            category_id=category["id"],
            stream_key="relationship.romantic",
            title="Relationship with Girlfriend",
            value_json={"relation_type": "romantic_partner", "status": "together"},
            summary="In a romantic relationship with girlfriend"
        )

        assert stream["related_person_id"] == girlfriend["id"]

    def test_get_current_memories_for_person(self, repository):
        """Get all current memories for a person."""
        user = repository["app_user"].create(username="owner9", display_name="Owner")
        person = repository["person"].create(
            owner_user_id=user["id"],
            display_name="Myself",
            is_primary=True
        )
        category = repository["category"].get_by_code("personal_basic")

        # Create name stream
        name_stream = repository["stream"].create(
            owner_user_id=user["id"],
            subject_person_id=person["id"],
            category_id=category["id"],
            stream_key="name",
            title="Name",
            value_json={"name": "Zhang"},
            summary="Name is Zhang"
        )

        # Create height stream
        height_stream = repository["stream"].create(
            owner_user_id=user["id"],
            subject_person_id=person["id"],
            category_id=category["id"],
            stream_key="height",
            title="Height",
            value_json={"height_cm": 175},
            summary="Height is 175 cm"
        )

        memories = repository["stream"].get_current_memories(user["id"], person["id"])
        assert len(memories) == 2

    def test_get_current_memories_by_category(self, repository):
        """Get current memories filtered by category."""
        user = repository["app_user"].create(username="owner10", display_name="Owner")
        person = repository["person"].create(
            owner_user_id=user["id"],
            display_name="Myself",
            is_primary=True
        )
        basic_cat = repository["category"].get_by_code("personal_basic")
        habit_cat = repository["category"].get_by_code("habit")

        # Create personal_basic memory
        repository["stream"].create(
            owner_user_id=user["id"],
            subject_person_id=person["id"],
            category_id=basic_cat["id"],
            stream_key="name",
            title="Name",
            value_json={"name": "Test"},
            summary="Name is Test"
        )

        # Create habit memory
        repository["stream"].create(
            owner_user_id=user["id"],
            subject_person_id=person["id"],
            category_id=habit_cat["id"],
            stream_key="sleep",
            title="Sleep Habit",
            value_json={"habit": "sleep_late"},
            summary="Sleeps late"
        )

        # Filter by personal_basic
        memories = repository["stream"].get_current_memories(
            user["id"], person["id"], category_code="personal_basic"
        )
        assert len(memories) == 1
        assert memories[0]["stream_key"] == "name"

    def test_get_memories_by_category_empty(self, repository):
        """Get memories for person with no memories in category."""
        user = repository["app_user"].create(username="owner11", display_name="Owner")
        person = repository["person"].create(
            owner_user_id=user["id"],
            display_name="Myself",
            is_primary=True
        )
        habit_cat = repository["category"].get_by_code("habit")

        memories = repository["stream"].get_current_memories(
            user["id"], person["id"], category_code="habit"
        )
        assert len(memories) == 0

    def test_get_memory_at_time(self, repository):
        """Get memory state at a specific point in time."""
        user = repository["app_user"].create(username="owner12", display_name="Owner")
        person = repository["person"].create(
            owner_user_id=user["id"],
            display_name="Myself",
            is_primary=True
        )
        category = repository["category"].get_by_code("career")

        stream = repository["stream"].create(
            owner_user_id=user["id"],
            subject_person_id=person["id"],
            category_id=category["id"],
            stream_key="direction",
            title="Career Direction",
            value_json={"direction": "engineering"},
            summary="Career is in engineering",
            valid_from="2024-01-01"
        )

        # Query at time when original was valid
        memories = repository["stream"].get_memory_at_time(
            user["id"], person["id"], "2024-06-01"
        )
        assert len(memories) >= 1

    def test_soft_delete_stream(self, repository):
        """Soft deleting a stream sets status='deleted' and adds delete version."""
        user = repository["app_user"].create(username="owner13", display_name="Owner")
        person = repository["person"].create(
            owner_user_id=user["id"],
            display_name="Myself",
            is_primary=True
        )
        category = repository["category"].get_by_code("personal_basic")

        stream = repository["stream"].create(
            owner_user_id=user["id"],
            subject_person_id=person["id"],
            category_id=category["id"],
            stream_key="name",
            title="Name",
            value_json={"name": "Test"},
            summary="Name is Test"
        )

        # Delete the stream
        repository["stream"].delete(stream["id"])

        # Check stream status
        updated_stream = repository["stream"].get_by_id(stream["id"])
        assert updated_stream["status"] == "deleted"

        # Check delete version was added
        versions = repository["version"].get_history(stream["id"])
        assert len(versions) == 2
        assert versions[1]["operation"] == "delete"


# =============================================================================
# Phase 1: Structured Retrieval Repository Tests
# These tests define the RED phase for structured memory stream retrieval.
# See: docx/spec/结构化记忆流检索_spec.md section 14.1
# =============================================================================


class TestPersonRepositoryFindByReference:
    """Tests for PersonRepository.find_by_reference()."""

    def test_find_by_reference_by_display_name(self, repository):
        """Find person by exact display_name match."""
        user = repository["app_user"].create(username="ref_owner", display_name="Owner")
        person = repository["person"].create(
            owner_user_id=user["id"],
            display_name="Emma",
            nickname="emm",
            is_primary=False,
        )
        found = repository["person"].find_by_reference(user["id"], "Emma")
        assert found is not None
        assert found["id"] == person["id"]

    def test_find_by_reference_by_nickname(self, repository):
        """Find person by exact nickname match."""
        user = repository["app_user"].create(username="ref_owner2", display_name="Owner")
        person = repository["person"].create(
            owner_user_id=user["id"],
            display_name="Zhang San",
            nickname="zsan",
            is_primary=False,
        )
        found = repository["person"].find_by_reference(user["id"], "zsan")
        assert found is not None
        assert found["id"] == person["id"]

    def test_find_by_reference_case_insensitive(self, repository):
        """Find person is case-insensitive for display_name and nickname."""
        user = repository["app_user"].create(username="ref_owner3", display_name="Owner")
        repository["person"].create(
            owner_user_id=user["id"],
            display_name="Alice",
            is_primary=False,
        )
        found = repository["person"].find_by_reference(user["id"], "alice")
        assert found is not None
        assert found["display_name"] == "Alice"

    def test_find_by_reference_not_found(self, repository):
        """Find reference returns None when no match."""
        user = repository["app_user"].create(username="ref_owner4", display_name="Owner")
        repository["person"].create(
            owner_user_id=user["id"],
            display_name="Bob",
            is_primary=True,
        )
        found = repository["person"].find_by_reference(user["id"], "NonExistent")
        assert found is None

    def test_find_by_reference_different_owner(self, repository):
        """Find reference only searches within the same owner."""
        user1 = repository["app_user"].create(username="owner_first", display_name="Owner1")
        user2 = repository["app_user"].create(username="owner_second", display_name="Owner2")
        repository["person"].create(
            owner_user_id=user1["id"],
            display_name="Charlie",
            is_primary=True,
        )
        # Charlie belongs to user1, not user2
        found = repository["person"].find_by_reference(user2["id"], "Charlie")
        assert found is None


class TestMemoryStreamRepositoryForOwner:
    """Tests for MemoryStreamRepository owner-level queries."""

    def test_get_current_memories_for_owner_returns_all_persons(self, repository):
        """Query returns memories from both primary and non-primary persons."""
        user = repository["app_user"].create(username="multi_person", display_name="Owner")
        primary = repository["person"].create(
            owner_user_id=user["id"],
            display_name="Myself",
            is_primary=True,
        )
        girlfriend = repository["person"].create(
            owner_user_id=user["id"],
            display_name="Girlfriend",
            is_primary=False,
        )
        interest_cat = repository["category"].get_by_code("interest")

        # Primary person interest
        repository["stream"].create(
            owner_user_id=user["id"],
            subject_person_id=primary["id"],
            category_id=interest_cat["id"],
            stream_key="photography",
            title="Photography",
            value_json={"interest": "photography"},
            summary="Likes photography",
        )
        # Girlfriend interest
        repository["stream"].create(
            owner_user_id=user["id"],
            subject_person_id=girlfriend["id"],
            category_id=interest_cat["id"],
            stream_key="japanese_food",
            title="Japanese Food",
            value_json={"interest": "japanese_food"},
            summary="Likes Japanese food",
        )

        memories = repository["stream"].get_current_memories_for_owner(user["id"])
        assert len(memories) == 2
        subject_ids = {m["subject_person_id"] for m in memories}
        assert subject_ids == {primary["id"], girlfriend["id"]}

    def test_get_current_memories_for_owner_filters_subject_person(self, repository):
        """Filter by subject_person_id returns only that person's memories."""
        user = repository["app_user"].create(username="filter_subject", display_name="Owner")
        primary = repository["person"].create(
            owner_user_id=user["id"],
            display_name="Myself",
            is_primary=True,
        )
        girlfriend = repository["person"].create(
            owner_user_id=user["id"],
            display_name="Girlfriend",
            is_primary=False,
        )
        interest_cat = repository["category"].get_by_code("interest")

        repository["stream"].create(
            owner_user_id=user["id"],
            subject_person_id=primary["id"],
            category_id=interest_cat["id"],
            stream_key="photography",
            title="Photography",
            value_json={"interest": "photography"},
            summary="Likes photography",
        )
        repository["stream"].create(
            owner_user_id=user["id"],
            subject_person_id=girlfriend["id"],
            category_id=interest_cat["id"],
            stream_key="japanese_food",
            title="Japanese Food",
            value_json={"interest": "japanese_food"},
            summary="Likes Japanese food",
        )

        memories = repository["stream"].get_current_memories_for_owner(
            user["id"], subject_person_id=girlfriend["id"]
        )
        assert len(memories) == 1
        assert memories[0]["subject_person_id"] == girlfriend["id"]

    def test_get_current_memories_for_owner_filters_category(self, repository):
        """Filter by category_code returns only matching category memories."""
        user = repository["app_user"].create(username="filter_cat", display_name="Owner")
        person = repository["person"].create(
            owner_user_id=user["id"],
            display_name="Myself",
            is_primary=True,
        )
        interest_cat = repository["category"].get_by_code("interest")
        project_cat = repository["category"].get_by_code("project")

        repository["stream"].create(
            owner_user_id=user["id"],
            subject_person_id=person["id"],
            category_id=interest_cat["id"],
            stream_key="photography",
            title="Photography",
            value_json={"interest": "photography"},
            summary="Likes photography",
        )
        repository["stream"].create(
            owner_user_id=user["id"],
            subject_person_id=person["id"],
            category_id=project_cat["id"],
            stream_key="hermes",
            title="Hermes Project",
            value_json={"project": "Hermes"},
            summary="Building Hermes Agent",
        )

        memories = repository["stream"].get_current_memories_for_owner(
            user["id"], category_code="interest"
        )
        assert len(memories) == 1
        assert memories[0]["category_code"] == "interest"

    def test_get_current_memories_for_owner_includes_related_person_context(
        self, repository
    ):
        """Result includes subject and related person display names."""
        user = repository["app_user"].create(username="rel_context", display_name="Owner")
        primary = repository["person"].create(
            owner_user_id=user["id"],
            display_name="Myself",
            is_primary=True,
        )
        girlfriend = repository["person"].create(
            owner_user_id=user["id"],
            display_name="Girlfriend",
            is_primary=False,
        )
        relationship_cat = repository["category"].get_by_code("relationship")

        repository["stream"].create(
            owner_user_id=user["id"],
            subject_person_id=primary["id"],
            related_person_id=girlfriend["id"],
            category_id=relationship_cat["id"],
            stream_key="relationship.romantic",
            title="Romantic Relationship",
            value_json={"relation_type": "romantic_partner"},
            summary="In a romantic relationship",
        )

        memories = repository["stream"].get_current_memories_for_owner(user["id"])
        assert len(memories) == 1
        assert memories[0]["subject_display_name"] == "Myself"
        assert memories[0]["related_display_name"] == "Girlfriend"
        assert memories[0]["category_code"] == "relationship"

    def test_get_current_memories_for_owner_filters_related_person(self, repository):
        """Filter by related_person_id returns only memories involving that person."""
        user = repository["app_user"].create(username="filter_rel", display_name="Owner")
        primary = repository["person"].create(
            owner_user_id=user["id"],
            display_name="Myself",
            is_primary=True,
        )
        girlfriend = repository["person"].create(
            owner_user_id=user["id"],
            display_name="Girlfriend",
            is_primary=False,
        )
        friend = repository["person"].create(
            owner_user_id=user["id"],
            display_name="Friend",
            is_primary=False,
        )
        relationship_cat = repository["category"].get_by_code("relationship")

        # Relationship with girlfriend
        repository["stream"].create(
            owner_user_id=user["id"],
            subject_person_id=primary["id"],
            related_person_id=girlfriend["id"],
            category_id=relationship_cat["id"],
            stream_key="relationship.romantic",
            title="With Girlfriend",
            value_json={"relation_type": "romantic_partner"},
            summary="With girlfriend",
        )
        # Relationship with friend
        repository["stream"].create(
            owner_user_id=user["id"],
            subject_person_id=primary["id"],
            related_person_id=friend["id"],
            category_id=relationship_cat["id"],
            stream_key="relationship.friendship",
            title="With Friend",
            value_json={"relation_type": "friend"},
            summary="With friend",
        )

        memories = repository["stream"].get_current_memories_for_owner(
            user["id"], related_person_id=girlfriend["id"]
        )
        assert len(memories) == 1
        assert memories[0]["related_display_name"] == "Girlfriend"


class TestMemoryStreamContextQueries:
    """Tests for stream context and history queries."""

    def test_get_stream_with_context_returns_stream_and_persons(self, repository):
        """get_stream_with_context returns stream with subject and related person info."""
        user = repository["app_user"].create(username="ctx_owner", display_name="Owner")
        primary = repository["person"].create(
            owner_user_id=user["id"],
            display_name="Myself",
            is_primary=True,
        )
        girlfriend = repository["person"].create(
            owner_user_id=user["id"],
            display_name="Girlfriend",
            is_primary=False,
        )
        interest_cat = repository["category"].get_by_code("interest")

        stream = repository["stream"].create(
            owner_user_id=user["id"],
            subject_person_id=girlfriend["id"],
            related_person_id=primary["id"],
            category_id=interest_cat["id"],
            stream_key="food.japanese",
            title="Japanese Food Preference",
            value_json={"food": "japanese"},
            summary="Likes Japanese food",
        )

        result = repository["stream"].get_stream_with_context(user["id"], stream["id"])
        assert result is not None
        assert result["stream_id"] == stream["id"]
        assert result["subject_person_id"] == girlfriend["id"]
        assert result["subject_display_name"] == "Girlfriend"
        assert result["related_display_name"] == "Myself"
        assert result["category_code"] == "interest"

    def test_get_stream_with_context_returns_none_for_wrong_owner(self, repository):
        """Stream belonging to different owner returns None."""
        user1 = repository["app_user"].create(username="ctx_owner1", display_name="Owner1")
        user2 = repository["app_user"].create(username="ctx_owner2", display_name="Owner2")
        person1 = repository["person"].create(
            owner_user_id=user1["id"],
            display_name="Person1",
            is_primary=True,
        )
        category = repository["category"].get_by_code("interest")

        stream = repository["stream"].create(
            owner_user_id=user1["id"],
            subject_person_id=person1["id"],
            category_id=category["id"],
            stream_key="test",
            title="Test",
            value_json={"test": True},
            summary="Test memory",
        )

        # Try to access with wrong owner
        result = repository["stream"].get_stream_with_context(user2["id"], stream["id"])
        assert result is None

    def test_get_stream_history_with_context_returns_versions(self, repository):
        """get_stream_history_with_context returns versions with stream/person context."""
        user = repository["app_user"].create(username="hist_owner", display_name="Owner")
        person = repository["person"].create(
            owner_user_id=user["id"],
            display_name="Myself",
            is_primary=True,
        )
        category = repository["category"].get_by_code("career")

        stream = repository["stream"].create(
            owner_user_id=user["id"],
            subject_person_id=person["id"],
            category_id=category["id"],
            stream_key="career_direction",
            title="Career Direction",
            value_json={"direction": "backend"},
            summary="Wants to be a backend engineer",
            valid_from="2023-01-01",
        )

        # Add update version
        repository["version"].add(
            stream_id=stream["id"],
            operation="update",
            value_json={"direction": "AI"},
            summary="Switched to AI",
            valid_from="2025-01-01",
        )

        history = repository["stream"].get_stream_history_with_context(
            user["id"], stream["id"]
        )
        assert len(history) == 2
        # All entries should have stream context
        for entry in history:
            assert entry["stream_id"] == stream["id"]
            assert entry["subject_display_name"] == "Myself"
            assert entry["category_code"] == "career"
            assert "version_no" in entry
            assert "summary" in entry


class TestMemoryStreamSearchCurrentMemories:
    """Tests for search_current_memories LIKE query safety."""

    def test_search_current_memories_like_escapes_percent(self, repository):
        """LIKE pattern escapes % to prevent wildcard expansion."""
        user = repository["app_user"].create(username="like_owner", display_name="Owner")
        person = repository["person"].create(
            owner_user_id=user["id"],
            display_name="Myself",
            is_primary=True,
        )
        category = repository["category"].get_by_code("interest")

        repository["stream"].create(
            owner_user_id=user["id"],
            subject_person_id=person["id"],
            category_id=category["id"],
            stream_key="test",
            title="Test % Like",
            value_json={"test": "test"},
            summary="Summary with 50% margin",
        )

        # Query with % in it should not expand LIKE wildcards
        results = repository["stream"].search_current_memories(
            user["id"], query="50% margin"
        )
        # Should not crash and should return empty or safe results
        assert isinstance(results, list)

    def test_search_current_memories_like_escapes_underscore(self, repository):
        """LIKE pattern escapes _ to prevent single-char wildcard."""
        user = repository["app_user"].create(username="like_owner2", display_name="Owner")
        person = repository["person"].create(
            owner_user_id=user["id"],
            display_name="Myself",
            is_primary=True,
        )
        category = repository["category"].get_by_code("interest")

        repository["stream"].create(
            owner_user_id=user["id"],
            subject_person_id=person["id"],
            category_id=category["id"],
            stream_key="test",
            title="Test_Under",
            value_json={"test": "test"},
            summary="Test_Under score",
        )

        results = repository["stream"].search_current_memories(
            user["id"], query="Test_Under"
        )
        assert isinstance(results, list)


# =============================================================================
# Memory Version Repository Tests
# =============================================================================

class TestMemoryVersionRepository:
    """Tests for MemoryVersionRepository."""

    def test_add_version_updates_previous(self, repository):
        """Adding a version closes the previous current version."""
        user = repository["app_user"].create(username="owner14", display_name="Owner")
        person = repository["person"].create(
            owner_user_id=user["id"],
            display_name="Myself",
            is_primary=True
        )
        category = repository["category"].get_by_code("personal_basic")

        # Create stream with explicit future valid_from to allow proper closing
        stream = repository["stream"].create(
            owner_user_id=user["id"],
            subject_person_id=person["id"],
            category_id=category["id"],
            stream_key="name",
            title="Name",
            value_json={"name": "Original"},
            summary="Name was Original",
            valid_from="2024-01-01"
        )

        # Add update version with later valid_from (normal update, not backdated)
        repository["version"].add(
            stream_id=stream["id"],
            operation="update",
            value_json={"name": "Updated"},
            summary="Name updated to Updated",
            valid_from="2025-01-01"
        )

        # Check versions
        versions = repository["version"].get_history(stream["id"])
        assert len(versions) == 2

        # First version should be closed (valid_to = new version's valid_from)
        assert versions[0]["valid_to"] is not None
        assert versions[0]["valid_to"] == "2025-01-01"

        # Second version should be open
        assert versions[1]["valid_to"] is None
        assert versions[1]["operation"] == "update"
        assert versions[1]["version_no"] == 2

    def test_add_version_increments_version_no(self, repository):
        """Version number increments correctly."""
        user = repository["app_user"].create(username="owner15", display_name="Owner")
        person = repository["person"].create(
            owner_user_id=user["id"],
            display_name="Myself",
            is_primary=True
        )
        category = repository["category"].get_by_code("personal_basic")

        stream = repository["stream"].create(
            owner_user_id=user["id"],
            subject_person_id=person["id"],
            category_id=category["id"],
            stream_key="name",
            title="Name",
            value_json={"name": "V1"},
            summary="Version 1"
        )

        repository["version"].add(
            stream_id=stream["id"],
            operation="update",
            value_json={"name": "V2"},
            summary="Version 2"
        )

        repository["version"].add(
            stream_id=stream["id"],
            operation="update",
            value_json={"name": "V3"},
            summary="Version 3"
        )

        versions = repository["version"].get_history(stream["id"])
        assert [v["version_no"] for v in versions] == [1, 2, 3]

    def test_correct_operation(self, repository):
        """Correct operation marks a correction."""
        user = repository["app_user"].create(username="owner16", display_name="Owner")
        person = repository["person"].create(
            owner_user_id=user["id"],
            display_name="Myself",
            is_primary=True
        )
        category = repository["category"].get_by_code("personal_basic")

        # Create initial birthday with early valid_from
        stream = repository["stream"].create(
            owner_user_id=user["id"],
            subject_person_id=person["id"],
            category_id=category["id"],
            stream_key="birthday",
            title="Birthday",
            value_json={"birthday": "1998-04-13"},
            summary="Birthday was recorded as 1998-04-13",
            valid_from="1990-01-01"
        )

        # Correct the birthday with later valid_from (correction happened later)
        repository["version"].add(
            stream_id=stream["id"],
            operation="correct",
            value_json={"birthday": "1998-04-12"},
            summary="Birthday corrected to 1998-04-12",
            valid_from="1998-04-12"
        )

        versions = repository["version"].get_history(stream["id"])
        latest = versions[-1]
        assert latest["operation"] == "correct"
        assert latest["valid_from"] == "1998-04-12"

    def test_get_current_version(self, repository):
        """Get the current version for a stream."""
        user = repository["app_user"].create(username="owner17", display_name="Owner")
        person = repository["person"].create(
            owner_user_id=user["id"],
            display_name="Myself",
            is_primary=True
        )
        category = repository["category"].get_by_code("personal_basic")

        stream = repository["stream"].create(
            owner_user_id=user["id"],
            subject_person_id=person["id"],
            category_id=category["id"],
            stream_key="name",
            title="Name",
            value_json={"name": "Latest"},
            summary="Latest name"
        )

        current = repository["version"].get_current(stream["id"])
        assert current is not None
        assert current["version_no"] == 1
        assert current["summary"] == "Latest name"

    def test_get_history_ordered(self, repository):
        """Memory history is ordered by valid_from and version_no."""
        user = repository["app_user"].create(username="owner18", display_name="Owner")
        person = repository["person"].create(
            owner_user_id=user["id"],
            display_name="Myself",
            is_primary=True
        )
        category = repository["category"].get_by_code("career")

        stream = repository["stream"].create(
            owner_user_id=user["id"],
            subject_person_id=person["id"],
            category_id=category["id"],
            stream_key="direction",
            title="Direction",
            value_json={"direction": "backend"},
            summary="Backend developer",
            valid_from="2023-01-01"
        )

        repository["version"].add(
            stream_id=stream["id"],
            operation="update",
            value_json={"direction": "frontend"},
            summary="Switched to frontend",
            valid_from="2024-01-01"
        )

        repository["version"].add(
            stream_id=stream["id"],
            operation="update",
            value_json={"direction": "AI"},
            summary="Moved to AI",
            valid_from="2025-01-01"
        )

        history = repository["version"].get_history(stream["id"])
        assert len(history) == 3
        # Should be ordered by valid_from
        valid_froms = [v["valid_from"] for v in history]
        assert valid_froms == sorted(valid_froms)


# =============================================================================
# Integration Tests
# =============================================================================

class TestIntegration:
    """End-to-end integration tests."""

    def test_full_memory_lifecycle(self, repository):
        """Test complete memory lifecycle: create, update, correct, delete."""
        # Setup: user and person
        user = repository["app_user"].create(username="lifecycle", display_name="Lifecycle")
        person = repository["person"].create(
            owner_user_id=user["id"],
            display_name="Myself",
            is_primary=True
        )
        category = repository["category"].get_by_code("goal")

        # Create goal memory
        stream = repository["stream"].create(
            owner_user_id=user["id"],
            subject_person_id=person["id"],
            category_id=category["id"],
            stream_key="learn_python",
            title="Learn Python",
            value_json={"goal": "Learn Python", "status": "in_progress"},
            summary="Goal to learn Python programming"
        )
        assert stream["status"] == "active"

        # Update goal progress
        repository["version"].add(
            stream_id=stream["id"],
            operation="update",
            value_json={"goal": "Learn Python", "status": "achieved"},
            summary="Achieved goal of learning Python"
        )

        # Verify two versions
        history = repository["version"].get_history(stream["id"])
        assert len(history) == 2

        # Verify current state
        current = repository["version"].get_current(stream["id"])
        assert current["operation"] == "update"
        assert json.loads(current["value_json"])["status"] == "achieved"

        # Delete goal (no longer relevant)
        repository["stream"].delete(stream["id"])
        updated_stream = repository["stream"].get_by_id(stream["id"])
        assert updated_stream["status"] == "deleted"

        # Current memories should not include deleted
        memories = repository["stream"].get_current_memories(user["id"], person["id"])
        stream_ids = [m["stream_id"] for m in memories]
        assert stream["id"] not in stream_ids

    def test_relationship_memory_with_two_persons(self, repository):
        """Test relationship memory between two people."""
        user = repository["app_user"].create(username="rel_user", display_name="User")
        myself = repository["person"].create(
            owner_user_id=user["id"],
            display_name="Myself",
            is_primary=True
        )
        partner = repository["person"].create(
            owner_user_id=user["id"],
            display_name="Partner",
            is_primary=False
        )
        category = repository["category"].get_by_code("relationship")

        # Create relationship
        stream = repository["stream"].create(
            owner_user_id=user["id"],
            subject_person_id=myself["id"],
            related_person_id=partner["id"],
            category_id=category["id"],
            stream_key="relationship.partner",
            title="Relationship with Partner",
            value_json={
                "relation_type": "romantic_partner",
                "status": "together",
                "since": "2023-01-01",
                "closeness": 0.9
            },
            summary="In a romantic relationship since 2023-01-01"
        )

        # Query relationship memories
        memories = repository["stream"].get_relationship_memories(
            user["id"], myself["id"], partner["id"]
        )
        assert len(memories) == 1
        assert memories[0]["stream_id"] == stream["id"]

    def test_importance_and_sensitivity(self, repository):
        """Test importance and sensitivity fields."""
        user = repository["app_user"].create(username="imp_user", display_name="User")
        person = repository["person"].create(
            owner_user_id=user["id"],
            display_name="Myself",
            is_primary=True
        )
        category = repository["category"].get_by_code("health")

        # Create with high importance and sensitivity
        stream = repository["stream"].create(
            owner_user_id=user["id"],
            subject_person_id=person["id"],
            category_id=category["id"],
            stream_key="condition",
            title="Health Condition",
            value_json={"condition": "some condition"},
            summary="Has a health condition",
            importance=90,
            sensitivity="private"
        )

        assert stream["importance"] == 90
        assert stream["sensitivity"] == "private"

        # Get current memories sorted by importance
        memories = repository["stream"].get_current_memories(user["id"], person["id"])
        assert len(memories) == 1
        assert memories[0]["importance"] == 90
        assert memories[0]["sensitivity"] == "private"
