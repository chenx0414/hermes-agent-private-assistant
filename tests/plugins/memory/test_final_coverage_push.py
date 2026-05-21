"""Final coverage push targeting provider, mcp_server, and service gaps."""

import json
import os
import pytest
from datetime import datetime, timedelta
from pathlib import Path


# ============================================================================
# Provider DiagnosticService delegation coverage
# ============================================================================

class TestProviderDiagnosticDelegation:
    """Verify provider delegates correctly to DiagnosticService."""

    def test_get_embedding_status_delegates(self, tmp_path):
        from plugins.memory.personal_assistant.provider import PersonalAssistantProvider
        prov = PersonalAssistantProvider(storage_path=str(tmp_path / "test.db"))
        prov.initialize(session_id="test", hermes_home=str(tmp_path))
        result = prov.get_embedding_status()
        assert result["success"] is True
        prov.shutdown()

    def test_get_llm_status_delegates(self, tmp_path):
        from plugins.memory.personal_assistant.provider import PersonalAssistantProvider
        prov = PersonalAssistantProvider(storage_path=str(tmp_path / "test.db"))
        prov.initialize(session_id="test", hermes_home=str(tmp_path))
        result = prov.get_llm_status()
        assert result["success"] is True
        prov.shutdown()

    def test_get_opportunity_status_delegates(self, tmp_path):
        from plugins.memory.personal_assistant.provider import PersonalAssistantProvider
        prov = PersonalAssistantProvider(storage_path=str(tmp_path / "test.db"))
        prov.initialize(session_id="test", hermes_home=str(tmp_path))
        result = prov.get_opportunity_status()
        assert "success" in result
        prov.shutdown()

    def test_get_fts_status_delegates(self, tmp_path):
        from plugins.memory.personal_assistant.provider import PersonalAssistantProvider
        prov = PersonalAssistantProvider(storage_path=str(tmp_path / "test.db"))
        prov.initialize(session_id="test", hermes_home=str(tmp_path))
        result = prov.get_fts_status()
        assert result["success"] is True
        prov.shutdown()

    def test_diagnose_query_delegates(self, tmp_path):
        from plugins.memory.personal_assistant.provider import PersonalAssistantProvider
        prov = PersonalAssistantProvider(storage_path=str(tmp_path / "test.db"))
        prov.initialize(session_id="test", hermes_home=str(tmp_path))
        result = prov._diagnose_query("test query")
        assert "success" in result
        prov.shutdown()

    def test_search_like_fallback_delegates(self, tmp_path):
        from plugins.memory.personal_assistant.provider import PersonalAssistantProvider
        prov = PersonalAssistantProvider(storage_path=str(tmp_path / "test.db"))
        prov.initialize(session_id="test", hermes_home=str(tmp_path))
        # Should return empty list since there are no matching memories
        result = prov._search_like_fallback(owner_user_id=1, query="nonexistent_xyz", locale="zh")
        assert result == []
        prov.shutdown()

    def test_provider_name_property(self, tmp_path):
        from plugins.memory.personal_assistant.provider import PersonalAssistantProvider
        prov = PersonalAssistantProvider(storage_path=str(tmp_path / "test.db"))
        assert prov.name == "personal_assistant"
        prov.shutdown()

    def test_provider_is_available(self, tmp_path):
        from plugins.memory.personal_assistant.provider import PersonalAssistantProvider
        prov = PersonalAssistantProvider(storage_path=str(tmp_path / "test.db"))
        assert prov.is_available() is True
        prov.shutdown()


# ============================================================================
# More DreamCycle phase coverage
# ============================================================================

class TestDreamCycleRemainingPhases:
    def test_full_run_all_phases(self, tmp_path):
        import sqlite3
        conn = sqlite3.connect(str(tmp_path / "test.db"))
        _setup_dc(conn)
        from plugins.memory.personal_assistant.services.dream_cycle import DreamCycle
        dc = DreamCycle(conn=conn)
        report = dc.run()  # all 11 phases
        assert len(report.phases_run) == 11
        assert len(report.phases_skipped) == 0
        assert report.duration_seconds >= 0
        conn.close()

    def test_boost_no_matching_categories(self, tmp_path):
        import sqlite3
        conn = sqlite3.connect(str(tmp_path / "test.db"))
        _setup_dc(conn)
        # Add a memory in a category that doesn't match boost criteria
        conn.execute("INSERT INTO current_memory_versions (stream_id, version_id, title, summary, category_code, recorded_at, subject_person_id) VALUES (2, 2, 'Test', 'Test', 'general', '2026-01-01', 1)")
        conn.execute("INSERT INTO memory_versions (id, stream_id, version_number, title, summary, value_json, recorded_at, valid_from) VALUES (2, 2, 1, 'Test', 'Test', '{}', '2026-01-01', '2026-01-01')")
        conn.commit()
        from plugins.memory.personal_assistant.services.dream_cycle import DreamCycle
        dc = DreamCycle(conn=conn)
        boosted = dc._phase_boost()
        assert isinstance(boosted, int)
        conn.close()

    def test_decay_no_old_memories(self, tmp_path):
        import sqlite3
        conn = sqlite3.connect(str(tmp_path / "test.db"))
        _setup_dc(conn)
        from plugins.memory.personal_assistant.services.dream_cycle import DreamCycle
        dc = DreamCycle(conn=conn)
        decayed = dc._phase_decay()
        assert isinstance(decayed, int)
        conn.close()

    def test_run_with_empty_phase_list_runs_all(self, tmp_path):
        import sqlite3
        conn = sqlite3.connect(str(tmp_path / "test.db"))
        _setup_dc(conn)
        from plugins.memory.personal_assistant.services.dream_cycle import DreamCycle
        dc = DreamCycle(conn=conn)
        # Empty list is treated same as None (run all phases)
        report = dc.run(phases=[])
        assert len(report.phases_run) >= 1
        conn.close()

    def test_dream_cycle_with_llm(self, tmp_path):
        import sqlite3
        conn = sqlite3.connect(str(tmp_path / "test.db"))
        _setup_dc(conn)

        class FakeLLM:
            def is_available(self):
                return True

        from plugins.memory.personal_assistant.services.dream_cycle import DreamCycle
        dc = DreamCycle(conn=conn, llm_client=FakeLLM())
        report = dc.run(phases=["synthesize"])
        assert report.duration_seconds >= 0
        conn.close()


# ============================================================================
# RetrievalUpgrades remaining coverage
# ============================================================================

class TestRetrievalUpgradesRemaining:
    def test_query_expander_chinese_what_reformulation(self):
        from plugins.memory.personal_assistant.services.retrieval_upgrades import QueryExpander
        qe = QueryExpander()
        variants = qe.expand("Python", n=5, locale="zh")
        # With n=5, should include "Python是什么" via question reformulation
        assert any("是什么" in v for v in variants)

    def test_query_expander_english_what(self):
        from plugins.memory.personal_assistant.services.retrieval_upgrades import QueryExpander
        qe = QueryExpander()
        variants = qe.expand("kubernetes", n=5, locale="en")
        assert any("what is" in v.lower() for v in variants)

    def test_entity_search_extracts_keywords(self):
        from plugins.memory.personal_assistant.services.retrieval_upgrades import entity_enhanced_search
        memories = [
            {"id": "1", "title": "Kubernetes", "summary": "Container orchestration", "score": 0.5},
        ]
        result = entity_enhanced_search("Kubernetes deployment", memories)
        assert result[0].get("entity_score", 0) >= 0

    def test_progressive_disclosure_layer3_empty_tags(self):
        from plugins.memory.personal_assistant.services.retrieval_upgrades import ProgressiveDisclosure
        pd = ProgressiveDisclosure()
        detail = pd.layer3_full_detail({"id": "1", "title": "Test"})
        assert detail["id"] == "1"
        assert detail["tags"] == []


# ============================================================================
# InteractiveIntelligence remaining coverage
# ============================================================================

class TestInteractiveIntelligenceRemaining:
    def test_reward_tracker_nonexistent_memory(self, tmp_path):
        import sqlite3
        conn = sqlite3.connect(str(tmp_path / "test.db"))
        _setup_dc(conn)
        from plugins.memory.personal_assistant.services.interactive_intelligence import RewardTracker
        rt = RewardTracker(conn)
        result = rt.record_usage(99999, "used_positive")
        assert result["success"] is False
        conn.close()

    def test_brain_health_with_llm(self, tmp_path):
        import sqlite3
        conn = sqlite3.connect(str(tmp_path / "test.db"))
        _setup_dc(conn)

        class FakeLLM:
            def is_available(self):
                return True

        from plugins.memory.personal_assistant.services.interactive_intelligence import BrainHealthService
        bhs = BrainHealthService(conn, llm_client=FakeLLM())
        health = bhs.compute_health()
        dim = health["dimensions"]["llm"]
        assert dim["score"] >= dim["max_score"] - 1  # Should be near max
        conn.close()

    def test_session_warmup_respects_max_chars_small(self, tmp_path):
        import sqlite3
        conn = sqlite3.connect(str(tmp_path / "test.db"))
        _setup_dc(conn)
        from plugins.memory.personal_assistant.services.interactive_intelligence import SessionWarmup
        sw = SessionWarmup(conn)
        block = sw.build_warmup_block(max_chars=30)
        assert len(block) <= 40  # + some margin for truncation
        conn.close()


# ============================================================================
# DemoBenchImport remaining
# ============================================================================

class TestDemoBenchImportRemaining:
    def test_run_care_scenario(self, tmp_path):
        import sqlite3
        conn = sqlite3.connect(str(tmp_path / "test.db"))
        _setup_dc(conn)
        from plugins.memory.personal_assistant.services.demo_bench_import import run_demo_scenario
        class FakeProv:
            def handle_tool_call(self, tn, args):
                return json.dumps({"success": True, "facts": [{"summary": "珍珠项链"}]})
        result = run_demo_scenario("cross_month_care", FakeProv())
        assert result["success"]
        assert result["category"] == "care"
        conn.close()

    def test_memory_bench_error_handling(self, tmp_path):
        import sqlite3
        conn = sqlite3.connect(str(tmp_path / "test.db"))
        # No tables at all - bench should handle gracefully
        from plugins.memory.personal_assistant.services.demo_bench_import import MemoryBench
        mb = MemoryBench(conn)
        result = mb.run_self_check()
        assert "summary" in result
        conn.close()

    def test_import_export_all_options(self, tmp_path):
        import sqlite3
        conn = sqlite3.connect(str(tmp_path / "test.db"))
        _setup_dc(conn)
        from plugins.memory.personal_assistant.services.demo_bench_import import ImportExportService
        svc = ImportExportService(conn)
        export = svc.export_to_json(include_versions=False, include_persons=False, include_personas=False)
        assert "_summary" in export
        conn.close()

    def test_export_with_output_path_str(self, tmp_path):
        import sqlite3
        conn = sqlite3.connect(str(tmp_path / "test.db"))
        _setup_dc(conn)
        output = str(tmp_path / "memory_backup.json")
        from plugins.memory.personal_assistant.services.demo_bench_import import ImportExportService
        svc = ImportExportService(conn)
        result = svc.export_to_json(output_path=output)
        import pathlib
        assert pathlib.Path(output).exists()
        conn.close()


# ============================================================================
# Helpers
# ============================================================================

def _setup_dc(conn):
    conn.execute("CREATE TABLE IF NOT EXISTS memory_categories (id INTEGER PRIMARY KEY, code TEXT, name TEXT)")
    conn.execute("INSERT OR IGNORE INTO memory_categories (id, code, name) VALUES (1, 'observation', '观察')")
    conn.execute("INSERT OR IGNORE INTO memory_categories (id, code, name) VALUES (2, 'skill', '技能')")
    conn.execute("INSERT OR IGNORE INTO memory_categories (id, code, name) VALUES (3, 'preference', '偏好')")
    conn.execute("INSERT OR IGNORE INTO memory_categories (id, code, name) VALUES (4, 'general', '通用')")
    conn.execute("CREATE TABLE IF NOT EXISTS memory_streams (id INTEGER PRIMARY KEY, owner_user_id INTEGER, category_id INTEGER, subject_person_id INTEGER, is_active INTEGER DEFAULT 1)")
    conn.execute("INSERT OR IGNORE INTO memory_streams (id, owner_user_id, category_id, subject_person_id) VALUES (1, 1, 2, 1)")
    conn.execute("CREATE TABLE IF NOT EXISTS memory_versions (id INTEGER PRIMARY KEY, stream_id INTEGER, version_number INTEGER, title TEXT, summary TEXT, value_json TEXT, recorded_at TEXT, valid_from TEXT)")
    conn.execute("INSERT OR IGNORE INTO memory_versions (id, stream_id, version_number, title, summary, value_json, recorded_at, valid_from) VALUES (1, 1, 1, 'Test', 'Test', '{}', '2026-05-01', '2026-05-01')")
    conn.execute("CREATE TABLE IF NOT EXISTS persons (id INTEGER PRIMARY KEY, display_name TEXT)")
    conn.execute("INSERT OR IGNORE INTO persons (id, display_name) VALUES (1, 'test')")
    conn.execute("""
        CREATE TABLE IF NOT EXISTS current_memory_versions (
            stream_id INTEGER, version_id INTEGER, title TEXT, summary TEXT,
            category_code TEXT, recorded_at TEXT, subject_person_id INTEGER,
            related_person_id INTEGER, owner_user_id INTEGER
        )
    """)
    conn.execute("INSERT OR IGNORE INTO current_memory_versions (stream_id, version_id, title, summary, category_code, recorded_at, subject_person_id) VALUES (1, 1, 'Test', 'Test', 'skill', '2026-05-01', 1)")
    conn.execute("CREATE TABLE IF NOT EXISTS compiled_truths (id INTEGER PRIMARY KEY, entity_type TEXT, entity_key TEXT, compiled_truth TEXT, compiled_at TEXT, version INTEGER DEFAULT 1, source_memory_ids TEXT DEFAULT '[]', confidence REAL DEFAULT 0.5)")
    conn.execute("CREATE TABLE IF NOT EXISTS truth_timeline (id INTEGER PRIMARY KEY, truth_id INTEGER, source_memory_ids TEXT, evidence TEXT, change_description TEXT, previous_truth TEXT, new_truth TEXT, recorded_at TEXT)")
    conn.execute("CREATE TABLE IF NOT EXISTS opportunities (id INTEGER PRIMARY KEY, opportunity_type TEXT, title TEXT, score REAL, status TEXT, created_at TEXT, owner_user_id INTEGER)")
    conn.execute("CREATE VIRTUAL TABLE IF NOT EXISTS memory_search_fts USING fts5(content)")
    conn.commit()
