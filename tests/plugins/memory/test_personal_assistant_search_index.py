"""Tests for Personal Assistant MemorySearchIndexRepository.

Phase 1: FTS5 schema and availability.
See: docx/spec/FTS5记忆流检索增强_spec.md section 16.1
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
    migration_003 = (
        Path(__file__).parent.parent.parent.parent
        / "plugins"
        / "memory"
        / "personal_assistant"
        / "003_person_aliases.sql"
    )
    migration_005 = (
        Path(__file__).parent.parent.parent.parent
        / "plugins"
        / "memory"
        / "personal_assistant"
        / "005_general_memory_subjects.sql"
    )
    migration_006 = (
        Path(__file__).parent.parent.parent.parent
        / "plugins"
        / "memory"
        / "personal_assistant"
        / "006_general_memory_view_columns.sql"
    )
    conn.executescript(schema_path.read_text())
    conn.executescript(migration_003.read_text())
    conn.executescript(migration_005.read_text())
    conn.executescript(migration_006.read_text())
    # Add new columns to memory_streams table
    conn.execute("ALTER TABLE memory_streams ADD COLUMN subject_kind TEXT NOT NULL DEFAULT 'person'")
    conn.execute("ALTER TABLE memory_streams ADD COLUMN memory_subject_id INTEGER")
    conn.execute("ALTER TABLE memory_streams ADD COLUMN context_json TEXT NOT NULL DEFAULT '{}'")
    conn.commit()
    yield conn
    conn.close()


@pytest.fixture
def search_index(conn):
    """Provide a MemorySearchIndexRepository instance."""
    from plugins.memory.personal_assistant.search_index import MemorySearchIndexRepository

    repo = MemorySearchIndexRepository(conn)
    yield repo


class TestFTS5Availability:
    """Tests for FTS5 availability detection."""

    def test_fts5_available_probe_returns_bool(self, conn, search_index):
        """FTS5 availability probe returns True or False (not raises)."""
        result = search_index.is_available()
        assert isinstance(result, bool)

    def test_fts5_available_probe_consistent(self, conn, search_index):
        """Calling is_available() multiple times returns the same result."""
        first = search_index.is_available()
        second = search_index.is_available()
        assert first == second


class TestFTS5Schema:
    """Tests for FTS5 schema creation."""

    def test_ensure_schema_creates_memory_search_fts(self, conn, search_index):
        """ensure_schema() creates memory_search_fts virtual table."""
        available = search_index.is_available()
        if not available:
            pytest.skip("FTS5 not available in this SQLite build")

        ok = search_index.ensure_schema()
        assert ok is True

        # Verify the table exists
        cursor = conn.execute(
            "SELECT name FROM sqlite_master WHERE type='table' AND name='memory_search_fts'"
        )
        row = cursor.fetchone()
        assert row is not None
        assert row[0] == "memory_search_fts"

    def test_ensure_schema_is_idempotent(self, conn, search_index):
        """Calling ensure_schema() twice does not raise."""
        available = search_index.is_available()
        if not available:
            pytest.skip("FTS5 not available in this SQLite build")

        ok1 = search_index.ensure_schema()
        assert ok1 is True

        ok2 = search_index.ensure_schema()
        assert ok2 is True

    def test_fts5_table_has_correct_columns(self, conn, search_index):
        """memory_search_fts has all required indexed and filter columns."""
        available = search_index.is_available()
        if not available:
            pytest.skip("FTS5 not available in this SQLite build")

        search_index.ensure_schema()

        cursor = conn.execute("PRAGMA table_info(memory_search_fts)")
        columns = {row[1] for row in cursor.fetchall()}

        # Indexed text columns
        assert "title" in columns
        assert "summary" in columns
        assert "content_text" in columns
        assert "tags_text" in columns
        assert "person_text" in columns
        assert "relation_text" in columns
        assert "category_text" in columns
        assert "cjk_text" in columns

        # Structural filter columns (UNINDEXED)
        assert "stream_id" in columns
        assert "version_id" in columns
        assert "owner_user_id" in columns
        assert "subject_person_id" in columns
        assert "related_person_id" in columns
        assert "category_code" in columns
        assert "recorded_at" in columns
        assert "valid_from" in columns


class TestProviderIntegration:
    """Tests for provider initialization when FTS5 is unavailable."""

    def test_provider_initializes_when_fts5_unavailable(self):
        """PersonalAssistantProvider does not crash when FTS5 is unavailable."""
        import tempfile
        from plugins.memory.personal_assistant.provider import PersonalAssistantProvider
        from plugins.memory.personal_assistant import search_index as si_module

        # Force FTS5 unavailability by patching is_available before provider init
        original_available = si_module.MemorySearchIndexRepository.is_available

        def fake_available(self):
            return False

        si_module.MemorySearchIndexRepository.is_available = fake_available

        try:
            with tempfile.TemporaryDirectory() as tmpdir:
                provider = PersonalAssistantProvider(storage_path=tmpdir + "/test.db")
                provider.initialize(session_id="test-session")
                # Provider should initialize without raising even if FTS5 is unavailable
                assert provider is not None
        finally:
            si_module.MemorySearchIndexRepository.is_available = original_available


# =============================================================================
# Phase 2: Document Building and Rebuild
# =============================================================================


@pytest.fixture
def owner_setup(conn):
    """Set up owner user, persons, and a memory for Phase 2 tests."""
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
    emma = person_repo.create(
        owner_user_id=user["id"],
        display_name="Emma",
        nickname="em",
        is_primary=False,
    )

    interest_cat = category_repo.get_by_code("interest")
    stream_repo.create(
        owner_user_id=user["id"],
        subject_person_id=emma["id"],
        category_id=interest_cat["id"],
        stream_key="interest.japanese_food",
        title="Emma likes Japanese food",
        value_json={
            "content": {"en": "Likes Japanese food", "zh": "喜欢日料"},
            "tags": ["food", "japanese"],
        },
        summary="Emma likes Japanese food",
    )

    return {"user": user, "primary": primary, "emma": emma}


@pytest.fixture
def search_index_with_schema(conn, search_index):
    """MemorySearchIndexRepository with schema ensured."""
    if search_index.is_available():
        search_index.ensure_schema()
    yield search_index


class TestDocumentBuilding:
    """Tests for FTS document building from memory rows."""

    def test_build_document_extracts_content_en_and_zh(self, conn, search_index_with_schema, owner_setup):
        """Content en and zh fields are both extracted into content_text."""
        available = search_index_with_schema.is_available()
        if not available:
            pytest.skip("FTS5 not available")

        from plugins.memory.personal_assistant.repositories import MemoryStreamRepository

        stream_repo = MemoryStreamRepository(conn)
        streams = stream_repo.get_current_memories_for_owner(
            owner_setup["user"]["id"], limit=10
        )
        assert len(streams) > 0

        doc = search_index_with_schema._build_index_document(streams[0])

        # content_text should contain both English and Chinese content
        content = doc.get("content_text", "")
        assert "Japanese food" in content or "Likes Japanese food" in content
        assert "日料" in content

    def test_build_document_extracts_tags(self, conn, search_index_with_schema, owner_setup):
        """Tags list is extracted into tags_text."""
        available = search_index_with_schema.is_available()
        if not available:
            pytest.skip("FTS5 not available")

        from plugins.memory.personal_assistant.repositories import MemoryStreamRepository

        stream_repo = MemoryStreamRepository(conn)
        streams = stream_repo.get_current_memories_for_owner(
            owner_setup["user"]["id"], limit=10
        )
        assert len(streams) > 0

        doc = search_index_with_schema._build_index_document(streams[0])

        tags_text = doc.get("tags_text", "")
        assert "food" in tags_text
        assert "japanese" in tags_text

    def test_build_document_extracts_relation_type(self, conn, search_index, owner_setup):
        """Relationship memory relation_type is extracted into relation_text."""
        available = search_index.is_available()
        if not available:
            pytest.skip("FTS5 not available")

        search_index.ensure_schema()

        # Create a relationship memory
        from plugins.memory.personal_assistant.repositories import (
            MemoryCategoryRepository,
            MemoryStreamRepository,
        )

        category_repo = MemoryCategoryRepository(conn)
        stream_repo = MemoryStreamRepository(conn)
        rel_cat = category_repo.get_by_code("relationship")
        stream_repo.create(
            owner_user_id=owner_setup["user"]["id"],
            subject_person_id=owner_setup["primary"]["id"],
            related_person_id=owner_setup["emma"]["id"],
            category_id=rel_cat["id"],
            stream_key="relationship.romantic",
            title="Relationship with Emma",
            value_json={"relation_type": "romantic_partner", "status": "together"},
            summary="In a romantic relationship with Emma",
        )

        streams = stream_repo.get_current_memories_for_owner(
            owner_setup["user"]["id"],
            category_code="relationship",
            limit=10,
        )
        assert len(streams) > 0

        doc = search_index._build_index_document(streams[0])

        relation_text = doc.get("relation_text", "")
        assert "romantic_partner" in relation_text

    def test_build_cjk_ngrams_contains_short_terms(self, conn, search_index_with_schema, owner_setup):
        """CJK n-grams are generated so short terms like 日料 are searchable."""
        available = search_index_with_schema.is_available()
        if not available:
            pytest.skip("FTS5 not available")

        from plugins.memory.personal_assistant.repositories import MemoryStreamRepository

        stream_repo = MemoryStreamRepository(conn)
        streams = stream_repo.get_current_memories_for_owner(
            owner_setup["user"]["id"], limit=10
        )
        assert len(streams) > 0

        doc = search_index_with_schema._build_index_document(streams[0])

        cjk_text = doc.get("cjk_text", "")
        # Should contain the short term 日料 (from 日料 itself)
        assert "日料" in cjk_text


class TestUpsertDelete:
    """Tests for upsert/delete synchronization with FTS index."""

    def test_upsert_current_stream_inserts_current_version(self, conn, search_index, owner_setup):
        """upsert_current_stream() inserts the current version into FTS."""
        available = search_index.is_available()
        if not available:
            pytest.skip("FTS5 not available")

        search_index.ensure_schema()

        # Get stream_id from the memory created in owner_setup
        from plugins.memory.personal_assistant.repositories import MemoryStreamRepository
        stream_repo = MemoryStreamRepository(conn)
        streams = stream_repo.get_current_memories_for_owner(
            owner_setup["user"]["id"], limit=10
        )
        assert len(streams) > 0
        stream_id = streams[0]["stream_id"]

        ok = search_index.upsert_current_stream(stream_id)
        assert ok is True

        cursor = conn.execute(
            "SELECT COUNT(*) FROM memory_search_fts WHERE stream_id = ?",
            (stream_id,),
        )
        count = cursor.fetchone()[0]
        assert count == 1

    def test_upsert_current_stream_replaces_old_version(self, conn, search_index, owner_setup):
        """upsert_current_stream() replaces any existing FTS row for the same stream."""
        available = search_index.is_available()
        if not available:
            pytest.skip("FTS5 not available")

        search_index.ensure_schema()

        from plugins.memory.personal_assistant.repositories import MemoryStreamRepository
        stream_repo = MemoryStreamRepository(conn)
        streams = stream_repo.get_current_memories_for_owner(
            owner_setup["user"]["id"], limit=10
        )
        assert len(streams) > 0
        stream_id = streams[0]["stream_id"]

        # Insert once
        search_index.upsert_current_stream(stream_id)

        # Insert again - should replace (still 1 row)
        search_index.upsert_current_stream(stream_id)

        cursor = conn.execute(
            "SELECT COUNT(*) FROM memory_search_fts WHERE stream_id = ?",
            (stream_id,),
        )
        count = cursor.fetchone()[0]
        assert count == 1

    def test_delete_stream_removes_fts_rows(self, conn, search_index, owner_setup):
        """delete_stream() removes all FTS rows for a stream."""
        available = search_index.is_available()
        if not available:
            pytest.skip("FTS5 not available")

        search_index.ensure_schema()

        from plugins.memory.personal_assistant.repositories import MemoryStreamRepository
        stream_repo = MemoryStreamRepository(conn)
        streams = stream_repo.get_current_memories_for_owner(
            owner_setup["user"]["id"], limit=10
        )
        assert len(streams) > 0
        stream_id = streams[0]["stream_id"]

        search_index.upsert_current_stream(stream_id)

        search_index.delete_stream(stream_id)

        cursor = conn.execute(
            "SELECT COUNT(*) FROM memory_search_fts WHERE stream_id = ?",
            (stream_id,),
        )
        count = cursor.fetchone()[0]
        assert count == 0


class TestFTSSearchRegression:
    """Regression tests for FTS search issues."""

    def test_update_memory_refreshes_fts_content_not_title(self, conn, search_index, owner_setup):
        """After updating memory content, FTS should not match old title or cjk_text.

        Per spec section 11: update后旧文本不再作为 current memory 返回。
        The FTS content_text and cjk_text should reflect current version content,
        not stale stream title (which is set once at create time).
        """
        available = search_index.is_available()
        if not available:
            pytest.skip("FTS5 not available")

        search_index.ensure_schema()

        from plugins.memory.personal_assistant.repositories import (
            MemoryCategoryRepository,
            MemoryStreamRepository,
            MemoryVersionRepository,
        )

        category_repo = MemoryCategoryRepository(conn)
        stream_repo = MemoryStreamRepository(conn)
        version_repo = MemoryVersionRepository(conn)
        interest_cat = category_repo.get_by_code("interest")

        # Create stream with Chinese content "喜欢日料" in value_json
        # and stream title "Emma likes Japanese food" (does NOT contain 日料 in content)
        stream = stream_repo.create(
            owner_user_id=owner_setup["user"]["id"],
            subject_person_id=owner_setup["emma"]["id"],
            category_id=interest_cat["id"],
            stream_key="interest.japanese_food.update_test",
            title="Emma likes Japanese food",
            value_json={
                "content": {"zh": "喜欢日料"},
                "tags": ["food"],
            },
            summary="Emma likes Japanese food",
        )

        search_index.upsert_current_stream(stream["id"])

        # Verify initial FTS matches 日料
        results = search_index.search(
            owner_setup["user"]["id"],
            "日料",
        )
        assert len(results) >= 1

        # Now update: change content to 火锅 (no longer contains 日料)
        version_repo.add(
            stream_id=stream["id"],
            operation="set",
            value_json={
                "content": {"zh": "喜欢火锅"},
                "tags": ["food"],
            },
            summary="Emma likes hot pot",
            confidence=0.8,
        )

        # Re-index
        search_index.upsert_current_stream(stream["id"])

        # Search for 日料 - should NOT match since current cjk_text reflects 火锅 not 日料
        results_after = search_index.search(
            owner_setup["user"]["id"],
            "日料",
        )
        stream_ids = [r["stream_id"] for r in results_after]
        assert stream["id"] not in stream_ids, (
            "Old content n-gram should not match after update - "
            "cjk_text must reflect current version content only"
        )

    def test_cjk_query_with_ngram_match(self, conn, search_index, owner_setup):
        """Short Chinese query should match via CJK n-gram and rank specific matches higher.

        Per spec section 8.2: query's CJK n-grams should be generated
        and matched against indexed cjk_text. The specific term "日料"
        should outrank generic term "喜欢" when both appear in query.
        """
        available = search_index.is_available()
        if not available:
            pytest.skip("FTS5 not available")

        search_index.ensure_schema()

        from plugins.memory.personal_assistant.repositories import (
            MemoryCategoryRepository,
            MemoryStreamRepository,
        )

        category_repo = MemoryCategoryRepository(conn)
        stream_repo = MemoryStreamRepository(conn)
        interest_cat = category_repo.get_by_code("interest")

        # Owner: "I like photography" (generic "喜欢" but no specific content)
        owner_stream = stream_repo.create(
            owner_user_id=owner_setup["user"]["id"],
            subject_person_id=owner_setup["primary"]["id"],
            category_id=interest_cat["id"],
            stream_key="interest.photography",
            title="Photography hobby",
            value_json={
                "content": {"zh": "我喜欢摄影", "en": "I like photography"},
                "tags": [],
            },
            summary="Likes photography",
        )

        # Emma: specific content about Japanese food
        emma_stream = stream_repo.create(
            owner_user_id=owner_setup["user"]["id"],
            subject_person_id=owner_setup["emma"]["id"],
            category_id=interest_cat["id"],
            stream_key="interest.food",
            title="Food preference",
            value_json={
                "content": {"zh": "喜欢日料"},
                "tags": [],
            },
            summary="Emma likes Japanese food",
        )

        search_index.upsert_current_stream(owner_stream["id"])
        search_index.upsert_current_stream(emma_stream["id"])

        # Query with question phrase "喜欢日料吗" - Emma should rank higher than Owner
        # because "日料" is a more specific match than generic "喜欢"
        results = search_index.search(
            owner_setup["user"]["id"],
            "喜欢日料吗",
        )
        assert len(results) >= 1, (
            "CJK n-gram query should match at least one result"
        )
        # Emma's stream should appear and rank higher (lower fts_rank = more relevant)
        emma_results = [r for r in results if r["stream_id"] == emma_stream["id"]]
        owner_results = [r for r in results if r["stream_id"] == owner_stream["id"]]
        assert len(emma_results) >= 1, "Emma's stream should match '喜欢日料吗'"
        if emma_results and owner_results:
            assert results.index(emma_results[0]) < results.index(owner_results[0]), (
                "Specific match (Emma likes 日料) should rank higher than generic (我喜欢摄影)"
            )



    """Tests for FTS search API."""

    def test_search_finds_title_match(self, conn, search_index, owner_setup):
        """search() finds memory by title keyword."""
        available = search_index.is_available()
        if not available:
            pytest.skip("FTS5 not available")

        search_index.ensure_schema()
        search_index.rebuild_all(owner_setup["user"]["id"])

        results = search_index.search(
            owner_setup["user"]["id"],
            "Japanese",
        )
        assert len(results) >= 1

    def test_search_finds_content_match(self, conn, search_index, owner_setup):
        """search() finds memory by content keyword."""
        available = search_index.is_available()
        if not available:
            pytest.skip("FTS5 not available")

        search_index.ensure_schema()
        search_index.rebuild_all(owner_setup["user"]["id"])

        results = search_index.search(
            owner_setup["user"]["id"],
            "food",
        )
        assert len(results) >= 1

    def test_search_finds_tag_match(self, conn, search_index, owner_setup):
        """search() finds memory by tag keyword."""
        available = search_index.is_available()
        if not available:
            pytest.skip("FTS5 not available")

        search_index.ensure_schema()
        search_index.rebuild_all(owner_setup["user"]["id"])

        results = search_index.search(
            owner_setup["user"]["id"],
            "japanese",
        )
        assert len(results) >= 1

    def test_search_finds_person_name_match(self, conn, search_index, owner_setup):
        """search() finds memory by person name."""
        available = search_index.is_available()
        if not available:
            pytest.skip("FTS5 not available")

        search_index.ensure_schema()
        search_index.rebuild_all(owner_setup["user"]["id"])

        results = search_index.search(
            owner_setup["user"]["id"],
            "Emma",
        )
        assert len(results) >= 1

    def test_search_filters_category(self, conn, search_index, owner_setup):
        """search() filters by category_code."""
        available = search_index.is_available()
        if not available:
            pytest.skip("FTS5 not available")

        search_index.ensure_schema()
        search_index.rebuild_all(owner_setup["user"]["id"])

        results = search_index.search(
            owner_setup["user"]["id"],
            "Japanese",
            category_code="interest",
        )
        assert all(r["category_code"] == "interest" for r in results)

        # Different category should return no results
        results2 = search_index.search(
            owner_setup["user"]["id"],
            "Japanese",
            category_code="career",
        )
        assert len(results2) == 0

    def test_search_filters_subject_person(self, conn, search_index, owner_setup):
        """search() filters by subject_person_id."""
        available = search_index.is_available()
        if not available:
            pytest.skip("FTS5 not available")

        search_index.ensure_schema()
        search_index.rebuild_all(owner_setup["user"]["id"])

        results = search_index.search(
            owner_setup["user"]["id"],
            "Japanese",
            subject_person_id=owner_setup["emma"]["id"],
        )
        assert all(r["subject_person_id"] == owner_setup["emma"]["id"] for r in results)

    def test_search_escapes_fts_syntax_characters(self, conn, search_index, owner_setup):
        """search() handles FTS operators gracefully without crashing."""
        available = search_index.is_available()
        if not available:
            pytest.skip("FTS5 not available")

        search_index.ensure_schema()
        search_index.rebuild_all(owner_setup["user"]["id"])

        # Should not raise even with FTS operators in query
        results = search_index.search(
            owner_setup["user"]["id"],
            'Japanese" OR "Emma',  # Attempt to inject FTS syntax
        )
        # Should return empty or valid results, not crash
        assert isinstance(results, list)

    def test_search_returns_fts_rank(self, conn, search_index, owner_setup):
        """search() results include fts_rank field."""
        available = search_index.is_available()
        if not available:
            pytest.skip("FTS5 not available")

        search_index.ensure_schema()
        search_index.rebuild_all(owner_setup["user"]["id"])

        results = search_index.search(
            owner_setup["user"]["id"],
            "Japanese",
        )
        if results:
            assert "fts_rank" in results[0]



    """Tests for full index rebuild."""

    def test_rebuild_all_indexes_current_memories(self, conn, search_index, owner_setup):
        """rebuild_all() indexes all current memory versions."""
        available = search_index.is_available()
        if not available:
            pytest.skip("FTS5 not available")

        search_index.ensure_schema()
        count = search_index.rebuild_all(owner_setup["user"]["id"])
        assert count >= 1

        # Verify FTS rows exist
        cursor = conn.execute(
            "SELECT COUNT(*) FROM memory_search_fts WHERE owner_user_id = ?",
            (owner_setup["user"]["id"],),
        )
        fts_count = cursor.fetchone()[0]
        assert fts_count >= 1

    def test_rebuild_all_does_not_index_deleted_streams(self, conn, search_index, owner_setup):
        """rebuild_all() excludes soft-deleted streams."""
        available = search_index.is_available()
        if not available:
            pytest.skip("FTS5 not available")

        search_index.ensure_schema()

        # Create and then soft-delete a stream
        from plugins.memory.personal_assistant.repositories import (
            MemoryCategoryRepository,
            MemoryStreamRepository,
        )

        category_repo = MemoryCategoryRepository(conn)
        stream_repo = MemoryStreamRepository(conn)
        habit_cat = category_repo.get_by_code("habit")
        deleted_stream = stream_repo.create(
            owner_user_id=owner_setup["user"]["id"],
            subject_person_id=owner_setup["emma"]["id"],
            category_id=habit_cat["id"],
            stream_key="habit.smoking",
            title="Smoking habit",
            value_json={"content": {"en": " Former smoker"}},
            summary="Former smoker",
        )
        # Soft delete
        conn.execute(
            "UPDATE memory_streams SET status = 'deleted' WHERE id = ?",
            (deleted_stream["id"],),
        )
        conn.commit()

        count = search_index.rebuild_all(owner_setup["user"]["id"])

        # The deleted stream should not appear in FTS
        cursor = conn.execute(
            "SELECT COUNT(*) FROM memory_search_fts WHERE stream_id = ?",
            (deleted_stream["id"],),
        )
        fts_deleted = cursor.fetchone()[0]
        assert fts_deleted == 0
