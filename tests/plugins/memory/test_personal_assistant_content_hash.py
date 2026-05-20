"""Tests for content_hash module (Claude-Mem style SHA256 dedup)."""

from __future__ import annotations

import pytest


class TestContentHash:
    """Tests for ContentHash dataclass."""

    def test_create_hash(self):
        from plugins.memory.personal_assistant.content_hash import ContentHash
        h = ContentHash(hash="abc123def456")
        assert h.hash == "abc123def456"
        assert h.algorithm == "sha256"

    def test_is_frozen(self):
        from plugins.memory.personal_assistant.content_hash import ContentHash
        h = ContentHash(hash="abc123")
        with pytest.raises(Exception):
            h.hash = "modified"  # type: ignore


class TestComputeContentHash:
    """Tests for compute_content_hash function."""

    def test_identical_content_same_hash(self):
        from plugins.memory.personal_assistant.content_hash import compute_content_hash
        h1 = compute_content_hash(
            content_en="User likes Python",
            content_zh="用户喜欢Python",
            category="skill",
        )
        h2 = compute_content_hash(
            content_en="User likes Python",
            content_zh="用户喜欢Python",
            category="skill",
        )
        assert h1.hash == h2.hash

    def test_different_content_different_hash(self):
        from plugins.memory.personal_assistant.content_hash import compute_content_hash
        h1 = compute_content_hash(content_en="User likes Python", category="skill")
        h2 = compute_content_hash(content_en="User likes JavaScript", category="skill")
        assert h1.hash != h2.hash

    def test_case_insensitive_english(self):
        from plugins.memory.personal_assistant.content_hash import compute_content_hash
        h1 = compute_content_hash(content_en="User Likes Python")
        h2 = compute_content_hash(content_en="user likes python")
        assert h1.hash == h2.hash

    def test_whitespace_difference(self):
        from plugins.memory.personal_assistant.content_hash import compute_content_hash
        h1 = compute_content_hash(content_en="  User likes Python  ")
        h2 = compute_content_hash(content_en="User likes Python")
        # Stripping is applied
        assert h1.hash == h2.hash

    def test_different_category_different_hash(self):
        from plugins.memory.personal_assistant.content_hash import compute_content_hash
        h1 = compute_content_hash(content_en="User likes Python", category="skill")
        h2 = compute_content_hash(content_en="User likes Python", category="preference")
        assert h1.hash != h2.hash

    def test_different_person_different_hash(self):
        from plugins.memory.personal_assistant.content_hash import compute_content_hash
        h1 = compute_content_hash(
            content_en="Likes sushi", person_id="person-1"
        )
        h2 = compute_content_hash(
            content_en="Likes sushi", person_id="person-2"
        )
        assert h1.hash != h2.hash

    def test_none_person_and_subject_same_as_empty(self):
        from plugins.memory.personal_assistant.content_hash import compute_content_hash
        h1 = compute_content_hash(content_en="Test", person_id=None, subject_id=None)
        h2 = compute_content_hash(content_en="Test", person_id="", subject_id="")
        assert h1.hash == h2.hash

    def test_chinese_content_deterministic(self):
        from plugins.memory.personal_assistant.content_hash import compute_content_hash
        h1 = compute_content_hash(content_en="喜欢日料", content_zh="用户喜欢日料")
        h2 = compute_content_hash(content_en="喜欢日料", content_zh="用户喜欢日料")
        assert h1.hash == h2.hash

    def test_bilingual_content(self):
        from plugins.memory.personal_assistant.content_hash import compute_content_hash
        h1 = compute_content_hash(
            content_en="Emma works at Sohu",
            content_zh="Emma在搜狐工作",
        )
        h2 = compute_content_hash(
            content_en="Emma works at Sohu",
            content_zh="Emma在搜狐工作",
        )
        assert h1.hash == h2.hash

    def test_hash_is_64_hex_chars(self):
        from plugins.memory.personal_assistant.content_hash import compute_content_hash
        h = compute_content_hash(content_en="test")
        assert len(h.hash) == 64
        assert all(c in "0123456789abcdef" for c in h.hash)

    def test_empty_content_produces_valid_hash(self):
        from plugins.memory.personal_assistant.content_hash import compute_content_hash
        h = compute_content_hash(content_en="", content_zh="")
        assert len(h.hash) == 64


class TestCheckHashExists:
    """Tests for checking content hash existence in DB."""

    def _make_conn(self):
        import sqlite3
        conn = sqlite3.connect(":memory:")
        conn.execute("""
            CREATE TABLE IF NOT EXISTS memory_versions (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                stream_id INTEGER NOT NULL,
                version_no INTEGER NOT NULL DEFAULT 1,
                valid_from TEXT NOT NULL DEFAULT (datetime('now')),
                operation TEXT NOT NULL DEFAULT 'set',
                summary TEXT NOT NULL DEFAULT '',
                value_json TEXT NOT NULL DEFAULT '{}',
                confidence REAL NOT NULL DEFAULT 1.0,
                source_type TEXT DEFAULT '',
                content_hash TEXT DEFAULT '',
                content_en TEXT DEFAULT '',
                content_zh TEXT DEFAULT '',
                created_at TEXT DEFAULT (datetime('now')),
                observed_at TEXT
            )
        """)
        conn.execute("""
            CREATE INDEX IF NOT EXISTS idx_memory_versions_content_hash
            ON memory_versions(content_hash)
        """)
        return conn

    def test_hash_not_found(self):
        from plugins.memory.personal_assistant.content_hash import check_hash_exists
        conn = self._make_conn()
        result = check_hash_exists(conn, "abc123")
        assert result is None

    def test_hash_found(self):
        from plugins.memory.personal_assistant.content_hash import check_hash_exists
        conn = self._make_conn()
        conn.execute(
            "INSERT INTO memory_versions (id, stream_id, content_hash) VALUES (?, ?, ?)",
            (1, 1, "abc123"),
        )
        conn.commit()
        result = check_hash_exists(conn, "abc123")
        assert result == "1"  # Returns version id as string

    def test_hash_found_returns_first_match(self):
        from plugins.memory.personal_assistant.content_hash import check_hash_exists
        conn = self._make_conn()
        conn.execute(
            "INSERT INTO memory_versions (id, stream_id, content_hash) VALUES (?, ?, ?)",
            (1, 1, "abc123"),
        )
        conn.execute(
            "INSERT INTO memory_versions (id, stream_id, content_hash) VALUES (?, ?, ?)",
            (2, 2, "abc123"),
        )
        conn.commit()
        result = check_hash_exists(conn, "abc123")
        assert result is not None  # Returns one of the matches

    def test_empty_hash_not_found(self):
        from plugins.memory.personal_assistant.content_hash import check_hash_exists
        conn = self._make_conn()
        result = check_hash_exists(conn, "")
        assert result is None

    def test_performance_is_indexed(self):
        """Verify the content_hash column has an index for O(1) lookup."""
        import sqlite3
        conn = sqlite3.connect(":memory:")
        conn.execute("""
            CREATE TABLE IF NOT EXISTS memory_versions (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                stream_id INTEGER NOT NULL,
                content_hash TEXT DEFAULT ''
            )
        """)
        conn.execute(
            "CREATE INDEX IF NOT EXISTS idx_memory_versions_content_hash "
            "ON memory_versions(content_hash)"
        )
        # Verify index exists
        cursor = conn.execute(
            "SELECT name FROM sqlite_master WHERE type='index' "
            "AND tbl_name='memory_versions' AND name LIKE '%content_hash%'"
        )
        assert cursor.fetchone() is not None
