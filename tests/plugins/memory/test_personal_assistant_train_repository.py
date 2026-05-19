"""Tests for train_repository.py - repository layer for Train tables."""

from __future__ import annotations

import json
import tempfile
from pathlib import Path

import pytest


@pytest.fixture
def db_path():
    with tempfile.TemporaryDirectory() as tmpdir:
        yield Path(tmpdir) / "test_train.db"


@pytest.fixture
def conn(db_path):
    import sqlite3
    c = sqlite3.connect(str(db_path))
    c.row_factory = sqlite3.Row
    base_dir = Path(__file__).parents[3] / "plugins" / "memory" / "personal_assistant"
    c.executescript((base_dir / "001_init_memory_schema.sql").read_text())
    # Apply general subjects schema for FK references
    c.executescript((base_dir / "005_general_memory_subjects.sql").read_text())
    train = base_dir / "010_memory_train.sql"
    if train.exists():
        c.executescript(train.read_text())
    c.commit()
    yield c
    c.close()


@pytest.fixture
def owner(conn):
    from plugins.memory.personal_assistant.repositories import AppUserRepository
    return AppUserRepository(conn).get_or_create(username="owner", display_name="Owner")


@pytest.fixture
def train_repo(conn):
    from plugins.memory.personal_assistant.train_repository import TrainRunRepository
    return TrainRunRepository(conn)


@pytest.fixture
def source_repo(conn):
    from plugins.memory.personal_assistant.train_repository import TrainSourceRepository
    return TrainSourceRepository(conn)


@pytest.fixture
def evidence_repo(conn):
    from plugins.memory.personal_assistant.train_repository import TrainEvidenceRepository
    return TrainEvidenceRepository(conn)


@pytest.fixture
def person_candidate_repo(conn):
    from plugins.memory.personal_assistant.train_repository import TrainPersonCandidateRepository
    return TrainPersonCandidateRepository(conn)


@pytest.fixture
def memory_candidate_repo(conn):
    from plugins.memory.personal_assistant.train_repository import TrainMemoryCandidateRepository
    return TrainMemoryCandidateRepository(conn)


@pytest.fixture
def import_repo(conn):
    from plugins.memory.personal_assistant.train_repository import TrainImportRepository
    return TrainImportRepository(conn)


@pytest.fixture
def sample_run(conn, owner):
    from plugins.memory.personal_assistant.train_repository import TrainRunRepository
    repo = TrainRunRepository(conn)
    return repo.create(run_id="tr_fixture", owner_user_id=owner["id"],
                       source_path="/tmp/test", source_type="diary")


class TestTrainRunRepository:
    def test_create_run(self, train_repo, owner):
        run = train_repo.create(
            run_id="tr_001", owner_user_id=owner["id"],
            source_path="/tmp/test", source_type="diary",
        )
        assert run["run_id"] == "tr_001"
        assert run["status"] == "draft"
        assert run["dry_run"] == 1

    def test_get_by_run_id(self, train_repo, owner):
        train_repo.create(run_id="tr_002", owner_user_id=owner["id"],
                          source_path="/tmp/test", source_type="diary")
        run = train_repo.get_by_run_id("tr_002")
        assert run is not None
        assert run["source_path"] == "/tmp/test"

    def test_get_by_run_id_not_found(self, train_repo):
        assert train_repo.get_by_run_id("nonexistent") is None

    def test_list_runs(self, train_repo, owner):
        train_repo.create(run_id="tr_a", owner_user_id=owner["id"],
                          source_path="/tmp/a", source_type="diary")
        train_repo.create(run_id="tr_b", owner_user_id=owner["id"],
                          source_path="/tmp/b", source_type="project")
        runs = train_repo.list_runs(owner_user_id=owner["id"])
        assert len(runs) >= 2

    def test_update_status(self, train_repo, owner):
        train_repo.create(run_id="tr_003", owner_user_id=owner["id"],
                          source_path="/tmp/test", source_type="diary")
        train_repo.update_status("tr_003", "applied")
        run = train_repo.get_by_run_id("tr_003")
        assert run["status"] == "applied"

    def test_update_summary(self, train_repo, owner):
        train_repo.create(run_id="tr_004", owner_user_id=owner["id"],
                          source_path="/tmp/test", source_type="diary")
        train_repo.update_summary("tr_004", {"files_scanned": 10})
        run = train_repo.get_by_run_id("tr_004")
        assert json.loads(run["summary_json"])["files_scanned"] == 10

    def test_run_id_uniqueness(self, train_repo, owner):
        train_repo.create(run_id="tr_uniq", owner_user_id=owner["id"],
                          source_path="/tmp/a", source_type="diary")
        with pytest.raises(Exception):
            train_repo.create(run_id="tr_uniq", owner_user_id=owner["id"],
                              source_path="/tmp/b", source_type="diary")


class TestTrainSourceRepository:
    def test_create_source(self, source_repo, sample_run):
        src = source_repo.create(
            run_id=sample_run["run_id"], source_uri="/tmp/test/2025-01-01.md",
            source_kind="file", parser_type="markdown_diary",
        )
        assert src["id"] > 0

    def test_list_by_run(self, source_repo, sample_run):
        rid = sample_run["run_id"]
        source_repo.create(run_id=rid, source_uri="/tmp/a.md",
                           source_kind="file", parser_type="markdown_diary")
        source_repo.create(run_id=rid, source_uri="/tmp/b.md",
                           source_kind="file", parser_type="markdown_diary")
        assert len(source_repo.list_by_run(rid)) == 2

    def test_get_by_id(self, source_repo, sample_run):
        src = source_repo.create(run_id=sample_run["run_id"], source_uri="/tmp/test.md",
                                 source_kind="file", parser_type="markdown_diary")
        assert source_repo.get_by_id(src["id"])["source_uri"] == "/tmp/test.md"


class TestTrainEvidenceRepository:
    def _create_source(self, source_repo, run_id):
        return source_repo.create(run_id=run_id, source_uri="/tmp/test.md",
                                  source_kind="file", parser_type="markdown_diary")

    def test_create_evidence(self, evidence_repo, source_repo, sample_run):
        src = self._create_source(source_repo, sample_run["run_id"])
        ev = evidence_repo.create(
            run_id=sample_run["run_id"], source_id=src["id"],
            evidence_hash="abc123", evidence_text="今天很开心",
        )
        assert ev["id"] > 0
        assert ev["sensitivity"] == "normal"

    def test_list_by_run(self, evidence_repo, source_repo, sample_run):
        rid = sample_run["run_id"]
        src = self._create_source(source_repo, rid)
        evidence_repo.create(run_id=rid, source_id=src["id"],
                             evidence_hash="h1", evidence_text="ev1")
        evidence_repo.create(run_id=rid, source_id=src["id"],
                             evidence_hash="h2", evidence_text="ev2")
        assert len(evidence_repo.list_by_run(rid)) == 2

    def test_evidence_hash_dedup(self, evidence_repo, source_repo, sample_run):
        rid = sample_run["run_id"]
        src = self._create_source(source_repo, rid)
        evidence_repo.create(run_id=rid, source_id=src["id"],
                             evidence_hash="dup_hash", evidence_text="dup")
        assert evidence_repo.exists_hash("dup_hash", rid) is True

    def test_exists_hash_false(self, evidence_repo):
        assert evidence_repo.exists_hash("nonexistent", "tr_dedup") is False

    def test_count_by_run(self, evidence_repo, source_repo, sample_run):
        rid = sample_run["run_id"]
        src = self._create_source(source_repo, rid)
        evidence_repo.create(run_id=rid, source_id=src["id"],
                             evidence_hash="h1", evidence_text="ev1")
        evidence_repo.create(run_id=rid, source_id=src["id"],
                             evidence_hash="h2", evidence_text="ev2")
        assert evidence_repo.count_by_run(rid) == 2

    def test_list_by_run_with_sources(self, evidence_repo, source_repo, sample_run):
        rid = sample_run["run_id"]
        src = self._create_source(source_repo, rid)
        evidence_repo.create(run_id=rid, source_id=src["id"],
                             evidence_hash="hj1", evidence_text="join test")
        items = evidence_repo.list_by_run_with_sources(rid)
        assert len(items) >= 1


class TestTrainPersonCandidateRepository:
    def _create_source(self, source_repo, run_id):
        return source_repo.create(run_id=run_id, source_uri="/tmp/test.md",
                                  source_kind="file", parser_type="markdown_diary")

    def _create_evidence(self, evidence_repo, source_repo, run_id):
        src = self._create_source(source_repo, run_id)
        return evidence_repo.create(run_id=run_id, source_id=src["id"],
                                    evidence_hash=f"ev_{run_id}", evidence_text="test evidence")

    def test_create_and_list(self, person_candidate_repo, evidence_repo, source_repo, sample_run):
        rid = sample_run["run_id"]
        ev = self._create_evidence(evidence_repo, source_repo, rid)
        pc = person_candidate_repo.create(
            run_id=rid, evidence_id=ev["id"],
            raw_reference="Emma", normalized_reference="emma",
            candidate_type="explicit_name", resolution_status="resolved",
        )
        assert pc["id"] > 0
        assert len(person_candidate_repo.list_by_run(rid)) == 1

    def test_update_resolution(self, person_candidate_repo, evidence_repo, source_repo, sample_run, owner, conn):
        from plugins.memory.personal_assistant.repositories import PersonRepository
        person = PersonRepository(conn).create(owner_user_id=owner["id"], display_name="Emma Chen")
        rid = sample_run["run_id"]
        ev = self._create_evidence(evidence_repo, source_repo, rid)
        pc = person_candidate_repo.create(
            run_id=rid, evidence_id=ev["id"],
            raw_reference="Emma", normalized_reference="emma",
            candidate_type="explicit_name", resolution_status="new_candidate",
        )
        person_candidate_repo.update_resolution(pc["id"], "resolved", resolved_person_id=person["id"])
        updated = person_candidate_repo.get_by_id(pc["id"])
        assert updated["resolution_status"] == "resolved"
        assert updated["resolved_person_id"] == person["id"]

    def test_count_by_status(self, person_candidate_repo, evidence_repo, source_repo, sample_run):
        rid = sample_run["run_id"]
        ev = self._create_evidence(evidence_repo, source_repo, rid)
        person_candidate_repo.create(
            run_id=rid, evidence_id=ev["id"],
            raw_reference="Emma", normalized_reference="emma",
            candidate_type="explicit_name", resolution_status="resolved",
        )
        counts = person_candidate_repo.count_by_status(rid)
        assert "resolved" in counts


class TestTrainMemoryCandidateRepository:
    def _create_source(self, source_repo, run_id):
        return source_repo.create(run_id=run_id, source_uri="/tmp/test.md",
                                  source_kind="file", parser_type="markdown_diary")

    def _create_evidence(self, evidence_repo, source_repo, run_id):
        src = self._create_source(source_repo, run_id)
        return evidence_repo.create(run_id=run_id, source_id=src["id"],
                                    evidence_hash=f"ev_{run_id}", evidence_text="test evidence")

    def test_create_and_list(self, memory_candidate_repo, evidence_repo, source_repo, sample_run):
        rid = sample_run["run_id"]
        ev = self._create_evidence(evidence_repo, source_repo, rid)
        mc = memory_candidate_repo.create(
            run_id=rid, evidence_id=ev["id"],
            category_code="personal_basic",
            content_json={"zh": "我喜欢吃日料"},
            write_action="create_stream",
        )
        assert mc["id"] > 0
        assert len(memory_candidate_repo.list_by_run(rid)) == 1

    def test_update_decision(self, memory_candidate_repo, evidence_repo, source_repo, sample_run):
        rid = sample_run["run_id"]
        ev = self._create_evidence(evidence_repo, source_repo, rid)
        mc = memory_candidate_repo.create(
            run_id=rid, evidence_id=ev["id"],
            category_code="personal_basic",
            content_json={"zh": "test"},
            write_action="create_stream",
        )
        memory_candidate_repo.update_decision(mc["id"], "applied")
        assert memory_candidate_repo.get_by_id(mc["id"])["decision_status"] == "applied"

    def test_count_by_action(self, memory_candidate_repo, evidence_repo, source_repo, sample_run):
        rid = sample_run["run_id"]
        ev = self._create_evidence(evidence_repo, source_repo, rid)
        memory_candidate_repo.create(
            run_id=rid, evidence_id=ev["id"],
            category_code="personal_basic",
            content_json={"zh": "test"},
            write_action="create_stream",
        )
        counts = memory_candidate_repo.count_by_action(rid)
        assert "create_stream" in counts


class TestTrainImportRepository:
    def _create_source(self, source_repo, run_id):
        return source_repo.create(run_id=run_id, source_uri="/tmp/test.md",
                                  source_kind="file", parser_type="markdown_diary")

    def _create_evidence(self, evidence_repo, source_repo, run_id):
        src = self._create_source(source_repo, run_id)
        return evidence_repo.create(run_id=run_id, source_id=src["id"],
                                    evidence_hash=f"ev_{run_id}", evidence_text="test evidence")

    def _create_mc(self, memory_candidate_repo, evidence_repo, source_repo, run_id):
        ev = self._create_evidence(evidence_repo, source_repo, run_id)
        return memory_candidate_repo.create(
            run_id=run_id, evidence_id=ev["id"],
            category_code="personal_basic",
            content_json={"zh": "test"},
            write_action="create_stream",
        )

    def test_create_import(self, import_repo, memory_candidate_repo, evidence_repo, source_repo, sample_run):
        rid = sample_run["run_id"]
        mc = self._create_mc(memory_candidate_repo, evidence_repo, source_repo, rid)
        imp = import_repo.create(run_id=rid, candidate_id=mc["id"], action="create_stream")
        assert imp["id"] > 0
        assert imp["rollback_status"] == "active"

    def test_list_by_run(self, import_repo, memory_candidate_repo, evidence_repo, source_repo, sample_run):
        rid = sample_run["run_id"]
        mc1 = self._create_mc(memory_candidate_repo, evidence_repo, source_repo, rid)
        import_repo.create(run_id=rid, candidate_id=mc1["id"], action="create_stream")
        mc2 = self._create_mc(memory_candidate_repo, evidence_repo, source_repo, rid)
        import_repo.create(run_id=rid, candidate_id=mc2["id"], action="add_historical_version")
        assert len(import_repo.list_by_run(rid)) == 2

    def test_update_rollback(self, import_repo, memory_candidate_repo, evidence_repo, source_repo, sample_run):
        rid = sample_run["run_id"]
        mc = self._create_mc(memory_candidate_repo, evidence_repo, source_repo, rid)
        imp = import_repo.create(run_id=rid, candidate_id=mc["id"], action="create_stream")
        import_repo.update_rollback_status(imp["id"], "rolled_back", reason="test")
        assert len(import_repo.list_active_by_run(rid)) == 0
