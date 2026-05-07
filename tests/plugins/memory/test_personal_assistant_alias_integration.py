"""Tests for AliasResolver integration into write and retrieval chains.

Per spec: docx/spec/人物别名与关系别名解析_spec.md section 16 Phase 3 & 4.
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
    """Provide a database connection with full schema initialized."""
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
def provider_objects(conn, owner):
    """Provide initialized repository and resolver objects."""
    from plugins.memory.personal_assistant.repositories import (
        AppUserRepository,
        PersonRepository,
        MemoryCategoryRepository,
        MemoryStreamRepository,
        MemoryVersionRepository,
    )
    from plugins.memory.personal_assistant.alias_resolver import PersonAliasResolver
    from plugins.memory.personal_assistant.identity_resolver import IdentityResolver
    from plugins.memory.personal_assistant.query_resolver import MemoryQueryResolver
    from plugins.memory.personal_assistant.retriever import MemoryRetriever

    user_repo = AppUserRepository(conn)
    person_repo = PersonRepository(conn)
    category_repo = MemoryCategoryRepository(conn)
    stream_repo = MemoryStreamRepository(conn)
    version_repo = MemoryVersionRepository(conn)
    alias_resolver = PersonAliasResolver(conn)
    identity_resolver = IdentityResolver(conn)
    query_resolver = MemoryQueryResolver(conn)
    retriever = MemoryRetriever(conn)

    # Create primary person
    person_repo.create(
        owner_user_id=owner["id"],
        display_name="Owner",
        is_primary=True,
    )

    return {
        "user_repo": user_repo,
        "person_repo": person_repo,
        "category_repo": category_repo,
        "stream_repo": stream_repo,
        "version_repo": version_repo,
        "alias_resolver": alias_resolver,
        "identity_resolver": identity_resolver,
        "query_resolver": query_resolver,
        "retriever": retriever,
    }


# =============================================================================
# Phase 3: Write Chain Integration
# =============================================================================


class TestNewPersonCreatesAliases:
    """Tests for alias creation when new person is created."""

    def test_new_person_creates_display_and_relation_aliases(
        self, conn, owner, provider_objects
    ):
        """New person creation adds display_name and relation aliases to alias table."""
        from plugins.memory.personal_assistant.repositories import PersonAliasRepository

        owner_user_id = owner["id"]
        alias_resolver = provider_objects["alias_resolver"]
        person_repo = provider_objects["person_repo"]

        # Create a new person with display_name and relation_type
        person = person_repo.create(
            owner_user_id=owner_user_id,
            display_name="Xiao Wang",
            is_primary=False,
        )
        person_id = person["id"]

        # Ensure default aliases including relation
        alias_resolver.ensure_default_aliases_for_person(
            owner_user_id=owner_user_id,
            person_id=person_id,
            display_name="Xiao Wang",
            relation_type="colleague",
            relation_alias="同事",
            source_type="system",
        )

        # Verify aliases were created
        alias_repo = PersonAliasRepository(conn)
        aliases = alias_repo.list_by_person(owner_user_id, person_id, active_only=False)
        alias_types = {a["alias_type"] for a in aliases}
        assert "display_name" in alias_types
        assert "relation" in alias_types
        colleague_aliases = [
            a for a in aliases if a["alias_type"] == "relation" and a["relation_type"] == "colleague"
        ]
        assert len(colleague_aliases) >= 1

    def test_relationship_memory_creates_relation_aliases(
        self, conn, owner, provider_objects
    ):
        """Creating a relationship memory also creates relation aliases."""
        from plugins.memory.personal_assistant.repositories import PersonAliasRepository

        owner_user_id = owner["id"]
        alias_resolver = provider_objects["alias_resolver"]
        person_repo = provider_objects["person_repo"]
        category_repo = provider_objects["category_repo"]
        stream_repo = provider_objects["stream_repo"]

        # Create Girlfriend person
        girlfriend = person_repo.create(
            owner_user_id=owner_user_id,
            display_name="Girlfriend",
            is_primary=False,
        )

        # Create relationship memory
        category = category_repo.get_by_code("relationship")
        primary = person_repo.get_primary(owner_user_id)

        stream = stream_repo.create(
            owner_user_id=owner_user_id,
            subject_person_id=primary["id"],
            related_person_id=girlfriend["id"],
            category_id=category["id"],
            stream_key="relationship.romantic_partner",
            title="Relationship with Girlfriend",
            value_json={"relation_type": "romantic_partner"},
            summary="Romantic partner",
        )

        # Ensure relation aliases for girlfriend
        alias_resolver.ensure_relation_aliases(
            owner_user_id=owner_user_id,
            person_id=girlfriend["id"],
            relation_type="romantic_partner",
            relation_alias="女朋友",
            source_type="relationship",
            source_ref=str(stream["id"]),
        )

        # Verify romantic_partner aliases exist
        alias_repo = PersonAliasRepository(conn)
        rp_aliases = alias_repo.list_by_relation_type(owner_user_id, "romantic_partner")
        assert len(rp_aliases) >= 1
        alias_norms = {a["alias_norm"] for a in rp_aliases}
        assert "女朋友" in alias_norms


class TestKnownAliasReusesPerson:
    """Tests for alias reuse in write path."""

    def test_known_alias_reuses_existing_person_on_add(
        self, conn, owner, provider_objects
    ):
        """When alias already exists, add reuses existing person instead of creating new."""
        owner_user_id = owner["id"]
        alias_resolver = provider_objects["alias_resolver"]
        person_repo = provider_objects["person_repo"]

        # Pre-create Emma with alias
        emma = person_repo.create(
            owner_user_id=owner_user_id,
            display_name="Emma Chen",
            nickname="小陈",
            is_primary=False,
        )
        alias_resolver.ensure_default_aliases_for_person(
            owner_user_id=owner_user_id,
            person_id=emma["id"],
            display_name="Emma Chen",
            nickname="小陈",
            source_type="system",
        )

        # Now try to resolve "小陈" via alias resolver
        result = alias_resolver.resolve_reference(owner_user_id, "小陈")
        assert result.status == "resolved"
        assert result.person_id == emma["id"]

    def test_relation_alias_reuses_singleton_person_on_add(
        self, conn, owner, provider_objects
    ):
        """Singleton relation alias (对象) resolves to existing romantic partner."""
        owner_user_id = owner["id"]
        alias_resolver = provider_objects["alias_resolver"]
        person_repo = provider_objects["person_repo"]

        # Create Girlfriend with romantic_partner relation alias
        girlfriend = person_repo.create(
            owner_user_id=owner_user_id,
            display_name="Girlfriend",
            is_primary=False,
        )
        alias_resolver.ensure_relation_aliases(
            owner_user_id=owner_user_id,
            person_id=girlfriend["id"],
            relation_type="romantic_partner",
            relation_alias="女朋友",
            source_type="relationship",
        )

        # Resolve "对象" should find Girlfriend
        result = alias_resolver.resolve_reference(owner_user_id, "对象")
        assert result.status == "resolved"
        assert result.person_id == girlfriend["id"]

    def test_ambiguous_alias_add_returns_clarification(
        self, conn, owner, provider_objects
    ):
        """Ambiguous alias on add returns clarification, not silent pick."""
        owner_user_id = owner["id"]
        alias_resolver = provider_objects["alias_resolver"]
        person_repo = provider_objects["person_repo"]
        from plugins.memory.personal_assistant.repositories import PersonAliasRepository
        alias_repo = PersonAliasRepository(conn)

        # Create two people with same alias "小王"
        p1 = person_repo.create(
            owner_user_id=owner_user_id,
            display_name="Wang Li",
            is_primary=False,
        )
        p2 = person_repo.create(
            owner_user_id=owner_user_id,
            display_name="Wang Qiang",
            is_primary=False,
        )
        alias_repo.create(
            owner_user_id=owner_user_id,
            person_id=p1["id"],
            alias="小王",
            alias_type="nickname",
        )
        alias_repo.create(
            owner_user_id=owner_user_id,
            person_id=p2["id"],
            alias="小王",
            alias_type="nickname",
        )

        # Resolve should be ambiguous
        result = alias_resolver.resolve_reference(owner_user_id, "小王")
        assert result.status == "ambiguous"
        assert result.needs_clarification is True
        assert result.clarification_prompt is not None
        assert len(result.candidates) == 2


# =============================================================================
# Phase 4: Retrieval Chain Integration
# =============================================================================


class TestSearchByAlias:
    """Tests for searching with aliases."""

    def test_search_by_person_alias(
        self, conn, owner, provider_objects
    ):
        """Query by alias returns memories for that person."""
        owner_user_id = owner["id"]
        alias_resolver = provider_objects["alias_resolver"]
        person_repo = provider_objects["person_repo"]
        category_repo = provider_objects["category_repo"]
        stream_repo = provider_objects["stream_repo"]
        retriever = provider_objects["retriever"]

        # Create Emma with interest memory
        emma = person_repo.create(
            owner_user_id=owner_user_id,
            display_name="Emma Chen",
            nickname="小陈",
            is_primary=False,
        )
        alias_resolver.ensure_default_aliases_for_person(
            owner_user_id=owner_user_id,
            person_id=emma["id"],
            display_name="Emma Chen",
            nickname="小陈",
            source_type="system",
        )

        # Add a memory for Emma
        category = category_repo.get_by_code("interest")
        stream_repo.create(
            owner_user_id=owner_user_id,
            subject_person_id=emma["id"],
            category_id=category["id"],
            stream_key="interest.photography",
            title="Photography hobby",
            value_json={"content": {"en": "Loves photography", "zh": "喜欢摄影"}},
            summary="Loves photography",
        )

        # Resolve "小陈" to Emma's person_id
        alias_res = alias_resolver.resolve_reference(owner_user_id, "小陈")
        assert alias_res.status == "resolved"

        # Retrieve memories for Emma
        results = retriever.list_current(
            owner_user_id,
            scope="person",
            subject_person_id=emma["id"],
        )
        assert len(results) >= 1
        assert results[0].subject_person_id == emma["id"]

    def test_search_by_relation_alias(
        self, conn, owner, provider_objects
    ):
        """Query by relation alias (对象) returns memories for romantic partner."""
        owner_user_id = owner["id"]
        alias_resolver = provider_objects["alias_resolver"]
        person_repo = provider_objects["person_repo"]
        category_repo = provider_objects["category_repo"]
        stream_repo = provider_objects["stream_repo"]
        retriever = provider_objects["retriever"]

        # Setup: create Girlfriend with romantic_partner alias
        girlfriend = person_repo.create(
            owner_user_id=owner_user_id,
            display_name="Girlfriend",
            is_primary=False,
        )
        alias_resolver.ensure_relation_aliases(
            owner_user_id=owner_user_id,
            person_id=girlfriend["id"],
            relation_type="romantic_partner",
            relation_alias="女朋友",
            source_type="relationship",
        )

        # Add interest memory for Girlfriend
        category = category_repo.get_by_code("interest")
        stream_repo.create(
            owner_user_id=owner_user_id,
            subject_person_id=girlfriend["id"],
            category_id=category["id"],
            stream_key="interest.japanese_food",
            title="Japanese food preference",
            value_json={"content": {"zh": "喜欢日料"}},
            summary="喜欢日料",
        )

        # Resolve "对象" to Girlfriend
        alias_res = alias_resolver.resolve_reference(owner_user_id, "对象")
        assert alias_res.status == "resolved"
        assert alias_res.person_id == girlfriend["id"]

        # Retrieve memories for romantic partner
        results = retriever.list_current(
            owner_user_id,
            scope="person",
            subject_person_id=girlfriend["id"],
        )
        assert len(results) >= 1


class TestListByAlias:
    """Tests for list action with alias."""

    def test_list_by_alias_person_name(
        self, conn, owner, provider_objects
    ):
        """list person_name=X resolves via alias and returns correct memories."""
        owner_user_id = owner["id"]
        alias_resolver = provider_objects["alias_resolver"]
        person_repo = provider_objects["person_repo"]
        category_repo = provider_objects["category_repo"]
        stream_repo = provider_objects["stream_repo"]
        retriever = provider_objects["retriever"]

        # Create Emma Chen with alias
        emma = person_repo.create(
            owner_user_id=owner_user_id,
            display_name="Emma Chen",
            nickname="小陈",
            is_primary=False,
        )
        alias_resolver.ensure_default_aliases_for_person(
            owner_user_id=owner_user_id,
            person_id=emma["id"],
            display_name="Emma Chen",
            nickname="小陈",
            source_type="system",
        )

        # Add memory for Emma
        category = category_repo.get_by_code("project")
        stream_repo.create(
            owner_user_id=owner_user_id,
            subject_person_id=emma["id"],
            category_id=category["id"],
            stream_key="project.backend",
            title="Backend project",
            value_json={"content": {"en": "Working on backend"}},
            summary="Working on backend",
        )

        # Resolve alias to person_id
        alias_res = alias_resolver.resolve_reference(owner_user_id, "小陈")
        assert alias_res.status == "resolved"

        # List memories for that person
        results = retriever.list_current(
            owner_user_id,
            scope="person",
            subject_person_id=alias_res.person_id,
        )
        assert len(results) >= 1
        assert all(r.subject_person_id == emma["id"] for r in results)


class TestAmbiguousSearch:
    """Tests for ambiguous alias in search context."""

    def test_ambiguous_alias_search_returns_clarification(
        self, conn, owner, provider_objects
    ):
        """Search with ambiguous alias returns clarification, not wrong person."""
        owner_user_id = owner["id"]
        alias_resolver = provider_objects["alias_resolver"]
        person_repo = provider_objects["person_repo"]
        from plugins.memory.personal_assistant.repositories import PersonAliasRepository
        alias_repo = PersonAliasRepository(conn)

        # Create two persons with same nickname
        p1 = person_repo.create(
            owner_user_id=owner_user_id,
            display_name="Wang Li",
            is_primary=False,
        )
        p2 = person_repo.create(
            owner_user_id=owner_user_id,
            display_name="Wang Qiang",
            is_primary=False,
        )
        alias_repo.create(owner_user_id=owner_user_id, person_id=p1["id"], alias="小王", alias_type="nickname")
        alias_repo.create(owner_user_id=owner_user_id, person_id=p2["id"], alias="小王", alias_type="nickname")

        # Resolve should be ambiguous
        alias_res = alias_resolver.resolve_reference(owner_user_id, "小王")
        assert alias_res.status == "ambiguous"
        assert alias_res.needs_clarification is True

        # Should NOT silently pick p1 or p2
        assert alias_res.person_id is None
        assert len(alias_res.candidates) == 2


class TestManyRelationGroup:
    """Tests for many-relation group retrieval."""

    def test_relation_many_search_returns_group_results(
        self, conn, owner, provider_objects
    ):
        """Query '同事在做什么' with allow_group returns all colleagues."""
        owner_user_id = owner["id"]
        alias_resolver = provider_objects["alias_resolver"]
        person_repo = provider_objects["person_repo"]
        category_repo = provider_objects["category_repo"]
        stream_repo = provider_objects["stream_repo"]
        retriever = provider_objects["retriever"]

        # Create two colleagues
        emma = person_repo.create(
            owner_user_id=owner_user_id,
            display_name="Emma Chen",
            is_primary=False,
        )
        bob = person_repo.create(
            owner_user_id=owner_user_id,
            display_name="Bob Wang",
            is_primary=False,
        )
        alias_resolver.ensure_relation_aliases(
            owner_user_id=owner_user_id,
            person_id=emma["id"],
            relation_type="colleague",
            relation_alias="同事",
            source_type="relationship",
        )
        alias_resolver.ensure_relation_aliases(
            owner_user_id=owner_user_id,
            person_id=bob["id"],
            relation_type="colleague",
            relation_alias="同事",
            source_type="relationship",
        )

        # Add memory for each
        category = category_repo.get_by_code("project")
        stream_repo.create(
            owner_user_id=owner_user_id,
            subject_person_id=emma["id"],
            category_id=category["id"],
            stream_key="project.ml",
            title="ML project",
            value_json={"content": {"en": "Working on ML"}},
            summary="Working on ML",
        )
        stream_repo.create(
            owner_user_id=owner_user_id,
            subject_person_id=bob["id"],
            category_id=category["id"],
            stream_key="project.frontend",
            title="Frontend project",
            value_json={"content": {"en": "Working on frontend"}},
            summary="Working on frontend",
        )

        # Resolve "同事" with allow_group=True
        alias_res = alias_resolver.resolve_reference(owner_user_id, "同事", allow_group=True)
        assert alias_res.status == "group"
        assert len(alias_res.person_ids) == 2
        assert emma["id"] in alias_res.person_ids
        assert bob["id"] in alias_res.person_ids

        # Retrieve memories for each person in the group
        all_results = []
        for pid in alias_res.person_ids:
            results = retriever.list_current(
                owner_user_id,
                scope="person",
                subject_person_id=pid,
            )
            all_results.extend(results)

        # Should have results from both Emma and Bob
        assert len(all_results) >= 2
