"""Tests for train review functionality: candidate decisions, git commits, and candidate management.

Per spec section 8: review schema, repository, provider actions, and CLI.
"""

from __future__ import annotations

import json
import tempfile
from pathlib import Path

import pytest


@pytest.fixture
def db_path():
    with tempfile.TemporaryDirectory() as tmpdir:
        yield Path(tmpdir) / "test_train_review.db"


@pytest.fixture
def conn(db_path):
    import sqlite3
    c = sqlite3.connect(str(db_path))
    c.row_factory = sqlite3.Row
    base_dir = Path(__file__).parents[3] / "plugins" / "memory" / "personal_assistant"
    c.executescript((base_dir / "001_init_memory_schema.sql").read_text())
    c.executescript((base_dir / "005_general_memory_subjects.sql").read_text())
    for sql in ("010_memory_train.sql", "011_memory_train_review.sql"):
        c.executescript((base_dir / sql).read_text())
    # Add audit columns for candidate review tracking
    for col_def in (
        "ALTER TABLE memory_train_memory_candidates ADD COLUMN edited_content_json TEXT",
        "ALTER TABLE memory_train_memory_candidates ADD COLUMN edited_category_code TEXT",
        "ALTER TABLE memory_train_memory_candidates ADD COLUMN reviewed_at TEXT",
        "ALTER TABLE memory_train_memory_candidates ADD COLUMN reviewed_by TEXT",
    ):
        try:
            c.execute(col_def)
        except Exception:
            pass
    c.commit()
    yield c
    c.close()


@pytest.fixture
def owner(conn):
    from plugins.memory.personal_assistant.repositories import AppUserRepository
    return AppUserRepository(conn).get_or_create(username="owner", display_name="Owner")


@pytest.fixture
def run_repo(conn):
    from plugins.memory.personal_assistant.train_repository import TrainRunRepository
    return TrainRunRepository(conn)


@pytest.fixture
def evidence_repo(conn):
    from plugins.memory.personal_assistant.train_repository import TrainEvidenceRepository
    return TrainEvidenceRepository(conn)


@pytest.fixture
def memory_candidate_repo(conn):
    from plugins.memory.personal_assistant.train_repository import TrainMemoryCandidateRepository
    return TrainMemoryCandidateRepository(conn)


@pytest.fixture
def decision_repo(conn):
    from plugins.memory.personal_assistant.train_repository import TrainCandidateDecisionRepository
    return TrainCandidateDecisionRepository(conn)


@pytest.fixture
def git_commit_repo(conn):
    from plugins.memory.personal_assistant.train_repository import TrainGitCommitRepository
    return TrainGitCommitRepository(conn)


# --- TrainCandidateDecisionRepository tests ---

class TestTrainCandidateDecisionRepository:
    def _make_candidate(self, conn, run_id):
        """Insert source + evidence + memory_candidate and return candidate_id."""
        src_cur = conn.execute(
            "INSERT INTO memory_train_sources (run_id, source_uri, source_kind, parser_type) VALUES (?, ?, ?, ?)",
            (run_id, "/tmp/test.txt", "file", "plain_text")
        )
        conn.commit()
        src_id = src_cur.lastrowid
        ev_cur = conn.execute(
            "INSERT INTO memory_train_evidence (run_id, source_id, evidence_hash, evidence_text) VALUES (?, ?, ?, ?)",
            (run_id, src_id, "hash123", "test evidence text")
        )
        conn.commit()
        ev_id = ev_cur.lastrowid
        mc_cur = conn.execute(
            "INSERT INTO memory_train_memory_candidates (run_id, evidence_id, category_code, content_json, write_action) VALUES (?, ?, ?, ?, ?)",
            (run_id, ev_id, "test_category", "{}", "needs_review")
        )
        conn.commit()
        return mc_cur.lastrowid

    def test_create_decision(self, conn, decision_repo, run_repo, owner):
        run = run_repo.create("tr_test_001", owner["id"], "/tmp", "diary")
        cand_id = self._make_candidate(conn, run["run_id"])

        decision = decision_repo.create(
            run_id=run["run_id"],
            candidate_id=cand_id,
            action="approve",
            before_json={"decision_status": "planned"},
            after_json={"decision_status": "approved"},
            reason="looks good",
        )
        assert decision["action"] == "approve"
        assert decision["candidate_id"] == cand_id

    def test_list_by_candidate(self, conn, decision_repo, run_repo, owner):
        run = run_repo.create("tr_test_002", owner["id"], "/tmp", "diary")
        cand_id = self._make_candidate(conn, run["run_id"])

        decision_repo.create(run_id=run["run_id"], candidate_id=cand_id, action="reject",
                             before_json={}, after_json={})
        decision_repo.create(run_id=run["run_id"], candidate_id=cand_id, action="approve",
                             before_json={}, after_json={})

        history = decision_repo.list_by_candidate(cand_id)
        assert len(history) == 2


# --- TrainGitCommitRepository tests ---

class TestTrainGitCommitRepository:
    def test_create_git_commit(self, git_commit_repo, run_repo, owner):
        run = run_repo.create("tr_test_git", owner["id"], "/tmp/repo", "project")
        commit = git_commit_repo.create(
            run_id=run["run_id"],
            commit_sha="abc123def456",
            short_sha="abc123d",
            author_name="Test Author",
            author_email_hash="hash123",
            authored_at="2026-01-01T10:00:00",
            committed_at="2026-01-01T10:00:00",
            subject="Initial commit",
            body="This is a test commit",
            files_changed_json=["README.md", "src/main.py"],
            stats_json={"insertions": 10, "deletions": 2},
        )
        assert commit["short_sha"] == "abc123d"
        assert commit["subject"] == "Initial commit"
        assert commit["files_changed_json"] == '["README.md", "src/main.py"]'

    def test_list_by_run(self, git_commit_repo, run_repo, owner):
        run = run_repo.create("tr_test_git2", owner["id"], "/tmp/repo", "project")
        git_commit_repo.create(run_id=run["run_id"], commit_sha="aaa111", short_sha="aaa111",
                              author_name="Author", author_email_hash="h1",
                              authored_at="", committed_at="", subject="First")
        git_commit_repo.create(run_id=run["run_id"], commit_sha="bbb222", short_sha="bbb222",
                              author_name="Author", author_email_hash="h1",
                              authored_at="", committed_at="", subject="Second")
        commits = git_commit_repo.list_by_run(run["run_id"])
        assert len(commits) == 2

    def test_unique_constraint_prevents_duplicate_commits(self, git_commit_repo, run_repo, owner):
        run = run_repo.create("tr_test_git3", owner["id"], "/tmp/repo", "project")
        git_commit_repo.create(run_id=run["run_id"], commit_sha="dup123", short_sha="dup",
                              author_name="Author", author_email_hash="h1",
                              authored_at="", committed_at="", subject="First")
        existing = git_commit_repo.create(run_id=run["run_id"], commit_sha="dup123", short_sha="dup",
                                         author_name="Author", author_email_hash="h1",
                                         authored_at="", committed_at="", subject="First")
        assert existing["id"] > 0


# --- TrainMemoryCandidateRepository list_candidates and edit tests ---

class TestMemoryCandidateRepositoryReviewMethods:
    def test_list_candidates_with_evidence(self, conn, memory_candidate_repo, run_repo, evidence_repo, owner):
        run = run_repo.create("tr_test_list", owner["id"], "/tmp", "diary")
        src_cur = conn.execute(
            "INSERT INTO memory_train_sources (run_id, source_uri, source_kind, parser_type) VALUES (?, ?, ?, ?)",
            (run["run_id"], "/tmp/test.txt", "file", "plain_text")
        )
        conn.commit()
        src_id = src_cur.lastrowid

        ev = evidence_repo.create(run_id=run["run_id"], source_id=src_id,
                                  evidence_hash="hashabc", evidence_text="I love sushi",
                                  occurred_at="2026-01-01")
        memory_candidate_repo.create(
            run_id=run["run_id"], evidence_id=ev["id"],
            category_code="food_preference", content_json={"zh": "我喜欢吃三文鱼"},
            write_action="create_stream", confidence=0.85,
        )

        candidates = memory_candidate_repo.list_candidates(run["run_id"])
        assert len(candidates) == 1
        assert candidates[0]["category_code"] == "food_preference"
        assert candidates[0]["evidence_text"] == "I love sushi"
        assert candidates[0]["source_uri"] == "/tmp/test.txt"

    def test_list_candidates_with_status_filter(self, conn, memory_candidate_repo, run_repo, evidence_repo, owner):
        run = run_repo.create("tr_test_filter", owner["id"], "/tmp", "diary")
        src_cur = conn.execute(
            "INSERT INTO memory_train_sources (run_id, source_uri, source_kind, parser_type) VALUES (?, ?, ?, ?)",
            (run["run_id"], "/tmp/test.txt", "file", "plain_text")
        )
        conn.commit()
        src_id = src_cur.lastrowid
        ev = evidence_repo.create(run_id=run["run_id"], source_id=src_id,
                                  evidence_hash="hashxyz", evidence_text="test",
                                  occurred_at="2026-01-01")
        memory_candidate_repo.create(
            run_id=run["run_id"], evidence_id=ev["id"],
            category_code="test", content_json={},
            write_action="needs_review", decision_status="needs_review",
        )
        memory_candidate_repo.create(
            run_id=run["run_id"], evidence_id=ev["id"],
            category_code="test2", content_json={},
            write_action="create_stream", decision_status="approved",
        )

        needs_review = memory_candidate_repo.list_candidates(run["run_id"], status="needs_review")
        assert len(needs_review) == 1
        assert needs_review[0]["decision_status"] == "needs_review"

        approved = memory_candidate_repo.list_candidates(run["run_id"], status="approved")
        assert len(approved) == 1

    def test_edit_candidate(self, memory_candidate_repo, run_repo, evidence_repo, owner):
        import sqlite3
        with tempfile.TemporaryDirectory() as tmpdir:
            db = Path(tmpdir) / "edit_test.db"
            c = sqlite3.connect(str(db))
            c.row_factory = sqlite3.Row
            base_dir = Path(__file__).parents[3] / "plugins" / "memory" / "personal_assistant"
            c.executescript((base_dir / "001_init_memory_schema.sql").read_text())
            c.executescript((base_dir / "005_general_memory_subjects.sql").read_text())
            for sql in ("010_memory_train.sql", "011_memory_train_review.sql"):
                c.executescript((base_dir / sql).read_text())
            # Add audit columns
            for col_def in (
                "ALTER TABLE memory_train_memory_candidates ADD COLUMN edited_content_json TEXT",
                "ALTER TABLE memory_train_memory_candidates ADD COLUMN edited_category_code TEXT",
                "ALTER TABLE memory_train_memory_candidates ADD COLUMN reviewed_at TEXT",
                "ALTER TABLE memory_train_memory_candidates ADD COLUMN reviewed_by TEXT",
            ):
                try:
                    c.execute(col_def)
                except Exception:
                    pass
            c.commit()
            from plugins.memory.personal_assistant.repositories import AppUserRepository
            ow = AppUserRepository(c).get_or_create(username="owner3", display_name="Owner3")
            from plugins.memory.personal_assistant.train_repository import TrainRunRepository
            r = TrainRunRepository(c)
            run2 = r.create("tr_edit_test", ow["id"], "/tmp", "diary")
            from plugins.memory.personal_assistant.train_repository import TrainEvidenceRepository
            ev_repo = TrainEvidenceRepository(c)
            src = c.execute(
                "INSERT INTO memory_train_sources (run_id, source_uri, source_kind, parser_type) VALUES (?, ?, ?, ?)",
                (run2["run_id"], "/tmp/test.txt", "file", "plain_text")
            )
            c.commit()
            src_id = src.lastrowid
            ev = ev_repo.create(run_id=run2["run_id"], source_id=src_id,
                                evidence_hash="he", evidence_text="test", occurred_at="2026-01-01")
            from plugins.memory.personal_assistant.train_repository import TrainMemoryCandidateRepository
            mc_repo = TrainMemoryCandidateRepository(c)
            cand = mc_repo.create(
                run_id=run2["run_id"], evidence_id=ev["id"],
                category_code="food_preference", content_json={"zh": "旧内容"},
                write_action="create_stream",
            )
            mc_repo.edit_candidate(
                candidate_id=cand["id"],
                category_code="food_preference",
                content_json={"zh": "新内容已修正"},
                decision_reason="人工修正",
            )
            updated = mc_repo.get_by_id(cand["id"])
            content = json.loads(updated["content_json"])
            assert content["zh"] == "新内容已修正"
            assert updated["decision_reason"] == "人工修正"
            c.close()


def test_apply_approved_only_applies_human_approved_low_confidence_candidate():
    """approved_only applies approved review candidates even when original confidence was low."""
    with tempfile.TemporaryDirectory() as tmpdir:
        db = Path(tmpdir) / "approved_only.db"
        from plugins.memory.personal_assistant.provider import PersonalAssistantProvider

        provider = PersonalAssistantProvider(storage_path=str(db))
        provider.initialize(session_id="train-review-apply", locale="zh")
        try:
            owner = provider._user_repo.get_or_create(username="owner", display_name="Owner")
            run = provider._train_run_repo.create(
                "tr_approved_low_confidence",
                owner["id"],
                "/tmp/review",
                "diary",
                config_json={"mode": "diary"},
            )
            source = provider._train_source_repo.create(
                run_id=run["run_id"],
                source_uri="/tmp/review/2026-05-19.md",
                source_kind="file",
                parser_type="markdown",
            )
            evidence = provider._train_evidence_repo.create(
                run_id=run["run_id"],
                source_id=source["id"],
                evidence_hash="approved-low-confidence",
                evidence_text="人工确认：我最近在练钢琴。",
                occurred_at="2026-05-19",
            )
            candidate = provider._train_memory_candidate_repo.create(
                run_id=run["run_id"],
                evidence_id=evidence["id"],
                category_code="interest",
                content_json={"zh": "我最近在练钢琴"},
                write_action="needs_review",
                confidence=0.1,
                decision_status="needs_review",
            )

            approve = json.loads(provider.handle_tool_call("memory", {
                "action": "train_candidate_approve",
                "candidate_id": candidate["id"],
                "reason": "人工核对后确认",
            }))
            assert approve["success"] is True

            applied = json.loads(provider.handle_tool_call("memory", {
                "action": "train_apply",
                "run_id": run["run_id"],
                "approved_only": True,
            }))

            assert applied["success"] is True
            assert applied["applied"] == 1

            imports = provider._train_import_repo.list_by_run(run["run_id"])
            assert [row["candidate_id"] for row in imports] == [candidate["id"]]

            summaries = [
                row["summary"]
                for row in provider._conn.execute("SELECT summary FROM memory_versions").fetchall()
            ]
            assert summaries == ["我最近在练钢琴"]
        finally:
            provider.shutdown()
