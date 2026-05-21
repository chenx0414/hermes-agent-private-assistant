"""CompiledTruthService — entity-page pattern inspired by GBrain.

Each entity (person, project, topic, tool) has one current "compiled truth"
(an LLM-rewritten summary of what we know) and an append-only timeline
recording how that truth has changed over time.

This replaces the need to join multiple memory streams when querying
information about a specific entity.
"""

from __future__ import annotations

import json
import logging
from datetime import datetime
from typing import Any

logger = logging.getLogger(__name__)


class CompiledTruthService:
    """Manages compiled truths for entities.

    Provides CRUD for compiled_truths and truth_timeline tables,
    supporting LLM-based truth compilation and evidence tracking.
    """

    def __init__(self, conn: Any, *, llm_client: Any = None):
        self._conn = conn
        self._llm_client = llm_client

    # ------------------------------------------------------------------
    # Schema
    # ------------------------------------------------------------------

    def ensure_schema(self) -> bool:
        """Create compiled_truths and truth_timeline tables if they don't exist."""
        try:
            from pathlib import Path
            sql_path = Path(__file__).parent.parent / "013_compiled_truths.sql"
            if sql_path.exists():
                self._conn.executescript(sql_path.read_text())
                self._conn.commit()
                return True
        except Exception as e:
            logger.warning("Failed to create compiled truths schema: %s", e)
        return False

    # ------------------------------------------------------------------
    # Get compiled truth
    # ------------------------------------------------------------------

    # Columns: id(0), entity_type(1), entity_key(2), compiled_truth(3),
    #          compiled_at(4), version(5), source_memory_ids(6), confidence(7)

    def get_truth(self, entity_type: str, entity_key: str) -> dict | None:
        """Get the current compiled truth for an entity."""
        try:
            cursor = self._conn.execute(
                """SELECT id, entity_type, entity_key, compiled_truth,
                          compiled_at, version, source_memory_ids, confidence
                   FROM compiled_truths
                   WHERE entity_type = ? AND entity_key = ?""",
                (entity_type, entity_key),
            )
            row = cursor.fetchone()
            if row is None:
                return None

            source_ids = row[6]
            if isinstance(source_ids, str):
                try:
                    source_ids = json.loads(source_ids)
                except json.JSONDecodeError:
                    source_ids = []

            return {
                "id": row[0],
                "entity_type": row[1],
                "entity_key": row[2],
                "compiled_truth": row[3],
                "compiled_at": row[4],
                "version": row[5],
                "source_memory_ids": source_ids,
                "confidence": row[7],
            }
        except Exception as e:
            logger.debug("Failed to get truth: %s", e)
            return None

    # ------------------------------------------------------------------
    # Upsert compiled truth
    # ------------------------------------------------------------------

    def upsert_truth(
        self,
        entity_type: str,
        entity_key: str,
        compiled_truth: str,
        *,
        source_memory_ids: list[int] | None = None,
        confidence: float = 0.5,
    ) -> dict | None:
        """Create or update a compiled truth for an entity.

        Records the change in truth_timeline if updating an existing truth.
        """
        try:
            existing = self.get_truth(entity_type, entity_key)
            source_ids_json = json.dumps(source_memory_ids or [])

            if existing is None:
                # Create new truth
                now = datetime.now().isoformat()
                self._conn.execute(
                    """INSERT INTO compiled_truths
                       (entity_type, entity_key, compiled_truth, compiled_at, version,
                        source_memory_ids, confidence)
                       VALUES (?, ?, ?, ?, 1, ?, ?)""",
                    (entity_type, entity_key, compiled_truth, now, source_ids_json, confidence),
                )
                self._conn.commit()
                truth_id = self._conn.execute("SELECT last_insert_rowid()").fetchone()[0]

                # Record initial timeline entry
                self._add_timeline_entry(
                    truth_id=truth_id,
                    source_memory_ids=source_ids_json,
                    evidence=compiled_truth,
                    change_description="Initial compiled truth",
                    previous_truth="",
                    new_truth=compiled_truth,
                )

                return self.get_truth(entity_type, entity_key)
            else:
                # Update existing truth
                previous_truth = existing["compiled_truth"]
                if previous_truth == compiled_truth:
                    return existing  # No change

                new_version = existing["version"] + 1
                now = datetime.now().isoformat()

                self._conn.execute(
                    """UPDATE compiled_truths
                       SET compiled_truth = ?, compiled_at = ?, version = ?,
                           source_memory_ids = ?, confidence = ?
                       WHERE id = ?""",
                    (compiled_truth, now, new_version, source_ids_json, confidence, existing["id"]),
                )
                self._conn.commit()

                # Record timeline entry
                self._add_timeline_entry(
                    truth_id=existing["id"],
                    source_memory_ids=source_ids_json,
                    evidence=compiled_truth,
                    change_description=f"Updated from version {existing['version']} to {new_version}",
                    previous_truth=previous_truth,
                    new_truth=compiled_truth,
                )

                return self.get_truth(entity_type, entity_key)
        except Exception as e:
            logger.error("Failed to upsert truth: %s", e)
            return None

    # ------------------------------------------------------------------
    # Compile from memories
    # ------------------------------------------------------------------

    def compile_from_memories(
        self, entity_type: str, entity_key: str, *, locale: str = "zh"
    ) -> dict | None:
        """Build a compiled truth by aggregating all memories about an entity.

        Uses LLM when available, falls back to simple concatenation.
        """
        try:
            # Query current memories for this entity
            if entity_type == "person":
                cursor = self._conn.execute(
                    """SELECT m.title, m.summary, m.category_code
                       FROM current_memory_versions m
                       JOIN persons p ON p.id = m.subject_person_id
                       WHERE p.display_name = ? OR p.id = ?
                       ORDER BY m.recorded_at DESC
                       LIMIT 30""",
                    (entity_key, int(entity_key) if entity_key.isdigit() else 0),
                )
            else:
                # For projects, topics, tools: search by title/summary match
                like_pattern = f"%{entity_key}%"
                cursor = self._conn.execute(
                    """SELECT m.title, m.summary, m.category_code
                       FROM current_memory_versions m
                       WHERE m.title LIKE ? OR m.summary LIKE ?
                       ORDER BY m.recorded_at DESC
                       LIMIT 30""",
                    (like_pattern, like_pattern),
                )

            rows = cursor.fetchall()
            if not rows:
                return None

            # Build compiled truth
            facts = [
                {"title": r[0] or "", "summary": r[1] or "", "category": r[2] or ""}
                for r in rows
            ]

            if self._llm_client is not None:
                truth_text = self._llm_compile(entity_type, entity_key, facts, locale)
            else:
                truth_text = self._rule_compile(entity_type, entity_key, facts, locale)

            source_ids = []  # Would need to get actual stream IDs
            return self.upsert_truth(
                entity_type=entity_type,
                entity_key=entity_key,
                compiled_truth=truth_text,
                source_memory_ids=source_ids,
                confidence=0.6 if self._llm_client else 0.4,
            )
        except Exception as e:
            logger.error("Failed to compile from memories: %s", e)
            return None

    def _llm_compile(
        self, entity_type: str, entity_key: str, facts: list[dict], locale: str
    ) -> str:
        """Use LLM to compile a truth summary. Placeholder for real LLM call."""
        titles = [f["title"] for f in facts[:5] if f["title"]]
        summaries = [f["summary"] for f in facts[:5] if f["summary"]]
        if locale == "zh":
            return f"关于{entity_key}的综合理解：{'；'.join(titles + summaries[:2])}"
        return f"Compiled understanding of {entity_key}: {'; '.join(titles + summaries[:2])}"

    def _rule_compile(
        self, entity_type: str, entity_key: str, facts: list[dict], locale: str
    ) -> str:
        """Rule-based truth compilation."""
        by_category: dict[str, list[str]] = {}
        for f in facts:
            cat = f.get("category", "general")
            text = f.get("summary") or f.get("title", "")
            if text:
                by_category.setdefault(cat, []).append(text)

        parts = []
        for cat, texts in sorted(by_category.items()):
            if texts:
                parts.append(f"[{cat}] {texts[0]}")

        if locale == "zh":
            return f"关于{entity_key}的记忆总结：{'；'.join(parts[:5])}"
        return f"Memory summary for {entity_key}: {'; '.join(parts[:5])}"

    # ------------------------------------------------------------------
    # Timeline
    # ------------------------------------------------------------------

    def get_timeline(self, entity_type: str, entity_key: str, limit: int = 20) -> list[dict]:
        """Get the truth timeline for an entity.

        Returns list of change records, most recent first.
        """
        try:
            truth = self.get_truth(entity_type, entity_key)
            if truth is None:
                return []

            cursor = self._conn.execute(
                """SELECT id, source_memory_ids, evidence, change_description,
                          previous_truth, new_truth, recorded_at
                   FROM truth_timeline
                   WHERE truth_id = ?
                   ORDER BY recorded_at DESC
                   LIMIT ?""",
                (truth["id"], limit),
            )
            rows = cursor.fetchall()
            return [
                {
                    "id": row[0],
                    "source_memory_ids": row[1],
                    "evidence": row[2],
                    "change_description": row[3],
                    "previous_truth": row[4],
                    "new_truth": row[5],
                    "recorded_at": row[6],
                }
                for row in rows
            ]
        except Exception as e:
            logger.debug("Failed to get timeline: %s", e)
            return []

    # ------------------------------------------------------------------
    # List compiled truths
    # ------------------------------------------------------------------

    def list_truths(
        self, entity_type: str | None = None, limit: int = 50
    ) -> list[dict]:
        """List compiled truths, optionally filtered by entity_type."""
        try:
            if entity_type:
                cursor = self._conn.execute(
                    """SELECT entity_type, entity_key, compiled_truth, compiled_at,
                              version, confidence
                       FROM compiled_truths
                       WHERE entity_type = ?
                       ORDER BY compiled_at DESC
                       LIMIT ?""",
                    (entity_type, limit),
                )
            else:
                cursor = self._conn.execute(
                    """SELECT entity_type, entity_key, compiled_truth, compiled_at,
                              version, confidence
                       FROM compiled_truths
                       ORDER BY compiled_at DESC
                       LIMIT ?""",
                    (limit,),
                )
            return [
                {
                    "entity_type": row[0],
                    "entity_key": row[1],
                    "compiled_truth": row[2],
                    "compiled_at": row[3],
                    "version": row[4],
                    "confidence": row[5],
                }
                for row in cursor.fetchall()
            ]
        except Exception as e:
            logger.debug("Failed to list truths: %s", e)
            return []

    # ------------------------------------------------------------------
    # Delete
    # ------------------------------------------------------------------

    def delete_truth(self, entity_type: str, entity_key: str) -> bool:
        """Delete a compiled truth and its timeline."""
        try:
            truth = self.get_truth(entity_type, entity_key)
            if truth is None:
                return False
            self._conn.execute("DELETE FROM truth_timeline WHERE truth_id = ?", (truth["id"],))
            self._conn.execute("DELETE FROM compiled_truths WHERE id = ?", (truth["id"],))
            self._conn.commit()
            return True
        except Exception as e:
            logger.debug("Failed to delete truth: %s", e)
            return False

    # ------------------------------------------------------------------
    # Helpers
    # ------------------------------------------------------------------

    def _add_timeline_entry(
        self,
        truth_id: int,
        source_memory_ids: str,
        evidence: str,
        change_description: str,
        previous_truth: str,
        new_truth: str,
    ) -> None:
        """Add an entry to the truth timeline."""
        self._conn.execute(
            """INSERT INTO truth_timeline
               (truth_id, source_memory_ids, evidence, change_description,
                previous_truth, new_truth, recorded_at)
               VALUES (?, ?, ?, ?, ?, ?, ?)""",
            (
                truth_id,
                source_memory_ids,
                evidence,
                change_description,
                previous_truth,
                new_truth,
                datetime.now().isoformat(),
            ),
        )
        self._conn.commit()
