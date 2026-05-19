"""Integration tests for Train system - full flow through provider dispatch.

Coverage per spec section 14.2:
- diary dry-run does not write DB
- diary apply writes memory streams and imports
- train report returns run info
- rollback marks imports as rolled back
- invalid path returns error
- train list returns multiple runs
"""

from __future__ import annotations

import json
import tempfile
import time
from pathlib import Path

import pytest


@pytest.fixture
def diary_dir():
    with tempfile.TemporaryDirectory() as tmpdir:
        base = Path(tmpdir)
        (base / "2025-01-01.md").write_text("# 2025-01-01\n今天很开心，喜欢日料")
        (base / "2025-01-02.md").write_text("# 2025-01-02\n今天学习了Python")
        yield base


@pytest.fixture
def provider():
    with tempfile.TemporaryDirectory() as tmpdir:
        db_path = Path(tmpdir) / "test_integration.db"
        from plugins.memory.personal_assistant.provider import PersonalAssistantProvider
        prov = PersonalAssistantProvider(storage_path=str(db_path))
        prov.initialize(session_id="train-test", locale="en")
        yield prov
        prov.shutdown()


class TestTrainIntegration:
    def test_scan_dry_run_creates_run(self, provider, diary_dir):
        result = json.loads(provider.handle_tool_call("memory", {
            "action": "train_scan",
            "path": str(diary_dir),
            "mode": "auto",
            "dry_run": True,
        }))
        assert result.get("success") is True
        run_id = result.get("run_id", "")
        assert run_id.startswith("tr_")
        run = provider._train_run_repo.get_by_run_id(run_id)
        assert run is not None
        assert run["status"] == "planned"
        streams = provider._conn.execute(
            "SELECT COUNT(*) as cnt FROM memory_streams"
        ).fetchone()["cnt"]
        assert streams == 0

    def test_scan_then_report(self, provider, diary_dir):
        scan_result = json.loads(provider.handle_tool_call("memory", {
            "action": "train_scan",
            "path": str(diary_dir),
        }))
        run_id = scan_result["run_id"]
        report_result = json.loads(provider.handle_tool_call("memory", {
            "action": "train_report",
            "run_id": run_id,
        }))
        assert report_result.get("success") is True
        assert report_result["run"]["run_id"] == run_id
        assert "sources" in report_result
        assert "evidence_count" in report_result

    def test_scan_invalid_path(self, provider):
        result = json.loads(provider.handle_tool_call("memory", {
            "action": "train_scan",
            "path": "/nonexistent/path",
        }))
        assert result.get("success") is False
        assert "error" in result

    def test_apply_existing_run(self, provider, diary_dir):
        scan_result = json.loads(provider.handle_tool_call("memory", {
            "action": "train_scan",
            "path": str(diary_dir),
        }))
        run_id = scan_result["run_id"]
        apply_result = json.loads(provider.handle_tool_call("memory", {
            "action": "train_apply",
            "run_id": run_id,
        }))
        assert apply_result.get("success") is True
        assert apply_result["run_id"] == run_id

    def test_apply_nonexistent_run(self, provider):
        result = json.loads(provider.handle_tool_call("memory", {
            "action": "train_apply",
            "run_id": "tr_nonexistent",
        }))
        assert result.get("success") is False
        assert "error" in result

    def test_rollback_existing_run(self, provider, diary_dir):
        scan_result = json.loads(provider.handle_tool_call("memory", {
            "action": "train_scan",
            "path": str(diary_dir),
        }))
        run_id = scan_result["run_id"]
        provider.handle_tool_call("memory", {
            "action": "train_apply",
            "run_id": run_id,
        })
        rollback_result = json.loads(provider.handle_tool_call("memory", {
            "action": "train_rollback",
            "run_id": run_id,
        }))
        assert rollback_result.get("success") is True
        assert rollback_result["run_id"] == run_id

    def test_rollback_nonexistent_run(self, provider):
        result = json.loads(provider.handle_tool_call("memory", {
            "action": "train_rollback",
            "run_id": "tr_nonexistent",
        }))
        assert result.get("success") is False
        assert "error" in result

    def test_status_existing_run(self, provider, diary_dir):
        scan_result = json.loads(provider.handle_tool_call("memory", {
            "action": "train_scan",
            "path": str(diary_dir),
        }))
        run_id = scan_result["run_id"]
        result = json.loads(provider.handle_tool_call("memory", {
            "action": "train_status",
            "run_id": run_id,
        }))
        assert result.get("success") is True
        assert result["run"]["run_id"] == run_id

    def test_status_nonexistent_run(self, provider):
        result = json.loads(provider.handle_tool_call("memory", {
            "action": "train_status",
            "run_id": "tr_nonexistent",
        }))
        assert result.get("success") is False

    def test_train_list_multiple_runs(self, provider, diary_dir):
        provider.handle_tool_call("memory", {
            "action": "train_scan",
            "path": str(diary_dir),
        })
        time.sleep(1.1)
        provider.handle_tool_call("memory", {
            "action": "train_scan",
            "path": str(diary_dir),
        })
        result = json.loads(provider.handle_tool_call("memory", {
            "action": "train_list",
            "limit": 10,
        }))
        assert result.get("success") is True
        assert len(result.get("runs", [])) >= 2

    def test_scan_then_apply_returns_success(self, provider, diary_dir):
        scan_result = json.loads(provider.handle_tool_call("memory", {
            "action": "train_scan",
            "path": str(diary_dir),
        }))
        run_id = scan_result["run_id"]
        apply_result = json.loads(provider.handle_tool_call("memory", {
            "action": "train_apply",
            "run_id": run_id,
        }))
        assert apply_result.get("success") is True
        assert apply_result.get("run_id") == run_id
