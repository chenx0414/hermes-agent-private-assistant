"""Repository layer for Train batch memory training system.

Provides CRUD operations for the train schema tables per spec section 8.2.
All SQL is parameterized.
"""

from __future__ import annotations

import json
from datetime import datetime, timezone
from typing import Any


def _row_to_dict(row: Any) -> dict[str, Any] | None:
    if row is None:
        return None
    return dict(row)


class TrainRunRepository:
    """Repository for memory_train_runs table."""

    def __init__(self, conn: Any) -> None:
        self.conn = conn

    def create(
        self,
        run_id: str,
        owner_user_id: int,
        source_path: str,
        source_type: str,
        config_json: str | dict | None = None,
    ) -> dict:
        cfg = json.dumps(config_json) if isinstance(config_json, dict) else (config_json or '{}')
        self.conn.execute(
            "INSERT INTO memory_train_runs (run_id, owner_user_id, source_path, source_type, config_json) VALUES (?, ?, ?, ?, ?)",
            (run_id, owner_user_id, source_path, source_type, cfg),
        )
        self.conn.commit()
        return self.get_by_run_id(run_id)

    def get_by_run_id(self, run_id: str) -> dict | None:
        cur = self.conn.execute("SELECT * FROM memory_train_runs WHERE run_id = ?", (run_id,))
        row = cur.fetchone()
        return _row_to_dict(row)

    def list_runs(self, owner_user_id: int | None = None, limit: int = 20, offset: int = 0) -> list[dict]:
        if owner_user_id is not None:
            cur = self.conn.execute(
                "SELECT * FROM memory_train_runs WHERE owner_user_id = ? ORDER BY created_at DESC LIMIT ? OFFSET ?",
                (owner_user_id, limit, offset),
            )
        else:
            cur = self.conn.execute(
                "SELECT * FROM memory_train_runs ORDER BY created_at DESC LIMIT ? OFFSET ?",
                (limit, offset),
            )
        return [_row_to_dict(r) for r in cur.fetchall()]

    def update_status(self, run_id: str, status: str) -> None:
        self.conn.execute("UPDATE memory_train_runs SET status = ? WHERE run_id = ?", (status, run_id))
        self.conn.commit()

    def update_summary(self, run_id: str, summary: dict) -> None:
        self.conn.execute(
            "UPDATE memory_train_runs SET summary_json = ? WHERE run_id = ?",
            (json.dumps(summary, ensure_ascii=False), run_id),
        )
        self.conn.commit()

    def update_timing(self, run_id: str, started_at: str = "", finished_at: str = "") -> None:
        if started_at:
            self.conn.execute("UPDATE memory_train_runs SET started_at = ? WHERE run_id = ?", (started_at, run_id))
        if finished_at:
            self.conn.execute("UPDATE memory_train_runs SET finished_at = ? WHERE run_id = ?", (finished_at, run_id))
        self.conn.commit()

    def update_error(self, run_id: str, error: str) -> None:
        self.conn.execute("UPDATE memory_train_runs SET status = 'failed', error_message = ? WHERE run_id = ?", (error, run_id))
        self.conn.commit()


class TrainSourceRepository:
    """Repository for memory_train_sources table."""

    def __init__(self, conn: Any) -> None:
        self.conn = conn

    def create(
        self, run_id: str, source_uri: str, source_kind: str, parser_type: str,
        source_hash: str = "", source_mtime: str = "", source_time: str = "",
        metadata_json: dict | None = None,
    ) -> dict:
        cur = self.conn.execute(
            "INSERT INTO memory_train_sources (run_id, source_uri, source_kind, source_hash, source_mtime, source_time, parser_type, metadata_json) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
            (run_id, source_uri, source_kind, source_hash or None, source_mtime or None, source_time or None,
             parser_type, json.dumps(metadata_json or {}, ensure_ascii=False)),
        )
        self.conn.commit()
        return self.get_by_id(cur.lastrowid)

    def get_by_id(self, source_id: int) -> dict | None:
        cur = self.conn.execute("SELECT * FROM memory_train_sources WHERE id = ?", (source_id,))
        return _row_to_dict(cur.fetchone())

    def list_by_run(self, run_id: str) -> list[dict]:
        cur = self.conn.execute("SELECT * FROM memory_train_sources WHERE run_id = ? ORDER BY id", (run_id,))
        return [_row_to_dict(r) for r in cur.fetchall()]

    def delete_by_run(self, run_id: str) -> None:
        self.conn.execute("DELETE FROM memory_train_sources WHERE run_id = ?", (run_id,))
        self.conn.commit()


class TrainEvidenceRepository:
    """Repository for memory_train_evidence table."""

    def __init__(self, conn: Any) -> None:
        self.conn = conn

    def create(
        self, run_id: str, source_id: int, evidence_hash: str, evidence_text: str,
        occurred_at: str = "", locator_json: dict | None = None, sensitivity: str = "normal",
    ) -> dict:
        cur = self.conn.execute(
            "INSERT INTO memory_train_evidence (run_id, source_id, evidence_hash, evidence_text, occurred_at, locator_json, sensitivity) VALUES (?, ?, ?, ?, ?, ?, ?)",
            (run_id, source_id, evidence_hash, evidence_text, occurred_at or None,
             json.dumps(locator_json or {}, ensure_ascii=False), sensitivity),
        )
        self.conn.commit()
        return self.get_by_id(cur.lastrowid)

    def get_by_id(self, evidence_id: int) -> dict | None:
        cur = self.conn.execute("SELECT * FROM memory_train_evidence WHERE id = ?", (evidence_id,))
        return _row_to_dict(cur.fetchone())

    def list_by_run(self, run_id: str) -> list[dict]:
        cur = self.conn.execute("SELECT * FROM memory_train_evidence WHERE run_id = ? ORDER BY id", (run_id,))
        return [_row_to_dict(r) for r in cur.fetchall()]

    def list_by_run_with_sources(self, run_id: str) -> list[dict]:
        cur = self.conn.execute(
            "SELECT e.*, s.source_uri, s.source_kind FROM memory_train_evidence e JOIN memory_train_sources s ON s.id = e.source_id WHERE e.run_id = ? ORDER BY e.id",
            (run_id,),
        )
        return [_row_to_dict(r) for r in cur.fetchall()]

    def exists_hash(self, evidence_hash: str, run_id: str) -> bool:
        cur = self.conn.execute(
            "SELECT 1 FROM memory_train_evidence WHERE evidence_hash = ? AND run_id = ? LIMIT 1",
            (evidence_hash, run_id),
        )
        return cur.fetchone() is not None

    def count_by_run(self, run_id: str) -> int:
        cur = self.conn.execute("SELECT COUNT(*) as cnt FROM memory_train_evidence WHERE run_id = ?", (run_id,))
        row = cur.fetchone()
        return row["cnt"] if row else 0

    def delete_by_run(self, run_id: str) -> None:
        self.conn.execute("DELETE FROM memory_train_evidence WHERE run_id = ?", (run_id,))
        self.conn.commit()


class TrainPersonCandidateRepository:
    """Repository for memory_train_person_candidates table."""

    def __init__(self, conn: Any) -> None:
        self.conn = conn

    def create(
        self, run_id: str, evidence_id: int,
        raw_reference: str, normalized_reference: str,
        candidate_type: str, resolution_status: str,
        relation_hint: str = "", name_hint: str = "", pronoun_hint: str = "",
        workplace_hint: str = "", role_hint: str = "",
        resolved_person_id: int = 0, confidence: float = 0.0,
        decision_reason: str = "", candidates_json: str | list | None = None,
    ) -> dict:
        cj = json.dumps(candidates_json) if isinstance(candidates_json, list) else (candidates_json or '[]')
        cur = self.conn.execute(
            "INSERT INTO memory_train_person_candidates (run_id, evidence_id, raw_reference, normalized_reference, relation_hint, name_hint, pronoun_hint, workplace_hint, role_hint, candidate_type, resolution_status, resolved_person_id, confidence, decision_reason, candidates_json) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (run_id, evidence_id, raw_reference, normalized_reference,
             relation_hint or None, name_hint or None, pronoun_hint or None,
             workplace_hint or None, role_hint or None,
             candidate_type, resolution_status,
             resolved_person_id or None, confidence, decision_reason, cj),
        )
        self.conn.commit()
        return self.get_by_id(cur.lastrowid)

    def get_by_id(self, pc_id: int) -> dict | None:
        cur = self.conn.execute("SELECT * FROM memory_train_person_candidates WHERE id = ?", (pc_id,))
        return _row_to_dict(cur.fetchone())

    def list_by_run(self, run_id: str) -> list[dict]:
        cur = self.conn.execute("SELECT * FROM memory_train_person_candidates WHERE run_id = ? ORDER BY id", (run_id,))
        return [_row_to_dict(r) for r in cur.fetchall()]

    def update_resolution(
        self, pc_id: int, resolution_status: str,
        resolved_person_id: int = 0, confidence: float = 0.0, decision_reason: str = "",
    ) -> None:
        self.conn.execute(
            "UPDATE memory_train_person_candidates SET resolution_status = ?, resolved_person_id = ?, confidence = ?, decision_reason = ? WHERE id = ?",
            (resolution_status, resolved_person_id or None, confidence, decision_reason, pc_id),
        )
        self.conn.commit()

    def count_by_status(self, run_id: str) -> dict[str, int]:
        cur = self.conn.execute(
            "SELECT resolution_status, COUNT(*) as cnt FROM memory_train_person_candidates WHERE run_id = ? GROUP BY resolution_status",
            (run_id,),
        )
        return {r["resolution_status"]: r["cnt"] for r in cur.fetchall()}

    def delete_by_run(self, run_id: str) -> None:
        self.conn.execute("DELETE FROM memory_train_person_candidates WHERE run_id = ?", (run_id,))
        self.conn.commit()


class TrainMemoryCandidateRepository:
    """Repository for memory_train_memory_candidates table."""

    def __init__(self, conn: Any) -> None:
        self.conn = conn

    def create(
        self, run_id: str, evidence_id: int,
        category_code: str, content_json: dict | str, write_action: str,
        subject_kind: str = "", subject_key: str = "",
        subject_person_id: int = 0, memory_subject_id: int = 0, related_person_id: int = 0,
        tags_json: list | None = None,
        occurred_at: str = "", valid_from: str = "", valid_to: str = "",
        confidence: float = 0.0, temporal_status: str = "current_candidate",
        target_stream_id: int = 0, decision_status: str = "planned",
        decision_reason: str = "", risk_flags_json: list | None = None,
    ) -> dict:
        content = json.dumps(content_json, ensure_ascii=False) if isinstance(content_json, dict) else content_json
        cur = self.conn.execute(
            "INSERT INTO memory_train_memory_candidates (run_id, evidence_id, subject_kind, subject_key, subject_person_id, memory_subject_id, related_person_id, category_code, content_json, tags_json, occurred_at, valid_from, valid_to, confidence, temporal_status, write_action, target_stream_id, decision_status, decision_reason, risk_flags_json) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (run_id, evidence_id, subject_kind or None, subject_key or None,
             subject_person_id or None, memory_subject_id or None, related_person_id or None,
             category_code, content, json.dumps(tags_json or [], ensure_ascii=False),
             occurred_at or None, valid_from or None, valid_to or None,
             confidence, temporal_status, write_action,
             target_stream_id or None, decision_status, decision_reason,
             json.dumps(risk_flags_json or [], ensure_ascii=False)),
        )
        self.conn.commit()
        return self.get_by_id(cur.lastrowid)

    def get_by_id(self, mc_id: int) -> dict | None:
        cur = self.conn.execute("SELECT * FROM memory_train_memory_candidates WHERE id = ?", (mc_id,))
        return _row_to_dict(cur.fetchone())

    def list_by_run(self, run_id: str) -> list[dict]:
        cur = self.conn.execute("SELECT * FROM memory_train_memory_candidates WHERE run_id = ? ORDER BY id", (run_id,))
        return [_row_to_dict(r) for r in cur.fetchall()]

    def list_by_decision(self, run_id: str, decision_status: str) -> list[dict]:
        cur = self.conn.execute(
            "SELECT * FROM memory_train_memory_candidates WHERE run_id = ? AND decision_status = ? ORDER BY id",
            (run_id, decision_status),
        )
        return [_row_to_dict(r) for r in cur.fetchall()]

    def list_candidates(
        self,
        run_id: str,
        status: str | None = None,
        limit: int = 100,
        offset: int = 0,
    ) -> list[dict]:
        """List candidates with evidence and source info for review."""
        query = """
            SELECT mc.*,
                   e.evidence_text,
                   e.occurred_at,
                   e.locator_json,
                   s.source_uri,
                   s.source_kind,
                   s.parser_type
            FROM memory_train_memory_candidates mc
            JOIN memory_train_evidence e ON e.id = mc.evidence_id
            JOIN memory_train_sources s ON s.id = e.source_id
            WHERE mc.run_id = ?
        """
        params: list[Any] = [run_id]
        if status is not None:
            query += " AND mc.decision_status = ?"
            params.append(status)
        query += " ORDER BY mc.id LIMIT ? OFFSET ?"
        params.extend([limit, offset])
        cur = self.conn.execute(query, params)
        return [_row_to_dict(r) for r in cur.fetchall()]

    def update_decision(
        self, mc_id: int, decision_status: str,
        target_stream_id: int = 0, decision_reason: str = "",
        reviewed_at: str = "", reviewed_by: str = "",
    ) -> None:
        sets = ["decision_status = ?", "target_stream_id = ?", "decision_reason = ?"]
        params: list[Any] = [decision_status, target_stream_id or None, decision_reason]
        if reviewed_at:
            sets.append("reviewed_at = ?")
            params.append(reviewed_at)
        if reviewed_by:
            sets.append("reviewed_by = ?")
            params.append(reviewed_by)
        params.append(mc_id)
        self.conn.execute(
            f"UPDATE memory_train_memory_candidates SET {', '.join(sets)} WHERE id = ?",
            params,
        )
        self.conn.commit()

    def edit_candidate(
        self,
        candidate_id: int,
        category_code: str | None = None,
        content_json: dict | None = None,
        decision_reason: str = "",
        reviewed_by: str = "",
    ) -> None:
        """Edit candidate content and/or category after human review.

        Stores original content/category into edited_content_json/edited_category_code
        before overwriting with new values. Sets reviewed_at and reviewed_by audit columns.
        """
        # Fetch original candidate to capture original values
        cand = self.get_by_id(candidate_id)
        if not cand:
            return

        original_content = cand.get("content_json", "")
        original_category = cand.get("category_code", "")
        reviewed_at = datetime.now(timezone.utc).isoformat()

        sets: list[str] = []
        params: list[Any] = []
        # Store original values before overwriting
        sets.append("edited_content_json = ?")
        params.append(original_content)
        sets.append("edited_category_code = ?")
        params.append(original_category)
        if category_code is not None:
            sets.append("category_code = ?")
            params.append(category_code)
        if content_json is not None:
            sets.append("content_json = ?")
            params.append(json.dumps(content_json, ensure_ascii=False))
        if decision_reason:
            sets.append("decision_reason = ?")
            params.append(decision_reason)
        sets.append("decision_status = 'edited'")
        sets.append("reviewed_at = ?")
        params.append(reviewed_at)
        if reviewed_by:
            sets.append("reviewed_by = ?")
            params.append(reviewed_by)
        if not sets:
            return
        params.append(candidate_id)
        self.conn.execute(
            f"UPDATE memory_train_memory_candidates SET {', '.join(sets)} WHERE id = ?",
            params,
        )
        self.conn.commit()

    def count_by_action(self, run_id: str) -> dict[str, int]:
        cur = self.conn.execute(
            "SELECT write_action, COUNT(*) as cnt FROM memory_train_memory_candidates WHERE run_id = ? GROUP BY write_action",
            (run_id,),
        )
        return {r["write_action"]: r["cnt"] for r in cur.fetchall()}

    def count_by_decision(self, run_id: str) -> dict[str, int]:
        cur = self.conn.execute(
            "SELECT decision_status, COUNT(*) as cnt FROM memory_train_memory_candidates WHERE run_id = ? GROUP BY decision_status",
            (run_id,),
        )
        return {r["decision_status"]: r["cnt"] for r in cur.fetchall()}

    def delete_by_run(self, run_id: str) -> None:
        self.conn.execute("DELETE FROM memory_train_memory_candidates WHERE run_id = ?", (run_id,))
        self.conn.commit()


class TrainImportRepository:
    """Repository for memory_train_imports table."""

    def __init__(self, conn: Any) -> None:
        self.conn = conn

    def create(
        self, run_id: str, candidate_id: int, action: str,
        stream_id: int = 0, version_id: int = 0,
        person_id: int = 0, subject_id: int = 0, alias_id: int = 0,
    ) -> dict:
        cur = self.conn.execute(
            "INSERT INTO memory_train_imports (run_id, candidate_id, action, stream_id, version_id, person_id, subject_id, alias_id) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
            (run_id, candidate_id or None, action, stream_id or None, version_id or None,
             person_id or None, subject_id or None, alias_id or None),
        )
        self.conn.commit()
        return self.get_by_id(cur.lastrowid)

    def get_by_id(self, imp_id: int) -> dict | None:
        cur = self.conn.execute("SELECT * FROM memory_train_imports WHERE id = ?", (imp_id,))
        return _row_to_dict(cur.fetchone())

    def list_by_run(self, run_id: str) -> list[dict]:
        cur = self.conn.execute("SELECT * FROM memory_train_imports WHERE run_id = ? ORDER BY id", (run_id,))
        return [_row_to_dict(r) for r in cur.fetchall()]

    def list_active_by_run(self, run_id: str) -> list[dict]:
        cur = self.conn.execute(
            "SELECT * FROM memory_train_imports WHERE run_id = ? AND rollback_status = 'active' ORDER BY id",
            (run_id,),
        )
        return [_row_to_dict(r) for r in cur.fetchall()]

    def update_rollback_status(self, imp_id: int, rollback_status: str, reason: str = "") -> None:
        self.conn.execute(
            "UPDATE memory_train_imports SET rollback_status = ?, rollback_reason = ? WHERE id = ?",
            (rollback_status, reason or None, imp_id),
        )
        self.conn.commit()

    def count_by_rollback_status(self, run_id: str) -> dict[str, int]:
        cur = self.conn.execute(
            "SELECT rollback_status, COUNT(*) as cnt FROM memory_train_imports WHERE run_id = ? GROUP BY rollback_status",
            (run_id,),
        )
        return {r["rollback_status"]: r["cnt"] for r in cur.fetchall()}

    def delete_by_run(self, run_id: str) -> None:
        self.conn.execute("DELETE FROM memory_train_imports WHERE run_id = ?", (run_id,))
        self.conn.commit()


class TrainCandidateDecisionRepository:
    """Repository for memory_train_candidate_decisions table — audit trail for review actions."""

    def __init__(self, conn: Any) -> None:
        self.conn = conn

    def create(
        self,
        run_id: str,
        candidate_id: int,
        action: str,
        before_json: dict | str,
        after_json: dict | str,
        reason: str = "",
    ) -> dict:
        before = json.dumps(before_json, ensure_ascii=False) if isinstance(before_json, dict) else before_json
        after = json.dumps(after_json, ensure_ascii=False) if isinstance(after_json, dict) else after_json
        cur = self.conn.execute(
            "INSERT INTO memory_train_candidate_decisions (run_id, candidate_id, action, before_json, after_json, reason) VALUES (?, ?, ?, ?, ?, ?)",
            (run_id, candidate_id, action, before, after, reason),
        )
        self.conn.commit()
        return self.get_by_id(cur.lastrowid)

    def get_by_id(self, dec_id: int) -> dict | None:
        cur = self.conn.execute("SELECT * FROM memory_train_candidate_decisions WHERE id = ?", (dec_id,))
        return _row_to_dict(cur.fetchone())

    def list_by_candidate(self, candidate_id: int) -> list[dict]:
        cur = self.conn.execute(
            "SELECT * FROM memory_train_candidate_decisions WHERE candidate_id = ? ORDER BY id",
            (candidate_id,),
        )
        return [_row_to_dict(r) for r in cur.fetchall()]


class TrainGitCommitRepository:
    """Repository for memory_train_git_commits table — git commit evidence storage."""

    def __init__(self, conn: Any) -> None:
        self.conn = conn

    def create(
        self,
        run_id: str,
        commit_sha: str,
        short_sha: str,
        author_name: str = "",
        author_email_hash: str = "",
        authored_at: str = "",
        committed_at: str = "",
        subject: str = "",
        body: str = "",
        files_changed_json: list | str = "[]",
        stats_json: dict | str = "{}",
    ) -> dict:
        files = json.dumps(files_changed_json, ensure_ascii=False) if isinstance(files_changed_json, list) else files_changed_json
        stats = json.dumps(stats_json, ensure_ascii=False) if isinstance(stats_json, dict) else stats_json
        try:
            cur = self.conn.execute(
                "INSERT INTO memory_train_git_commits (run_id, commit_sha, short_sha, author_name, author_email_hash, authored_at, committed_at, subject, body, files_changed_json, stats_json) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (run_id, commit_sha, short_sha, author_name or None, author_email_hash or None,
                 authored_at or None, committed_at or None, subject, body or None, files, stats),
            )
            self.conn.commit()
            return self.get_by_id(cur.lastrowid)
        except Exception:
            # Unique constraint violation — return existing
            cur = self.conn.execute(
                "SELECT * FROM memory_train_git_commits WHERE run_id = ? AND commit_sha = ? LIMIT 1",
                (run_id, commit_sha),
            )
            return _row_to_dict(cur.fetchone())

    def get_by_id(self, gc_id: int) -> dict | None:
        cur = self.conn.execute("SELECT * FROM memory_train_git_commits WHERE id = ?", (gc_id,))
        return _row_to_dict(cur.fetchone())

    def list_by_run(self, run_id: str) -> list[dict]:
        cur = self.conn.execute(
            "SELECT * FROM memory_train_git_commits WHERE run_id = ? ORDER BY id",
            (run_id,),
        )
        return [_row_to_dict(r) for r in cur.fetchall()]
