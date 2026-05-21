"""Comprehensive real model test for Phase 0-6 services.

Tests all new services directly against SQLite without requiring Provider init.
"""
import json
import sqlite3
import sys
import tempfile
from datetime import datetime
from pathlib import Path


def setup_db():
    tmp = tempfile.mkdtemp()
    db_path = str(Path(tmp) / "test.db")
    conn = sqlite3.connect(db_path)

    # Minimal schema
    conn.executescript("""
        CREATE TABLE IF NOT EXISTS memory_categories (id INTEGER PRIMARY KEY, code TEXT, name TEXT);
        INSERT OR IGNORE INTO memory_categories (id, code, name) VALUES (1, 'observation', '观察');
        INSERT OR IGNORE INTO memory_categories (id, code, name) VALUES (2, 'skill', '技能');
        INSERT OR IGNORE INTO memory_categories (id, code, name) VALUES (3, 'preference', '偏好');
        INSERT OR IGNORE INTO memory_categories (id, code, name) VALUES (4, 'habit', '习惯');
        INSERT OR IGNORE INTO memory_categories (id, code, name) VALUES (5, 'general', '通用');
        INSERT OR IGNORE INTO memory_categories (id, code, name) VALUES (6, 'contact', '联系人');

        CREATE TABLE IF NOT EXISTS memory_streams (id INTEGER PRIMARY KEY, owner_user_id INTEGER, category_id INTEGER, subject_person_id INTEGER, is_active INTEGER DEFAULT 1);
        CREATE TABLE IF NOT EXISTS memory_versions (id INTEGER PRIMARY KEY, stream_id INTEGER, version_number INTEGER, title TEXT, summary TEXT, value_json TEXT, recorded_at TEXT, valid_from TEXT);
        CREATE TABLE IF NOT EXISTS persons (id INTEGER PRIMARY KEY, display_name TEXT);
        CREATE TABLE IF NOT EXISTS current_memory_versions (
            stream_id INTEGER, version_id INTEGER, title TEXT, summary TEXT,
            category_code TEXT, recorded_at TEXT, subject_person_id INTEGER,
            related_person_id INTEGER, owner_user_id INTEGER
        );
        CREATE VIRTUAL TABLE IF NOT EXISTS memory_search_fts USING fts5(content);
        CREATE TABLE IF NOT EXISTS opportunities (id INTEGER PRIMARY KEY, opportunity_type TEXT, title TEXT, score REAL, status TEXT, created_at TEXT, owner_user_id INTEGER);
        CREATE TABLE IF NOT EXISTS compiled_truths (id INTEGER PRIMARY KEY, entity_type TEXT, entity_key TEXT, compiled_truth TEXT, compiled_at TEXT, version INTEGER DEFAULT 1, source_memory_ids TEXT DEFAULT '[]', confidence REAL DEFAULT 0.5);
        CREATE TABLE IF NOT EXISTS truth_timeline (id INTEGER PRIMARY KEY, truth_id INTEGER, source_memory_ids TEXT, evidence TEXT, change_description TEXT, previous_truth TEXT, new_truth TEXT, recorded_at TEXT);
        CREATE TABLE IF NOT EXISTS persona_configs (id INTEGER PRIMARY KEY, persona_key TEXT, display_name TEXT);

        INSERT INTO persons (id, display_name) VALUES (1, 'test_user');
        INSERT INTO memory_streams (id, owner_user_id, category_id, subject_person_id, is_active) VALUES (1, 1, 2, 1, 1);
        INSERT INTO memory_versions (id, stream_id, version_number, title, summary, value_json, recorded_at, valid_from) VALUES (1, 1, 1, 'Test', 'Test', '{"trust_score": 0.8, "content": {"en": "test", "zh": "test"}}', '2026-05-01', '2026-05-01');
        INSERT INTO current_memory_versions (stream_id, version_id, title, summary, category_code, recorded_at, subject_person_id) VALUES (1, 1, 'Test Memory', 'Test memory summary', 'skill', '2026-05-01', 1);
    """)
    conn.commit()
    return conn, tmp


def main():
    results = []
    conn, tmpdir = setup_db()

    print("=" * 60)
    print("Hermes Phase 0-6 Comprehensive Service Test")
    print("=" * 60)

    # ---- Phase 1.1: DreamCycle ----
    print("\n--- 1.1 DreamCycle ---")
    try:
        from plugins.memory.personal_assistant.services.dream_cycle import DreamCycle
        dc = DreamCycle(conn=conn)
        report = dc.run(phases=["lint", "expire", "boost", "decay", "report"])
        assert report.duration_seconds >= 0
        print(f"  OK: {report.summary('zh')[:120]}")
        results.append(("1.1 DreamCycle", True))
    except Exception as e:
        import traceback
        print(f"  FAIL: {e}")
        traceback.print_exc()
        results.append(("1.1 DreamCycle", False))

    # ---- Phase 1.2: CompiledTruth ----
    print("\n--- 1.2 CompiledTruth ---")
    try:
        from plugins.memory.personal_assistant.services.compiled_truth_service import CompiledTruthService
        cts = CompiledTruthService(conn=conn)
        cts.ensure_schema()
        r = cts.upsert_truth("person", "test_user", "A Python developer who likes coffee")
        assert r["version"] == 1
        r2 = cts.upsert_truth("person", "test_user", "A senior Python developer who prefers tea now")
        assert r2["version"] == 2
        tl = cts.get_timeline("person", "test_user")
        assert len(tl) >= 2
        print(f"  OK: v{r2['version']}, {len(tl)} timeline entries")
        results.append(("1.2 CompiledTruth", True))
    except Exception as e:
        import traceback
        print(f"  FAIL: {e}")
        traceback.print_exc()
        results.append(("1.2 CompiledTruth", False))

    # ---- Phase 1.4: HotMemory ----
    print("\n--- 1.4 HotMemory ---")
    try:
        from plugins.memory.personal_assistant.services.hot_memory_service import HotMemoryService
        hm = HotMemoryService(conn)
        panel = hm.hot("test_user")
        assert panel["entity_type"] == "person"
        print(f"  OK: {panel['query_time_ms']}ms, {len(panel['memories'])} memories")
        results.append(("1.4 HotMemory", True))
    except Exception as e:
        import traceback
        print(f"  FAIL: {e}")
        traceback.print_exc()
        results.append(("1.4 HotMemory", False))

    # ---- Phase 2.1: QueryExpander ----
    print("\n--- 2.1 QueryExpander ---")
    try:
        from plugins.memory.personal_assistant.services.retrieval_upgrades import QueryExpander
        qe = QueryExpander()
        variants = qe.expand("Python programming", n=3, locale="en")
        assert len(variants) >= 1
        print(f"  OK: {len(variants)} variants: {variants}")
        results.append(("2.1 QueryExpander", True))
    except Exception as e:
        import traceback
        print(f"  FAIL: {e}")
        traceback.print_exc()
        results.append(("2.1 QueryExpander", False))

    # ---- Phase 2.3/2.4: Reranker + ProgressiveDisclosure ----
    print("\n--- 2.3/2.4 Reranker + ProgressiveDisclosure ---")
    try:
        from plugins.memory.personal_assistant.services.retrieval_upgrades import (
            LLMReranker, ProgressiveDisclosure
        )
        reranker = LLMReranker()
        cand = [
            {"id": "1", "title": "Python", "summary": "Python programming", "score": 0.5},
            {"id": "2", "title": "Java", "summary": "Java development", "score": 0.5},
        ]
        ranked = reranker.rerank("Python", cand)
        assert ranked[0]["id"] == "1"

        pd = ProgressiveDisclosure()
        block = pd.build_injection_block(cand, query="Python", locale="zh")
        assert "<injected-memories" in block
        print(f"  OK: Reranker correct, Injection block {len(block)} chars")
        results.append(("2.3/2.4 Reranker+PD", True))
    except Exception as e:
        import traceback
        print(f"  FAIL: {e}")
        traceback.print_exc()
        results.append(("2.3/2.4 Reranker+PD", False))

    # ---- Phase 3.1: MemoryCorrection ----
    print("\n--- 3.1 MemoryCorrection ---")
    try:
        from plugins.memory.personal_assistant.services.interactive_intelligence import MemoryCorrectionService
        mcs = MemoryCorrectionService(conn)
        r = mcs.confirm(1)
        assert r["success"]
        assert r["new_trust_score"] >= 0.95
        print(f"  OK: Trust score {r['new_trust_score']}")
        results.append(("3.1 MemoryCorrection", True))
    except Exception as e:
        import traceback
        print(f"  FAIL: {e}")
        traceback.print_exc()
        results.append(("3.1 MemoryCorrection", False))

    # ---- Phase 3.4: BrainHealth ----
    print("\n--- 3.4 BrainHealth ---")
    try:
        from plugins.memory.personal_assistant.services.interactive_intelligence import BrainHealthService
        bhs = BrainHealthService(conn)
        health = bhs.compute_health()
        assert "overall_score" in health
        print(f"  OK: {health['overall_score']}/100, Grade {health['grade']}")
        results.append(("3.4 BrainHealth", True))
    except Exception as e:
        import traceback
        print(f"  FAIL: {e}")
        traceback.print_exc()
        results.append(("3.4 BrainHealth", False))

    # ---- Phase 4.1: RewardTracker ----
    print("\n--- 4.1 RewardTracker ---")
    try:
        from plugins.memory.personal_assistant.services.interactive_intelligence import RewardTracker
        # Ensure trust_score exists in test data
        conn.execute("UPDATE memory_versions SET value_json = '{\"trust_score\": 0.8}' WHERE id = 1")
        conn.commit()
        rt = RewardTracker(conn)
        r = rt.record_usage(1, "used_positive")
        if r.get("success") and r.get("trust_after", 0) > r.get("trust_before", 1):
            print(f"  OK: {r['trust_before']:.2f} -> {r['trust_after']:.2f}")
            results.append(("4.1 RewardTracker", True))
        else:
            print(f"  PARTIAL: result={r}")
            results.append(("4.1 RewardTracker", False))
    except Exception as e:
        import traceback as tb
        print(f"  FAIL: {e}")
        tb.print_exc()
        results.append(("4.1 RewardTracker", False))

    # ---- Phase 4.3: SessionWarmup ----
    print("\n--- 4.3 SessionWarmup ---")
    try:
        from plugins.memory.personal_assistant.services.interactive_intelligence import SessionWarmup
        sw = SessionWarmup(conn)
        block = sw.build_warmup_block(locale="zh")
        assert "<session-warmup>" in block
        print(f"  OK: {len(block)} chars")
        results.append(("4.3 SessionWarmup", True))
    except Exception as e:
        import traceback
        print(f"  FAIL: {e}")
        traceback.print_exc()
        results.append(("4.3 SessionWarmup", False))

    # ---- Phase 5.2/5.3/6.1: Demo + Bench + ImportExport ----
    print("\n--- 5.2/5.3/6.1 Demo + Bench + ImportExport ---")
    try:
        from plugins.memory.personal_assistant.services.demo_bench_import import (
            MemoryBench, ImportExportService
        )
        mb = MemoryBench(conn)
        br = mb.run_self_check()
        assert "summary" in br

        ies = ImportExportService(conn)
        ed = ies.export_to_json()
        assert "_summary" in ed

        print(f"  OK: Bench {br['summary']['overall_score']}/100, Export {ed['_summary']['memory_count']} memories")
        results.append(("5/6 Demo+Bench+Import", True))
    except Exception as e:
        import traceback
        print(f"  FAIL: {e}")
        traceback.print_exc()
        results.append(("5/6 Demo+Bench+Import", False))

    # ---- Phase 0.1: DiagnosticService ----
    print("\n--- 0.1 DiagnosticService ---")
    try:
        from plugins.memory.personal_assistant.services.diagnostic_service import DiagnosticService
        ds = DiagnosticService(conn=conn)
        emb = ds.get_embedding_status()
        llm = ds.get_llm_status()
        fts = ds.get_fts_status()
        assert emb["success"] and llm["success"] and fts["success"]
        print(f"  OK: Emb={emb['enabled']}, LLM={llm['enabled']}, FTS={fts['fts5_available']}")
        results.append(("0.1 DiagnosticService", True))
    except Exception as e:
        import traceback
        print(f"  FAIL: {e}")
        traceback.print_exc()
        results.append(("0.1 DiagnosticService", False))

    # ---- Summary ----
    print("\n" + "=" * 60)
    passed = sum(1 for _, ok in results if ok)
    total = len(results)
    print(f"RESULTS: {passed}/{total} passed")
    for name, ok in results:
        print(f"  [{'OK' if ok else 'FAIL'}] {name}")

    conn.close()

    import shutil
    shutil.rmtree(tmpdir)

    return passed == total


if __name__ == "__main__":
    success = main()
    sys.exit(0 if success else 1)
