"""TrainApplier - transactional write execution for Train per spec 8.8."""

from __future__ import annotations

import json
from datetime import datetime
from typing import Any

from .train_models import MemoryCandidate
from .train_repository import TrainImportRepository


class TrainApplier:
    def __init__(self, conn: Any) -> None:
        self.conn = conn
        self._import_repo = TrainImportRepository(conn)

    def apply_safe(self, run_id: str, candidates: list[MemoryCandidate], owner_user_id: int) -> dict[str, Any]:
        cursor = self.conn.execute("SELECT id FROM app_users WHERE id = ?", (owner_user_id,))
        if cursor.fetchone() is None:
            return {"success": False, "error": "Owner not found", "applied": 0}

        # Ensure primary person exists before entering per-candidate transactions
        self._get_primary_person_id(owner_user_id)

        applied = 0
        errors: list[str] = []
        now = datetime.now().isoformat()

        for cand in candidates:
            try:
                with self.conn:
                    stream = self._create_or_get_stream(cand, owner_user_id, now)
                    version = self._create_version(stream["id"], cand, now)
                    self._record_import(run_id, cand, stream["id"], version["id"])
                    applied += 1
            except Exception as e:
                errors.append(str(e))

        status = "applied" if not errors else "partially_applied"
        self.conn.execute("UPDATE memory_train_runs SET status = ?, finished_at = ? WHERE run_id = ?", (status, now, run_id))
        self.conn.commit()
        return {"success": not errors, "applied": applied, "errors": errors}

    def _get_primary_person_id(self, owner_user_id: int) -> int:
        cur = self.conn.execute("SELECT id FROM persons WHERE owner_user_id = ? AND is_primary = 1 LIMIT 1", (owner_user_id,))
        row = cur.fetchone()
        if row:
            return row["id"]
        cur = self.conn.execute("INSERT INTO persons (owner_user_id, display_name, is_primary) VALUES (?, 'Owner', 1)", (owner_user_id,))
        self.conn.commit()
        return cur.lastrowid

    def _find_person_id(self, owner_user_id: int) -> int:
        cur = self.conn.execute("SELECT id FROM persons WHERE owner_user_id = ? AND is_primary = 1 LIMIT 1", (owner_user_id,))
        row = cur.fetchone()
        return row["id"]

    def _create_or_get_stream(self, cand: MemoryCandidate, owner_user_id: int, now: str) -> dict:
        cur = self.conn.execute("SELECT id FROM memory_streams WHERE owner_user_id = ? AND stream_key = ? AND status = 'active' LIMIT 1",
                                (owner_user_id, cand.category_code))
        existing = cur.fetchone()
        if existing:
            return {"id": existing["id"]}
        person_id = self._find_person_id(owner_user_id)
        cur = self.conn.execute(
            "INSERT INTO memory_streams (owner_user_id, subject_person_id, category_id, stream_key, title, status) VALUES (?, ?, (SELECT id FROM memory_categories WHERE code = ?), ?, ?, 'active')",
            (owner_user_id, person_id, cand.category_code, cand.category_code, cand.category_code),
        )
        self.conn.commit()
        return {"id": cur.lastrowid}

    def _create_version(self, stream_id: int, cand: MemoryCandidate, now: str) -> dict:
        content = json.dumps(cand.content_json, ensure_ascii=False)
        cur = self.conn.execute(
            "INSERT INTO memory_versions (stream_id, version_no, summary, value_json, valid_from, observed_at, operation) VALUES (?, 1, ?, ?, ?, ?, 'note')",
            (stream_id, cand.evidence_text[:200], content, cand.occurred_at or now, now),
        )
        self.conn.commit()
        return {"id": cur.lastrowid}

    def _record_import(self, run_id: str, cand: MemoryCandidate, stream_id: int, version_id: int) -> None:
        self._import_repo.create(run_id=run_id, candidate_id=0, action=cand.write_action, stream_id=stream_id, version_id=version_id)
