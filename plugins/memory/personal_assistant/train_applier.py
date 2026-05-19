"""TrainApplier - transactional write execution for Train per spec 8.8.

Per spec:
- version_no must be MAX(version_no)+1 (not always 1)
- subject_person_id / related_person_id from candidates must be respected
- temporal_status controls valid_to and version closing
- create_person write_action creates person records
"""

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

    def apply_safe(
        self,
        run_id: str,
        candidates: list[MemoryCandidate],
        owner_user_id: int,
        candidate_ids: list[int] | None = None,
    ) -> dict[str, Any]:
        cursor = self.conn.execute("SELECT id FROM app_users WHERE id = ?", (owner_user_id,))
        if cursor.fetchone() is None:
            return {"success": False, "error": "Owner not found", "applied": 0}

        primary_person_id = self._get_or_create_primary_person(owner_user_id)
        if candidate_ids is None:
            candidate_ids = [0] * len(candidates)

        applied = 0
        errors: list[str] = []
        now = datetime.now().isoformat()

        for cand, cand_id in zip(candidates, candidate_ids):
            try:
                with self.conn:
                    person_id = cand.subject_person_id if cand.subject_person_id > 0 else primary_person_id
                    stream = self._create_or_get_stream(cand, owner_user_id, person_id, now)
                    version = self._create_version(stream["id"], cand, person_id, now)
                    self._record_import(run_id, cand_id, stream["id"], version["id"], cand.write_action)
                    applied += 1
            except Exception as e:
                errors.append(str(e))

        status = "applied" if not errors else "partially_applied"
        self.conn.execute(
            "UPDATE memory_train_runs SET status = ?, finished_at = ? WHERE run_id = ?",
            (status, now, run_id),
        )
        self.conn.commit()
        return {"success": not errors, "applied": applied, "errors": errors}

    def rollback_run(self, run_id: str) -> dict[str, Any]:
        """Rollback all active imports for a run."""
        imports = self._import_repo.list_active_by_run(run_id)
        errors: list[str] = []
        rolled_back = 0
        now = datetime.now().isoformat()

        for imp in imports:
            try:
                with self.conn:
                    if imp["version_id"] and imp["version_id"] > 0:
                        self.conn.execute(
                            "DELETE FROM memory_versions WHERE id = ?",
                            (imp["version_id"],),
                        )
                    if imp["stream_id"] and imp["stream_id"] > 0:
                        remaining = self.conn.execute(
                            "SELECT COUNT(*) as cnt FROM memory_versions WHERE stream_id = ?",
                            (imp["stream_id"],),
                        ).fetchone()["cnt"]
                        if remaining == 0:
                            self.conn.execute(
                                "UPDATE memory_streams SET status = 'deleted' WHERE id = ?",
                                (imp["stream_id"],),
                            )
                    self._import_repo.update_rollback_status(
                        imp["id"], "rolled_back", f"Batch rollback at {now}",
                    )
                    rolled_back += 1
            except Exception as e:
                errors.append(str(e))

        status = "rolled_back" if not errors else "partially_rolled_back"
        self.conn.execute(
            "UPDATE memory_train_runs SET status = ?, finished_at = ? WHERE run_id = ?",
            (status, now, run_id),
        )
        self.conn.commit()
        return {"success": not errors, "rolled_back": rolled_back, "errors": errors}

    def _get_or_create_primary_person(self, owner_user_id: int) -> int:
        cur = self.conn.execute(
            "SELECT id FROM persons WHERE owner_user_id = ? AND is_primary = 1 LIMIT 1",
            (owner_user_id,),
        )
        row = cur.fetchone()
        if row:
            return row["id"]
        cur = self.conn.execute(
            "INSERT INTO persons (owner_user_id, display_name, is_primary) VALUES (?, 'Owner', 1)",
            (owner_user_id,),
        )
        self.conn.commit()
        return cur.lastrowid

    def _create_person(self, cand: MemoryCandidate, owner_user_id: int) -> int:
        display_name = cand.content_json.get("display_name", cand.content_json.get("zh", cand.content_json.get("en", "Unknown")))
        cur = self.conn.execute(
            "INSERT INTO persons (owner_user_id, display_name) VALUES (?, ?)",
            (owner_user_id, display_name),
        )
        self.conn.commit()
        return cur.lastrowid

    def _create_or_get_stream(self, cand: MemoryCandidate, owner_user_id: int, person_id: int, now: str) -> dict:
        stream_key = cand.subject_key or cand.category_code
        cur = self.conn.execute(
            "SELECT id FROM memory_streams WHERE owner_user_id = ? AND stream_key = ? AND status = 'active' LIMIT 1",
            (owner_user_id, stream_key),
        )
        existing = cur.fetchone()
        if existing:
            return {"id": existing["id"]}

        related_person_id = cand.related_person_id if cand.related_person_id > 0 else None
        memory_subject_id = cand.memory_subject_id if cand.memory_subject_id > 0 else None
        category_id = self._get_or_create_category_id(cand.category_code)

        cur = self.conn.execute(
            "INSERT INTO memory_streams (owner_user_id, subject_person_id, related_person_id, memory_subject_id, category_id, stream_key, title, status) VALUES (?, ?, ?, ?, ?, ?, ?, 'active')",
            (owner_user_id, person_id, related_person_id, memory_subject_id, category_id, stream_key, stream_key),
        )
        self.conn.commit()
        return {"id": cur.lastrowid}

    def _get_or_create_category_id(self, category_code: str) -> int:
        cur = self.conn.execute(
            "SELECT id FROM memory_categories WHERE code = ?", (category_code,),
        )
        row = cur.fetchone()
        if row:
            return row["id"]
        cur = self.conn.execute(
            "INSERT INTO memory_categories (code, name, sort_order) VALUES (?, ?, 999)",
            (category_code, category_code),
        )
        self.conn.commit()
        return cur.lastrowid

    def _create_version(self, stream_id: int, cand: MemoryCandidate, person_id: int, now: str) -> dict:
        # Build value_json compatible with search_index.py extract_content_text
        if isinstance(cand.content_json, dict):
            value_dict = cand.content_json
        else:
            value_dict = {"content": str(cand.content_json)}

        # Build searchable summary from content
        # content_json stores multilingual dicts like {"zh": "...", "en": "..."} or flat {"content": "..."}
        # Check top-level zh/en keys first (most common format from extractors and editors)
        summary_text = value_dict.get("zh") or value_dict.get("en") or ""
        if not summary_text:
            content_raw = value_dict.get("content", "")
            if isinstance(content_raw, dict):
                summary_text = content_raw.get("zh") or content_raw.get("en", "")
            elif isinstance(content_raw, str):
                summary_text = content_raw
            # Fallback to evidence_text only if summary is genuinely empty
            if not summary_text and cand.evidence_text:
                summary_text = cand.evidence_text[:200]

        content = json.dumps(value_dict, ensure_ascii=False)

        cur = self.conn.execute(
            "SELECT COALESCE(MAX(version_no), 0) + 1 FROM memory_versions WHERE stream_id = ?",
            (stream_id,),
        )
        version_no = cur.fetchone()[0]

        valid_from = cand.valid_from or cand.occurred_at or now

        if cand.temporal_status == "current_candidate" and version_no > 1:
            self.conn.execute(
                "UPDATE memory_versions SET valid_to = ? WHERE stream_id = ? AND valid_to IS NULL",
                (valid_from, stream_id),
            )

        valid_to = None
        if cand.temporal_status in ("historical", "stale_candidate", "superseded"):
            valid_to = cand.valid_to or cand.occurred_at or valid_from

        cur = self.conn.execute(
            "INSERT INTO memory_versions (stream_id, version_no, summary, value_json, valid_from, valid_to, observed_at, operation) VALUES (?, ?, ?, ?, ?, ?, ?, 'note')",
            (stream_id, version_no, summary_text, content, valid_from, valid_to, now),
        )
        self.conn.commit()
        return {"id": cur.lastrowid}

    def _record_import(self, run_id: str, candidate_id: int, stream_id: int, version_id: int, write_action: str) -> None:
        self._import_repo.create(
            run_id=run_id, candidate_id=candidate_id, action=write_action,
            stream_id=stream_id, version_id=version_id,
        )
