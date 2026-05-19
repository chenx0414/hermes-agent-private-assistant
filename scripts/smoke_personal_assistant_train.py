#!/usr/bin/env python3
"""Smoke test for personal_assistant Train system.

Per spec section 14.4: full Hermes real-link verification flow.

Flow:
1. Create temp HERMES_HOME and initialize provider
2. Write diary directory with test entries (likes, preferences, person)
3. train scan diary -> verify sources, evidence, candidates produced
4. train report -> verify non-zero counts
5. train apply -> verify memory streams and versions created
6. search "火锅" -> verify applied memory is searchable
7. train rollback -> verify imports marked as rolled_back
8. train list -> verify multiple runs listed

Usage:
    python scripts/smoke_personal_assistant_train.py
"""

from __future__ import annotations

import json
import os
import sys
import tempfile
import time
from pathlib import Path


def main() -> int:
    print("=" * 60)
    print("PersonalAssistant Train System - Smoke Test")
    print("=" * 60)

    with tempfile.TemporaryDirectory() as tmpdir:
        hermes_home = Path(tmpdir)
        db_path = hermes_home / "memory" / "personal_assistant.db"
        db_path.parent.mkdir(parents=True, exist_ok=True)
        print(f"\n[1] HERMES_HOME: {hermes_home}")

        # Create diary directory with test entries
        diary = hermes_home / "diary"
        diary.mkdir(parents=True, exist_ok=True)
        entries = {
            "2025-08-01.md": "# 2025-08-01\n今天很开心，我最近喜欢日料",
            "2026-01-10.md": "# 2026-01-10\n我不太吃日料了，更喜欢火锅",
            "2026-02-01.md": "# 2026-02-01\n段勇是我的 leader，工作在搜狐",
        }
        for filename, content in entries.items():
            (diary / filename).write_text(content)
        print(f"[2] Diary entries: {len(entries)} files written")

        # Initialize provider
        sys.path.insert(0, str(Path(__file__).parents[1]))
        from plugins.memory.personal_assistant.provider import PersonalAssistantProvider
        os.environ["HERMES_HOME"] = str(hermes_home)
        provider = PersonalAssistantProvider(storage_path=str(db_path))
        provider.initialize(session_id="smoke-test", locale="zh")
        print("[3] Provider initialized")

        # --- Scan dry-run ---
        scan_result = json.loads(provider.handle_tool_call("memory", {
            "action": "train_scan", "path": str(diary),
            "mode": "diary", "dry_run": True,
        }))
        assert scan_result.get("success"), f"Scan failed: {scan_result}"
        run_id = scan_result["run_id"]
        summary = scan_result.get("summary", {})
        assert summary.get("files_scanned", 0) >= 3, f"Expected >=3 files, got {summary}"
        assert summary.get("evidence_found", 0) >= 1, f"Expected evidence, got {summary}"
        assert summary.get("candidate_memories", 0) >= 1, f"Expected candidates, got {summary}"
        print(f"[4] Scan dry-run: run_id={run_id}, files={summary['files_scanned']}, "
              f"evidence={summary['evidence_found']}, candidates={summary['candidate_memories']}")

        # Verify no memory streams were written during dry-run
        pre_streams = provider._conn.execute(
            "SELECT COUNT(*) as cnt FROM memory_streams"
        ).fetchone()["cnt"]
        assert pre_streams == 0, f"Expected 0 streams during dry-run, got {pre_streams}"
        print(f"    Memory streams after dry-run: {pre_streams} (correct)")

        time.sleep(1.1)

        # --- Scan for apply ---
        scan2_result = json.loads(provider.handle_tool_call("memory", {
            "action": "train_scan", "path": str(diary),
            "mode": "diary", "dry_run": False,
        }))
        assert scan2_result.get("success"), f"Second scan failed: {scan2_result}"
        run_id2 = scan2_result["run_id"]
        summary2 = scan2_result.get("summary", {})
        print(f"[5] Scan (apply): run_id={run_id2}, files={summary2.get('files_scanned', 0)}, "
              f"candidates={summary2.get('candidate_memories', 0)}")

        # Verify person candidates created
        person_cands = provider._train_person_candidate_repo.list_by_run(run_id2)
        duan = [pc for pc in person_cands if "段" in pc.get("raw_reference", "")]
        print(f"    Person candidates: {len(person_cands)} (段勇 found: {len(duan) > 0})")

        # --- Report ---
        report_result = json.loads(provider.handle_tool_call("memory", {
            "action": "train_report", "run_id": run_id2,
        }))
        assert report_result.get("success"), f"Report failed: {report_result}"
        assert report_result.get("evidence_count", 0) >= 1, "Expected evidence in report"
        print(f"[6] Report: evidence={report_result['evidence_count']}, "
              f"person_candidates={report_result.get('person_candidates', 0)}, "
              f"memory_candidates={report_result.get('memory_candidates', 0)}")

        # --- Apply ---
        apply_result = json.loads(provider.handle_tool_call("memory", {
            "action": "train_apply", "run_id": run_id2,
        }))
        assert apply_result.get("success"), f"Apply failed: {apply_result}"
        applied = apply_result.get("applied", 0)
        assert applied >= 1, f"Expected >=1 applied, got {applied}"
        print(f"[7] Apply: {applied} applied, errors={apply_result.get('errors', [])}")

        # Verify memory streams and versions created
        streams = provider._conn.execute(
            "SELECT COUNT(*) as cnt FROM memory_streams"
        ).fetchone()["cnt"]
        versions = provider._conn.execute(
            "SELECT COUNT(*) as cnt FROM memory_versions"
        ).fetchone()["cnt"]
        assert streams >= 1, f"Expected >=1 streams, got {streams}"
        assert versions >= 1, f"Expected >=1 versions, got {versions}"
        print(f"    Memory streams: {streams}, versions: {versions}")

        # Verify imports recorded
        imports = provider._train_import_repo.list_by_run(run_id2)
        assert len(imports) >= 1, f"Expected >=1 imports, got {len(imports)}"
        print(f"    Imports recorded: {len(imports)}")

        # --- Status ---
        status_result = json.loads(provider.handle_tool_call("memory", {
            "action": "train_status", "run_id": run_id2,
        }))
        assert status_result.get("success"), f"Status failed: {status_result}"
        status_val = status_result.get("run", {}).get("status", "?")
        assert status_val in ("applied", "partially_applied"), f"Expected applied, got {status_val}"
        print(f"[8] Status: {status_val}")

        # --- Search: keyword ---
        search_hg_result = json.loads(provider.handle_tool_call("memory", {
            "action": "search", "query": "火锅", "locale": "zh",
        }))
        hg_facts = search_hg_result.get("facts", [])
        assert len(hg_facts) >= 1, f"Search '火锅' returned 0 facts: {search_hg_result}"
        print(f"[9] Search '火锅': {len(hg_facts)} facts found")

        # --- Search: natural query ---
        search_nl_result = json.loads(provider.handle_tool_call("memory", {
            "action": "search", "query": "我现在喜欢吃什么", "locale": "zh",
        }))
        nl_facts = search_nl_result.get("facts", [])
        assert len(nl_facts) >= 1, f"Search '我现在喜欢吃什么' returned 0 facts: {search_nl_result}"
        content_joined = " ".join(str(f.get("summary", "")) for f in nl_facts)
        assert "火锅" in content_joined, (
            f"Expected 火锅 in natural query results, got: {content_joined}"
        )
        print(f"[10] Search '我现在喜欢吃什么': {len(nl_facts)} facts, 火锅 confirmed")

        # --- Search: person overview ---
        search_po_result = json.loads(provider.handle_tool_call("memory", {
            "action": "search", "query": "段勇是谁", "locale": "zh",
        }))
        po_facts = search_po_result.get("facts", [])
        assert len(po_facts) >= 1, f"Search '段勇是谁' returned 0 facts: {search_po_result}"
        print(f"[11] Search '段勇是谁': {len(po_facts)} facts found")

        # --- Rollback ---
        rollback_result = json.loads(provider.handle_tool_call("memory", {
            "action": "train_rollback", "run_id": run_id2,
        }))
        assert rollback_result.get("success"), f"Rollback failed: {rollback_result}"
        rolled_back = rollback_result.get("rolled_back", 0)
        assert rolled_back >= 1, f"Expected >=1 rolled_back, got {rolled_back}"
        print(f"[12] Rollback: {rolled_back} rolled back, errors={rollback_result.get('errors', [])}")

        # Verify imports marked as rolled_back
        imports_after = provider._train_import_repo.list_by_run(run_id2)
        rolled = [i for i in imports_after if i["rollback_status"] == "rolled_back"]
        assert len(rolled) >= 1, f"Expected rolled_back imports, got {len(rolled)}"
        print(f"    Imports rolled back: {len(rolled)}/{len(imports_after)}")

        # --- List ---
        list_result = json.loads(provider.handle_tool_call("memory", {
            "action": "train_list", "limit": 10,
        }))
        assert list_result.get("success"), f"List failed: {list_result}"
        runs_count = len(list_result.get("runs", []))
        assert runs_count >= 2, f"Expected >=2 runs, got {runs_count}"
        print(f"[13] List: {runs_count} runs found")

        provider.shutdown()

    print("\n" + "=" * 60)
    print("ALL SMOKE TESTS PASSED - Train pipeline fully operational")
    print("=" * 60)
    return 0


if __name__ == "__main__":
    sys.exit(main())
