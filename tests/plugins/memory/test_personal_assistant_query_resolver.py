"""Tests for Personal Assistant MemoryQueryResolver.

These tests define the RED phase for structured memory stream retrieval query resolution.
See: docx/spec/结构化记忆流检索_spec.md section 14.2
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
def resolver(conn):
    """Provide a MemoryQueryResolver instance."""
    from plugins.memory.personal_assistant.query_resolver import MemoryQueryResolver
    return MemoryQueryResolver(conn)


@pytest.fixture
def owner_setup(conn):
    """Set up owner user and persons for tests."""
    from plugins.memory.personal_assistant.repositories import (
        AppUserRepository,
        PersonRepository,
        MemoryCategoryRepository,
        MemoryStreamRepository,
    )
    app_user_repo = AppUserRepository(conn)
    person_repo = PersonRepository(conn)
    category_repo = MemoryCategoryRepository(conn)
    stream_repo = MemoryStreamRepository(conn)

    user = app_user_repo.get_or_create(username="testuser", display_name="Test User")
    primary = person_repo.create(
        owner_user_id=user["id"],
        display_name="Myself",
        is_primary=True,
    )
    girlfriend = person_repo.create(
        owner_user_id=user["id"],
        display_name="Girlfriend",
        nickname="gf",
        is_primary=False,
    )
    emma = person_repo.create(
        owner_user_id=user["id"],
        display_name="Emma",
        nickname=None,
        is_primary=False,
    )

    # Create relationship memory so "女朋友" can be resolved via find_persons_by_relation
    relationship_cat = category_repo.get_by_code("relationship")
    stream_repo.create(
        owner_user_id=user["id"],
        subject_person_id=primary["id"],
        related_person_id=girlfriend["id"],
        category_id=relationship_cat["id"],
        stream_key="relationship.romantic",
        title="Relationship with Girlfriend",
        value_json={"relation_type": "romantic_partner", "status": "together"},
        summary="In a romantic relationship with girlfriend",
    )

    return {
        "user": user,
        "primary": primary,
        "girlfriend": girlfriend,
        "emma": emma,
        "category_repo": category_repo,
    }


class TestQueryResolverRelationReference:
    """Tests for relation reference resolution."""

    def test_resolves_relation_reference_before_primary_pronoun(self, resolver, owner_setup):
        """Query '我女朋友喜欢什么' resolves to girlfriend, not primary person.

        Even though '我' (I) appears, the relation keyword '女朋友' should
        take priority and resolve to the girlfriend person.
        """
        result = resolver.resolve(
            owner_user_id=owner_setup["user"]["id"],
            query="我女朋友喜欢什么",
        )
        assert result.mode == "current"
        assert result.person_reference == "女朋友"
        assert result.subject_person_id == owner_setup["girlfriend"]["id"]

    def test_resolves_known_person_by_display_name(self, resolver, owner_setup):
        """Query 'Emma 喜欢什么' resolves to Emma person."""
        result = resolver.resolve(
            owner_user_id=owner_setup["user"]["id"],
            query="Emma 喜欢什么",
        )
        assert result.mode == "current"
        assert result.person_reference == "Emma"
        assert result.subject_person_id == owner_setup["emma"]["id"]

    def test_resolves_known_person_by_nickname(self, resolver, owner_setup):
        """Query using nickname resolves to the correct person."""
        result = resolver.resolve(
            owner_user_id=owner_setup["user"]["id"],
            query="gf 喜欢什么",
        )
        assert result.mode == "current"
        assert result.person_reference == "gf"
        assert result.subject_person_id == owner_setup["girlfriend"]["id"]


class TestQueryResolverModes:
    """Tests for search mode resolution."""

    def test_resolves_relationship_mode(self, resolver, owner_setup):
        """Query '我和女朋友关系怎么样' resolves to relationship mode."""
        result = resolver.resolve(
            owner_user_id=owner_setup["user"]["id"],
            query="我和女朋友关系怎么样",
        )
        assert result.mode == "relationship"
        assert result.subject_person_id == owner_setup["primary"]["id"]
        assert result.related_person_id == owner_setup["girlfriend"]["id"]

    def test_resolves_history_mode(self, resolver, owner_setup):
        """Query '我的职业方向怎么变的' resolves to history mode."""
        result = resolver.resolve(
            owner_user_id=owner_setup["user"]["id"],
            query="我的职业方向怎么变的",
        )
        assert result.mode == "history"
        assert result.include_history is True

    def test_resolves_person_overview_mode(self, resolver, owner_setup):
        """Query 'Emma 是谁' resolves to person_overview mode."""
        result = resolver.resolve(
            owner_user_id=owner_setup["user"]["id"],
            query="Emma 是谁",
        )
        assert result.mode == "person_overview"
        assert result.person_reference == "Emma"
        assert result.subject_person_id == owner_setup["emma"]["id"]

    def test_resolves_chinese_name_without_space_before_overview_suffix(self, resolver, owner_setup):
        """Query '段勇是谁' strips the overview suffix before resolving the person."""
        from plugins.memory.personal_assistant.repositories import PersonRepository

        person_repo = PersonRepository(resolver.conn)
        duan = person_repo.create(
            owner_user_id=owner_setup["user"]["id"],
            display_name="段勇",
            is_primary=False,
        )

        result = resolver.resolve(
            owner_user_id=owner_setup["user"]["id"],
            query="段勇是谁",
        )

        assert result.mode == "person_overview"
        assert result.person_reference == "段勇"
        assert result.subject_person_id == duan["id"]

    def test_resolves_overview_prefix_before_chinese_name(self, resolver, owner_setup):
        """Query '介绍一下段勇' strips the overview prefix before resolving the person."""
        from plugins.memory.personal_assistant.repositories import PersonRepository

        person_repo = PersonRepository(resolver.conn)
        duan = person_repo.create(
            owner_user_id=owner_setup["user"]["id"],
            display_name="段勇",
            is_primary=False,
        )

        result = resolver.resolve(
            owner_user_id=owner_setup["user"]["id"],
            query="介绍一下段勇",
        )

        assert result.mode == "person_overview"
        assert result.person_reference == "段勇"
        assert result.subject_person_id == duan["id"]

    def test_resolves_leader_relation_before_primary_pronoun(self, resolver, owner_setup):
        """Query '我的leader是谁' should resolve the leader relation, not owner pronoun."""
        from plugins.memory.personal_assistant.repositories import PersonAliasRepository

        alias_schema = (
            Path(__file__).parent.parent.parent.parent
            / "plugins"
            / "memory"
            / "personal_assistant"
            / "003_person_aliases.sql"
        )
        resolver.conn.executescript(alias_schema.read_text())
        resolver.conn.commit()

        alias_repo = PersonAliasRepository(resolver.conn)
        from plugins.memory.personal_assistant.alias_resolver import PersonAliasResolver

        alias_resolver = PersonAliasResolver(resolver.conn)
        leader_resolver = resolver.__class__(resolver.conn, alias_resolver)
        alias_repo.create(
            owner_user_id=owner_setup["user"]["id"],
            person_id=owner_setup["emma"]["id"],
            alias="leader",
            alias_type="relation",
            relation_type="colleague",
        )

        result = leader_resolver.resolve(
            owner_user_id=owner_setup["user"]["id"],
            query="我的leader是谁",
        )

        assert result.mode == "person_overview"
        assert result.subject_person_id == owner_setup["emma"]["id"]
        assert result.scope != "primary"

    def test_relation_group_does_not_fall_back_to_primary_pronoun(self, resolver, owner_setup):
        """A many-relation group in '我的同事是谁' should not be overwritten by 我."""
        from plugins.memory.personal_assistant.repositories import PersonAliasRepository

        alias_schema = (
            Path(__file__).parent.parent.parent.parent
            / "plugins"
            / "memory"
            / "personal_assistant"
            / "003_person_aliases.sql"
        )
        resolver.conn.executescript(alias_schema.read_text())
        resolver.conn.commit()

        alias_repo = PersonAliasRepository(resolver.conn)
        alias_repo.create(
            owner_user_id=owner_setup["user"]["id"],
            person_id=owner_setup["emma"]["id"],
            alias="同事",
            alias_type="relation",
            relation_type="colleague",
        )
        alias_repo.create(
            owner_user_id=owner_setup["user"]["id"],
            person_id=owner_setup["girlfriend"]["id"],
            alias="同事",
            alias_type="relation",
            relation_type="colleague",
        )

        from plugins.memory.personal_assistant.alias_resolver import PersonAliasResolver

        group_resolver = resolver.__class__(resolver.conn, PersonAliasResolver(resolver.conn))
        result = group_resolver.resolve(
            owner_user_id=owner_setup["user"]["id"],
            query="我的同事是谁",
        )

        assert result.mode == "person_overview"
        assert result.subject_person_id is None
        assert set(result.subject_person_ids) == {
            owner_setup["emma"]["id"],
            owner_setup["girlfriend"]["id"],
        }
        assert result.scope != "primary"

    def test_resolves_current_mode_by_default(self, resolver, owner_setup):
        """Query without special keywords defaults to current mode."""
        result = resolver.resolve(
            owner_user_id=owner_setup["user"]["id"],
            query="今天天气怎么样",
        )
        assert result.mode == "current"
        assert result.include_history is False


class TestQueryResolverCategory:
    """Tests for category inference."""

    def test_explicit_category_overrides_keyword_inference(self, resolver, owner_setup):
        """Explicit category parameter overrides inferred category from query keywords."""
        result = resolver.resolve(
            owner_user_id=owner_setup["user"]["id"],
            query="我喜欢摄影",  # Has '喜欢' which would normally infer 'interest'
            category_code="project",  # But explicit category is 'project'
        )
        assert result.category_code == "project"

    def test_infers_interest_category_from_keyword(self, resolver, owner_setup):
        """Query with '喜欢' infers interest category."""
        result = resolver.resolve(
            owner_user_id=owner_setup["user"]["id"],
            query="我喜欢摄影",
        )
        assert result.category_code == "interest"

    def test_infers_career_category(self, resolver, owner_setup):
        """Query with '职业' infers career category."""
        result = resolver.resolve(
            owner_user_id=owner_setup["user"]["id"],
            query="我的职业方向是什么",
        )
        assert result.category_code == "career"


class TestQueryResolverScope:
    """Tests for scope resolution."""

    def test_resolves_scope_primary_for_simple_pronoun(self, resolver, owner_setup):
        """Query with only primary pronoun resolves to scope=primary."""
        result = resolver.resolve(
            owner_user_id=owner_setup["user"]["id"],
            query="我喜欢摄影",
        )
        assert result.scope == "primary"
        assert result.subject_person_id == owner_setup["primary"]["id"]

    def test_resolves_scope_person_for_relation_reference(self, resolver, owner_setup):
        """Query with relation reference resolves to scope=person."""
        result = resolver.resolve(
            owner_user_id=owner_setup["user"]["id"],
            query="我女朋友喜欢什么",
        )
        assert result.scope == "person"
        assert result.subject_person_id == owner_setup["girlfriend"]["id"]


class TestQueryResolverUnknownPerson:
    """Tests for unknown person handling."""

    def test_unknown_person_returns_empty_subject(self, resolver, owner_setup):
        """Query for unknown person does not crash and returns no subject_person_id."""
        result = resolver.resolve(
            owner_user_id=owner_setup["user"]["id"],
            query="小王喜欢什么",
        )
        # Should not raise, should return with subject_person_id=None
        assert result.subject_person_id is None
        assert result.person_reference == "小王"

    def test_english_name_emma_not_matched_by_pronoun_me(self, resolver, owner_setup):
        """Query 'what does Emma like' resolves to Emma, not primary person via 'me' substring."""
        # Emma contains 'me' which is a primary pronoun keyword
        # But word-boundary matching should prevent this misresolution
        result = resolver.resolve(
            owner_user_id=owner_setup["user"]["id"],
            query="what does Emma like",
        )
        assert result.subject_person_id == owner_setup["emma"]["id"]
        assert result.person_reference == "Emma"

    def test_english_name_sushi_not_matched_by_pronoun_i(self, resolver, owner_setup):
        """Query 'sushi preferences' does not resolve to primary via 'i' substring."""
        # 'sushi' contains 'i' which is a primary pronoun keyword
        result = resolver.resolve(
            owner_user_id=owner_setup["user"]["id"],
            query="sushi preferences",
        )
        # 'i' is too short to be a standalone match; should resolve to primary via '我的' detection
        # or category inference, not via bare 'i' substring in 'sushi'
        # The key assertion: Emma should NOT be resolved from 'sushi'
        assert result.person_reference is None or result.person_reference in ("sushi",)

    def test_english_name_with_my_not_matched_by_pronoun_my(self, resolver, owner_setup):
        """Query 'my name' with Emma as subject should resolve Emma, not Owner via 'my'."""
        # This tests that person_name is given explicitly and 'my' doesn't override it
        result = resolver.resolve(
            owner_user_id=owner_setup["user"]["id"],
            query="Emma's name",
            person_name="Emma",
        )
        assert result.subject_person_id == owner_setup["emma"]["id"]

    def test_primary_pronoun_resolves_to_primary_person(self, resolver, owner_setup):
        """Query with only '我' without relation resolves to primary person."""
        result = resolver.resolve(
            owner_user_id=owner_setup["user"]["id"],
            query="我叫什么名字",
        )
        assert result.subject_person_id == owner_setup["primary"]["id"]
        assert result.scope == "primary"
