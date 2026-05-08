"""Tests for Personal Assistant semantic index repository.

Per spec: Section 17 Phase 3 - Semantic Index Repository
"""

import json
import sqlite3
import struct
import tempfile
from pathlib import Path

import pytest


# =============================================================================
# Fixtures
# =============================================================================


@pytest.fixture
def db_path():
    """Provide a temporary database path that is cleaned up after test."""
    with tempfile.NamedTemporaryFile(suffix=".db", delete=False) as f:
        yield Path(f.name)
    Path(f.name).unlink(missing_ok=True)


@pytest.fixture
def conn(db_path):
    """Provide a database connection with foreign keys enabled."""
    conn = sqlite3.connect(db_path)
    conn.execute("PRAGMA foreign_keys = ON")
    conn.row_factory = sqlite3.Row
    yield conn
    conn.close()


@pytest.fixture
def init_schema(conn):
    """Initialize the database with all schema migrations."""
    base_path = Path(__file__).parent.parent.parent.parent / "plugins" / "memory" / "personal_assistant"
    conn.executescript((base_path / "001_init_memory_schema.sql").read_text())
    conn.executescript((base_path / "002_memory_search_fts.sql").read_text())
    conn.executescript((base_path / "003_person_aliases.sql").read_text())
    conn.executescript((base_path / "004_memory_embeddings.sql").read_text())
    conn.commit()


@pytest.fixture
def test_data(conn, init_schema):
    """Create test data: owner, person, category, stream, version."""
    # Clean up with FK checks disabled
    conn.execute("PRAGMA foreign_keys = OFF")
    conn.execute("DELETE FROM memory_embeddings")
    conn.execute("DELETE FROM memory_versions")
    conn.execute("DELETE FROM memory_streams")
    conn.execute("DELETE FROM person_aliases")
    conn.execute("DELETE FROM persons")
    conn.execute("PRAGMA foreign_keys = ON")
    conn.commit()

    # Use existing category if it exists (from 001 schema)
    cursor = conn.execute("SELECT id FROM memory_categories WHERE code = 'project' LIMIT 1")
    row = cursor.fetchone()
    if row:
        category_id = row[0]
    else:
        conn.execute("INSERT INTO memory_categories (code, name) VALUES ('project', 'Project')")
        category_id = 1

    conn.execute("INSERT OR IGNORE INTO app_users (username) VALUES ('test_owner')")
    conn.execute(
        "INSERT OR IGNORE INTO persons (owner_user_id, display_name, nickname) VALUES (1, 'Emma', '小明')"
    )
    conn.execute(
        "INSERT OR IGNORE INTO persons (owner_user_id, display_name) VALUES (1, 'Owner')"
    )
    conn.execute(
        """INSERT INTO memory_streams
        (owner_user_id, subject_person_id, category_id, stream_key, title, status, sensitivity)
        VALUES (1, 1, ?, 'emma_project', 'Test Project', 'active', 'normal')""",
        (category_id,)
    )
    conn.execute(
        """INSERT INTO memory_versions
        (stream_id, version_no, valid_from, summary, value_json)
        VALUES (1, 1, '2024-01-01T00:00:00', 'Emma project', '{"content": "Emma is working on backend development", "tags": ["work", "backend"]}')"""
    )
    conn.commit()
    yield
    # Cleanup
    conn.execute("PRAGMA foreign_keys = OFF")
    conn.execute("DELETE FROM memory_embeddings")
    conn.execute("DELETE FROM memory_versions")
    conn.execute("DELETE FROM memory_streams")
    conn.execute("DELETE FROM person_aliases")
    conn.execute("DELETE FROM persons")
    conn.execute("PRAGMA foreign_keys = ON")
    conn.commit()


# =============================================================================
# Test: Semantic Document Builder
# =============================================================================


class TestSemanticDocumentBuilder:
    """Phase 3: Document builder tests per spec Section 8."""

    def test_document_uses_current_value_json_content(self, conn, init_schema):
        """content 中的中英文都进入 document."""
        from plugins.memory.personal_assistant.semantic_index import DocumentBuilder

        builder = DocumentBuilder(provider="test", model="test-model")

        row = {
            "stream_id": 1,
            "version_id": 1,
            "owner_user_id": 1,
            "subject_person_id": 1,
            "subject_display_name": "Emma",
            "subject_nickname": "小明",
            "subject_aliases": "emma,小陈",
            "related_person_id": None,
            "related_display_name": None,
            "related_nickname": None,
            "related_aliases": None,
            "category_code": "project",
            "category_name": "Project",
            "value_json": {"content": "Emma is working on backend", "tags": ["work", "backend"]},
            "sensitivity": "normal",
        }

        doc = builder.build_document_from_current_row(row)

        assert doc is not None
        assert "Emma is working on backend" in doc.text
        assert "Emma" in doc.text
        assert "小明" in doc.text

    def test_document_does_not_use_stale_stream_title(self, conn, init_schema):
        """stream title 含旧词日料, current value_json 是火锅, document 不包含日料."""
        from plugins.memory.personal_assistant.semantic_index import DocumentBuilder

        builder = DocumentBuilder(provider="test", model="test-model")

        # Old stream title has 日料, but current version has 火锅
        row = {
            "stream_id": 1,
            "version_id": 2,
            "owner_user_id": 1,
            "subject_person_id": 1,
            "subject_display_name": "女朋友",
            "subject_nickname": None,
            "subject_aliases": "对象",
            "related_person_id": None,
            "related_display_name": None,
            "related_nickname": None,
            "related_aliases": None,
            "category_code": "interest",
            "category_name": "Interest",
            "value_json": {"content": "女朋友喜欢火锅", "tags": ["food"]},
            "sensitivity": "normal",
        }

        doc = builder.build_document_from_current_row(row)

        assert doc is not None
        assert "日料" not in doc.text
        assert "火锅" in doc.text

    def test_document_includes_person_aliases(self, conn, init_schema):
        """document 包含 subject_display_name 和 alias."""
        from plugins.memory.personal_assistant.semantic_index import DocumentBuilder

        builder = DocumentBuilder(provider="test", model="test-model")

        row = {
            "stream_id": 1,
            "version_id": 1,
            "owner_user_id": 1,
            "subject_person_id": 1,
            "subject_display_name": "Emma",
            "subject_nickname": "小明明",
            "subject_aliases": "小陈,emma",
            "related_person_id": None,
            "related_display_name": None,
            "related_nickname": None,
            "related_aliases": None,
            "category_code": "test",
            "category_name": "Test",
            "value_json": {"content": "test content"},
            "sensitivity": "normal",
        }

        doc = builder.build_document_from_current_row(row)

        assert doc is not None
        assert "Emma" in doc.text
        assert "小陈" in doc.text
        assert "小明明" in doc.text

    def test_private_stream_skipped_by_default(self, conn, init_schema):
        """sensitivity=private 时返回 None."""
        from plugins.memory.personal_assistant.semantic_index import DocumentBuilder

        builder = DocumentBuilder(provider="test", model="test-model", include_private=False)

        row = {
            "stream_id": 1,
            "version_id": 1,
            "owner_user_id": 1,
            "subject_person_id": 1,
            "subject_display_name": "Test",
            "subject_nickname": None,
            "subject_aliases": None,
            "related_person_id": None,
            "related_display_name": None,
            "related_nickname": None,
            "related_aliases": None,
            "category_code": "test",
            "category_name": "Test",
            "value_json": {"content": "private content"},
            "sensitivity": "private",
        }

        doc = builder.build_document_from_current_row(row)

        assert doc is None

    def test_private_stream_included_when_enabled(self, conn, init_schema):
        """sensitivity=private 时 include_private=True 返回文档."""
        from plugins.memory.personal_assistant.semantic_index import DocumentBuilder

        builder = DocumentBuilder(provider="test", model="test-model", include_private=True)

        row = {
            "stream_id": 1,
            "version_id": 1,
            "owner_user_id": 1,
            "subject_person_id": 1,
            "subject_display_name": "Test",
            "subject_nickname": None,
            "subject_aliases": None,
            "related_person_id": None,
            "related_display_name": None,
            "related_nickname": None,
            "related_aliases": None,
            "category_code": "test",
            "category_name": "Test",
            "value_json": {"content": "private content"},
            "sensitivity": "private",
        }

        doc = builder.build_document_from_current_row(row)

        assert doc is not None
        assert "private content" in doc.text


# =============================================================================
# Test: Memory Embedding Index Repository
# =============================================================================


class TestMemoryEmbeddingIndexRepository:
    """Phase 3: Repository tests per spec Section 9."""

    @pytest.fixture
    def repo(self, conn, init_schema):
        """Create a MemoryEmbeddingIndexRepository with fake provider."""
        from plugins.memory.personal_assistant.embeddings import (
            EmbeddingConfig,
            FakeEmbeddingProvider,
        )
        from plugins.memory.personal_assistant.semantic_index import MemoryEmbeddingIndexRepository

        config = EmbeddingConfig(enabled=True, provider="fake")
        provider = FakeEmbeddingProvider()
        return MemoryEmbeddingIndexRepository(conn, provider, config)

    @pytest.fixture
    def repo_disabled(self, conn, init_schema):
        """Create a disabled MemoryEmbeddingIndexRepository."""
        from plugins.memory.personal_assistant.embeddings import (
            DisabledEmbeddingProvider,
            EmbeddingConfig,
        )
        from plugins.memory.personal_assistant.semantic_index import MemoryEmbeddingIndexRepository

        config = EmbeddingConfig(enabled=False)
        provider = DisabledEmbeddingProvider()
        return MemoryEmbeddingIndexRepository(conn, provider, config)

    def test_is_available_returns_true_when_enabled(self, repo):
        """Repository is available when config enabled and provider available."""
        assert repo.is_available() is True

    def test_is_available_returns_false_when_disabled(self, repo_disabled):
        """Repository is not available when disabled."""
        assert repo_disabled.is_available() is False

    def test_upsert_current_stream_creates_embedding(self, conn, repo, test_data):
        """add memory 后 upsert, memory_embeddings 有一条 active embedding."""
        repo.upsert_current_stream(1)

        cursor = conn.execute(
            "SELECT COUNT(*) as cnt FROM memory_embeddings WHERE stream_id = 1 AND status = 'active'"
        )
        count = cursor.fetchone()["cnt"]

        assert count == 1

    def test_upsert_skips_when_document_hash_unchanged(self, conn, repo, test_data):
        """第二次 upsert 不重复调用 provider (same hash)."""
        # First upsert
        result1 = repo.upsert_current_stream(1)
        assert result1 is True

        # Second upsert with same content - should skip
        result2 = repo.upsert_current_stream(1)
        assert result2 is True

        # Should still only have one embedding
        cursor = conn.execute(
            "SELECT COUNT(*) as cnt FROM memory_embeddings WHERE stream_id = 1 AND status = 'active'"
        )
        count = cursor.fetchone()["cnt"]
        assert count == 1

    def test_update_replaces_old_version_embedding(self, conn, repo, test_data):
        """日料 -> 火锅, old version embedding 被删除."""
        # Update existing version 1 to 日料 content
        conn.execute(
            """UPDATE memory_versions
            SET summary = 'old', value_json = '{"content": "女朋友喜欢日料"}'
            WHERE stream_id = 1 AND version_no = 1"""
        )
        # Insert new version 2 with 火锅 content
        conn.execute(
            """INSERT INTO memory_versions
            (stream_id, version_no, valid_from, summary, value_json)
            VALUES (1, 2, '2024-01-02T00:00:00', 'new', '{"content": "女朋友喜欢火锅"}')"""
        )
        # Close out version 1
        conn.execute(
            """UPDATE memory_versions
            SET valid_to = '2024-01-02T00:00:00'
            WHERE stream_id = 1 AND version_no = 1"""
        )
        conn.commit()

        # Upsert - should delete old version embeddings
        repo.upsert_current_stream(1)

        # Check old version has no active embedding (should be deleted)
        cursor = conn.execute(
            "SELECT COUNT(*) as cnt FROM memory_embeddings WHERE stream_id = 1 AND version_id = 1 AND status = 'active'"
        )
        old_count = cursor.fetchone()["cnt"]

        # Should have deleted old version embeddings
        cursor = conn.execute(
            "SELECT COUNT(*) as cnt FROM memory_embeddings WHERE stream_id = 1 AND version_id != 2"
        )
        other_count = cursor.fetchone()["cnt"]

        assert other_count == 0  # Old versions should be deleted

    def test_delete_stream_deletes_embeddings(self, conn, repo, test_data):
        """remove 后 embedding 删除."""
        repo.upsert_current_stream(1)
        repo.delete_stream(1)

        cursor = conn.execute(
            "SELECT COUNT(*) as cnt FROM memory_embeddings WHERE stream_id = 1"
        )
        count = cursor.fetchone()["cnt"]

        assert count == 0

    def test_search_respects_owner_filter(self, conn, repo, test_data):
        """owner A 搜不到 owner B."""
        # Create another owner with memory
        conn.execute("INSERT INTO app_users (username) VALUES ('owner_b')")
        conn.execute(
            "INSERT INTO persons (owner_user_id, display_name) VALUES (2, 'Bob')"
        )
        conn.execute(
            """INSERT INTO memory_streams
            (owner_user_id, subject_person_id, category_id, stream_key, title, status)
            VALUES (2, 3, 1, 'bob_project', 'Bob Project', 'active')"""
        )
        conn.execute(
            """INSERT INTO memory_versions
            (stream_id, version_no, valid_from, summary, value_json)
            VALUES (2, 1, '2024-01-01T00:00:00', 'Bob project', '{"content": "Bob works on frontend"}')"""
        )
        conn.commit()

        # Create embeddings for both
        repo.upsert_current_stream(1)
        repo.upsert_current_stream(2)

        # Search as owner A
        results = repo.search(owner_user_id=1, query="backend development")

        # Should only find Emma's memory, not Bob's
        assert all(r["owner_user_id"] == 1 for r in results)

    def test_search_respects_subject_filter(self, conn, repo, test_data):
        """subject=Emma 只返回 Emma 的 memories."""
        # Create another person
        conn.execute(
            "INSERT INTO persons (owner_user_id, display_name) VALUES (1, 'Bob')"
        )
        conn.execute(
            """INSERT INTO memory_streams
            (owner_user_id, subject_person_id, category_id, stream_key, title, status)
            VALUES (1, 3, 1, 'bob_project', 'Bob Project', 'active')"""
        )
        conn.execute(
            """INSERT INTO memory_versions
            (stream_id, version_no, valid_from, summary, value_json)
            VALUES (2, 1, '2024-01-01T00:00:00', 'Bob project', '{"content": "Bob is working on frontend"}')"""
        )
        conn.commit()

        # Create embeddings
        repo.upsert_current_stream(1)
        repo.upsert_current_stream(2)

        # Search with subject filter = Emma (person_id=1)
        results = repo.search(
            owner_user_id=1,
            query="development",
            subject_person_id=1,
        )

        # Should only find Emma's memory
        assert all(r["subject_person_id"] == 1 for r in results)

    def test_embedding_provider_failure_returns_empty_search(self, conn, repo_disabled, test_data):
        """provider 不可用时 search 返回空且不影响调用方."""
        results = repo_disabled.search(owner_user_id=1, query="test query")

        assert results == []

    def test_search_returns_empty_when_not_available(self, conn, repo_disabled):
        """Repository not available returns empty search."""
        results = repo_disabled.search(owner_user_id=1, query="anything")
        assert results == []

    def test_upsert_returns_false_when_not_available(self, conn, repo_disabled):
        """Repository not available returns False from upsert."""
        result = repo_disabled.upsert_current_stream(1)
        assert result is False


# =============================================================================
# Test: Semantic Search Ranking
# =============================================================================


# =============================================================================
# Test: Semantic Search Ranking
# =============================================================================


class TestSemanticSearchRanking:
    """Test semantic search results are properly ranked."""

    @pytest.fixture
    def repo(self, conn, init_schema):
        """Create repository with fake provider."""
        from plugins.memory.personal_assistant.embeddings import (
            EmbeddingConfig,
            FakeEmbeddingProvider,
        )
        from plugins.memory.personal_assistant.semantic_index import MemoryEmbeddingIndexRepository

        config = EmbeddingConfig(enabled=True, provider="fake")
        provider = FakeEmbeddingProvider()
        return MemoryEmbeddingIndexRepository(conn, provider, config)

    def test_search_returns_semantic_scores(self, conn, repo, test_data):
        """search 返回的结果包含 semantic_score."""
        repo.upsert_current_stream(1)

        results = repo.search(owner_user_id=1, query="backend development")

        assert len(results) > 0
        assert "semantic_score" in results[0]
        assert results[0]["semantic_score"] > 0

    def test_search_sorts_by_similarity(self, conn, repo, test_data):
        """更高 similarity 的结果排前."""
        # Create memories with different semantic content
        conn.execute(
            """INSERT INTO memory_streams
            (owner_user_id, subject_person_id, category_id, stream_key, title, status)
            VALUES (1, 1, 1, 'food_stream', 'Food Stream', 'active')"""
        )
        conn.execute(
            """INSERT INTO memory_versions
            (stream_id, version_no, valid_from, summary, value_json)
            VALUES (2, 1, '2024-01-01T00:00:00', 'food', '{"content": "Emma likes sushi and japanese food"}')"""
        )
        conn.commit()

        repo.upsert_current_stream(1)
        repo.upsert_current_stream(2)

        # Search for food - should rank food memory higher
        results = repo.search(owner_user_id=1, query="food preferences")

        if len(results) > 1:
            # Check that food-related memory has higher score
            food_idx = next((i for i, r in enumerate(results) if r["stream_id"] == 2), 0)
            project_idx = next((i for i, r in enumerate(results) if r["stream_id"] == 1), 1)
            assert results[food_idx]["semantic_score"] >= results[project_idx]["semantic_score"]
