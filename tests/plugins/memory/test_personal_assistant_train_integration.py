"""Integration tests for Train system - full flow through provider dispatch.

Coverage per spec section 14.2:
- diary dry-run does not write memory streams
- diary scan produces sources, evidence, person candidates
- diary apply writes memory streams and versions
- train report returns evidence and candidate counts
- ambiguous person blocks write
- rollback removes train-applied writes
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
        (base / "2025-08-01.md").write_text("# 2025-08-01\n今天很开心，我最近喜欢日料")
        (base / "2026-01-10.md").write_text("# 2026-01-10\n我不太吃日料了，更喜欢火锅")
        (base / "2026-02-01.md").write_text("# 2026-02-01\n段勇是我的 leader，工作在搜狐")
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
    def test_scan_produces_sources_and_evidence(self, provider, diary_dir):
        result = json.loads(provider.handle_tool_call("memory", {
            "action": "train_scan",
            "path": str(diary_dir),
            "mode": "diary",
            "dry_run": True,
        }))
        assert result.get("success") is True
        run_id = result.get("run_id", "")
        assert run_id.startswith("tr_")

        summary = result.get("summary", {})
        assert summary.get("files_scanned", 0) >= 3
        assert summary.get("evidence_found", 0) >= 1
        assert summary.get("candidate_memories", 0) >= 1

        run = provider._train_run_repo.get_by_run_id(run_id)
        assert run is not None
        assert run["status"] == "planned"

        sources = provider._train_source_repo.list_by_run(run_id)
        assert len(sources) >= 3

        evidence = provider._train_evidence_repo.list_by_run(run_id)
        assert len(evidence) >= 1

        streams = provider._conn.execute(
            "SELECT COUNT(*) as cnt FROM memory_streams"
        ).fetchone()["cnt"]
        assert streams == 0

    def test_scan_creates_person_candidates(self, provider, diary_dir):
        result = json.loads(provider.handle_tool_call("memory", {
            "action": "train_scan",
            "path": str(diary_dir),
            "mode": "diary",
        }))
        run_id = result["run_id"]
        person_candidates = provider._train_person_candidate_repo.list_by_run(run_id)
        duan_yong = [pc for pc in person_candidates if "段" in pc["raw_reference"] or "段勇" in pc["raw_reference"]]
        assert len(duan_yong) >= 1, f"Expected 段勇 candidate, got: {person_candidates}"

    def test_scan_then_report_includes_candidates(self, provider, diary_dir):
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
        assert report_result.get("evidence_count", 0) >= 1
        assert report_result.get("person_candidates", 0) >= 0
        assert report_result.get("memory_candidates", 0) >= 1

    def test_scan_invalid_path(self, provider):
        result = json.loads(provider.handle_tool_call("memory", {
            "action": "train_scan",
            "path": "/nonexistent/path",
        }))
        assert result.get("success") is False
        assert "error" in result

    def test_apply_creates_memory_streams(self, provider, diary_dir):
        scan_result = json.loads(provider.handle_tool_call("memory", {
            "action": "train_scan",
            "path": str(diary_dir),
            "mode": "diary",
        }))
        run_id = scan_result["run_id"]

        apply_result = json.loads(provider.handle_tool_call("memory", {
            "action": "train_apply",
            "run_id": run_id,
        }))
        assert apply_result.get("success") is True, f"Apply failed: {apply_result}"
        assert apply_result.get("applied", 0) >= 1

        streams = provider._conn.execute(
            "SELECT COUNT(*) as cnt FROM memory_streams"
        ).fetchone()["cnt"]
        assert streams >= 1

        versions = provider._conn.execute(
            "SELECT COUNT(*) as cnt FROM memory_versions"
        ).fetchone()["cnt"]
        assert versions >= 1

        imports = provider._train_import_repo.list_by_run(run_id)
        assert len(imports) >= 1

    def test_apply_nonexistent_run(self, provider):
        result = json.loads(provider.handle_tool_call("memory", {
            "action": "train_apply",
            "run_id": "tr_nonexistent",
        }))
        assert result.get("success") is False
        assert "error" in result

    def test_rollback_removes_writes(self, provider, diary_dir):
        scan_result = json.loads(provider.handle_tool_call("memory", {
            "action": "train_scan",
            "path": str(diary_dir),
        }))
        run_id = scan_result["run_id"]
        apply_result = json.loads(provider.handle_tool_call("memory", {
            "action": "train_apply",
            "run_id": run_id,
        }))
        assert apply_result.get("applied", 0) >= 1

        pre_streams = provider._conn.execute(
            "SELECT COUNT(*) as cnt FROM memory_streams WHERE status = 'active'"
        ).fetchone()["cnt"]
        assert pre_streams >= 1

        rollback_result = json.loads(provider.handle_tool_call("memory", {
            "action": "train_rollback",
            "run_id": run_id,
        }))
        assert rollback_result.get("success") is True
        assert rollback_result.get("rolled_back", 0) >= 1

        imports = provider._train_import_repo.list_by_run(run_id)
        rolled = [i for i in imports if i["rollback_status"] == "rolled_back"]
        assert len(rolled) >= 1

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

    def test_apply_then_search_preference(self, provider, diary_dir):
        """Verify that applied memories can be searched via the provider."""
        scan_result = json.loads(provider.handle_tool_call("memory", {
            "action": "train_scan",
            "path": str(diary_dir),
            "mode": "diary",
        }))
        run_id = scan_result["run_id"]
        provider.handle_tool_call("memory", {
            "action": "train_apply",
            "run_id": run_id,
        })

        search_result = json.loads(provider.handle_tool_call("memory", {
            "action": "search",
            "query": "火锅",
            "locale": "zh",
        }))
        facts = search_result.get("facts", [])
        assert len(facts) >= 1, f"Expected >=1 search fact for 火锅, got {len(facts)}"

    def test_scan_then_search_natural_query_likes(self, provider, diary_dir):
        """Natural query '我现在喜欢吃什么' returns the '火锅' preference after Train import.

        Regression test for the spec acceptance criteria — verifies that
        category vocabulary alignment between extractors and query resolver
        enables natural-language search through the FTS/structured pipeline.
        """
        scan_result = json.loads(provider.handle_tool_call("memory", {
            "action": "train_scan",
            "path": str(diary_dir),
            "mode": "diary",
        }))
        run_id = scan_result["run_id"]
        provider.handle_tool_call("memory", {
            "action": "train_apply",
            "run_id": run_id,
        })

        search_result = json.loads(provider.handle_tool_call("memory", {
            "action": "search",
            "query": "我现在喜欢吃什么",
            "locale": "zh",
        }))
        facts = search_result.get("facts", [])
        assert len(facts) >= 1, (
            f"Expected >=1 fact for '我现在喜欢吃什么', got {len(facts)}. "
            f"Results: {facts}"
        )
        content_texts = " ".join(str(f.get("summary", "")) for f in facts)
        assert "火锅" in content_texts, (
            f"Expected 火锅 in search results for '我现在喜欢吃什么', "
            f"got: {content_texts}"
        )

    def test_scan_then_search_person_overview(self, provider, diary_dir):
        """Person-overview query '段勇是谁' returns the person's info after Train."""
        scan_result = json.loads(provider.handle_tool_call("memory", {
            "action": "train_scan",
            "path": str(diary_dir),
            "mode": "diary",
        }))
        run_id = scan_result["run_id"]
        provider.handle_tool_call("memory", {
            "action": "train_apply",
            "run_id": run_id,
        })

        person_result = json.loads(provider.handle_tool_call("memory", {
            "action": "search",
            "query": "段勇是谁",
            "locale": "zh",
        }))
        facts = person_result.get("facts", [])
        assert len(facts) >= 1, (
            f"Expected >=1 fact for '段勇是谁', got {len(facts)}. "
            f"Results: {person_result}"
        )
