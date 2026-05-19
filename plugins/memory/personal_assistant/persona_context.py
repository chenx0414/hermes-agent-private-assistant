"""PersonaContextBuilder - builds persona injection blocks for system prompt.

Per spec section 9: constructs <persona-context> and <persona-baseline-memory>
blocks for session start injection into the system prompt.
"""

from __future__ import annotations

import json
import logging
from typing import Any

from .personas import PersonaProfile

logger = logging.getLogger(__name__)

MAX_PER_CATEGORY = 4


class PersonaContextBuilder:
    """Builds persona context and baseline memory blocks.

    Per spec section 8.3: produces the <persona-context> and
    <persona-baseline-memory> XML blocks for system prompt injection.
    """

    def build_system_block(
        self,
        owner_user_id: int,
        profile: PersonaProfile,
        conn: Any,
        *,
        locale: str = "zh",
        limit: int | None = None,
    ) -> str:
        """Build the complete persona system block."""
        parts = [
            self.build_persona_block(profile, locale=locale),
            self.build_baseline_memory_block(
                owner_user_id, profile, conn, limit=limit,
            ),
        ]
        return "\n\n".join(parts)

    def build_persona_block(
        self,
        profile: PersonaProfile,
        *,
        locale: str = "zh",
    ) -> str:
        """Build the <persona-context> block.

        Per spec section 9.2: describes current persona, purpose,
        style, and safety boundaries.
        """
        lines = ["<persona-context>"]
        lines.append(
            f"Current personal assistant persona: {profile.display_name}"
        )
        lines.append(f"Purpose: {profile.description}")

        # CRITICAL: dynamically inject user_address when non-default
        user_address = profile.style.user_address
        if user_address and user_address != "你":
            lines.append("")
            lines.append(
                f"CRITICAL: You MUST address the user as \"{user_address}\" "
                f"in every response. Never use any other form of address."
            )

        lines.append("Style:")
        lines.append(f"- Tone: {profile.style.tone}")
        lines.append(f"- Verbosity: {profile.style.verbosity}")
        lines.append(f"- Initiative: {profile.style.initiative}")
        lines.append(f"- Address the user as: {user_address}")

        lines.append("Boundaries:")
        for boundary in profile.safety_boundaries:
            lines.append(f"- {boundary}")

        lines.append("</persona-context>")
        return "\n".join(lines)

    def build_baseline_memory_block(
        self,
        owner_user_id: int,
        profile: PersonaProfile,
        conn: Any,
        *,
        limit: int | None = None,
    ) -> str:
        """Build the <persona-baseline-memory> block.

        Per spec section 10: selects, scores, filters, and formats
        baseline memories for the given persona.
        """
        effective_limit = limit if limit is not None else profile.policy.baseline_limit

        try:
            memories = self._query_current_memories(owner_user_id, conn)
        except Exception as e:
            logger.debug("Failed to query baseline memories: %s", e)
            memories = []

        filtered = self._filter_memories(memories)
        scored = self._score_memories(filtered, profile)
        diverse = self._apply_diversity_limit(scored, profile)
        top = diverse[:effective_limit]

        if not top:
            return "<persona-baseline-memory>\n</persona-baseline-memory>"

        lines = ["<persona-baseline-memory>"]
        lines.append(f"Baseline memories selected for {profile.display_name}:")

        for mem in top:
            label = self._format_memory_label(mem)
            content = self._format_memory_content(mem)
            if content:
                lines.append(f"- [{label}] {content}")

        lines.append("</persona-baseline-memory>")
        return "\n".join(lines)

    def _query_current_memories(self, owner_user_id: int, conn: Any) -> list[dict]:
        """Query current memory versions for an owner."""
        cursor = conn.execute(
            "SELECT name FROM sqlite_master WHERE type='view' AND name='current_memory_versions'"
        )
        if cursor.fetchone() is None:
            return []

        cursor = conn.execute(
            "SELECT name FROM sqlite_master WHERE type='table' AND name='memory_categories'"
        )
        if cursor.fetchone() is None:
            return []

        cursor = conn.execute(
            """
            SELECT
                m.id AS stream_id,
                m.owner_user_id,
                m.title,
                m.description,
                m.importance,
                m.sensitivity,
                m.confidence,
                m.subject_kind,
                v.summary,
                v.value_json,
                c.code AS category_code,
                c.name AS category_name
            FROM current_memory_versions v
            JOIN memory_streams m ON m.id = v.stream_id
            JOIN memory_categories c ON c.id = v.category_id
            WHERE v.owner_user_id = ?
            ORDER BY m.importance DESC, v.confidence DESC
            """,
            (owner_user_id,),
        )
        columns = [desc[0] for desc in cursor.description]
        return [dict(zip(columns, row)) for row in cursor.fetchall()]

    def _filter_memories(self, memories: list[dict]) -> list[dict]:
        """Filter out sensitive, low-confidence, and deleted memories."""
        result = []
        for mem in memories:
            sensitivity = (mem.get("sensitivity") or "normal").lower()
            if sensitivity in ("sensitive", "private"):
                continue
            confidence = float(mem.get("confidence") or 0)
            if confidence < 0.3:
                continue
            result.append(mem)
        return result

    def _score_memories(
        self, memories: list[dict], profile: PersonaProfile,
    ) -> list[dict]:
        """Score memories by persona policy weights.

        Per spec section 10.3:
        baseline_score = persona_relevance * 0.35 + confidence * 0.25
                         + importance * 0.25 + base * 0.15
        """
        policy = profile.policy
        for mem in memories:
            category = mem.get("category_code") or ""
            subject_kind = mem.get("subject_kind") or "person"

            cat_weight = policy.baseline_category_weights.get(category, 0.3)
            subject_weight = policy.baseline_subject_kind_weights.get(subject_kind, 0.5)
            persona_relevance = max(cat_weight, subject_weight)

            confidence = float(mem.get("confidence") or 0.5)
            importance = float(mem.get("importance") or 0.5)

            score = (
                0.35 * persona_relevance
                + 0.25 * confidence
                + 0.25 * importance
                + 0.15 * 0.5
            )

            mem["_persona_score"] = round(score, 4)

        memories.sort(key=lambda m: m.get("_persona_score", 0), reverse=True)
        return memories

    def _apply_diversity_limit(
        self, memories: list[dict], profile: PersonaProfile,
    ) -> list[dict]:
        """Apply category diversity limits (spec section 10.4)."""
        category_count: dict[str, int] = {}
        diverse = []

        for mem in memories:
            cat = mem.get("category_code") or "unknown"
            current = category_count.get(cat, 0)
            if current < MAX_PER_CATEGORY:
                diverse.append(mem)
                category_count[cat] = current + 1

        return diverse

    def _format_memory_label(self, mem: dict) -> str:
        """Format a memory label for display."""
        category = mem.get("category_code") or ""
        subject_kind = mem.get("subject_kind") or "person"
        title = (mem.get("title") or "").strip()

        if subject_kind and subject_kind != "person":
            return f"{subject_kind}: {title}"
        return title or category

    def _format_memory_content(self, mem: dict) -> str:
        """Extract display content from a memory."""
        value_json_str = mem.get("value_json") or "{}"
        try:
            value = json.loads(value_json_str) if isinstance(value_json_str, str) else value_json_str
            content = value.get("content", {})
            if isinstance(content, dict):
                return content.get("zh") or content.get("en") or ""
            return str(content)
        except (json.JSONDecodeError, TypeError):
            pass

        return mem.get("summary") or mem.get("title") or ""
