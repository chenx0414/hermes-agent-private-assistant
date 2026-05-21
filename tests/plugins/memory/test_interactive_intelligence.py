"""Tests for Phase 3-4 services: MemoryCorrection, BrainHealth, RewardTracker, SessionWarmup."""

import json
import pytest
from datetime import datetime, timedelta


class TestMemoryCorrection:
    def test_correct_memory_content(self, tmp_path):
        import sqlite3
        conn = sqlite3.connect(str(tmp_path / "test.db"))
        _setup(conn)
        from plugins.memory.personal_assistant.services.interactive_intelligence import MemoryCorrectionService
        svc = MemoryCorrectionService(conn)

        result = svc.correct(1, content_en="Updated content", reason="Fixed typo")
        assert result["success"] is True
        assert result["version_number"] == 2
        conn.close()

    def test_correct_nonexistent_memory(self, tmp_path):
        import sqlite3
        conn = sqlite3.connect(str(tmp_path / "test.db"))
        _setup(conn)
        from plugins.memory.personal_assistant.services.interactive_intelligence import MemoryCorrectionService
        svc = MemoryCorrectionService(conn)
        result = svc.correct(99999, content_en="test")
        assert result["success"] is False
        conn.close()

    def test_reject_memory(self, tmp_path):
        import sqlite3
        conn = sqlite3.connect(str(tmp_path / "test.db"))
        _setup(conn)
        from plugins.memory.personal_assistant.services.interactive_intelligence import MemoryCorrectionService
        svc = MemoryCorrectionService(conn)
        result = svc.reject(1, reason="Extracted from a joke")
        assert result["success"] is True
        # Stream should be deactivated
        cursor = conn.execute("SELECT is_active FROM memory_streams WHERE id = 1")
        assert cursor.fetchone()[0] == 0
        conn.close()

    def test_confirm_memory(self, tmp_path):
        import sqlite3
        conn = sqlite3.connect(str(tmp_path / "test.db"))
        _setup(conn)
        from plugins.memory.personal_assistant.services.interactive_intelligence import MemoryCorrectionService
        svc = MemoryCorrectionService(conn)
        result = svc.confirm(1)
        assert result["success"] is True
        assert result["new_trust_score"] >= 0.95
        conn.close()


class TestBrainHealth:
    def test_compute_health(self, tmp_path):
        import sqlite3
        conn = sqlite3.connect(str(tmp_path / "test.db"))
        _setup(conn)
        from plugins.memory.personal_assistant.services.interactive_intelligence import BrainHealthService
        svc = BrainHealthService(conn)
        result = svc.compute_health()
        assert result["success"] is True
        assert "overall_score" in result
        assert "grade" in result
        assert "dimensions" in result
        assert 0 <= result["overall_score"] <= 100
        conn.close()

    def test_health_dimensions_present(self, tmp_path):
        import sqlite3
        conn = sqlite3.connect(str(tmp_path / "test.db"))
        _setup(conn)
        from plugins.memory.personal_assistant.services.interactive_intelligence import BrainHealthService
        svc = BrainHealthService(conn)
        result = svc.compute_health()
        dims = result["dimensions"]
        assert "freshness" in dims
        assert "index_health" in dims
        assert "storage" in dims
        assert "llm" in dims
        assert "engagement" in dims
        conn.close()

    def test_health_with_issues(self, tmp_path):
        import sqlite3
        conn = sqlite3.connect(str(tmp_path / "test.db"))
        _setup(conn)
        from plugins.memory.personal_assistant.services.interactive_intelligence import BrainHealthService
        svc = BrainHealthService(conn)
        result = svc.compute_health()
        assert isinstance(result["issues"], list)
        assert isinstance(result["recommendations"], list)
        conn.close()


class TestRewardTracker:
    def test_record_positive_usage(self, tmp_path):
        import sqlite3
        conn = sqlite3.connect(str(tmp_path / "test.db"))
        _setup(conn)
        from plugins.memory.personal_assistant.services.interactive_intelligence import RewardTracker
        rt = RewardTracker(conn)
        result = rt.record_usage(1, "used_positive")
        assert result["success"] is True
        assert result["reward"] > 0
        assert result["trust_after"] > result["trust_before"]
        conn.close()

    def test_record_negative_usage(self, tmp_path):
        import sqlite3
        conn = sqlite3.connect(str(tmp_path / "test.db"))
        _setup(conn)
        from plugins.memory.personal_assistant.services.interactive_intelligence import RewardTracker
        rt = RewardTracker(conn)
        result = rt.record_usage(1, "explicit_reject")
        assert result["success"] is True
        assert result["reward"] < 0
        conn.close()

    def test_record_unknown_outcome_defaults(self, tmp_path):
        import sqlite3
        conn = sqlite3.connect(str(tmp_path / "test.db"))
        _setup(conn)
        from plugins.memory.personal_assistant.services.interactive_intelligence import RewardTracker
        rt = RewardTracker(conn)
        result = rt.record_usage(1, "unknown_outcome")
        assert result["reward"] == 0.0
        conn.close()

    def test_backpropagate(self, tmp_path):
        import sqlite3
        conn = sqlite3.connect(str(tmp_path / "test.db"))
        _setup(conn)
        from plugins.memory.personal_assistant.services.interactive_intelligence import RewardTracker
        rt = RewardTracker(conn)
        affected = rt.backpropagate(1, 0.5, depth=2)
        assert isinstance(affected, list)
        assert 1 in affected
        conn.close()


class TestSessionWarmup:
    def test_build_warmup_block_zh(self, tmp_path):
        import sqlite3
        conn = sqlite3.connect(str(tmp_path / "test.db"))
        _setup(conn)
        from plugins.memory.personal_assistant.services.interactive_intelligence import SessionWarmup
        sw = SessionWarmup(conn)
        block = sw.build_warmup_block(locale="zh")
        assert "<session-warmup>" in block
        assert "</session-warmup>" in block
        conn.close()

    def test_build_warmup_block_en(self, tmp_path):
        import sqlite3
        conn = sqlite3.connect(str(tmp_path / "test.db"))
        _setup(conn)
        from plugins.memory.personal_assistant.services.interactive_intelligence import SessionWarmup
        sw = SessionWarmup(conn)
        block = sw.build_warmup_block(locale="en")
        assert "<session-warmup>" in block
        conn.close()

    def test_warmup_respects_max_chars(self, tmp_path):
        import sqlite3
        conn = sqlite3.connect(str(tmp_path / "test.db"))
        _setup(conn)
        from plugins.memory.personal_assistant.services.interactive_intelligence import SessionWarmup
        sw = SessionWarmup(conn)
        block = sw.build_warmup_block(max_chars=100)
        assert len(block) <= 100 + 5  # +5 for "..." or newlines
        conn.close()


def _setup(conn):
    conn.execute("CREATE TABLE IF NOT EXISTS memory_versions (id INTEGER PRIMARY KEY, stream_id INTEGER, version_number INTEGER, title TEXT, summary TEXT, value_json TEXT, recorded_at TEXT, valid_from TEXT)")
    conn.execute("CREATE TABLE IF NOT EXISTS memory_streams (id INTEGER PRIMARY KEY, owner_user_id INTEGER, category_id INTEGER, subject_person_id INTEGER, is_active INTEGER DEFAULT 1)")
    conn.execute("CREATE TABLE IF NOT EXISTS memory_categories (id INTEGER PRIMARY KEY, code TEXT, name TEXT)")
    conn.execute("""
        CREATE TABLE IF NOT EXISTS current_memory_versions (
            stream_id INTEGER, version_id INTEGER, title TEXT, summary TEXT,
            category_code TEXT, recorded_at TEXT, subject_person_id INTEGER,
            related_person_id INTEGER
        )
    """)
    conn.execute("CREATE TABLE IF NOT EXISTS persons (id INTEGER PRIMARY KEY, display_name TEXT)")
    conn.execute("CREATE TABLE IF NOT EXISTS opportunities (id INTEGER PRIMARY KEY, opportunity_type TEXT, title TEXT, score REAL, status TEXT, created_at TEXT, owner_user_id INTEGER)")
    conn.execute("CREATE VIRTUAL TABLE IF NOT EXISTS memory_search_fts USING fts5(content)")

    recent = datetime.now().isoformat()
    conn.execute("INSERT INTO memory_streams (id, owner_user_id, category_id, subject_person_id, is_active) VALUES (1, 1, 1, 1, 1)")
    conn.execute("INSERT INTO memory_versions (id, stream_id, version_number, title, summary, value_json, recorded_at, valid_from) VALUES (1, 1, 1, 'Test', 'Test summary', ?, ?, ?)", (json.dumps({"trust_score": 0.8, "content": {"en": "test", "zh": "测试"}}), recent, recent))
    conn.execute("INSERT INTO current_memory_versions (stream_id, version_id, title, summary, category_code, recorded_at, subject_person_id) VALUES (1, 1, 'Test', 'Test summary', 'skill', ?, 1)", (recent,))
    conn.commit()
