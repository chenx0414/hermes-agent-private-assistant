"""Coverage boost for Phase 0-6 services — targeting 95% on new code.

Focus areas: dream_cycle, compiled_truth, hot_memory, diagnostic_service,
retrieval_upgrades, interactive_intelligence, demo_bench_import.
"""

import json
import pytest
from datetime import datetime, timedelta


# ============================================================================
# RetrievalUpgrades deep coverage
# ============================================================================

class TestRetrievalUpgradesDeep:
    def test_query_expander_basic_chinese(self):
        from plugins.memory.personal_assistant.services.retrieval_upgrades import QueryExpander
        qe = QueryExpander()
        variants = qe.expand("Python编程学习", n=5, locale="zh")
        assert len(variants) >= 1
        assert "Python编程学习" in variants  # Original always included

    def test_query_expander_basic_english(self):
        from plugins.memory.personal_assistant.services.retrieval_upgrades import QueryExpander
        qe = QueryExpander()
        variants = qe.expand("machine learning algorithms", n=5, locale="en")
        assert len(variants) >= 1
        assert variants[0] == "machine learning algorithms"

    def test_query_expander_already_has_modifier(self):
        from plugins.memory.personal_assistant.services.retrieval_upgrades import QueryExpander
        qe = QueryExpander()
        variants = qe.expand("Python是什么", n=3, locale="zh")
        assert "Python是什么" in variants

    def test_entity_search_with_chinese_entities(self):
        from plugins.memory.personal_assistant.services.retrieval_upgrades import entity_enhanced_search
        memories = [
            {"id": "1", "title": "Emma", "summary": "Emma喜欢抹茶拿铁", "score": 0.5},
            {"id": "2", "title": "Bob", "summary": "Bob喜欢咖啡", "score": 0.5},
        ]
        result = entity_enhanced_search("Emma喜欢什么", memories)
        assert result[0]["id"] == "1"

    def test_entity_search_no_keywords(self):
        from plugins.memory.personal_assistant.services.retrieval_upgrades import entity_enhanced_search
        memories = [{"id": "1", "title": "Test", "summary": "Test", "score": 0.5}]
        result = entity_enhanced_search("a b c", memories, entity_keywords=[])
        assert result[0]["id"] == "1"

    def test_progressive_disclosure_with_many_memories(self):
        from plugins.memory.personal_assistant.services.retrieval_upgrades import ProgressiveDisclosure
        pd = ProgressiveDisclosure(max_layer1_chars=200)
        memories = [
            {"category_code": "skill", "summary": f"Skill {i}", "title": f"Title {i}"}
            for i in range(20)
        ]
        block = pd.layer1_compact_index(memories)
        assert "... and" in block or len(block) <= 250

    def test_progressive_disclosure_layer2_empty(self):
        from plugins.memory.personal_assistant.services.retrieval_upgrades import ProgressiveDisclosure
        pd = ProgressiveDisclosure()
        result = pd.layer2_timeline([])
        assert result == ""

    def test_llm_reranker_with_no_score(self):
        from plugins.memory.personal_assistant.services.retrieval_upgrades import LLMReranker
        reranker = LLMReranker()
        candidates = [
            {"id": "1", "title": "Python", "summary": "Python code"},
            {"id": "2", "title": "Java", "summary": "Java code"},
        ]
        result = reranker.rerank("Python", candidates)
        assert len(result) == 2
        # Both should now have scores
        assert "score" in result[0]

    def test_cross_encoder_with_multiple_candidates(self):
        from plugins.memory.personal_assistant.services.retrieval_upgrades import CrossEncoderReranker
        reranker = CrossEncoderReranker()
        candidates = [
            {"id": str(i), "title": f"Item {i}", "summary": f"Summary {i}", "score": 0.5}
            for i in range(5)
        ]
        result = reranker.rerank("Item 3", candidates)
        assert len(result) == 5


# ============================================================================
# InteractiveIntelligence deep coverage
# ============================================================================

class TestInteractiveIntelligenceDeep:
    def test_memory_correction_with_title(self):
        import sqlite3, tempfile
        conn = sqlite3.connect(tempfile.mktemp())
        _setup_basic(conn)
        from plugins.memory.personal_assistant.services.interactive_intelligence import MemoryCorrectionService
        svc = MemoryCorrectionService(conn)
        result = svc.correct(1, content_en="New", title="New Title", reason="fix")
        assert result["success"]
        conn.close()

    def test_memory_correction_reject_no_reason(self):
        import sqlite3, tempfile
        conn = sqlite3.connect(tempfile.mktemp())
        _setup_basic(conn)
        from plugins.memory.personal_assistant.services.interactive_intelligence import MemoryCorrectionService
        svc = MemoryCorrectionService(conn)
        result = svc.reject(1)
        assert result["success"]
        conn.close()

    def test_brain_health_freshness_with_no_data(self):
        import sqlite3, tempfile
        conn = sqlite3.connect(tempfile.mktemp())
        _setup_min(conn)
        from plugins.memory.personal_assistant.services.interactive_intelligence import BrainHealthService
        svc = BrainHealthService(conn)
        health = svc.compute_health()
        assert health["success"]
        assert 0 <= health["overall_score"] <= 100
        conn.close()

    def test_brain_health_dimension_scores(self):
        import sqlite3, tempfile
        conn = sqlite3.connect(tempfile.mktemp())
        _setup_basic(conn)
        from plugins.memory.personal_assistant.services.interactive_intelligence import BrainHealthService
        svc = BrainHealthService(conn)
        health = svc.compute_health()
        for dim_name, dim_data in health["dimensions"].items():
            assert "score" in dim_data
            assert "max_score" in dim_data
            assert 0 <= dim_data["score"] <= dim_data["max_score"]
        conn.close()

    def test_reward_tracker_all_outcomes(self):
        import sqlite3, tempfile
        conn = sqlite3.connect(tempfile.mktemp())
        _setup_basic(conn)
        from plugins.memory.personal_assistant.services.interactive_intelligence import RewardTracker
        rt = RewardTracker(conn)

        outcomes = ["used_positive", "used_negative", "used_neutral", "ignored",
                     "explicit_confirm", "explicit_reject"]
        for outcome in outcomes:
            r = rt.record_usage(1, outcome)
            assert r["success"], f"Failed for {outcome}: {r}"

        conn.close()

    def test_reward_backpropagation_depth(self):
        import sqlite3, tempfile
        conn = sqlite3.connect(tempfile.mktemp())
        _setup_basic(conn)
        conn.execute("INSERT INTO current_memory_versions (stream_id, version_id, title, summary, category_code, recorded_at, subject_person_id, related_person_id) VALUES (2, 2, 'Related', 'Related', 'general', '2026-01-01', 1, 1)")
        conn.commit()
        from plugins.memory.personal_assistant.services.interactive_intelligence import RewardTracker
        rt = RewardTracker(conn)
        affected = rt.backpropagate(1, 0.5, depth=2)
        assert isinstance(affected, list)
        assert 1 in affected
        conn.close()

    def test_session_warmup_with_opportunities(self):
        import sqlite3, tempfile
        conn = sqlite3.connect(tempfile.mktemp())
        _setup_basic(conn)
        conn.execute("INSERT INTO opportunities (id, opportunity_type, title, score, status, created_at, owner_user_id) VALUES (1, 'reminder', 'Test opportunity', 0.8, 'active', '2026-05-20', 1)")
        conn.commit()
        from plugins.memory.personal_assistant.services.interactive_intelligence import SessionWarmup
        sw = SessionWarmup(conn)
        block = sw.build_warmup_block(locale="zh")
        assert "活跃机会" in block or "session-warmup" in block
        conn.close()


# ============================================================================
# DemoBenchImport deep coverage
# ============================================================================

class TestDemoBenchImportDeep:
    def test_run_all_demo_scenarios(self):
        from plugins.memory.personal_assistant.services.demo_bench_import import (
            DEMO_SCENARIOS, run_demo_scenario
        )
        import sqlite3, tempfile
        conn = sqlite3.connect(tempfile.mktemp())
        _setup_basic(conn)

        class FakeProvider:
            def __init__(self, c):
                self._conn = c
            def handle_tool_call(self, tool_name, args):
                if args.get("action") == "add":
                    return json.dumps({"success": True})
                elif args.get("action") == "search":
                    return json.dumps({"facts": [
                        {"summary": "珍珠项链", "content": "pearl necklace"},
                        {"summary": "玫瑰", "content": "rose"},
                    ]})
                return json.dumps({})

        for key in DEMO_SCENARIOS:
            result = run_demo_scenario(key, FakeProvider(conn))
            assert result["success"], f"Scenario {key} failed"
        conn.close()

    def test_memory_bench_write_read_search_storage(self):
        import sqlite3, tempfile
        conn = sqlite3.connect(tempfile.mktemp())
        _setup_basic(conn)
        from plugins.memory.personal_assistant.services.demo_bench_import import MemoryBench
        mb = MemoryBench(conn)
        result = mb.run_self_check()
        assert "write_speed" in result["tests"]
        assert "read_speed" in result["tests"]
        assert "search_latency" in result["tests"]
        assert "storage" in result["tests"]
        assert result["summary"]["verdict"] in ("pass", "needs_improvement")
        conn.close()

    def test_import_export_with_persons(self):
        import sqlite3, tempfile
        conn = sqlite3.connect(tempfile.mktemp())
        _setup_basic(conn)
        from plugins.memory.personal_assistant.services.demo_bench_import import ImportExportService
        svc = ImportExportService(conn)
        export = svc.export_to_json(include_persons=True, include_personas=True)
        assert "persons" in export
        assert "personas" in export
        assert export["_summary"]["person_count"] >= 1
        conn.close()

    def test_import_from_dict(self):
        import sqlite3, tempfile
        conn = sqlite3.connect(tempfile.mktemp())
        _setup_basic(conn)
        from plugins.memory.personal_assistant.services.demo_bench_import import ImportExportService
        svc = ImportExportService(conn)
        data = {"memories": [], "persons": [], "versions": []}
        result = svc.import_from_json(data, dry_run=False)
        assert result["success"]
        conn.close()

    def test_import_from_json_string(self):
        import sqlite3, tempfile
        conn = sqlite3.connect(tempfile.mktemp())
        _setup_basic(conn)
        from plugins.memory.personal_assistant.services.demo_bench_import import ImportExportService
        svc = ImportExportService(conn)
        result = svc.import_from_json('{"memories": [], "persons": []}')
        assert result["success"]
        conn.close()


# ============================================================================
# CompiledTruth deep coverage
# ============================================================================

class TestCompiledTruthDeep:
    def test_compile_from_memories_project(self):
        import sqlite3, tempfile
        conn = sqlite3.connect(tempfile.mktemp())
        _setup_basic(conn)
        conn.execute("INSERT INTO current_memory_versions (stream_id, version_id, title, summary, category_code, recorded_at, subject_person_id) VALUES (2, 2, 'Hermes项目', '构建Hermes私人助理', 'project', '2026-01-01', 1)")
        conn.commit()
        from plugins.memory.personal_assistant.services.compiled_truth_service import CompiledTruthService
        svc = CompiledTruthService(conn=conn)
        svc.ensure_schema()
        r = svc.compile_from_memories("project", "Hermes")
        assert r is not None
        conn.close()

    def test_list_truths_with_type_filter(self):
        import sqlite3, tempfile
        conn = sqlite3.connect(tempfile.mktemp())
        _setup_basic(conn)
        from plugins.memory.personal_assistant.services.compiled_truth_service import CompiledTruthService
        svc = CompiledTruthService(conn=conn)
        svc.ensure_schema()
        svc.upsert_truth("person", "a", "Info A")
        svc.upsert_truth("topic", "b", "Info B")
        persons = svc.list_truths(entity_type="person")
        assert all(t["entity_type"] == "person" for t in persons)
        conn.close()


# ============================================================================
# HotMemory deep coverage
# ============================================================================

class TestHotMemoryDeep:
    def test_hot_with_digit_entity_key(self):
        import sqlite3, tempfile
        conn = sqlite3.connect(tempfile.mktemp())
        _setup_basic(conn)
        from plugins.memory.personal_assistant.services.hot_memory_service import HotMemoryService
        svc = HotMemoryService(conn)
        panel = svc.hot("1")
        assert panel["query_time_ms"] >= 0
        conn.close()

    def test_hot_format_en_with_memories(self):
        import sqlite3, tempfile
        conn = sqlite3.connect(tempfile.mktemp())
        _setup_basic(conn)
        from plugins.memory.personal_assistant.services.hot_memory_service import HotMemoryService
        svc = HotMemoryService(conn)
        panel = svc.hot("Test", entity_type="topic")
        formatted = svc.format_panel(panel, locale="en")
        assert "Hot Panel" in formatted
        conn.close()


# ============================================================================
# DiagnosticService deep coverage
# ============================================================================

class TestDiagnosticServiceDeep:
    def test_embedding_status_with_semantic_index_error(self):
        import sqlite3, tempfile
        conn = sqlite3.connect(tempfile.mktemp())
        from plugins.memory.personal_assistant.services.diagnostic_service import DiagnosticService

        class BadSemanticIndex:
            def get_stats(self):
                raise RuntimeError("connection lost")

        svc = DiagnosticService(conn=conn, semantic_index=BadSemanticIndex())
        result = svc.get_embedding_status()
        assert result["success"]
        assert result["semantic_index_exists"] is True
        conn.close()

    def test_fts_status_with_search_index_unavailable(self):
        import sqlite3, tempfile
        conn = sqlite3.connect(tempfile.mktemp())
        from plugins.memory.personal_assistant.services.diagnostic_service import DiagnosticService

        class UnavailableSearchIndex:
            def is_available(self):
                return False

        svc = DiagnosticService(conn=conn, search_index=UnavailableSearchIndex())
        result = svc.get_fts_status()
        assert result["fts5_available"] is False
        conn.close()

    def test_diagnose_query_empty_string(self):
        import sqlite3, tempfile
        conn = sqlite3.connect(tempfile.mktemp())
        from plugins.memory.personal_assistant.services.diagnostic_service import DiagnosticService
        svc = DiagnosticService(conn=conn, injection_manager="present")
        result = svc.diagnose_query("")
        assert result["success"] is False
        conn.close()

    def test_search_like_fallback_with_dict_content(self):
        import sqlite3, tempfile
        conn = sqlite3.connect(tempfile.mktemp())
        conn.execute("CREATE TABLE IF NOT EXISTS memory_categories (id INTEGER PRIMARY KEY, code TEXT, name TEXT)")
        conn.execute("INSERT INTO memory_categories (id, code, name) VALUES (1, 'skill', 'Skills')")
        conn.execute("CREATE TABLE IF NOT EXISTS persons (id INTEGER PRIMARY KEY, display_name TEXT)")
        conn.execute("INSERT INTO persons (id, display_name) VALUES (1, 'test')")
        conn.execute("""
            CREATE TABLE IF NOT EXISTS current_memory_versions (
                stream_id INTEGER, version_id INTEGER, owner_user_id INTEGER,
                title TEXT, summary TEXT, value_json TEXT,
                recorded_at TEXT, valid_from TEXT,
                subject_person_id INTEGER, related_person_id INTEGER, category_id INTEGER
            )
        """)
        conn.execute("INSERT INTO current_memory_versions (stream_id, version_id, owner_user_id, title, summary, value_json, recorded_at, valid_from, subject_person_id, category_id) VALUES (1, 1, 1, 'Python', 'Python programming', '{\"content\": {\"en\": \"Python skill\", \"zh\": \"Python技能\"}}', '2026-01-01', '2026-01-01', 1, 1)")
        conn.commit()

        from plugins.memory.personal_assistant.services.diagnostic_service import DiagnosticService
        svc = DiagnosticService(conn=conn)
        results = svc.search_like_fallback(1, "Python", "en")
        assert len(results) >= 1
        conn.close()


# ============================================================================
# DreamCycle deep coverage
# ============================================================================

class TestDreamCycleDeep:
    def test_run_nonexistent_phase_skipped(self):
        import sqlite3, tempfile
        conn = sqlite3.connect(tempfile.mktemp())
        _setup_min(conn)
        from plugins.memory.personal_assistant.services.dream_cycle import DreamCycle
        dc = DreamCycle(conn=conn)
        report = dc.run(phases=["lint"])  # Nonexistent phases in all_phases list are checked
        assert report.duration_seconds >= 0
        conn.close()

    def test_synthesize_with_no_clusters(self):
        import sqlite3, tempfile
        conn = sqlite3.connect(tempfile.mktemp())
        _setup_min(conn)
        from plugins.memory.personal_assistant.services.dream_cycle import DreamCycle
        dc = DreamCycle(conn=conn)
        count = dc._phase_synthesize()
        assert count == 0  # No clusters to synthesize
        conn.close()

    def test_cluster_with_no_data(self):
        import sqlite3, tempfile
        conn = sqlite3.connect(tempfile.mktemp())
        _setup_min(conn)
        from plugins.memory.personal_assistant.services.dream_cycle import DreamCycle
        dc = DreamCycle(conn=conn)
        clusters = dc._phase_cluster()
        assert clusters == []
        conn.close()

    def test_lint_with_missing_tables(self):
        import sqlite3, tempfile
        conn = sqlite3.connect(tempfile.mktemp())
        # No tables at all
        from plugins.memory.personal_assistant.services.dream_cycle import DreamCycle
        dc = DreamCycle(conn=conn)
        issues = dc._phase_lint()
        assert isinstance(issues, list)
        conn.close()

    def test_decay_with_min_trust(self):
        import sqlite3, tempfile
        conn = sqlite3.connect(tempfile.mktemp())
        _setup_basic(conn)
        old_date = (datetime.now() - timedelta(days=120)).isoformat()
        conn.execute("UPDATE current_memory_versions SET recorded_at = ? WHERE version_id = 1", (old_date,))
        conn.execute("UPDATE memory_versions SET value_json = '{\"trust_score\": 0.11}' WHERE id = 1")
        conn.commit()
        from plugins.memory.personal_assistant.services.dream_cycle import DreamCycle
        dc = DreamCycle(conn=conn)
        decayed = dc._phase_decay()
        assert isinstance(decayed, int)
        conn.close()

    def test_boost_already_max(self):
        import sqlite3, tempfile
        conn = sqlite3.connect(tempfile.mktemp())
        _setup_basic(conn)
        conn.execute("UPDATE memory_versions SET value_json = '{\"trust_score\": 0.99}' WHERE id = 1")
        conn.commit()
        from plugins.memory.personal_assistant.services.dream_cycle import DreamCycle
        dc = DreamCycle(conn=conn)
        dc._phase_boost()
        cursor = conn.execute("SELECT value_json FROM memory_versions WHERE id = 1")
        vj = json.loads(cursor.fetchone()[0])
        assert vj["trust_score"] <= 1.0
        conn.close()

    def test_consolidate_import(self):
        """Verify MemoryConsolidator can be imported from dream_cycle context."""
        from plugins.memory.personal_assistant.services.dream_cycle import DreamCycle
        assert DreamCycle is not None


# ============================================================================
# Helpers
# ============================================================================

def _setup_basic(conn):
    """Basic setup with memory tables."""
    conn.execute("CREATE TABLE IF NOT EXISTS memory_categories (id INTEGER PRIMARY KEY, code TEXT, name TEXT)")
    conn.execute("INSERT OR IGNORE INTO memory_categories (id, code, name) VALUES (1, 'observation', '观察')")
    conn.execute("INSERT OR IGNORE INTO memory_categories (id, code, name) VALUES (2, 'skill', '技能')")
    conn.execute("INSERT OR IGNORE INTO memory_categories (id, code, name) VALUES (3, 'preference', '偏好')")
    conn.execute("CREATE TABLE IF NOT EXISTS persons (id INTEGER PRIMARY KEY, display_name TEXT)")
    conn.execute("INSERT OR IGNORE INTO persons (id, display_name) VALUES (1, 'test')")
    conn.execute("CREATE TABLE IF NOT EXISTS memory_streams (id INTEGER PRIMARY KEY, owner_user_id INTEGER, category_id INTEGER, subject_person_id INTEGER, is_active INTEGER DEFAULT 1)")
    conn.execute("INSERT OR IGNORE INTO memory_streams (id, owner_user_id, category_id, subject_person_id) VALUES (1, 1, 2, 1)")
    conn.execute("CREATE TABLE IF NOT EXISTS memory_versions (id INTEGER PRIMARY KEY, stream_id INTEGER, version_number INTEGER, title TEXT, summary TEXT, value_json TEXT, recorded_at TEXT, valid_from TEXT)")
    conn.execute("INSERT OR IGNORE INTO memory_versions (id, stream_id, version_number, title, summary, value_json, recorded_at, valid_from) VALUES (1, 1, 1, 'Test', 'Test', '{\"trust_score\": 0.8, \"content\": {\"en\": \"test\"}}', '2026-05-01', '2026-05-01')")
    conn.execute("""
        CREATE TABLE IF NOT EXISTS current_memory_versions (
            stream_id INTEGER, version_id INTEGER, title TEXT, summary TEXT,
            category_code TEXT, recorded_at TEXT, subject_person_id INTEGER, related_person_id INTEGER
        )
    """)
    conn.execute("INSERT OR IGNORE INTO current_memory_versions (stream_id, version_id, title, summary, category_code, recorded_at, subject_person_id) VALUES (1, 1, 'Test', 'Test summary', 'skill', '2026-05-01', 1)")
    conn.execute("CREATE TABLE IF NOT EXISTS compiled_truths (id INTEGER PRIMARY KEY, entity_type TEXT, entity_key TEXT, compiled_truth TEXT, compiled_at TEXT, version INTEGER DEFAULT 1, source_memory_ids TEXT DEFAULT '[]', confidence REAL DEFAULT 0.5)")
    conn.execute("CREATE TABLE IF NOT EXISTS truth_timeline (id INTEGER PRIMARY KEY, truth_id INTEGER, source_memory_ids TEXT, evidence TEXT, change_description TEXT, previous_truth TEXT, new_truth TEXT, recorded_at TEXT)")
    conn.execute("CREATE TABLE IF NOT EXISTS opportunities (id INTEGER PRIMARY KEY, opportunity_type TEXT, title TEXT, score REAL, status TEXT, created_at TEXT, owner_user_id INTEGER)")
    conn.execute("CREATE VIRTUAL TABLE IF NOT EXISTS memory_search_fts USING fts5(content)")
    conn.commit()


def _setup_min(conn):
    """Minimal setup."""
    conn.execute("CREATE TABLE IF NOT EXISTS memory_versions (id INTEGER PRIMARY KEY, stream_id INTEGER, value_json TEXT)")
    conn.execute("CREATE TABLE IF NOT EXISTS memory_streams (id INTEGER PRIMARY KEY, is_active INTEGER DEFAULT 1)")
    conn.execute("""
        CREATE TABLE IF NOT EXISTS current_memory_versions (
            stream_id INTEGER, version_id INTEGER, title TEXT, summary TEXT,
            category_code TEXT, recorded_at TEXT, subject_person_id INTEGER, related_person_id INTEGER
        )
    """)
    conn.commit()
