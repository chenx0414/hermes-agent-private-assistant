"""Tests for train_applier.py - transactional write execution for Train."""

from __future__ import annotations

import tempfile
from pathlib import Path

import pytest

from plugins.memory.personal_assistant.train_models import MemoryCandidate


@pytest.fixture
def db_setup():
    with tempfile.TemporaryDirectory() as tmpdir:
        db_path = Path(tmpdir) / "test_applier.db"
        import sqlite3
        conn = sqlite3.connect(str(db_path))
        conn.row_factory = sqlite3.Row
        base_dir = Path(__file__).parents[3] / "plugins" / "memory" / "personal_assistant"
        conn.executescript((base_dir / "001_init_memory_schema.sql").read_text())
        conn.executescript((base_dir / "005_general_memory_subjects.sql").read_text())
        # Add columns that provider._ensure_general_memory_subjects_schema adds inline
        for alter_sql in (
            "ALTER TABLE memory_streams ADD COLUMN subject_kind TEXT NOT NULL DEFAULT 'person'",
            "ALTER TABLE memory_streams ADD COLUMN memory_subject_id INTEGER",
            "ALTER TABLE memory_streams ADD COLUMN context_json TEXT NOT NULL DEFAULT '{}'",
        ):
            try:
                conn.execute(alter_sql)
            except Exception:
                pass
        conn.executescript((base_dir / "006_general_memory_view_columns.sql").read_text())
        conn.executescript((base_dir / "010_memory_train.sql").read_text())
        conn.commit()
        from plugins.memory.personal_assistant.repositories import AppUserRepository
        owner = AppUserRepository(conn).get_or_create(username="owner", display_name="Owner")
        yield conn, owner
        conn.close()


class TestTrainApplier:
    def test_apply_empty(self, db_setup):
        from plugins.memory.personal_assistant.train_applier import TrainApplier
        conn, owner = db_setup
        result = TrainApplier(conn).apply_safe("tr_test", [], owner["id"])
        assert result["applied"] == 0

    def test_apply_invalid_owner(self, db_setup):
        from plugins.memory.personal_assistant.train_applier import TrainApplier
        conn, _ = db_setup
        result = TrainApplier(conn).apply_safe("tr_test", [], 9999)
        assert not result.get("success", True)

    def test_apply_personal_candidate(self, db_setup):
        from plugins.memory.personal_assistant.train_applier import TrainApplier
        from plugins.memory.personal_assistant.train_repository import TrainRunRepository
        conn, owner = db_setup
        TrainRunRepository(conn).create(run_id="tr_a1", owner_user_id=owner["id"], source_path="/tmp/test", source_type="diary")
        cand = MemoryCandidate(category_code="personal_basic", content_json={"zh": "我喜欢吃日料"}, write_action="create_stream", evidence_text="test", source_uri="/tmp/d.md", confidence=0.9)
        result = TrainApplier(conn).apply_safe("tr_a1", [cand], owner["id"])
        assert result.get("errors") == [], f"Errors: {result.get('errors')}"
        assert result["applied"] >= 1
        # Verify stream was created
        streams = conn.execute("SELECT id FROM memory_streams WHERE owner_user_id = ?", (owner["id"],)).fetchall()
        assert len(streams) >= 1

    def test_apply_creates_imports(self, db_setup):
        from plugins.memory.personal_assistant.train_applier import TrainApplier
        from plugins.memory.personal_assistant.train_repository import TrainRunRepository, TrainImportRepository
        conn, owner = db_setup
        TrainRunRepository(conn).create(run_id="tr_a2", owner_user_id=owner["id"], source_path="/tmp/test", source_type="diary")
        cand = MemoryCandidate(category_code="interest", content_json={"zh": "喜欢火锅"}, write_action="create_stream", evidence_text="test", source_uri="/tmp/d.md", confidence=0.9)
        TrainApplier(conn).apply_safe("tr_a2", [cand], owner["id"])
        assert len(TrainImportRepository(conn).list_by_run("tr_a2")) >= 1

    def test_apply_updates_run_status(self, db_setup):
        from plugins.memory.personal_assistant.train_applier import TrainApplier
        from plugins.memory.personal_assistant.train_repository import TrainRunRepository
        conn, owner = db_setup
        run_repo = TrainRunRepository(conn)
        run_repo.create(run_id="tr_st", owner_user_id=owner["id"], source_path="/tmp/test", source_type="diary")
        cand = MemoryCandidate(category_code="personal_basic", content_json={"zh": "test"}, write_action="create_stream", evidence_text="t", source_uri="/tmp/d.md", confidence=0.9)
        TrainApplier(conn).apply_safe("tr_st", [cand], owner["id"])
        assert run_repo.get_by_run_id("tr_st")["status"] in ("applied", "partially_applied")
