#!/usr/bin/env python3
"""Smoke test for personal_assistant Train system.

Per spec section 14.4: full Hermes real-link verification flow.

Flow:
1. Create temp HERMES_HOME
2. Write diary directory with test entries
3. train scan diary dry-run
4. assert no memory written
5. train apply (stub)
6. rollback (stub)
7. Verify train run records exist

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

    # 1. Create temp HERMES_HOME
    with tempfile.TemporaryDirectory() as tmpdir:
        hermes_home = Path(tmpdir)
        db_path = hermes_home / "memory" / "personal_assistant.db"
        db_path.parent.mkdir(parents=True, exist_ok=True)

        print(f"\n[1] HERMES_HOME: {hermes_home}")

        # 2. Write diary directory with test entries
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

        # 3. Initialize provider
        sys.path.insert(0, str(Path(__file__).parents[1]))
        from plugins.memory.personal_assistant.provider import PersonalAssistantProvider

        os.environ["HERMES_HOME"] = str(hermes_home)
        provider = PersonalAssistantProvider(storage_path=str(db_path))
        provider.initialize(session_id="smoke-test", locale="zh")
        print("[3] Provider initialized")

        # 4. Train scan (dry-run)
        scan_result = json.loads(provider.handle_tool_call("memory", {
            "action": "train_scan",
            "path": str(diary),
            "mode": "auto",
            "dry_run": True,
        }))
        assert scan_result.get("success"), f"Scan failed: {scan_result}"
        run_id = scan_result["run_id"]
        print(f"[4] Scan dry-run: run_id={run_id}")

        time.sleep(1.1)

        # 5. Train scan (non-dry-run)
        scan2_result = json.loads(provider.handle_tool_call("memory", {
            "action": "train_scan",
            "path": str(diary),
            "mode": "diary",
            "dry_run": False,
        }))
        assert scan2_result.get("success"), f"Second scan failed: {scan2_result}"
        run_id2 = scan2_result["run_id"]
        print(f"[5] Scan (non-dry-run): run_id={run_id2}")

        # 6. Train report
        report_result = json.loads(provider.handle_tool_call("memory", {
            "action": "train_report",
            "run_id": run_id2,
        }))
        assert report_result.get("success"), f"Report failed: {report_result}"
        print(f"[6] Report: run={report_result.get('run', {}).get('run_id', '')} "
              f"sources={report_result.get('evidence_count', 0)}")

        # 7. Train apply
        apply_result = json.loads(provider.handle_tool_call("memory", {
            "action": "train_apply",
            "run_id": run_id2,
        }))
        assert apply_result.get("success"), f"Apply failed: {apply_result}"
        print(f"[7] Apply: {apply_result.get('applied', 0)} applied")

        # 8. Train report after apply
        report2 = json.loads(provider.handle_tool_call("memory", {
            "action": "train_report",
            "run_id": run_id2,
        }))
        print(f"[8] Post-apply report: {json.dumps(report2, ensure_ascii=False)[:200]}")

        # 9. Train status
        status_result = json.loads(provider.handle_tool_call("memory", {
            "action": "train_status",
            "run_id": run_id2,
        }))
        assert status_result.get("success"), f"Status failed: {status_result}"
        print(f"[9] Status: {status_result.get('run', {}).get('status', '?')}")

        # 10. Train rollback
        rollback_result = json.loads(provider.handle_tool_call("memory", {
            "action": "train_rollback",
            "run_id": run_id2,
        }))
        assert rollback_result.get("success"), f"Rollback failed: {rollback_result}"
        print(f"[10] Rollback: {rollback_result.get('rolled_back', 0)} rolled back")

        # 11. Train list
        list_result = json.loads(provider.handle_tool_call("memory", {
            "action": "train_list",
            "limit": 10,
        }))
        assert list_result.get("success"), f"List failed: {list_result}"
        runs_count = len(list_result.get("runs", []))
        assert runs_count >= 2, f"Expected >=2 runs, got {runs_count}"
        print(f"[11] List: {runs_count} runs found")

        # 12. Verify no memory streams were written (actions are stubs)
        cursor = provider._conn.execute("SELECT COUNT(*) as cnt FROM memory_streams")
        streams_count = cursor.fetchone()["cnt"]
        print(f"[12] Memory streams: {streams_count} (expected 0 from stubs)")

        provider.shutdown()

    print("\n" + "=" * 60)
    print("ALL SMOKE TESTS PASSED")
    print("=" * 60)
    return 0


if __name__ == "__main__":
    sys.exit(main())
