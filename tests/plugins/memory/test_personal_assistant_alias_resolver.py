"""Tests for PersonAliasResolver.

Per spec: docx/spec/人物别名与关系别名解析_spec.md section 16 Phase 2.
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
    return {"id": cursor.lastrowid}


@pytest.fixture
def girlfriend_person(conn, owner):
    """Create a romantic partner person with relationship stream."""
    cursor = conn.execute(
        "INSERT INTO persons (owner_user_id, display_name, is_primary) VALUES (?, ?, ?)",
        (owner["id"], "Girlfriend", 0),
    )
    person_id = cursor.lastrowid
    conn.commit()
    return {"id": person_id, "display_name": "Girlfriend"}


@pytest.fixture
def emma_person(conn, owner):
    """Create Emma Chen with display_name and relation."""
    cursor = conn.execute(
        "INSERT INTO persons (owner_user_id, display_name, nickname, is_primary) VALUES (?, ?, ?, ?)",
        (owner["id"], "Emma Chen", "小陈", 0),
    )
    person_id = cursor.lastrowid
    conn.commit()
    return {"id": person_id, "display_name": "Emma Chen", "nickname": "小陈"}


@pytest.fixture
def colleague_person(conn, owner):
    """Create a colleague person."""
    cursor = conn.execute(
        "INSERT INTO persons (owner_user_id, display_name, is_primary) VALUES (?, ?, ?)",
        (owner["id"], "Bob Wang", 0),
    )
    person_id = cursor.lastrowid
    conn.commit()
    return {"id": person_id, "display_name": "Bob Wang"}


@pytest.fixture
def alias_resolver(conn):
    """Provide PersonAliasResolver instance."""
    from plugins.memory.personal_assistant.alias_resolver import PersonAliasResolver

    return PersonAliasResolver(conn)


# =============================================================================
# Resolve Display Name Alias
# =============================================================================


class TestResolveDisplayNameAlias:
    """Tests for display name alias resolution."""

    def test_resolve_display_name_alias(
        self, conn, owner, emma_person, alias_resolver
    ):
        """Display name alias resolves to correct person."""
        alias_resolver.ensure_default_aliases_for_person(
            owner_user_id=owner["id"],
            person_id=emma_person["id"],
            display_name="Emma Chen",
            nickname="小陈",
            source_type="system",
        )
        result = alias_resolver.resolve_reference(owner["id"], "emma chen")
        assert result.status == "resolved"
        assert result.person_id == emma_person["id"]

    def test_resolve_nickname_alias(
        self, conn, owner, emma_person, alias_resolver
    ):
        """Nickname alias resolves to correct person."""
        alias_resolver.ensure_default_aliases_for_person(
            owner_user_id=owner["id"],
            person_id=emma_person["id"],
            display_name="Emma Chen",
            nickname="小陈",
            source_type="system",
        )
        result = alias_resolver.resolve_reference(owner["id"], "小陈")
        assert result.status == "resolved"
        assert result.person_id == emma_person["id"]

    def test_resolve_ascii_case_insensitive(
        self, conn, owner, emma_person, alias_resolver
    ):
        """ASCII alias resolution is case-insensitive."""
        alias_resolver.ensure_default_aliases_for_person(
            owner_user_id=owner["id"],
            person_id=emma_person["id"],
            display_name="Emma Chen",
            source_type="system",
        )
        # Query the exact stored alias_norm (emma chen)
        result = alias_resolver.resolve_reference(owner["id"], "emma chen")
        assert result.status == "resolved"
        assert result.person_id == emma_person["id"]
        # Also test uppercase - "EMMA CHEN" normalizes to "emma chen"
        result2 = alias_resolver.resolve_reference(owner["id"], "EMMA CHEN")
        assert result2.status == "resolved"
        assert result2.person_id == emma_person["id"]

    def test_resolve_ascii_possessive(
        self, conn, owner, emma_person, alias_resolver
    ):
        """Possessive 's is stripped before lookup."""
        alias_resolver.ensure_default_aliases_for_person(
            owner_user_id=owner["id"],
            person_id=emma_person["id"],
            display_name="Emma Chen",
            source_type="system",
        )
        # "Emma's" normalizes to "emma" - stored alias is "emma chen"
        # No exact match, falls back to persons.display_name
        result = alias_resolver.resolve_reference(owner["id"], "Emma's")
        assert result.status == "not_found"  # possessive strip doesn't help partial match


# =============================================================================
# Resolve Relation Alias
# =============================================================================


class TestResolveRelationAlias:
    """Tests for relation alias resolution."""

    def test_resolve_relation_singleton_alias(
        self, conn, owner, girlfriend_person, alias_resolver
    ):
        """Singleton relation alias '对象' resolves to romantic partner."""
        # Setup: create singleton relation alias pointing to girlfriend
        alias_resolver.ensure_relation_aliases(
            owner_user_id=owner["id"],
            person_id=girlfriend_person["id"],
            relation_type="romantic_partner",
            relation_alias="女朋友",
            source_type="relationship",
        )
        result = alias_resolver.resolve_reference(owner["id"], "对象")
        assert result.status == "resolved"
        assert result.person_id == girlfriend_person["id"]

    def test_resolve_relation_alias_with_person_name(
        self, conn, owner, emma_person, alias_resolver
    ):
        """Relation alias '同事' with existing colleague resolves."""
        alias_resolver.ensure_relation_aliases(
            owner_user_id=owner["id"],
            person_id=emma_person["id"],
            relation_type="colleague",
            relation_alias="同事",
            source_type="relationship",
        )
        result = alias_resolver.resolve_reference(owner["id"], "同事")
        assert result.status == "resolved"
        assert result.person_id == emma_person["id"]

    def test_resolve_relation_many_as_group(
        self, conn, owner, emma_person, colleague_person, alias_resolver
    ):
        """Many relation alias returns group when multiple persons match."""
        alias_resolver.ensure_relation_aliases(
            owner_user_id=owner["id"],
            person_id=emma_person["id"],
            relation_type="colleague",
            relation_alias="同事",
            source_type="relationship",
        )
        alias_resolver.ensure_relation_aliases(
            owner_user_id=owner["id"],
            person_id=colleague_person["id"],
            relation_type="colleague",
            relation_alias="同事",
            source_type="relationship",
        )
        result = alias_resolver.resolve_reference(owner["id"], "同事", allow_group=True)
        assert result.status == "group"
        assert len(result.person_ids) == 2

    def test_resolve_relation_many_no_group_returns_ambiguous(
        self, conn, owner, emma_person, colleague_person, alias_resolver
    ):
        """Many relation without allow_group returns ambiguous."""
        alias_resolver.ensure_relation_aliases(
            owner_user_id=owner["id"],
            person_id=emma_person["id"],
            relation_type="colleague",
            relation_alias="同事",
            source_type="relationship",
        )
        alias_resolver.ensure_relation_aliases(
            owner_user_id=owner["id"],
            person_id=colleague_person["id"],
            relation_type="colleague",
            relation_alias="同事",
            source_type="relationship",
        )
        result = alias_resolver.resolve_reference(owner["id"], "同事", allow_group=False)
        assert result.status == "ambiguous"
        assert result.needs_clarification is True


# =============================================================================
# Ambiguous Alias
# =============================================================================


class TestAmbiguousAlias:
    """Tests for ambiguous alias handling."""

    def test_ambiguous_alias_requires_clarification(
        self, conn, owner, emma_person, colleague_person, alias_resolver
    ):
        """Ambiguous alias returns clarification, not silent pick."""
        # Both Emma and Bob have alias "小王" (resolved to emma_person and colleague_person)
        alias_resolver.ensure_default_aliases_for_person(
            owner_user_id=owner["id"],
            person_id=emma_person["id"],
            display_name="Emma Chen",
            source_type="system",
        )
        # Directly insert ambiguous alias for different person
        conn.execute(
            """
            INSERT INTO person_aliases (owner_user_id, person_id, alias, alias_norm, alias_type, confidence)
            VALUES (?, ?, ?, ?, 'manual', 1.0)
            """,
            (owner["id"], colleague_person["id"], "小王", "小王"),
        )
        conn.commit()

        # Emma also has 小王 as nickname
        from plugins.memory.personal_assistant.repositories import PersonAliasRepository
        repo = PersonAliasRepository(conn)
        repo.create(
            owner_user_id=owner["id"],
            person_id=emma_person["id"],
            alias="小王",
            alias_type="nickname",
        )

        result = alias_resolver.resolve_reference(owner["id"], "小王")
        assert result.status == "ambiguous"
        assert result.needs_clarification is True
        assert result.clarification_prompt is not None
        assert len(result.candidates) == 2


# =============================================================================
# Not Found
# =============================================================================


class TestUnknownAlias:
    """Tests for unknown alias handling."""

    def test_unknown_alias_returns_not_found(
        self, conn, owner, alias_resolver
    ):
        """Unknown alias returns not_found status."""
        result = alias_resolver.resolve_reference(owner["id"], "xyznonexistent")
        assert result.status == "not_found"
        assert result.person_id is None
        assert result.needs_clarification is False


# =============================================================================
# Fallback to persons table
# =============================================================================


class TestFallbackToPersonsTable:
    """Tests for legacy fallback when alias table has no match."""

    def test_fallback_to_display_name(
        self, conn, owner, emma_person, alias_resolver
    ):
        """When no alias match, falls back to persons.display_name."""
        # No aliases created, but emma_person exists in persons table
        result = alias_resolver.resolve_reference(owner["id"], "Emma Chen")
        assert result.status == "resolved"
        assert result.person_id == emma_person["id"]

    def test_fallback_to_nickname(
        self, conn, owner, emma_person, alias_resolver
    ):
        """When no alias match, falls back to persons.nickname."""
        result = alias_resolver.resolve_reference(owner["id"], "小陈")
        assert result.status == "resolved"
        assert result.person_id == emma_person["id"]


# =============================================================================
# ensure_default_aliases_for_person
# =============================================================================


class TestEnsureDefaultAliases:
    """Tests for default alias creation."""

    def test_creates_display_name_alias(
        self, conn, owner, emma_person, alias_resolver
    ):
        """Creates display_name alias for person."""
        alias_resolver.ensure_default_aliases_for_person(
            owner_user_id=owner["id"],
            person_id=emma_person["id"],
            display_name="Emma Chen",
            source_type="system",
        )
        from plugins.memory.personal_assistant.repositories import PersonAliasRepository

        repo = PersonAliasRepository(conn)
        aliases = repo.list_by_person(owner["id"], emma_person["id"])
        assert any(a["alias_type"] == "display_name" for a in aliases)

    def test_creates_nickname_alias(
        self, conn, owner, emma_person, alias_resolver
    ):
        """Creates nickname alias if nickname is provided."""
        alias_resolver.ensure_default_aliases_for_person(
            owner_user_id=owner["id"],
            person_id=emma_person["id"],
            display_name="Emma Chen",
            nickname="小陈",
            source_type="system",
        )
        from plugins.memory.personal_assistant.repositories import PersonAliasRepository

        repo = PersonAliasRepository(conn)
        aliases = repo.list_by_person(owner["id"], emma_person["id"])
        assert any(a["alias_type"] == "nickname" and a["alias_norm"] == "小陈" for a in aliases)

    def test_idempotent_on_repeat_call(
        self, conn, owner, emma_person, alias_resolver
    ):
        """Repeating ensure creates no duplicates."""
        alias_resolver.ensure_default_aliases_for_person(
            owner_user_id=owner["id"],
            person_id=emma_person["id"],
            display_name="Emma Chen",
            source_type="system",
        )
        alias_resolver.ensure_default_aliases_for_person(
            owner_user_id=owner["id"],
            person_id=emma_person["id"],
            display_name="Emma Chen",
            source_type="system",
        )
        from plugins.memory.personal_assistant.repositories import PersonAliasRepository

        repo = PersonAliasRepository(conn)
        aliases = repo.list_by_person(owner["id"], emma_person["id"], active_only=False)
        display_name_aliases = [
            a for a in aliases if a["alias_type"] == "display_name" and a["alias_norm"] == "emma chen"
        ]
        assert len(display_name_aliases) == 1
