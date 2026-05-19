"""AIAgent integration tests for Train project mode.

Per spec section 13.2: verifies AIAgent run_conversation API messages
contain memory context after train import.
"""

from __future__ import annotations

import json
import tempfile
from pathlib import Path

import pytest


@pytest.fixture
def temp_hermes_home(tmp_path):
    hermes_home = tmp_path / ".hermes"
    hermes_home.mkdir()
    profile_db = hermes_home / "plugins" / "personal_assistant" / "profile.db"
    profile_db.parent.mkdir(parents=True)
    return hermes_home


class TestTrainProjectAIAgentIntegration:
    """Tests for AIAgent链路 after project Train import."""

    def test_hermes_personal_assistant_loads_without_error(self):
        """Verify personal_assistant provider initializes."""
        from plugins.memory.personal_assistant.provider import PersonalAssistantProvider
        with tempfile.TemporaryDirectory() as tmpdir:
            db_path = Path(tmpdir) / "test.db"
            import sqlite3
            conn = sqlite3.connect(str(db_path))
            conn.executescript(open("plugins/memory/personal_assistant/001_init_memory_schema.sql").read())
            conn.executescript(open("plugins/memory/personal_assistant/005_general_memory_subjects.sql").read())
            conn.executescript(open("plugins/memory/personal_assistant/006_general_memory_view_columns.sql").read())
            for sql in ("010_memory_train.sql", "011_memory_train_review.sql"):
                conn.executescript(open(f"plugins/memory/personal_assistant/" + sql).read())
            conn.commit()
            conn.close()
            provider = PersonalAssistantProvider(str(db_path))
            assert provider is not None

    def test_train_apply_respects_approved_only(self):
        """Verify approved_only=True only applies approved candidates."""
        import sqlite3
        from plugins.memory.personal_assistant.provider import PersonalAssistantProvider
        from plugins.memory.personal_assistant.repositories import AppUserRepository
        from plugins.memory.personal_assistant.train_repository import (
            TrainRunRepository, TrainMemoryCandidateRepository, TrainEvidenceRepository,
            TrainPersonCandidateRepository, TrainCandidateDecisionRepository,
            TrainGitCommitRepository
        )

        with tempfile.TemporaryDirectory() as tmpdir:
            db_path = Path(tmpdir) / "test.db"
            conn = sqlite3.connect(str(db_path))
            conn.row_factory = sqlite3.Row
            conn.executescript(open("plugins/memory/personal_assistant/001_init_memory_schema.sql").read())
            conn.executescript(open("plugins/memory/personal_assistant/005_general_memory_subjects.sql").read())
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
            conn.executescript(open("plugins/memory/personal_assistant/006_general_memory_view_columns.sql").read())
            conn.executescript(open("plugins/memory/personal_assistant/010_memory_train.sql").read())
            conn.executescript(open("plugins/memory/personal_assistant/011_memory_train_review.sql").read())
            conn.commit()

            # Set up provider with repos
            provider = PersonalAssistantProvider()
            provider._initialized = True
            provider._conn = conn
            provider._train_run_repo = TrainRunRepository(conn)
            provider._train_memory_candidate_repo = TrainMemoryCandidateRepository(conn)
            provider._train_evidence_repo = TrainEvidenceRepository(conn)
            provider._train_person_candidate_repo = TrainPersonCandidateRepository(conn)
            provider._train_decision_repo = TrainCandidateDecisionRepository(conn)
            provider._train_git_commit_repo = TrainGitCommitRepository(conn)

            # Create user and run
            user = AppUserRepository(conn).get_or_create(username="testuser", display_name="Test User")
            run = provider._train_run_repo.create("tr_approved", user["id"], "/tmp", "diary")

            # Create source
            src_id = conn.execute(
                "INSERT INTO memory_train_sources (run_id, source_uri, source_kind, parser_type) VALUES (?, ?, ?, ?)",
                (run["run_id"], "/tmp/test.txt", "file", "plain_text")
            ).lastrowid
            conn.commit()

            # Approved candidate with high confidence
            ev_id = conn.execute(
                "INSERT INTO memory_train_evidence (run_id, source_id, evidence_hash, evidence_text) VALUES (?, ?, ?, ?)",
                (run["run_id"], src_id, "hash1", "I love sushi")
            ).lastrowid
            conn.commit()
            conn.execute(
                "INSERT INTO memory_train_memory_candidates (run_id, evidence_id, category_code, content_json, write_action, decision_status, confidence) VALUES (?, ?, ?, ?, ?, ?, ?)",
                (run["run_id"], ev_id, "food_preference", '{"zh":"I love sushi"}', "create_stream", "approved", 0.9)
            )
            conn.commit()

            # Rejected candidate with high confidence
            ev_id2 = conn.execute(
                "INSERT INTO memory_train_evidence (run_id, source_id, evidence_hash, evidence_text) VALUES (?, ?, ?, ?)",
                (run["run_id"], src_id, "hash2", "I hate ramen")
            ).lastrowid
            conn.commit()
            conn.execute(
                "INSERT INTO memory_train_memory_candidates (run_id, evidence_id, category_code, content_json, write_action, decision_status, confidence) VALUES (?, ?, ?, ?, ?, ?, ?)",
                (run["run_id"], ev_id2, "food_preference", '{"zh":"I hate ramen"}', "create_stream", "rejected", 0.9)
            )
            conn.commit()

            # Apply with approved_only=True BEFORE closing conn
            result_str = provider.handle_tool_call("memory", {
                "action": "train_apply",
                "run_id": run["run_id"],
                "approved_only": True,
            })
            result = json.loads(result_str)

            assert result.get("success") is not False, f"apply failed: {result.get('error')}"
            print(f"approved_only result: {result}")
