"""Coverage boost tests for new Phase 0-1 services."""

import json
import pytest
from datetime import datetime, timedelta


# ============================================================================
# DreamCycle coverage boost
# ============================================================================

class TestDreamCycleCoverageBoost:
    """Additional tests for DreamCycle uncovered paths."""

    def test_run_with_explicit_phases_list(self, tmp_path):
        import sqlite3
        conn = sqlite3.connect(str(tmp_path / "test.db"))
        _ensure_minimal_schema(conn)
        from plugins.memory.personal_assistant.services.dream_cycle import DreamCycle
        dc = DreamCycle(conn=conn)
        report = dc.run(phases=["lint", "expire", "report"])
        assert report.duration_seconds >= 0
        assert "lint" in report.phases_run
        assert "cluster" in report.phases_skipped
        conn.close()

    def test_run_with_string_phases(self, tmp_path):
        import sqlite3
        conn = sqlite3.connect(str(tmp_path / "test.db"))
        _ensure_minimal_schema(conn)
        from plugins.memory.personal_assistant.services.dream_cycle import DreamCycle
        dc = DreamCycle(conn=conn)
        report = dc.run(phases=["expire", "decay"])
        assert report.duration_seconds >= 0
        conn.close()

    def test_full_report_with_contradictions(self, tmp_path):
        import sqlite3
        from plugins.memory.personal_assistant.services.dream_cycle import DreamCycleReport
        report = DreamCycleReport(
            phases_run=["contradiction", "report"],
            contradictions_found=3,
            duration_seconds=1.5,
            started_at="2026-05-21T03:00:00",
            completed_at="2026-05-21T03:00:01",
        )
        full = report.full_report(locale="zh")
        assert "矛盾检测" in full

    def test_full_report_with_clusters(self, tmp_path):
        from plugins.memory.personal_assistant.services.dream_cycle import DreamCycleReport
        report = DreamCycleReport(
            phases_run=["cluster", "report"],
            clusters_found=5,
            duration_seconds=2.0,
            started_at="2026-05-21T03:00:00",
            completed_at="2026-05-21T03:00:02",
        )
        full = report.full_report(locale="zh")
        assert "记忆聚类" in full

    def test_full_report_with_errors(self, tmp_path):
        from plugins.memory.personal_assistant.services.dream_cycle import DreamCycleReport
        report = DreamCycleReport(
            phases_run=["lint"],
            errors=["Phase 'cluster': database error"],
            duration_seconds=0.5,
            started_at="2026-05-21T03:00:00",
            completed_at="2026-05-21T03:00:00",
        )
        full = report.full_report(locale="zh")
        assert "错误" in full

    def test_summary_zh_comprehensive(self, tmp_path):
        from plugins.memory.personal_assistant.services.dream_cycle import DreamCycleReport
        report = DreamCycleReport(
            phases_run=["all"],
            lint_issues=["issue1"],
            clusters_found=3,
            observations_generated=2,
            contradictions_found=1,
            expired_count=5,
            boosted_count=10,
            decayed_count=8,
            duration_seconds=3.0,
        )
        summary = report.summary("zh")
        assert "3.0s" in summary
        assert "问题" in summary or "聚类" in summary or "清理" in summary

    def test_summary_en_comprehensive(self, tmp_path):
        from plugins.memory.personal_assistant.services.dream_cycle import DreamCycleReport
        report = DreamCycleReport(
            phases_run=["all"],
            lint_issues=["issue1"],
            clusters_found=3,
            expired_count=5,
            boosted_count=10,
            decayed_count=8,
            duration_seconds=3.0,
        )
        summary = report.summary("en")
        assert "3.0s" in summary

    def test_pattern_detection_with_data(self, tmp_path):
        import sqlite3
        conn = sqlite3.connect(str(tmp_path / "test.db"))
        _ensure_minimal_schema(conn)
        for i in range(10):
            conn.execute(
                "INSERT INTO current_memory_versions (stream_id, version_id, title, summary, category_code, recorded_at, subject_person_id) VALUES (?, ?, ?, ?, 'habit', ?, 1)",
                (i + 1, i + 1, f'每天早上跑步', f'跑步第{i}天', f'2026-0{i+1}-01'),
            )
        conn.commit()
        from plugins.memory.personal_assistant.services.dream_cycle import DreamCycle
        dc = DreamCycle(conn=conn)
        patterns = dc._phase_pattern()
        assert isinstance(patterns, int)
        conn.close()

    def test_crosslink(self, tmp_path):
        import sqlite3
        conn = sqlite3.connect(str(tmp_path / "test.db"))
        _ensure_minimal_schema(conn)
        conn.execute("INSERT INTO current_memory_versions (stream_id, version_id, title, summary, category_code, recorded_at, subject_person_id, related_person_id) VALUES (1, 1, 'test', 'test', 'general', '2026-01-01', 1, 2)")
        conn.execute("INSERT INTO current_memory_versions (stream_id, version_id, title, summary, category_code, recorded_at, subject_person_id, related_person_id) VALUES (2, 2, 'test2', 'test2', 'general', '2026-01-02', 1, 2)")
        conn.commit()
        from plugins.memory.personal_assistant.services.dream_cycle import DreamCycle
        dc = DreamCycle(conn=conn)
        crosslinks = dc._phase_crosslink()
        assert crosslinks >= 1
        conn.close()

    def test_consolidate_with_data(self, tmp_path):
        import sqlite3
        conn = sqlite3.connect(str(tmp_path / "test.db"))
        _ensure_minimal_schema(conn)
        for i in range(5):
            conn.execute(
                "INSERT INTO current_memory_versions (stream_id, version_id, title, summary, category_code, recorded_at, subject_person_id) VALUES (?, ?, '跑步习惯', '每天跑步', 'habit', '2026-01-01', 1)",
                (i + 1, i + 1),
            )
        conn.execute("CREATE TABLE IF NOT EXISTS memory_versions (id INTEGER PRIMARY KEY, stream_id INTEGER, version_number INTEGER, title TEXT, summary TEXT, value_json TEXT, recorded_at TEXT, valid_from TEXT)")
        conn.execute("CREATE TABLE IF NOT EXISTS memory_streams (id INTEGER PRIMARY KEY, owner_user_id INTEGER, category_id INTEGER, subject_person_id INTEGER, is_active INTEGER DEFAULT 1)")
        for i in range(5):
            conn.execute("INSERT INTO memory_versions (id, stream_id, version_number, title, summary, value_json, recorded_at, valid_from) VALUES (?, ?, 1, 'test', 'test', '{}', '2026-01-01', '2026-01-01')", (i + 1, i + 1))
        conn.commit()
        from plugins.memory.personal_assistant.services.dream_cycle import DreamCycle
        dc = DreamCycle(conn=conn)
        result = dc._phase_consolidate()
        assert isinstance(result, int)
        conn.close()

    def test_synthesize_with_clusters(self, tmp_path):
        import sqlite3
        conn = sqlite3.connect(str(tmp_path / "test.db"))
        _ensure_minimal_schema(conn)
        for i in range(5):
            conn.execute(
                "INSERT INTO current_memory_versions (stream_id, version_id, title, summary, category_code, recorded_at, subject_person_id) VALUES (?, ?, 'Python技能', 'Python programming', 'skill', '2026-01-01', 1)",
                (i + 1, i + 1),
            )
        conn.execute("CREATE TABLE IF NOT EXISTS memory_streams (id INTEGER PRIMARY KEY, owner_user_id INTEGER, category_id INTEGER, subject_person_id INTEGER, is_active INTEGER DEFAULT 1)")
        conn.execute("CREATE TABLE IF NOT EXISTS memory_versions (id INTEGER PRIMARY KEY, stream_id INTEGER, version_number INTEGER, title TEXT, summary TEXT, value_json TEXT, recorded_at TEXT, valid_from TEXT)")
        conn.commit()
        from plugins.memory.personal_assistant.services.dream_cycle import DreamCycle
        dc = DreamCycle(conn=conn)
        count = dc._phase_synthesize()
        assert isinstance(count, int)
        conn.close()

    def test_expire_non_temporary_skips(self, tmp_path):
        import sqlite3
        conn = sqlite3.connect(str(tmp_path / "test.db"))
        _ensure_minimal_schema(conn)
        conn.execute("CREATE TABLE IF NOT EXISTS memory_streams (id INTEGER PRIMARY KEY, owner_user_id INTEGER, category_id INTEGER, subject_person_id INTEGER, is_active INTEGER DEFAULT 1)")
        # Non-temporary category
        conn.execute("INSERT INTO current_memory_versions (stream_id, version_id, title, summary, category_code, recorded_at, subject_person_id) VALUES (1, 1, 'Identity', '我叫小马', 'identity', '2020-01-01', 1)")
        conn.commit()
        from plugins.memory.personal_assistant.services.dream_cycle import DreamCycle
        dc = DreamCycle(conn=conn)
        expired = dc._phase_expire()
        # Identity memories should not be expired
        assert expired == 0
        conn.close()

    def test_report_phase_noop(self, tmp_path):
        import sqlite3
        conn = sqlite3.connect(str(tmp_path / "test.db"))
        from plugins.memory.personal_assistant.services.dream_cycle import DreamCycle
        dc = DreamCycle(conn=conn)
        result = dc._phase_report()
        assert result is None
        conn.close()

    def test_lint_checks_fts_consistency(self, tmp_path):
        import sqlite3
        conn = sqlite3.connect(str(tmp_path / "test.db"))
        conn.execute("CREATE TABLE IF NOT EXISTS memory_versions (id INTEGER PRIMARY KEY, stream_id INTEGER, value_json TEXT)")
        conn.execute("CREATE TABLE IF NOT EXISTS memory_streams (id INTEGER PRIMARY KEY, is_active INTEGER DEFAULT 1)")
        conn.execute("CREATE TABLE IF NOT EXISTS current_memory_versions (stream_id INTEGER, version_id INTEGER, title TEXT, summary TEXT, category_code TEXT, recorded_at TEXT, subject_person_id INTEGER)")
        conn.execute("CREATE VIRTUAL TABLE IF NOT EXISTS memory_search_fts USING fts5(content)")
        conn.execute("INSERT INTO memory_search_fts(content) VALUES ('test')")
        conn.commit()
        from plugins.memory.personal_assistant.services.dream_cycle import DreamCycle
        dc = DreamCycle(conn=conn)
        issues = dc._phase_lint()
        assert isinstance(issues, list)
        conn.close()


# ============================================================================
# CompiledTruthService coverage boost
# ============================================================================

class TestCompiledTruthCoverageBoost:
    """Additional tests for CompiledTruthService."""

    def test_compile_from_memories_no_results(self, tmp_path):
        import sqlite3
        conn = sqlite3.connect(str(tmp_path / "test.db"))
        from plugins.memory.personal_assistant.services.compiled_truth_service import CompiledTruthService
        svc = CompiledTruthService(conn=conn)
        svc.ensure_schema()
        result = svc.compile_from_memories("person", "nonexistent")
        assert result is None
        conn.close()

    def test_compile_from_memories_topic(self, tmp_path):
        import sqlite3
        conn = sqlite3.connect(str(tmp_path / "test.db"))
        from plugins.memory.personal_assistant.services.compiled_truth_service import CompiledTruthService
        svc = CompiledTruthService(conn=conn)
        svc.ensure_schema()
        conn.execute("""
            CREATE TABLE IF NOT EXISTS current_memory_versions (
                stream_id INTEGER, version_id INTEGER, title TEXT, summary TEXT,
                category_code TEXT, recorded_at TEXT, subject_person_id INTEGER
            )
        """)
        conn.execute("INSERT INTO current_memory_versions (stream_id, version_id, title, summary, category_code, recorded_at, subject_person_id) VALUES (1, 1, 'Python', 'Python programming language', 'skill', '2026-01-01', 1)")
        conn.commit()
        result = svc.compile_from_memories("topic", "Python")
        assert result is not None
        assert "Python" in result["entity_key"]
        conn.close()

    def test_get_timeline_empty_for_missing(self, tmp_path):
        import sqlite3
        conn = sqlite3.connect(str(tmp_path / "test.db"))
        from plugins.memory.personal_assistant.services.compiled_truth_service import CompiledTruthService
        svc = CompiledTruthService(conn=conn)
        svc.ensure_schema()
        timeline = svc.get_timeline("person", "nonexistent")
        assert timeline == []
        conn.close()

    def test_list_truths_empty(self, tmp_path):
        import sqlite3
        conn = sqlite3.connect(str(tmp_path / "test.db"))
        from plugins.memory.personal_assistant.services.compiled_truth_service import CompiledTruthService
        svc = CompiledTruthService(conn=conn)
        svc.ensure_schema()
        truths = svc.list_truths()
        assert truths == []
        conn.close()

    def test_upsert_with_source_ids(self, tmp_path):
        import sqlite3
        conn = sqlite3.connect(str(tmp_path / "test.db"))
        from plugins.memory.personal_assistant.services.compiled_truth_service import CompiledTruthService
        svc = CompiledTruthService(conn=conn)
        svc.ensure_schema()
        result = svc.upsert_truth("person", "bob", "Bob info", source_memory_ids=[1, 2, 3], confidence=0.8)
        assert result is not None
        assert result["confidence"] == 0.8
        conn.close()

    def test_ensure_schema_idempotent(self, tmp_path):
        import sqlite3
        conn = sqlite3.connect(str(tmp_path / "test.db"))
        from plugins.memory.personal_assistant.services.compiled_truth_service import CompiledTruthService
        svc = CompiledTruthService(conn=conn)
        assert svc.ensure_schema() is True
        assert svc.ensure_schema() is True  # Idempotent
        conn.close()


# ============================================================================
# HotMemoryService coverage boost
# ============================================================================

class TestHotMemoryCoverageBoost:
    """Additional tests for HotMemoryService."""

    def test_hot_with_explicit_entity_type(self, tmp_path):
        import sqlite3
        conn = sqlite3.connect(str(tmp_path / "test.db"))
        _ensure_minimal_schema(conn)
        conn.execute("INSERT INTO current_memory_versions (stream_id, version_id, title, summary, category_code, recorded_at, subject_person_id) VALUES (1, 1, 'VS Code', 'Editor', 'tool', '2026-01-01', 1)")
        conn.commit()
        from plugins.memory.personal_assistant.services.hot_memory_service import HotMemoryService
        svc = HotMemoryService(conn)
        panel = svc.hot("VS Code", entity_type="tool")
        assert panel["entity_type"] == "tool"
        conn.close()

    def test_hot_person_stats(self, tmp_path):
        import sqlite3
        conn = sqlite3.connect(str(tmp_path / "test.db"))
        _ensure_minimal_schema(conn)
        conn.execute("INSERT INTO persons (id, display_name) VALUES (1, 'alice')")
        conn.execute("INSERT INTO current_memory_versions (stream_id, version_id, title, summary, category_code, recorded_at, subject_person_id) VALUES (1, 1, 't1', 's1', 'preference', '2026-01-01', 1)")
        conn.execute("INSERT INTO current_memory_versions (stream_id, version_id, title, summary, category_code, recorded_at, subject_person_id) VALUES (2, 2, 't2', 's2', 'skill', '2026-01-02', 1)")
        conn.commit()
        from plugins.memory.personal_assistant.services.hot_memory_service import HotMemoryService
        svc = HotMemoryService(conn)
        panel = svc.hot("alice")
        assert panel["entity_type"] == "person"
        stats = panel.get("stats", {})
        assert stats.get("total_memories", 0) == 2
        conn.close()

    def test_format_panel_with_memories(self, tmp_path):
        import sqlite3
        conn = sqlite3.connect(str(tmp_path / "test.db"))
        _ensure_minimal_schema(conn)
        conn.execute("INSERT INTO current_memory_versions (stream_id, version_id, title, summary, category_code, recorded_at, subject_person_id) VALUES (1, 1, '记忆标题', '记忆摘要', 'skill', '2026-01-01', 1)")
        conn.commit()
        from plugins.memory.personal_assistant.services.hot_memory_service import HotMemoryService
        svc = HotMemoryService(conn)
        panel = svc.hot("记忆")
        formatted = svc.format_panel(panel, locale="zh")
        assert "记忆标题" in formatted or "热度面板" in formatted
        conn.close()


# ============================================================================
# DiagnosticService coverage boost
# ============================================================================

class TestDiagnosticCoverageBoost:
    """Additional tests for DiagnosticService."""

    def test_get_embedding_status_enabled_but_unavailable(self, tmp_path):
        import sqlite3
        from dataclasses import dataclass
        conn = sqlite3.connect(str(tmp_path / "test.db"))
        from plugins.memory.personal_assistant.services.diagnostic_service import DiagnosticService

        @dataclass
        class FakeConfig:
            enabled: bool = True
            provider: str = "openai_compatible"
            model: str = "text-embedding-3-small"
            dim: int = 1536
            min_similarity: float = 0.35
            sync_on_write: bool = False

        class FakeProvider:
            name = "openai_compatible"
            model = "text-embedding-3-small"
            def is_available(self):
                return False

        svc = DiagnosticService(conn=conn, embedding_config=FakeConfig(), embedding_provider=FakeProvider())
        result = svc.get_embedding_status()
        assert result["enabled"] is True
        assert result["provider_available"] is False
        conn.close()

    def test_get_llm_status_all_providers(self, tmp_path):
        import sqlite3
        conn = sqlite3.connect(str(tmp_path / "test.db"))
        from plugins.memory.personal_assistant.services.diagnostic_service import DiagnosticService
        svc = DiagnosticService(conn=conn)
        result = svc.get_llm_status()
        assert "how_to_enable" in result
        assert "minimax" in result["how_to_enable"].lower() or "MINIMAX" in result["how_to_enable"]
        conn.close()

    def test_diagnose_query_with_session(self, tmp_path):
        import sqlite3
        conn = sqlite3.connect(str(tmp_path / "test.db"))
        from plugins.memory.personal_assistant.services.diagnostic_service import DiagnosticService
        svc = DiagnosticService(conn=conn, injection_manager=None)
        result = svc.diagnose_query("test", session_id="custom_session")
        assert result["success"] is False  # injection_manager is None
        conn.close()


# ============================================================================
# Helpers
# ============================================================================

def _ensure_minimal_schema(conn):
    """Create minimal tables needed for tests."""
    conn.execute("CREATE TABLE IF NOT EXISTS memory_categories (id INTEGER PRIMARY KEY, code TEXT, name TEXT)")
    conn.execute("INSERT OR IGNORE INTO memory_categories (id, code, name) VALUES (1, 'observation', '观察')")
    conn.execute("INSERT OR IGNORE INTO memory_categories (id, code, name) VALUES (2, 'habit', '习惯')")
    conn.execute("INSERT OR IGNORE INTO memory_categories (id, code, name) VALUES (3, 'skill', '技能')")
    conn.execute("INSERT OR IGNORE INTO memory_categories (id, code, name) VALUES (4, 'preference', '偏好')")
    conn.execute("INSERT OR IGNORE INTO memory_categories (id, code, name) VALUES (5, 'general', '通用')")
    conn.execute("""
        CREATE TABLE IF NOT EXISTS current_memory_versions (
            stream_id INTEGER, version_id INTEGER, title TEXT, summary TEXT,
            category_code TEXT, recorded_at TEXT, subject_person_id INTEGER,
            related_person_id INTEGER, owner_user_id INTEGER
        )
    """)
    conn.execute("CREATE TABLE IF NOT EXISTS persons (id INTEGER PRIMARY KEY, display_name TEXT)")
    conn.commit()
