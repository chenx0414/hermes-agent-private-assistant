"""HotMemoryService — fast entity lookup panel.

Inspired by GBrain's gbrain recall. Provides instant fact retrieval
for a given entity (person, project, topic, tool) using direct SQL
queries, targeting <50ms response time.
"""

from __future__ import annotations

import json
import logging
import time
from datetime import datetime
from typing import Any

logger = logging.getLogger(__name__)


class HotMemoryService:
    """Fast entity-centric memory lookup.

    Usage:
        svc = HotMemoryService(conn)
        panel = svc.hot("emma")
        panel = svc.hot("python", entity_type="topic")
    """

    def __init__(self, conn: Any):
        self._conn = conn

    def hot(
        self,
        entity_key: str,
        *,
        entity_type: str | None = None,
        locale: str = "zh",
        limit: int = 10,
    ) -> dict[str, Any]:
        """Get a hot memory panel for an entity.

        Args:
            entity_key: Entity name or ID to look up.
            entity_type: Optional type filter (person, project, topic, tool).
            locale: Language for content.
            limit: Max memories to return.

        Returns:
            Dict with entity info, recent memories, stats, and compiled truth if available.
        """
        start = time.time()

        panel: dict[str, Any] = {
            "entity_key": entity_key,
            "entity_type": entity_type or "auto",
            "memories": [],
            "stats": {},
            "compiled_truth": None,
            "query_time_ms": 0,
        }

        try:
            # Determine entity type if not specified
            if entity_type is None:
                entity_type = self._detect_entity_type(entity_key)
                panel["entity_type"] = entity_type

            # Get memories
            if entity_type == "person":
                panel["memories"] = self._query_person_memories(entity_key, locale, limit)
                panel["stats"] = self._person_stats(entity_key)
            else:
                panel["memories"] = self._query_entity_memories(entity_key, locale, limit)
                panel["stats"] = self._entity_stats(entity_key)

            # Try to get compiled truth
            try:
                from .compiled_truth_service import CompiledTruthService
                cts = CompiledTruthService(self._conn)
                truth = cts.get_truth(entity_type, entity_key)
                if truth:
                    panel["compiled_truth"] = {
                        "text": truth["compiled_truth"],
                        "version": truth["version"],
                        "confidence": truth["confidence"],
                        "compiled_at": truth["compiled_at"],
                    }
            except Exception:
                pass  # Compiled truth is optional

        except Exception as e:
            logger.warning("Hot memory lookup failed for %s: %s", entity_key, e)
            panel["error"] = str(e)

        panel["query_time_ms"] = round((time.time() - start) * 1000, 1)
        return panel

    # ------------------------------------------------------------------
    # Entity type detection
    # ------------------------------------------------------------------

    def _detect_entity_type(self, entity_key: str) -> str:
        """Auto-detect entity type by checking various tables."""
        # Check persons first
        cursor = self._conn.execute(
            "SELECT id FROM persons WHERE display_name = ? OR id = ?",
            (entity_key, int(entity_key) if entity_key.isdigit() else 0),
        )
        if cursor.fetchone():
            return "person"

        # Check if appears as project/topic/tool in memories
        like = f"%{entity_key}%"
        cursor = self._conn.execute(
            "SELECT category_code FROM current_memory_versions WHERE title LIKE ? OR summary LIKE ? LIMIT 1",
            (like, like),
        )
        row = cursor.fetchone()
        if row:
            cat = row[0]
            if cat in ("project",):
                return "project"
            if cat in ("tool",):
                return "tool"

        return "topic"

    # ------------------------------------------------------------------
    # Person queries
    # ------------------------------------------------------------------

    def _query_person_memories(
        self, entity_key: str, locale: str, limit: int
    ) -> list[dict]:
        """Get memories about a person."""
        cursor = self._conn.execute(
            """SELECT m.stream_id, m.version_id, m.title, m.summary,
                      m.category_code, m.recorded_at, m.subject_person_id,
                      sp.display_name AS subject_name, mc.name AS category_name
               FROM current_memory_versions m
               LEFT JOIN persons sp ON sp.id = m.subject_person_id
               JOIN memory_categories mc ON mc.id = (
                   SELECT id FROM memory_categories WHERE code = m.category_code LIMIT 1
               )
               WHERE sp.display_name = ? OR m.subject_person_id = ?
               ORDER BY m.recorded_at DESC
               LIMIT ?""",
            (entity_key, int(entity_key) if entity_key.isdigit() else 0, limit),
        )
        return [
            {
                "stream_id": row[0],
                "version_id": row[1],
                "title": row[2],
                "summary": row[3],
                "category_code": row[4],
                "category_name": row[7] or row[4],
                "recorded_at": row[5],
                "subject_name": row[6],
            }
            for row in cursor.fetchall()
        ]

    def _person_stats(self, entity_key: str) -> dict:
        """Get memory statistics for a person."""
        cursor = self._conn.execute(
            """SELECT COUNT(*) as total, m.category_code
               FROM current_memory_versions m
               JOIN persons sp ON sp.id = m.subject_person_id
               WHERE sp.display_name = ? OR m.subject_person_id = ?
               GROUP BY m.category_code
               ORDER BY total DESC""",
            (entity_key, int(entity_key) if entity_key.isdigit() else 0),
        )
        by_category = {row[1]: row[0] for row in cursor.fetchall()}
        total = sum(by_category.values())
        return {
            "total_memories": total,
            "by_category": by_category,
        }

    # ------------------------------------------------------------------
    # Generic entity queries
    # ------------------------------------------------------------------

    def _query_entity_memories(
        self, entity_key: str, locale: str, limit: int
    ) -> list[dict]:
        """Get memories mentioning an entity by keyword match."""
        like = f"%{entity_key}%"
        cursor = self._conn.execute(
            """SELECT m.stream_id, m.version_id, m.title, m.summary,
                      m.category_code, m.recorded_at, m.subject_person_id,
                      sp.display_name AS subject_name
               FROM current_memory_versions m
               LEFT JOIN persons sp ON sp.id = m.subject_person_id
               WHERE m.title LIKE ? OR m.summary LIKE ?
               ORDER BY m.recorded_at DESC
               LIMIT ?""",
            (like, like, limit),
        )
        return [
            {
                "stream_id": row[0],
                "version_id": row[1],
                "title": row[2],
                "summary": row[3],
                "category_code": row[4],
                "recorded_at": row[5],
                "subject_name": row[7],
            }
            for row in cursor.fetchall()
        ]

    def _entity_stats(self, entity_key: str) -> dict:
        """Get memory statistics for a generic entity."""
        like = f"%{entity_key}%"
        cursor = self._conn.execute(
            """SELECT COUNT(*), category_code
               FROM current_memory_versions
               WHERE title LIKE ? OR summary LIKE ?
               GROUP BY category_code""",
            (like, like),
        )
        by_category = {row[1] or "unknown": row[0] for row in cursor.fetchall()}
        total = sum(by_category.values())
        return {
            "total_memories": total,
            "by_category": by_category,
        }

    # ------------------------------------------------------------------
    # Formatting
    # ------------------------------------------------------------------

    def format_panel(self, panel: dict, locale: str = "zh") -> str:
        """Format a hot memory panel as human-readable text."""
        lines = []
        entity = panel["entity_key"]
        etype = panel["entity_type"]

        if locale == "zh":
            lines.append(f"=== {entity} 热度面板 ({etype}) ===")
            lines.append(f"查询耗时: {panel['query_time_ms']}ms")
            lines.append("")

            stats = panel.get("stats", {})
            if stats.get("total_memories"):
                lines.append(f"总记忆数: {stats['total_memories']}")
                by_cat = stats.get("by_category", {})
                if by_cat:
                    cat_str = ", ".join(f"{k}: {v}" for k, v in sorted(by_cat.items()))
                    lines.append(f"分类分布: {cat_str}")
                lines.append("")

            if panel.get("compiled_truth"):
                ct = panel["compiled_truth"]
                lines.append(f"[综合理解 v{ct['version']}] (confidence: {ct['confidence']:.0%})")
                lines.append(f"  {ct['text']}")
                lines.append("")

            memories = panel.get("memories", [])
            if memories:
                lines.append(f"最近 {len(memories)} 条记忆:")
                for m in memories:
                    title = m.get("title", "") or m.get("summary", "") or "(无标题)"
                    lines.append(f"  [{m.get('category_code', '')}] {title}")
            else:
                lines.append("(无相关记忆)")
        else:
            lines.append(f"=== Hot Panel: {entity} ({etype}) ===")
            lines.append(f"Query time: {panel['query_time_ms']}ms")
            lines.append("")

            stats = panel.get("stats", {})
            if stats.get("total_memories"):
                lines.append(f"Total memories: {stats['total_memories']}")
                lines.append("")

            if panel.get("compiled_truth"):
                ct = panel["compiled_truth"]
                lines.append(f"[Compiled Truth v{ct['version']}] (confidence: {ct['confidence']:.0%})")
                lines.append(f"  {ct['text']}")
                lines.append("")

            memories = panel.get("memories", [])
            if memories:
                lines.append(f"Recent {len(memories)} memories:")
                for m in memories:
                    title = m.get("title", "") or m.get("summary", "") or "(untitled)"
                    lines.append(f"  [{m.get('category_code', '')}] {title}")
            else:
                lines.append("(no memories)")

        return "\n".join(lines)
