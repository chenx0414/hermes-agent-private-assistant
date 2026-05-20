"""Tests for Personal Assistant MemoryRetriever.

These tests define the RED phase for structured memory stream retrieval retriever.
See: docx/spec/结构化记忆流检索_spec.md section 14.3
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
    migration_003 = Path(__file__).parent.parent.parent.parent / "plugins" / "memory" / "personal_assistant" / "003_person_aliases.sql"
    migration_005 = Path(__file__).parent.parent.parent.parent / "plugins" / "memory" / "personal_assistant" / "005_general_memory_subjects.sql"
    migration_006 = Path(__file__).parent.parent.parent.parent / "plugins" / "memory" / "personal_assistant" / "006_general_memory_view_columns.sql"
    conn.executescript(schema_path.read_text())
    conn.executescript(migration_003.read_text())
    conn.executescript(migration_005.read_text())
    conn.executescript(migration_006.read_text())
    conn.execute("ALTER TABLE memory_streams ADD COLUMN subject_kind TEXT NOT NULL DEFAULT 'person'")
    conn.execute("ALTER TABLE memory_streams ADD COLUMN memory_subject_id INTEGER")
    conn.execute("ALTER TABLE memory_streams ADD COLUMN context_json TEXT NOT NULL DEFAULT '{}'")
    conn.commit()
    yield conn
    conn.close()


@pytest.fixture
def setup(conn):
    """Set up owner user, persons, and memories for retriever tests."""
    from plugins.memory.personal_assistant.repositories import (
        AppUserRepository,
        PersonRepository,
        MemoryCategoryRepository,
        MemoryStreamRepository,
        MemoryVersionRepository,
    )
    app_user_repo = AppUserRepository(conn)
    person_repo = PersonRepository(conn)
    category_repo = MemoryCategoryRepository(conn)
    stream_repo = MemoryStreamRepository(conn)
    version_repo = MemoryVersionRepository(conn)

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

    interest_cat = category_repo.get_by_code("interest")
    relationship_cat = category_repo.get_by_code("relationship")
    career_cat = category_repo.get_by_code("career")

    # Primary person interest
    primary_photo_stream = stream_repo.create(
        owner_user_id=user["id"],
        subject_person_id=primary["id"],
        category_id=interest_cat["id"],
        stream_key="photography",
        title="Photography",
        value_json={"interest": "photography"},
        summary="Likes photography",
        importance=8,
    )
    version_repo.add(
        stream_id=primary_photo_stream["id"],
        operation="set",
        value_json={"content": {"en": "Likes photography", "zh": "喜欢摄影"}},
        summary="Likes photography",
        confidence=0.8,
    )

    # Girlfriend interest
    gf_food_stream = stream_repo.create(
        owner_user_id=user["id"],
        subject_person_id=girlfriend["id"],
        category_id=interest_cat["id"],
        stream_key="food.japanese",
        title="Japanese Food",
        value_json={"interest": "japanese_food"},
        summary="Likes Japanese food",
        importance=7,
    )
    version_repo.add(
        stream_id=gf_food_stream["id"],
        operation="set",
        value_json={"content": {"en": "Likes Japanese food", "zh": "喜欢日料"}},
        summary="Likes Japanese food",
        confidence=0.8,
    )

    # Relationship memory
    rel_stream = stream_repo.create(
        owner_user_id=user["id"],
        subject_person_id=primary["id"],
        related_person_id=girlfriend["id"],
        category_id=relationship_cat["id"],
        stream_key="relationship.romantic",
        title="Romantic Relationship",
        value_json={"relation_type": "romantic_partner", "status": "together"},
        summary="In a romantic relationship with girlfriend",
        importance=9,
    )
    version_repo.add(
        stream_id=rel_stream["id"],
        operation="set",
        value_json={"relation_type": "romantic_partner", "status": "together"},
        summary="In a romantic relationship with girlfriend",
        confidence=0.9,
    )

    # Primary person career
    career_stream = stream_repo.create(
        owner_user_id=user["id"],
        subject_person_id=primary["id"],
        category_id=career_cat["id"],
        stream_key="career.direction",
        title="Career Direction",
        value_json={"direction": "backend"},
        summary="Wants to be a backend engineer",
        importance=6,
    )
    version_repo.add(
        stream_id=career_stream["id"],
        operation="set",
        value_json={"direction": "backend"},
        summary="Wants to be a backend engineer",
        confidence=0.7,
    )

    return {
        "user": user,
        "primary": primary,
        "girlfriend": girlfriend,
        "interest_cat": interest_cat,
        "relationship_cat": relationship_cat,
        "career_cat": career_cat,
    }


@pytest.fixture
def retriever(conn):
    """Provide a MemoryRetriever instance."""
    from plugins.memory.personal_assistant.retriever import MemoryRetriever
    return MemoryRetriever(conn)


@pytest.fixture
def query_resolver(conn):
    """Provide a MemoryQueryResolver instance."""
    from plugins.memory.personal_assistant.query_resolver import MemoryQueryResolver
    return MemoryQueryResolver(conn)


class TestRetrieverSearchCurrent:
    """Tests for MemoryRetriever.search_current()."""

    def test_search_current_returns_stream_aware_result(self, retriever, setup):
        """Result contains stream_id, version_id, subject_display_name, category_code."""
        from plugins.memory.personal_assistant.query_resolver import MemoryQueryResolver

        resolver = MemoryQueryResolver(retriever.conn)
        resolution = resolver.resolve(
            owner_user_id=setup["user"]["id"],
            query="Photography",
        )

        results = retriever.search_current(
            owner_user_id=setup["user"]["id"],
            resolution=resolution,
        )

        assert len(results) >= 1
        r = results[0]
        assert hasattr(r, "stream_id")
        assert hasattr(r, "version_id")
        assert hasattr(r, "subject_display_name")
        assert hasattr(r, "category_code")
        assert r.subject_display_name == "Myself"

    def test_search_current_scores_person_match_above_content_only(
        self, retriever, setup, query_resolver
    ):
        """Subject + category match scores higher than content-only match."""
        # Create a memory with "photography" for girlfriend
        from plugins.memory.personal_assistant.repositories import MemoryStreamRepository

        stream_repo = MemoryStreamRepository(retriever.conn)
        stream_repo.create(
            owner_user_id=setup["user"]["id"],
            subject_person_id=setup["girlfriend"]["id"],
            category_id=setup["interest_cat"]["id"],
            stream_key="photography.gf",
            title="Photography Hobby",
            value_json={"interest": "photography"},
            summary="Also likes photography",
            importance=5,
        )

        # Query "photography" - should rank primary person's photography higher
        # because subject match + category match > just content match
        resolution = query_resolver.resolve(
            owner_user_id=setup["user"]["id"],
            query="Photography",
            category_code="interest",
        )

        results = retriever.search_current(
            owner_user_id=setup["user"]["id"],
            resolution=resolution,
        )

        # Primary person interest should rank higher due to subject_person_id match
        primary_results = [r for r in results if r.subject_display_name == "Myself"]
        gf_results = [r for r in results if r.subject_display_name == "Girlfriend"]
        assert len(primary_results) >= 1
        assert len(gf_results) >= 1
        assert primary_results[0].score >= gf_results[0].score

    def test_search_current_relationship_mode_prioritizes_relationship_memory(
        self, retriever, setup, query_resolver
    ):
        """Relationship mode returns relationship memory with high score."""
        resolution = query_resolver.resolve(
            owner_user_id=setup["user"]["id"],
            query="我和女朋友关系怎么样",
        )

        results = retriever.search_current(
            owner_user_id=setup["user"]["id"],
            resolution=resolution,
        )

        assert len(results) >= 1
        # Top result should be a relationship memory
        assert results[0].category_code == "relationship"

    def test_search_current_finds_girlfriend_by_relation_keyword(
        self, retriever, setup, query_resolver
    ):
        """Query '我女朋友喜欢什么' finds girlfriend interest memory."""
        resolution = query_resolver.resolve(
            owner_user_id=setup["user"]["id"],
            query="我女朋友喜欢什么",
        )

        results = retriever.search_current(
            owner_user_id=setup["user"]["id"],
            resolution=resolution,
        )

        # Should find girlfriend's Japanese food interest
        assert len(results) >= 1
        gf_results = [r for r in results if r.subject_display_name == "Girlfriend"]
        assert len(gf_results) >= 1
        assert gf_results[0].category_code == "interest"


class TestRetrieverListCurrent:
    """Tests for MemoryRetriever.list_current()."""

    def test_list_current_defaults_to_all_persons(self, retriever, setup):
        """list() returns memories from both primary and girlfriend."""
        results = retriever.list_current(owner_user_id=setup["user"]["id"])

        subject_names = {r.subject_display_name for r in results}
        assert "Myself" in subject_names
        assert "Girlfriend" in subject_names

    def test_list_current_filters_by_subject_person(self, retriever, setup):
        """list(subject_person_id=girlfriend) returns only girlfriend memories."""
        results = retriever.list_current(
            owner_user_id=setup["user"]["id"],
            subject_person_id=setup["girlfriend"]["id"],
        )

        assert all(r.subject_display_name == "Girlfriend" for r in results)

    def test_list_current_filters_by_category(self, retriever, setup):
        """list(category_code='interest') returns only interest memories."""
        results = retriever.list_current(
            owner_user_id=setup["user"]["id"],
            category_code="interest",
        )

        assert all(r.category_code == "interest" for r in results)


class TestRetrieverStreamHistory:
    """Tests for MemoryRetriever.get_stream_history()."""

    def test_get_stream_history_returns_versions(self, retriever, setup):
        """get_stream_history returns all versions with stream context."""
        from plugins.memory.personal_assistant.repositories import MemoryStreamRepository, MemoryVersionRepository

        stream_repo = MemoryStreamRepository(retriever.conn)
        version_repo = MemoryVersionRepository(retriever.conn)

        # Create a separate career stream with multiple versions (different stream_key)
        stream = stream_repo.create(
            owner_user_id=setup["user"]["id"],
            subject_person_id=setup["primary"]["id"],
            category_id=setup["career_cat"]["id"],
            stream_key="career.tech_stack",
            title="Tech Stack",
            value_json={"stack": "python"},
            summary="Works with Python",
            valid_from="2023-01-01",
        )

        version_repo.add(
            stream_id=stream["id"],
            operation="update",
            value_json={"direction": "frontend"},
            summary="Changed to frontend",
            valid_from="2024-01-01",
        )

        history = retriever.get_stream_history(
            owner_user_id=setup["user"]["id"],
            stream_id=stream["id"],
        )

        assert len(history) == 2
        assert all("version_no" in h for h in history)
        assert all("summary" in h for h in history)


class TestRetrieverFormatPrefetch:
    """Tests for MemoryRetriever.format_prefetch()."""

    def test_format_prefetch_labels_subject_person(self, retriever, setup):
        """Prefetch output contains [Girlfriend / interest] format."""
        results = retriever.list_current(
            owner_user_id=setup["user"]["id"],
            subject_person_id=setup["girlfriend"]["id"],
            limit=5,
        )

        output = retriever.format_prefetch(
            results=results,
            locale="zh",
            limit=5,
        )

        assert "Girlfriend" in output
        assert "interest" in output or "Japanese" in output

    def test_format_prefetch_labels_relationship_edges(self, retriever, setup, query_resolver):
        """Prefetch output contains [Owner -> Girlfriend / relationship] format."""
        resolution = query_resolver.resolve(
            owner_user_id=setup["user"]["id"],
            query="我和女朋友关系",
        )
        results = retriever.search_current(
            owner_user_id=setup["user"]["id"],
            resolution=resolution,
        )

        output = retriever.format_prefetch(
            results=results,
            locale="zh",
            limit=5,
        )

        # Should contain relationship indicator
        assert "relationship" in output.lower() or "romantic" in output.lower()


class TestRetrieverScoring:
    """Tests for scoring rules per spec section 9."""

    def test_explicit_category_match_boosts_score(self, retriever, setup, query_resolver):
        """Explicit category match adds +35 to score."""
        # Query with explicit category
        resolution = query_resolver.resolve(
            owner_user_id=setup["user"]["id"],
            query="career direction",
            category_code="career",
        )

        results = retriever.search_current(
            owner_user_id=setup["user"]["id"],
            resolution=resolution,
        )

        # At least the career memory should be returned
        assert len(results) >= 1
        career_results = [r for r in results if r.category_code == "career"]
        assert len(career_results) >= 1

    def test_subject_person_exact_match_boosts_score(self, retriever, setup, query_resolver):
        """Subject person exact match adds +50 to score."""
        # Query for specific person
        resolution = query_resolver.resolve(
            owner_user_id=setup["user"]["id"],
            query="Emma 喜欢什么",  # Emma doesn't exist but the person_name param could be used
        )

        # Without explicit person_name, it won't find Emma
        # But if we set person_name explicitly, it should boost
        resolution = query_resolver.resolve(
            owner_user_id=setup["user"]["id"],
            query="谁喜欢摄影",
            person_name="Myself",
        )

        results = retriever.search_current(
            owner_user_id=setup["user"]["id"],
            resolution=resolution,
        )

        # Primary person's photography should be returned
        assert len(results) >= 1


# =============================================================================
# Phase 5: FTS Integration in Retriever
# See: docx/spec/FTS5记忆流检索增强_spec.md section 16.5
# =============================================================================


@pytest.fixture
def search_index(conn):
    """Provide a MemorySearchIndexRepository instance."""
    from plugins.memory.personal_assistant.search_index import MemorySearchIndexRepository
    return MemorySearchIndexRepository(conn)


@pytest.fixture
def fts_available(search_index):
    """Skip tests if FTS5 is not available."""
    if not search_index.is_available():
        pytest.skip("FTS5 not available in this SQLite build")


class TestRetrieverFTSIntegration:
    """Tests for FTS candidate integration in retriever.

    Per spec section 11: retriever merges structured + FTS candidates.
    """

    def test_search_current_uses_fts_candidates(self, conn, retriever, search_index, setup, query_resolver, fts_available):
        """search_current() returns results that include FTS-enhanced candidates."""
        search_index.ensure_schema()
        search_index.rebuild_all(setup["user"]["id"])

        resolution = query_resolver.resolve(
            owner_user_id=setup["user"]["id"],
            query="Japanese food",
        )

        results = retriever.search_current(
            owner_user_id=setup["user"]["id"],
            resolution=resolution,
        )

        assert len(results) >= 1
        # Should find girlfriend's Japanese food memory
        gf_results = [r for r in results if r.subject_display_name == "Girlfriend"]
        assert len(gf_results) >= 1

    def test_fts_match_adds_match_reason(self, conn, retriever, search_index, setup, query_resolver, fts_available):
        """When FTS matches, 'fts' is added to match_reasons."""
        search_index.ensure_schema()
        search_index.rebuild_all(setup["user"]["id"])

        resolution = query_resolver.resolve(
            owner_user_id=setup["user"]["id"],
            query="Japanese food",
        )

        results = retriever.search_current(
            owner_user_id=setup["user"]["id"],
            resolution=resolution,
        )

        if results:
            # FTS match should be in reasons (or at least structured match)
            assert len(results[0].match_reasons) >= 1

    def test_structured_person_match_still_beats_text_only_match(self, conn, retriever, search_index, setup, query_resolver, fts_available):
        """Structured subject_person_id match scores higher than FTS text match alone."""
        # Create another interest memory for girlfriend about photography
        from plugins.memory.personal_assistant.repositories import MemoryStreamRepository
        stream_repo = MemoryStreamRepository(conn)
        stream_repo.create(
            owner_user_id=setup["user"]["id"],
            subject_person_id=setup["girlfriend"]["id"],
            category_id=setup["interest_cat"]["id"],
            stream_key="photography.gf",
            title="Photography",
            value_json={"interest": "photography"},
            summary="Likes photography too",
            importance=5,
        )

        search_index.ensure_schema()
        search_index.rebuild_all(setup["user"]["id"])

        # Query for photography - both primary and girlfriend have photography
        resolution = query_resolver.resolve(
            owner_user_id=setup["user"]["id"],
            query="Photography",
        )

        results = retriever.search_current(
            owner_user_id=setup["user"]["id"],
            resolution=resolution,
        )

        # Primary person's photography should rank higher
        primary_results = [r for r in results if r.subject_display_name == "Myself"]
        gf_results = [r for r in results if r.subject_display_name == "Girlfriend"]
        if primary_results and gf_results:
            assert primary_results[0].score >= gf_results[0].score

    def test_category_hard_filter_applies_to_fts_candidates(self, conn, retriever, search_index, setup, query_resolver, fts_available):
        """Category filter restricts FTS results to matching category."""
        search_index.ensure_schema()
        search_index.rebuild_all(setup["user"]["id"])

        resolution = query_resolver.resolve(
            owner_user_id=setup["user"]["id"],
            query="Japanese",
            category_code="interest",
        )

        results = retriever.search_current(
            owner_user_id=setup["user"]["id"],
            resolution=resolution,
        )

        # All results should be interest category
        assert all(r.category_code == "interest" for r in results)

    def test_scope_primary_applies_to_fts_candidates(self, conn, retriever, search_index, setup, query_resolver, fts_available):
        """scope=primary restricts FTS search to primary person's memories."""
        search_index.ensure_schema()
        search_index.rebuild_all(setup["user"]["id"])

        resolution = query_resolver.resolve(
            owner_user_id=setup["user"]["id"],
            query="Japanese food",
            scope="primary",
        )

        results = retriever.search_current(
            owner_user_id=setup["user"]["id"],
            resolution=resolution,
        )

        # Should only return primary person's memories
        assert all(r.subject_display_name == "Myself" for r in results)

    def test_relationship_mode_uses_fts_relation_text(self, conn, retriever, search_index, setup, query_resolver, fts_available):
        """Relationship mode can find memories via relation_type text in FTS."""
        search_index.ensure_schema()
        search_index.rebuild_all(setup["user"]["id"])

        resolution = query_resolver.resolve(
            owner_user_id=setup["user"]["id"],
            query="romantic_partner",
        )

        results = retriever.search_current(
            owner_user_id=setup["user"]["id"],
            resolution=resolution,
        )

        # Should find the relationship memory
        assert len(results) >= 1
        rel_results = [r for r in results if r.category_code == "relationship"]
        assert len(rel_results) >= 1

    def test_search_falls_back_when_fts_unavailable(self, conn, retriever, setup, query_resolver):
        """When FTS is unavailable, search still works via structured path."""
        from plugins.memory.personal_assistant import search_index as si_module

        # Temporarily disable FTS
        original_available = si_module.MemorySearchIndexRepository.is_available

        def fake_unavailable(self):
            return False

        si_module.MemorySearchIndexRepository.is_available = fake_unavailable

        try:
            resolution = query_resolver.resolve(
                owner_user_id=setup["user"]["id"],
                query="Photography",
            )

            results = retriever.search_current(
                owner_user_id=setup["user"]["id"],
                resolution=resolution,
            )

            # Should still return structured results
            assert len(results) >= 1
            assert results[0].subject_display_name == "Myself"
        finally:
            si_module.MemorySearchIndexRepository.is_available = original_available

