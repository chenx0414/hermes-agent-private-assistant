"""Tests for HotMemoryService."""
import pytest
from plugins.memory.personal_assistant.services.hot_memory_service import HotMemoryService


class TestHotMemoryService:
    def test_hot_returns_panel_for_person(self, tmp_path):
        import sqlite3
        conn = sqlite3.connect(str(tmp_path / "test.db"))
        _setup_schema(conn)
        conn.execute("INSERT INTO persons (id, display_name) VALUES (1, 'emma')")
        conn.execute("""
            INSERT INTO current_memory_versions
            (stream_id, version_id, title, summary, category_code, recorded_at, subject_person_id)
            VALUES (1, 1, 'Emma喜欢咖啡', 'Emma喜欢喝抹茶拿铁', 'preference', '2026-01-01', 1)
        """)
        conn.commit()

        svc = HotMemoryService(conn)
        panel = svc.hot("emma")
        assert panel["entity_key"] == "emma"
        assert panel["entity_type"] == "person"
        assert len(panel["memories"]) >= 1
        assert panel["query_time_ms"] >= 0
        conn.close()

    def test_hot_returns_panel_for_topic(self, tmp_path):
        import sqlite3
        conn = sqlite3.connect(str(tmp_path / "test.db"))
        _setup_schema(conn)
        conn.execute("""
            INSERT INTO current_memory_versions
            (stream_id, version_id, title, summary, category_code, recorded_at, subject_person_id)
            VALUES (1, 1, 'Python技能', '用户精通Python', 'skill', '2026-01-01', 1)
        """)
        conn.commit()

        svc = HotMemoryService(conn)
        panel = svc.hot("Python")
        assert panel["entity_type"] in ("topic", "skill")
        assert len(panel["memories"]) >= 1
        conn.close()

    def test_hot_handles_unknown_entity(self, tmp_path):
        import sqlite3
        conn = sqlite3.connect(str(tmp_path / "test.db"))
        _setup_schema(conn)
        svc = HotMemoryService(conn)
        panel = svc.hot("nonexistent_entity_xyz")
        assert panel["entity_key"] == "nonexistent_entity_xyz"
        assert panel["memories"] == []
        conn.close()

    def test_format_panel_zh(self, tmp_path):
        import sqlite3
        conn = sqlite3.connect(str(tmp_path / "test.db"))
        _setup_schema(conn)
        svc = HotMemoryService(conn)
        panel = svc.hot("test")
        formatted = svc.format_panel(panel, locale="zh")
        assert "热度面板" in formatted
        conn.close()

    def test_format_panel_en(self, tmp_path):
        import sqlite3
        conn = sqlite3.connect(str(tmp_path / "test.db"))
        _setup_schema(conn)
        svc = HotMemoryService(conn)
        panel = svc.hot("test")
        formatted = svc.format_panel(panel, locale="en")
        assert "Hot Panel" in formatted
        conn.close()


def _setup_schema(conn):
    conn.execute("CREATE TABLE IF NOT EXISTS persons (id INTEGER PRIMARY KEY, display_name TEXT)")
    conn.execute("CREATE TABLE IF NOT EXISTS memory_categories (id INTEGER PRIMARY KEY, code TEXT, name TEXT)")
    conn.execute("INSERT OR IGNORE INTO memory_categories (id, code, name) VALUES (1, 'skill', '技能')")
    conn.execute("INSERT OR IGNORE INTO memory_categories (id, code, name) VALUES (2, 'preference', '偏好')")
    conn.execute("INSERT OR IGNORE INTO memory_categories (id, code, name) VALUES (3, 'project', '项目')")
    conn.execute("INSERT OR IGNORE INTO memory_categories (id, code, name) VALUES (4, 'tool', '工具')")
    conn.execute("""
        CREATE TABLE IF NOT EXISTS current_memory_versions (
            stream_id INTEGER, version_id INTEGER, title TEXT, summary TEXT,
            category_code TEXT, recorded_at TEXT, subject_person_id INTEGER
        )
    """)
    conn.commit()
