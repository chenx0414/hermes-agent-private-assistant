"""Tests for Phase 5-6: DemoScenarios, MemoryBench, ImportExport."""

import json
import pytest


class TestDemoScenarios:
    def test_all_scenarios_defined(self):
        from plugins.memory.personal_assistant.services.demo_bench_import import DEMO_SCENARIOS
        assert "cross_month_care" in DEMO_SCENARIOS
        assert "contradiction_detection" in DEMO_SCENARIOS
        assert "digital_twin_report" in DEMO_SCENARIOS
        assert len(DEMO_SCENARIOS) == 3

    def test_scenario_structure(self):
        from plugins.memory.personal_assistant.services.demo_bench_import import DEMO_SCENARIOS
        for key, scenario in DEMO_SCENARIOS.items():
            assert scenario.name
            assert scenario.description
            assert scenario.category in ("care", "contradiction", "digital_twin")
            assert len(scenario.steps) > 0

    def test_run_demo_scenario(self, tmp_path):
        import sqlite3
        conn = sqlite3.connect(str(tmp_path / "test.db"))
        _setup(conn)

        class FakeProvider:
            def __init__(self, c):
                self._conn = c
            def handle_tool_call(self, tool_name, args):
                if args.get("action") == "add":
                    return json.dumps({"success": True})
                elif args.get("action") == "search":
                    return json.dumps({"facts": [{"summary": "珍珠项链", "content": "pearl necklace"}]})
                return json.dumps({"success": False})

        from plugins.memory.personal_assistant.services.demo_bench_import import run_demo_scenario
        result = run_demo_scenario("cross_month_care", FakeProvider(conn))
        assert result["success"] is True
        assert result["scenario"] == "cross_month_care"
        conn.close()

    def test_run_unknown_scenario(self, tmp_path):
        from plugins.memory.personal_assistant.services.demo_bench_import import run_demo_scenario
        result = run_demo_scenario("nonexistent", None)
        assert result["success"] is False


class TestMemoryBench:
    def test_self_check(self, tmp_path):
        import sqlite3
        conn = sqlite3.connect(str(tmp_path / "test.db"))
        _setup(conn)
        from plugins.memory.personal_assistant.services.demo_bench_import import MemoryBench
        bench = MemoryBench(conn)
        result = bench.run_self_check()
        assert "tests" in result
        assert "summary" in result
        assert "overall_score" in result["summary"]
        assert "write_speed" in result["tests"]
        assert "read_speed" in result["tests"]
        assert "search_latency" in result["tests"]
        assert "storage" in result["tests"]
        conn.close()


class TestImportExport:
    def test_export_to_dict(self, tmp_path):
        import sqlite3
        conn = sqlite3.connect(str(tmp_path / "test.db"))
        _setup(conn)
        from plugins.memory.personal_assistant.services.demo_bench_import import ImportExportService
        svc = ImportExportService(conn)
        result = svc.export_to_json()
        assert "format_version" in result
        assert "memories" in result
        assert "_summary" in result
        conn.close()

    def test_export_to_file(self, tmp_path):
        import sqlite3
        conn = sqlite3.connect(str(tmp_path / "test.db"))
        _setup(conn)
        output = str(tmp_path / "export.json")
        from plugins.memory.personal_assistant.services.demo_bench_import import ImportExportService
        svc = ImportExportService(conn)
        result = svc.export_to_json(output_path=output)
        import pathlib
        assert pathlib.Path(output).exists()
        with open(output) as f:
            data = json.load(f)
        assert "memories" in data
        conn.close()

    def test_import_dry_run(self, tmp_path):
        import sqlite3
        conn = sqlite3.connect(str(tmp_path / "test.db"))
        _setup(conn)
        from plugins.memory.personal_assistant.services.demo_bench_import import ImportExportService
        svc = ImportExportService(conn)
        data = {"memories": [{"stream_id": 999, "title": "test"}]}
        result = svc.import_from_json(data, dry_run=True)
        assert result["success"] is True
        assert result["summary"]["dry_run"] is True
        conn.close()

    def test_import_invalid_json(self, tmp_path):
        import sqlite3
        conn = sqlite3.connect(str(tmp_path / "test.db"))
        _setup(conn)
        from plugins.memory.personal_assistant.services.demo_bench_import import ImportExportService
        svc = ImportExportService(conn)
        result = svc.import_from_json("not valid json{{{")
        assert result["success"] is False
        conn.close()

    def test_import_invalid_type(self, tmp_path):
        import sqlite3
        conn = sqlite3.connect(str(tmp_path / "test.db"))
        _setup(conn)
        from plugins.memory.personal_assistant.services.demo_bench_import import ImportExportService
        svc = ImportExportService(conn)
        result = svc.import_from_json([1, 2, 3])  # list, not dict
        assert result["success"] is False
        conn.close()

    def test_roundtrip(self, tmp_path):
        import sqlite3
        conn = sqlite3.connect(str(tmp_path / "test.db"))
        _setup(conn)
        from plugins.memory.personal_assistant.services.demo_bench_import import ImportExportService
        svc = ImportExportService(conn)
        export_data = svc.export_to_json()
        assert export_data["_summary"]["memory_count"] >= 1
        conn.close()


def _setup(conn):
    from pathlib import Path
    conn.execute("CREATE TABLE IF NOT EXISTS memory_versions (id INTEGER PRIMARY KEY, stream_id INTEGER, version_number INTEGER, title TEXT, summary TEXT, value_json TEXT, recorded_at TEXT, valid_from TEXT)")
    conn.execute("CREATE TABLE IF NOT EXISTS memory_streams (id INTEGER PRIMARY KEY, owner_user_id INTEGER, category_id INTEGER, subject_person_id INTEGER, is_active INTEGER DEFAULT 1)")
    conn.execute("CREATE TABLE IF NOT EXISTS memory_categories (id INTEGER PRIMARY KEY, code TEXT, name TEXT)")
    conn.execute("CREATE TABLE IF NOT EXISTS persons (id INTEGER PRIMARY KEY, display_name TEXT)")
    conn.execute("""
        CREATE TABLE IF NOT EXISTS current_memory_versions (
            stream_id INTEGER, version_id INTEGER, title TEXT, summary TEXT,
            category_code TEXT, recorded_at TEXT, subject_person_id INTEGER,
            related_person_id INTEGER
        )
    """)
    conn.execute("CREATE VIRTUAL TABLE IF NOT EXISTS memory_search_fts USING fts5(content)")
    conn.execute("CREATE TABLE IF NOT EXISTS compiled_truths (id INTEGER PRIMARY KEY, entity_type TEXT, entity_key TEXT, compiled_truth TEXT, compiled_at TEXT, version INTEGER DEFAULT 1, source_memory_ids TEXT DEFAULT '[]', confidence REAL DEFAULT 0.5)")
    conn.execute("CREATE TABLE IF NOT EXISTS persona_configs (id INTEGER PRIMARY KEY, persona_key TEXT, display_name TEXT)")

    conn.execute("INSERT INTO memory_streams (id, owner_user_id, category_id, subject_person_id, is_active) VALUES (1, 1, 1, 1, 1)")
    conn.execute("INSERT INTO memory_versions (id, stream_id, version_number, title, summary, value_json, recorded_at, valid_from) VALUES (1, 1, 1, 'Test', 'Test summary', '{}', '2026-01-01', '2026-01-01')")
    conn.execute("INSERT INTO current_memory_versions (stream_id, version_id, title, summary, category_code, recorded_at, subject_person_id) VALUES (1, 1, 'Test', 'Test summary', 'skill', '2026-01-01', 1)")
    conn.execute("INSERT INTO persons (id, display_name) VALUES (1, 'test_user')")
    conn.commit()
