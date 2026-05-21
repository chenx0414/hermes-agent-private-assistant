"""Tests for CompiledTruthService."""

import json
import pytest
from plugins.memory.personal_assistant.services.compiled_truth_service import CompiledTruthService


class TestCompiledTruthService:
    """Test compiled truth CRUD operations."""

    def test_ensure_schema_creates_tables(self, tmp_path):
        import sqlite3
        conn = sqlite3.connect(str(tmp_path / "test.db"))
        svc = CompiledTruthService(conn=conn)
        svc.ensure_schema()
        # Verify tables exist
        tables = conn.execute(
            "SELECT name FROM sqlite_master WHERE type='table' AND name IN ('compiled_truths', 'truth_timeline')"
        ).fetchall()
        assert len(tables) == 2
        conn.close()

    def test_upsert_creates_new_truth(self, tmp_path):
        import sqlite3
        conn = sqlite3.connect(str(tmp_path / "test.db"))
        svc = CompiledTruthService(conn=conn)
        svc.ensure_schema()

        result = svc.upsert_truth("person", "emma", "Emma likes matcha latte and Rust")
        assert result is not None
        assert result["entity_type"] == "person"
        assert result["entity_key"] == "emma"
        assert result["version"] == 1
        conn.close()

    def test_upsert_updates_existing_truth(self, tmp_path):
        import sqlite3
        conn = sqlite3.connect(str(tmp_path / "test.db"))
        svc = CompiledTruthService(conn=conn)
        svc.ensure_schema()

        svc.upsert_truth("topic", "python", "User knows Python well")
        result = svc.upsert_truth("topic", "python", "User is a Python expert with 10 years experience")
        assert result["version"] == 2
        assert "expert" in result["compiled_truth"]
        conn.close()

    def test_upsert_no_change_returns_existing(self, tmp_path):
        import sqlite3
        conn = sqlite3.connect(str(tmp_path / "test.db"))
        svc = CompiledTruthService(conn=conn)
        svc.ensure_schema()

        first = svc.upsert_truth("tool", "vim", "User uses Vim")
        second = svc.upsert_truth("tool", "vim", "User uses Vim")
        assert second["version"] == 1  # No version bump
        conn.close()

    def test_get_truth_returns_none_for_missing(self, tmp_path):
        import sqlite3
        conn = sqlite3.connect(str(tmp_path / "test.db"))
        svc = CompiledTruthService(conn=conn)
        svc.ensure_schema()
        assert svc.get_truth("person", "nonexistent") is None
        conn.close()

    def test_get_timeline(self, tmp_path):
        import sqlite3
        conn = sqlite3.connect(str(tmp_path / "test.db"))
        svc = CompiledTruthService(conn=conn)
        svc.ensure_schema()

        svc.upsert_truth("project", "hermes", "Hermes is a CLI agent")
        svc.upsert_truth("project", "hermes", "Hermes is a CLI agent with memory system")

        timeline = svc.get_timeline("project", "hermes")
        assert len(timeline) >= 2  # initial + update
        conn.close()

    def test_list_truths(self, tmp_path):
        import sqlite3
        conn = sqlite3.connect(str(tmp_path / "test.db"))
        svc = CompiledTruthService(conn=conn)
        svc.ensure_schema()

        svc.upsert_truth("person", "alice", "Alice info")
        svc.upsert_truth("topic", "rust", "Rust info")

        all_truths = svc.list_truths()
        assert len(all_truths) == 2

        persons = svc.list_truths(entity_type="person")
        assert len(persons) == 1
        assert persons[0]["entity_key"] == "alice"
        conn.close()

    def test_delete_truth(self, tmp_path):
        import sqlite3
        conn = sqlite3.connect(str(tmp_path / "test.db"))
        svc = CompiledTruthService(conn=conn)
        svc.ensure_schema()

        svc.upsert_truth("topic", "test", "Test content")
        assert svc.delete_truth("topic", "test") is True
        assert svc.get_truth("topic", "test") is None
        conn.close()

    def test_delete_nonexistent_returns_false(self, tmp_path):
        import sqlite3
        conn = sqlite3.connect(str(tmp_path / "test.db"))
        svc = CompiledTruthService(conn=conn)
        svc.ensure_schema()
        assert svc.delete_truth("topic", "fake") is False
        conn.close()

    def test_compile_from_memories(self, tmp_path):
        import sqlite3
        conn = sqlite3.connect(str(tmp_path / "test.db"))
        svc = CompiledTruthService(conn=conn)
        svc.ensure_schema()

        conn.execute("CREATE TABLE IF NOT EXISTS persons (id INTEGER PRIMARY KEY, display_name TEXT)")
        conn.execute("""
            CREATE TABLE IF NOT EXISTS current_memory_versions (
                stream_id INTEGER, version_id INTEGER, title TEXT, summary TEXT,
                category_code TEXT, recorded_at TEXT, subject_person_id INTEGER
            )
        """)
        conn.execute("INSERT INTO persons (id, display_name) VALUES (1, 'emma')")
        conn.execute("INSERT INTO current_memory_versions (stream_id, version_id, title, summary, category_code, recorded_at, subject_person_id) VALUES (1, 1, 'Emma喜欢咖啡', 'Emma喜欢喝抹茶拿铁', 'preference', '2026-01-01', 1)")
        conn.commit()

        result = svc.compile_from_memories("person", "emma")
        assert result is not None
        assert "emma" in result["entity_key"]
        conn.close()
