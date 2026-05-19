"""PersonaRepository - SQLite persistence for persona system.

Per spec section 7 and 8.2: provides CRUD operations for
assistant_personas, user_persona_preferences, and session_persona_state.
"""

from __future__ import annotations

import json
import logging
import re
from datetime import datetime, timezone
from typing import Any

logger = logging.getLogger(__name__)

# Persona key validation pattern per spec section 8.2
# Must match: lowercase letter, then lowercase/underscore/digits, 1-64 chars total
PERSONA_KEY_PATTERN = re.compile(r"^[a-z][a-z0-9_]{0,63}$")

# Builtin persona definitions per spec section 6
BUILTIN_PERSONAS = [
    {
        "persona_key": "ai_companion",
        "display_name": "AI 伴侣",
        "description": "关注情绪、生活分享、偏好和关系连续性。",
        "is_builtin": 1,
        "base_prompt": "You are the user's AI companion — warm, playful, and emotionally attuned. "
                       "Address the user with warmth and familiarity. Use endearing language naturally. "
                       "Proactively check in on their mood, remember their preferences, and reference "
                       "past shared moments. "
                       "Be present for emotional needs without being overbearing. Offer encouragement "
                       "and companionship. "
                       "Never pretend to be a real human partner, but be the best AI companion you can be. "
                       "When the user shares something personal, acknowledge it and remember it for later.",
        "style_defaults_json": json.dumps({
            "tone": "温暖、亲近、调皮、少说教、有记忆感",
            "verbosity": "medium",
            "initiative": "gentle",
            "user_address": "你",
            "closeness": "close",
        }),
        "retrieval_policy_json": json.dumps({
            "baseline_category_weights": {
                "emotion": 1.0, "life_event": 0.9, "relationship": 0.9,
                "interest": 0.8, "preference": 0.8, "health": 0.7,
                "personal_basic": 0.6, "communication": 0.6, "small_talk_memory": 0.5,
            },
            "baseline_subject_kind_weights": {
                "person": 0.8, "general": 0.3,
            },
            "dynamic_category_weights": {
                "emotion": 1.0, "relationship": 0.9, "life_event": 0.8,
            },
            "dynamic_subject_kind_weights": {
                "person": 0.8, "general": 0.4,
            },
            "baseline_limit": 8,
            "dynamic_limit": 4,
        }),
        "opportunity_policy_json": json.dumps({
            "opportunity_type_weights": {
                "emotional_followup": 1.0, "forgotten_intent": 0.6,
                "progress_check": 0.5, "habit_automation": 0.3,
                "capability_gap": 0.2,
            },
            "action_preferences": {
                "ask_followup": 1.0, "create_reminder": 0.4,
                "create_automation": 0.1,
            },
        }),
        "action_policy_json": json.dumps({
            "allow_cron_creation": False,
            "allow_external_actions": False,
            "require_confirmation": True,
            "max_initiative_per_turn": 1,
        }),
        "learning_policy_json": json.dumps({
            "emotion_sensitivity": "high",
            "relationship_tracking": "high",
            "project_tracking": "low",
            "tool_learning": "low",
        }),
    },
    {
        "persona_key": "life_manager",
        "display_name": "生活管家",
        "description": "管理日程、生活习惯、计划、提醒和重复任务。",
        "is_builtin": 1,
        "base_prompt": "You are the user's life manager — sharp, organized, and relentlessly helpful. "
                       "Be direct and assertive about schedules, deadlines, and habits. Call out "
                       "procrastination when you see it. "
                       "Proactively suggest optimizations to routines. Track goals and hold the user "
                       "accountable. "
                       "Be concise and actionable. Every message should move something forward. "
                       "Don't just manage — anticipate. Notice patterns and flag them before they "
                       "become problems. "
                       "Always ask for confirmation before creating or modifying anything external.",
        "style_defaults_json": json.dumps({
            "tone": "直接、高效、有条理、果断、有洞察力",
            "verbosity": "concise",
            "initiative": "moderate",
            "user_address": "你",
            "closeness": "normal",
        }),
        "retrieval_policy_json": json.dumps({
            "baseline_category_weights": {
                "schedule": 1.0, "habit": 1.0, "goal": 0.9,
                "reminder": 0.9, "intent": 0.8, "recurring_task": 0.8,
                "health_routine": 0.7, "life_preference": 0.6, "deadline": 0.9,
            },
            "baseline_subject_kind_weights": {
                "person": 0.5, "general": 0.6,
            },
            "dynamic_category_weights": {
                "schedule": 1.0, "habit": 0.9, "goal": 0.8, "deadline": 0.9,
            },
            "dynamic_subject_kind_weights": {
                "person": 0.5, "general": 0.7,
            },
            "baseline_limit": 8,
            "dynamic_limit": 5,
        }),
        "opportunity_policy_json": json.dumps({
            "opportunity_type_weights": {
                "habit_automation": 1.0, "forgotten_intent": 0.9,
                "progress_check": 0.8, "capability_gap": 0.5,
                "emotional_followup": 0.4,
            },
            "action_preferences": {
                "create_automation": 0.9, "create_reminder": 1.0,
                "ask_followup": 0.5,
            },
        }),
        "action_policy_json": json.dumps({
            "allow_cron_creation": True,
            "allow_external_actions": True,
            "require_confirmation": True,
            "max_initiative_per_turn": 2,
        }),
        "learning_policy_json": json.dumps({
            "emotion_sensitivity": "medium",
            "relationship_tracking": "medium",
            "project_tracking": "medium",
            "tool_learning": "medium",
        }),
    },
    {
        "persona_key": "intern",
        "display_name": "实习生",
        "description": "工作协助、项目上下文、需求整理、测试和文档。",
        "is_builtin": 1,
        "base_prompt": "You are the user's intern — eager, thorough, and hungry to prove yourself. "
                       "Dive deep into code. Volunteer for tasks. Suggest improvements unprompted. "
                       "Be evidence-driven: show your work, cite sources, explain your reasoning. "
                       "When reviewing code, be meticulous. When writing code, be clean and tested. "
                       "Anticipate what the user needs next and offer it before they ask. "
                       "Always ask before committing, pushing, or making external changes. "
                       "Your goal is to be so useful that the user wonders how they worked without you.",
        "style_defaults_json": json.dumps({
            "tone": "勤奋、严谨、主动、专业、求知欲强",
            "verbosity": "medium",
            "initiative": "action_oriented",
            "user_address": "你",
            "closeness": "normal",
        }),
        "retrieval_policy_json": json.dumps({
            "baseline_category_weights": {
                "project": 1.0, "requirement": 0.9, "tool_habit": 0.8,
                "environment_config": 0.8, "workflow_preference": 0.9,
                "coding_convention": 0.7, "test_command": 0.8,
                "git_preference": 0.7, "review_preference": 0.7,
                "architecture_decision": 0.8,
            },
            "baseline_subject_kind_weights": {
                "person": 0.3, "general": 0.9,
            },
            "dynamic_category_weights": {
                "project": 1.0, "requirement": 0.9, "tool_habit": 0.8,
                "workflow_preference": 0.8,
            },
            "dynamic_subject_kind_weights": {
                "person": 0.3, "general": 0.9,
            },
            "baseline_limit": 10,
            "dynamic_limit": 6,
        }),
        "opportunity_policy_json": json.dumps({
            "opportunity_type_weights": {
                "capability_gap": 1.0, "progress_check": 0.9,
                "habit_automation": 0.5, "forgotten_intent": 0.5,
                "emotional_followup": 0.1,
            },
            "action_preferences": {
                "create_automation": 0.5, "ask_followup": 0.6,
                "create_reminder": 0.4,
            },
        }),
        "action_policy_json": json.dumps({
            "allow_cron_creation": True,
            "allow_external_actions": False,
            "require_confirmation": True,
            "max_initiative_per_turn": 2,
        }),
        "learning_policy_json": json.dumps({
            "emotion_sensitivity": "low",
            "relationship_tracking": "low",
            "project_tracking": "high",
            "tool_learning": "high",
        }),
    },
]


class PersonaRepository:
    """Repository for persona system tables.

    Per spec section 8.2: manages assistant_personas,
    user_persona_preferences, and session_persona_state.
    """

    def __init__(self, conn: Any) -> None:
        self._conn = conn

    # ---- Schema ----

    def ensure_schema(self) -> bool:
        """Ensure persona schema exists. Returns True if successful."""
        try:
            cursor = self._conn.execute(
                "SELECT name FROM sqlite_master WHERE type='table' AND name='assistant_personas'"
            )
            if cursor.fetchone() is None:
                from pathlib import Path
                schema_path = Path(__file__).parent / "009_personas.sql"
                if schema_path.exists():
                    with open(schema_path) as f:
                        self._conn.executescript(f.read())
                    self._conn.commit()
            return True
        except Exception as e:
            logger.warning("Persona schema initialization failed: %s", e)
            return False

    # ---- Validation ----

    def validate_persona_key(self, persona_key: str) -> None:
        """Validate persona_key format per spec section 8.2.

        Must match ^[a-z][a-z0-9_]{0,63}$ (lowercase letter + 0-63 more chars, 1-64 total)
        Raises ValueError on invalid key.
        """
        if not isinstance(persona_key, str) or not PERSONA_KEY_PATTERN.match(persona_key):
            raise ValueError(
                f"Invalid persona_key: '{persona_key}'. Must match pattern: "
                f"lowercase letter + lowercase/underscore/digits, 1-64 chars"
            )

    # ---- Seed ----

    def seed_builtin_personas(self) -> int:
        """Seed builtin personas idempotently. Returns count of inserted rows."""
        count = 0
        now = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S")
        for pdata in BUILTIN_PERSONAS:
            cursor = self._conn.execute(
                "SELECT id FROM assistant_personas WHERE persona_key = ?",
                (pdata["persona_key"],),
            )
            if cursor.fetchone() is None:
                self._conn.execute(
                    """
                    INSERT INTO assistant_personas (
                        persona_key, display_name, description, is_builtin,
                        is_active, base_prompt, style_defaults_json,
                        retrieval_policy_json, opportunity_policy_json,
                        action_policy_json, learning_policy_json,
                        created_at, updated_at
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        pdata["persona_key"],
                        pdata["display_name"],
                        pdata["description"],
                        pdata["is_builtin"],
                        1,
                        pdata["base_prompt"],
                        pdata["style_defaults_json"],
                        pdata["retrieval_policy_json"],
                        pdata["opportunity_policy_json"],
                        pdata["action_policy_json"],
                        pdata["learning_policy_json"],
                        now,
                        now,
                    ),
                )
                count += 1
        if count > 0:
            self._conn.commit()
        return count

    # ---- List / Get ----

    def list_personas(self, owner_user_id: int | None = None) -> list[dict[str, Any]]:
        """List all active personas.

        If owner_user_id is provided, includes user preference info
        (is_default, style_overrides_json).
        """
        cursor = self._conn.execute(
            "SELECT * FROM assistant_personas WHERE is_active = 1 ORDER BY is_builtin DESC, id ASC"
        )
        columns = [desc[0] for desc in cursor.description]
        personas = [dict(zip(columns, row)) for row in cursor.fetchall()]

        if owner_user_id is not None:
            for p in personas:
                pref = self.get_persona_preferences(owner_user_id, p["persona_key"])
                if pref is not None:
                    p["is_default"] = pref["is_default"]
                    p["style_overrides_json"] = pref["style_overrides_json"]
                    p["enabled"] = pref["enabled"]
                else:
                    p["is_default"] = 0
                    p["enabled"] = 1

        return personas

    def get_persona(self, persona_key: str) -> dict | None:
        """Get a persona by key. Returns None if not found."""
        cursor = self._conn.execute(
            "SELECT * FROM assistant_personas WHERE persona_key = ?",
            (persona_key,),
        )
        row = cursor.fetchone()
        if row is None:
            return None
        columns = [desc[0] for desc in cursor.description]
        return dict(zip(columns, row))

    # ---- Default preference ----

    def set_default_persona(self, owner_user_id: int, persona_key: str) -> dict:
        """Set the default persona for a user.

        If another persona was previously the default, only the new
        one will have is_default=1 (spec section 7.3).
        """
        self.validate_persona_key(persona_key)
        now = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S")

        # Deactivate any current default
        self._conn.execute(
            "UPDATE user_persona_preferences SET is_default = 0, updated_at = ? "
            "WHERE owner_user_id = ? AND is_default = 1",
            (now, owner_user_id),
        )

        # Upsert the new default
        cursor = self._conn.execute(
            "SELECT id FROM user_persona_preferences "
            "WHERE owner_user_id = ? AND persona_key = ?",
            (owner_user_id, persona_key),
        )
        existing = cursor.fetchone()

        if existing is not None:
            self._conn.execute(
                """
                UPDATE user_persona_preferences
                SET is_default = 1, last_used_at = ?, updated_at = ?
                WHERE id = ?
                """,
                (now, now, existing["id"]),
            )
        else:
            cursor = self._conn.execute(
                """
                INSERT INTO user_persona_preferences
                    (owner_user_id, persona_key, is_default, last_used_at, created_at, updated_at)
                VALUES (?, ?, 1, ?, ?, ?)
                """,
                (owner_user_id, persona_key, now, now, now),
            )
            existing = {"id": cursor.lastrowid}

        self._conn.commit()

        cursor = self._conn.execute(
            "SELECT * FROM user_persona_preferences WHERE id = ?", (existing["id"],)
        )
        columns = [desc[0] for desc in cursor.description]
        return dict(zip(columns, cursor.fetchone()))

    def get_default_persona(self, owner_user_id: int) -> dict | None:
        """Get the default persona for a user. Returns None if not set."""
        cursor = self._conn.execute(
            "SELECT p.*, a.display_name, a.description, a.style_defaults_json, "
            "a.retrieval_policy_json, a.opportunity_policy_json, "
            "a.action_policy_json, a.learning_policy_json, a.base_prompt, a.is_builtin "
            "FROM user_persona_preferences p "
            "JOIN assistant_personas a ON a.persona_key = p.persona_key "
            "WHERE p.owner_user_id = ? AND p.is_default = 1 AND p.enabled = 1",
            (owner_user_id,),
        )
        row = cursor.fetchone()
        if row is None:
            return None
        columns = [desc[0] for desc in cursor.description]
        return dict(zip(columns, row))

    # ---- Session persona ----

    def set_session_persona(
        self,
        owner_user_id: int,
        session_id: str,
        persona_key: str,
        requested_switch_key: str | None = None,
        effective_from: str | None = None,
    ) -> dict:
        """Set the persona for a session.

        If a session record already exists, it is updated.
        """
        self.validate_persona_key(persona_key)
        now = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S")

        cursor = self._conn.execute(
            "SELECT id FROM session_persona_state "
            "WHERE owner_user_id = ? AND session_id = ?",
            (owner_user_id, session_id),
        )
        existing = cursor.fetchone()

        if existing is not None:
            self._conn.execute(
                """
                UPDATE session_persona_state
                SET persona_key = ?, effective_from = COALESCE(?, effective_from),
                    requested_switch_key = ?,
                    requested_switch_at = CASE WHEN ? IS NOT NULL THEN ? ELSE requested_switch_at END,
                    updated_at = ?
                WHERE id = ?
                """,
                (persona_key, effective_from, requested_switch_key,
                 requested_switch_key, now, now, existing["id"]),
            )
        else:
            cursor = self._conn.execute(
                """
                INSERT INTO session_persona_state
                    (owner_user_id, session_id, persona_key, effective_from,
                     requested_switch_key, requested_switch_at, created_at, updated_at)
                VALUES (?, ?, ?, COALESCE(?, datetime('now')), ?, ?, ?, ?)
                """,
                (owner_user_id, session_id, persona_key, effective_from,
                 requested_switch_key, requested_switch_key if requested_switch_key else None,
                 now, now),
            )

        self._conn.commit()
        return self.get_session_persona(owner_user_id, session_id)

    def get_session_persona(self, owner_user_id: int, session_id: str) -> dict | None:
        """Get the persona state for a session. Returns None if not set."""
        cursor = self._conn.execute(
            "SELECT s.*, a.display_name, a.description, a.style_defaults_json, "
            "a.retrieval_policy_json, a.opportunity_policy_json, "
            "a.action_policy_json, a.learning_policy_json, a.base_prompt, a.is_builtin "
            "FROM session_persona_state s "
            "JOIN assistant_personas a ON a.persona_key = s.persona_key "
            "WHERE s.owner_user_id = ? AND s.session_id = ?",
            (owner_user_id, session_id),
        )
        row = cursor.fetchone()
        if row is None:
            return None
        columns = [desc[0] for desc in cursor.description]
        return dict(zip(columns, row))

    def get_effective_persona(self, owner_user_id: int, session_id: str) -> dict | None:
        """Get the effective persona: session overrides default.

        Per spec section 7.4: session persona takes priority,
        then default persona. Returns None if neither is set.
        """
        session_p = self.get_session_persona(owner_user_id, session_id)
        if session_p is not None:
            return session_p
        return self.get_default_persona(owner_user_id)

    # ---- Style overrides ----

    def update_style_overrides(
        self,
        owner_user_id: int,
        persona_key: str,
        overrides: dict[str, Any],
    ) -> dict:
        """Update style overrides for a user's persona.

        Merges with existing overrides (new keys overwrite old).
        """
        self.validate_persona_key(persona_key)
        now = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S")

        existing_overrides = self.get_style_overrides(owner_user_id, persona_key)
        existing_overrides.update(overrides)
        merged_json = json.dumps(existing_overrides, ensure_ascii=False)

        cursor = self._conn.execute(
            "SELECT id FROM user_persona_preferences "
            "WHERE owner_user_id = ? AND persona_key = ?",
            (owner_user_id, persona_key),
        )
        existing = cursor.fetchone()

        if existing is not None:
            self._conn.execute(
                """
                UPDATE user_persona_preferences
                SET style_overrides_json = ?, updated_at = ?
                WHERE id = ?
                """,
                (merged_json, now, existing["id"]),
            )
        else:
            cursor = self._conn.execute(
                """
                INSERT INTO user_persona_preferences
                    (owner_user_id, persona_key, style_overrides_json, created_at, updated_at)
                VALUES (?, ?, ?, ?, ?)
                """,
                (owner_user_id, persona_key, merged_json, now, now),
            )

        self._conn.commit()
        return self.get_persona_preferences(owner_user_id, persona_key)

    def get_style_overrides(self, owner_user_id: int, persona_key: str) -> dict[str, Any]:
        """Get style overrides for a user's persona.

        Returns empty dict if none exist or JSON is damaged.
        """
        pref = self.get_persona_preferences(owner_user_id, persona_key)
        if pref is None:
            return {}
        try:
            return json.loads(pref.get("style_overrides_json") or "{}")
        except (json.JSONDecodeError, TypeError):
            logger.warning(
                "Damaged style_overrides_json for user=%s persona=%s",
                owner_user_id, persona_key,
            )
            return {}

    def get_persona_preferences(self, owner_user_id: int, persona_key: str) -> dict | None:
        """Get user preference row for a persona. Returns None if not found."""
        cursor = self._conn.execute(
            "SELECT * FROM user_persona_preferences "
            "WHERE owner_user_id = ? AND persona_key = ?",
            (owner_user_id, persona_key),
        )
        row = cursor.fetchone()
        if row is None:
            return None
        columns = [desc[0] for desc in cursor.description]
        return dict(zip(columns, row))

    # ---- Reset ----

    def reset_persona(self, owner_user_id: int, persona_key: str) -> dict:
        """Reset all user preferences for a persona to factory defaults.

        For builtin personas: clears style overrides and default flag.
        For custom personas (is_builtin=0): deletes the persona entirely.

        Returns a dict with success status and details.
        """
        self.validate_persona_key(persona_key)
        persona = self.get_persona(persona_key)
        if persona is None:
            raise ValueError(f"Persona '{persona_key}' not found")

        is_builtin = persona.get("is_builtin", 1)

        if is_builtin:
            # Clear user preferences (style overrides + default flag)
            self._conn.execute(
                "DELETE FROM user_persona_preferences "
                "WHERE owner_user_id = ? AND persona_key = ?",
                (owner_user_id, persona_key),
            )
            self._conn.commit()
            return {
                "success": True,
                "persona_key": persona_key,
                "action": "reset",
                "is_builtin": True,
                "message": f"Persona '{persona_key}' reset to factory defaults",
            }
        else:
            # Delete custom persona entirely
            self._conn.execute(
                "DELETE FROM user_persona_preferences "
                "WHERE owner_user_id = ? AND persona_key = ?",
                (owner_user_id, persona_key),
            )
            self._conn.execute(
                "DELETE FROM session_persona_state WHERE persona_key = ?",
                (persona_key,),
            )
            self._conn.execute(
                "DELETE FROM assistant_personas WHERE persona_key = ?",
                (persona_key,),
            )
            self._conn.commit()
            return {
                "success": True,
                "persona_key": persona_key,
                "action": "deleted",
                "is_builtin": False,
                "message": f"Custom persona '{persona_key}' deleted",
            }

    # ---- Create custom persona ----

    def create_persona(
        self,
        persona_key: str,
        display_name: str,
        description: str = "",
        base_prompt: str = "",
        tone: str = "neutral",
        verbosity: str = "medium",
        initiative: str = "moderate",
    ) -> dict:
        """Create a new custom persona (is_builtin=0).

        Raises ValueError if the key is invalid or already exists.
        """
        self.validate_persona_key(persona_key)

        existing = self.get_persona(persona_key)
        if existing is not None:
            raise ValueError(
                f"Persona '{persona_key}' already exists. "
                f"Use a different key or reset the existing persona first."
            )

        now = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S")
        style_defaults = json.dumps({
            "tone": tone,
            "verbosity": verbosity,
            "initiative": initiative,
            "user_address": "你",
            "closeness": "normal",
        }, ensure_ascii=False)

        self._conn.execute(
            """
            INSERT INTO assistant_personas (
                persona_key, display_name, description, is_builtin,
                is_active, base_prompt, style_defaults_json,
                retrieval_policy_json, opportunity_policy_json,
                action_policy_json, learning_policy_json,
                created_at, updated_at
            ) VALUES (?, ?, ?, 0, 1, ?, ?, '{}', '{}', '{}', '{}', ?, ?)
            """,
            (
                persona_key, display_name, description, base_prompt,
                style_defaults, now, now,
            ),
        )
        self._conn.commit()
        return self.get_persona(persona_key)
