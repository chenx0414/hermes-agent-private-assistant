"""Tests for PersonAliasRepository.

Per spec: docx/spec/人物别名与关系别名解析_spec.md section 16 Phase 1.
"""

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
    schema_path = (
        Path(__file__).parent.parent.parent.parent
        / "plugins"
        / "memory"
        / "personal_assistant"
        / "001_init_memory_schema.sql"
    )
    conn.executescript(schema_path.read_text())
    # Run alias migration
    alias_path = (
        Path(__file__).parent.parent.parent.parent
        / "plugins"
        / "memory"
        / "personal_assistant"
        / "003_person_aliases.sql"
    )
    if alias_path.exists():
        conn.executescript(alias_path.read_text())
    conn.commit()
    yield conn
    conn.close()


@pytest.fixture
def owner(conn):
    """Create a test owner user."""
    cursor = conn.execute(
        "INSERT INTO app_users (username, display_name) VALUES (?, ?)",
        ("testowner", "Test Owner"),
    )
    conn.commit()
    return {"id": cursor.lastrowid, "username": "testowner"}


@pytest.fixture
def owner2(conn):
    """Create a second test owner user for cross-owner tests."""
    cursor = conn.execute(
        "INSERT INTO app_users (username, display_name) VALUES (?, ?)",
        ("testowner2", "Test Owner 2"),
    )
    conn.commit()
    return {"id": cursor.lastrowid, "username": "testowner2"}


@pytest.fixture
def person(conn, owner):
    """Create a test person."""
    cursor = conn.execute(
        "INSERT INTO persons (owner_user_id, display_name, nickname) VALUES (?, ?, ?)",
        (owner["id"], "Emma Chen", "小陈"),
    )
    conn.commit()
    return {"id": cursor.lastrowid, "display_name": "Emma Chen", "nickname": "小陈"}


@pytest.fixture
def person2(conn, owner):
    """Create a second test person."""
    cursor = conn.execute(
        "INSERT INTO persons (owner_user_id, display_name) VALUES (?, ?)",
        (owner["id"], "Bob Wang"),
    )
    conn.commit()
    return {"id": cursor.lastrowid, "display_name": "Bob Wang"}


@pytest.fixture
def alias_repo(conn):
    """Provide PersonAliasRepository instance."""
    from plugins.memory.personal_assistant.repositories import PersonAliasRepository

    return PersonAliasRepository(conn)


# =============================================================================
# Create Tests
# =============================================================================


class TestCreatePersonAlias:
    """Tests for alias creation."""

    def test_create_person_alias(self, conn, owner, person, alias_repo):
        """Can create a person alias."""
        alias = alias_repo.create(
            owner_user_id=owner["id"],
            person_id=person["id"],
            alias="Emma",
            alias_type="manual",
        )
        assert alias["id"] is not None
        assert alias["owner_user_id"] == owner["id"]
        assert alias["person_id"] == person["id"]
        assert alias["alias"] == "Emma"
        assert alias["alias_norm"] == "emma"
        assert alias["alias_type"] == "manual"
        assert alias["is_active"] == 1

    def test_alias_norm_is_stored(self, conn, owner, person, alias_repo):
        """alias_norm is generated correctly per normalization rules."""
        # ASCII lowercase
        alias = alias_repo.create(
            owner_user_id=owner["id"],
            person_id=person["id"],
            alias="Emma's",
            alias_type="manual",
        )
        assert alias["alias_norm"] == "emma"

        # Chinese preserved
        alias2 = alias_repo.create(
            owner_user_id=owner["id"],
            person_id=person["id"],
            alias="小陈",
            alias_type="manual",
        )
        assert alias2["alias_norm"] == "小陈"

    def test_get_or_create_alias_is_idempotent(
        self, conn, owner, person, alias_repo
    ):
        """Duplicate alias for same person returns existing record."""
        a1 = alias_repo.create(
            owner_user_id=owner["id"],
            person_id=person["id"],
            alias="Emma",
            alias_type="manual",
        )
        a2 = alias_repo.get_or_create(
            owner_user_id=owner["id"],
            person_id=person["id"],
            alias="Emma",
            alias_type="manual",
        )
        assert a1["id"] == a2["id"]

    def test_same_alias_can_point_to_multiple_persons(
        self, conn, owner, person, person2, alias_repo
    ):
        """Same alias can refer to different persons in same owner (conflict detection)."""
        alias_repo.create(
            owner_user_id=owner["id"],
            person_id=person["id"],
            alias="小王",
            alias_type="manual",
        )
        alias_repo.create(
            owner_user_id=owner["id"],
            person_id=person2["id"],
            alias="小王",
            alias_type="manual",
        )
        # Both exist - conflict is allowed at storage level
        results = alias_repo.find_by_alias(
            owner["id"], "小王", active_only=False
        )
        assert len(results) == 2
        person_ids = {r["person_id"] for r in results}
        assert person_ids == {person["id"], person2["id"]}


# =============================================================================
# Lookup Tests
# =============================================================================


class TestFindByAlias:
    """Tests for alias lookup."""

    def test_find_by_alias_is_owner_scoped(
        self, conn, owner, owner2, person, alias_repo
    ):
        """Alias lookup does not cross owner boundaries."""
        alias_repo.create(
            owner_user_id=owner["id"],
            person_id=person["id"],
            alias="Emma",
            alias_type="manual",
        )
        # Same alias for different owner should not find it
        results = alias_repo.find_by_alias(owner2["id"], "emma")
        assert results == []

    def test_find_by_alias_case_insensitive(self, conn, owner, person, alias_repo):
        """Alias lookup is case-insensitive."""
        alias_repo.create(
            owner_user_id=owner["id"],
            person_id=person["id"],
            alias="Emma",
            alias_type="manual",
        )
        results = alias_repo.find_by_alias(owner["id"], "emma")
        assert len(results) == 1
        assert results[0]["person_id"] == person["id"]

    def test_find_by_alias_excludes_inactive(self, conn, owner, person, alias_repo):
        """Inactive aliases are excluded by default."""
        alias = alias_repo.create(
            owner_user_id=owner["id"],
            person_id=person["id"],
            alias="Emma",
            alias_type="manual",
        )
        alias_repo.deactivate(alias["id"])
        results = alias_repo.find_by_alias(owner["id"], "emma")
        assert results == []


# =============================================================================
# List Tests
# =============================================================================


class TestListAliasesByPerson:
    """Tests for listing aliases by person."""

    def test_list_aliases_by_person(self, conn, owner, person, alias_repo):
        """Can list all aliases for a person."""
        alias_repo.create(
            owner_user_id=owner["id"],
            person_id=person["id"],
            alias="Emma",
            alias_type="manual",
        )
        alias_repo.create(
            owner_user_id=owner["id"],
            person_id=person["id"],
            alias="小陈",
            alias_type="manual",
        )
        results = alias_repo.list_by_person(owner["id"], person["id"])
        assert len(results) == 2
        alias_norms = {r["alias_norm"] for r in results}
        assert alias_norms == {"emma", "小陈"}

    def test_list_aliases_by_person_excludes_inactive(
        self, conn, owner, person, alias_repo
    ):
        """Inactive aliases excluded from list_by_person by default."""
        a1 = alias_repo.create(
            owner_user_id=owner["id"],
            person_id=person["id"],
            alias="Emma",
            alias_type="manual",
        )
        alias_repo.create(
            owner_user_id=owner["id"],
            person_id=person["id"],
            alias="小陈",
            alias_type="manual",
        )
        alias_repo.deactivate(a1["id"])
        results = alias_repo.list_by_person(owner["id"], person["id"])
        assert len(results) == 1
        assert results[0]["alias_norm"] == "小陈"


# =============================================================================
# Deactivate Tests
# =============================================================================


class TestDeactivateAlias:
    """Tests for alias deactivation."""

    def test_deactivate_alias(self, conn, owner, person, alias_repo):
        """Can deactivate an alias."""
        alias = alias_repo.create(
            owner_user_id=owner["id"],
            person_id=person["id"],
            alias="Emma",
            alias_type="manual",
        )
        alias_repo.deactivate(alias["id"])
        # Verify inactive
        result = alias_repo.get_by_id(alias["id"])
        assert result["is_active"] == 0


# =============================================================================
# Relation Alias Tests
# =============================================================================


class TestRelationAliasLookup:
    """Tests for relation alias lookup."""

    def test_relation_alias_lookup(self, conn, owner, person, alias_repo):
        """Can look up aliases by relation_type."""
        alias_repo.create(
            owner_user_id=owner["id"],
            person_id=person["id"],
            alias="女朋友",
            alias_type="relation",
            relation_type="romantic_partner",
        )
        results = alias_repo.list_by_relation_type(
            owner["id"], "romantic_partner"
        )
        assert len(results) == 1
        assert results[0]["alias_norm"] == "女朋友"
        assert results[0]["relation_type"] == "romantic_partner"

    def test_relation_alias_inactive_excluded(
        self, conn, owner, person, alias_repo
    ):
        """Inactive relation aliases are excluded by default."""
        alias = alias_repo.create(
            owner_user_id=owner["id"],
            person_id=person["id"],
            alias="女朋友",
            alias_type="relation",
            relation_type="romantic_partner",
        )
        alias_repo.deactivate(alias["id"])
        results = alias_repo.list_by_relation_type(
            owner["id"], "romantic_partner"
        )
        assert results == []


# =============================================================================
# normalize_alias Tests
# =============================================================================


class TestNormalizeAlias:
    """Tests for normalize_alias function."""

    def test_ascii_lowercase(self):
        """ASCII is lowercased."""
        from plugins.memory.personal_assistant.repositories import normalize_alias

        assert normalize_alias("Emma") == "emma"
        assert normalize_alias("EMMA") == "emma"

    def test_ascii_possessive(self):
        """Possessive 's is stripped."""
        from plugins.memory.personal_assistant.repositories import normalize_alias

        assert normalize_alias("Emma's") == "emma"
        assert normalize_alias("Emma's") == "emma"

    def test_chinese_preserved(self):
        """Chinese characters are preserved as-is."""
        from plugins.memory.personal_assistant.repositories import normalize_alias

        assert normalize_alias("小陈") == "小陈"
        assert normalize_alias("女朋友") == "女朋友"

    def test_whitespace_folded(self):
        """Multiple spaces are folded to one."""
        from plugins.memory.personal_assistant.repositories import normalize_alias

        assert normalize_alias("Emma   Chen") == "emma chen"

    def test_leading_trailing_whitespace_stripped(self):
        """Leading and trailing whitespace is stripped."""
        from plugins.memory.personal_assistant.repositories import normalize_alias

        assert normalize_alias("  Emma  ") == "emma"
