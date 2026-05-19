"""TDD Tests for PersonaRepository per spec Phase 1.

Tests cover:
1. Schema creation (assistant_personas, user_persona_preferences, session_persona_state)
2. Seed builtin personas idempotently
3. list_personas returns ai_companion/life_manager/intern
4. get_persona by key
5. get/set default persona (only one default)
6. style overrides merge with defaults
7. Session persona get/set
8. Invalid persona_key rejected
9. Damaged JSON degrades gracefully
"""

from __future__ import annotations

import json
import tempfile
from pathlib import Path

import pytest


@pytest.fixture
def temp_db():
    """Provide a temporary database with schema."""
    with tempfile.TemporaryDirectory() as tmpdir:
        db_path = Path(tmpdir) / "test_persona.db"
        import sqlite3
        conn = sqlite3.connect(str(db_path))
        conn.row_factory = sqlite3.Row

        conn.executescript("""
            CREATE TABLE IF NOT EXISTS app_users (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                username TEXT NOT NULL UNIQUE,
                display_name TEXT,
                timezone TEXT NOT NULL DEFAULT 'Asia/Shanghai',
                created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
            );

            INSERT INTO app_users (username) VALUES ('test_owner');

            CREATE TABLE IF NOT EXISTS assistant_personas (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                persona_key TEXT NOT NULL,
                display_name TEXT NOT NULL,
                description TEXT NOT NULL DEFAULT '',
                is_builtin INTEGER NOT NULL DEFAULT 0,
                is_active INTEGER NOT NULL DEFAULT 1,
                base_prompt TEXT NOT NULL DEFAULT '',
                style_defaults_json TEXT NOT NULL DEFAULT '{}',
                retrieval_policy_json TEXT NOT NULL DEFAULT '{}',
                opportunity_policy_json TEXT NOT NULL DEFAULT '{}',
                action_policy_json TEXT NOT NULL DEFAULT '{}',
                learning_policy_json TEXT NOT NULL DEFAULT '{}',
                created_at TEXT NOT NULL DEFAULT (datetime('now')),
                updated_at TEXT NOT NULL DEFAULT (datetime('now')),
                UNIQUE(persona_key)
            );

            CREATE TABLE IF NOT EXISTS user_persona_preferences (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                owner_user_id INTEGER NOT NULL,
                persona_key TEXT NOT NULL,
                is_default INTEGER NOT NULL DEFAULT 0,
                style_overrides_json TEXT NOT NULL DEFAULT '{}',
                enabled INTEGER NOT NULL DEFAULT 1,
                last_used_at TEXT,
                created_at TEXT NOT NULL DEFAULT (datetime('now')),
                updated_at TEXT NOT NULL DEFAULT (datetime('now')),
                UNIQUE(owner_user_id, persona_key),
                FOREIGN KEY(owner_user_id) REFERENCES app_users(id) ON DELETE CASCADE
            );

            CREATE TABLE IF NOT EXISTS session_persona_state (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                owner_user_id INTEGER NOT NULL,
                session_id TEXT NOT NULL,
                persona_key TEXT NOT NULL,
                effective_from TEXT NOT NULL DEFAULT (datetime('now')),
                requested_switch_key TEXT,
                requested_switch_at TEXT,
                created_at TEXT NOT NULL DEFAULT (datetime('now')),
                updated_at TEXT NOT NULL DEFAULT (datetime('now')),
                UNIQUE(owner_user_id, session_id),
                FOREIGN KEY(owner_user_id) REFERENCES app_users(id) ON DELETE CASCADE
            );
        """)
        conn.commit()

        yield conn
        conn.close()


@pytest.fixture
def repo(temp_db):
    """Provide a PersonaRepository instance."""
    from plugins.memory.personal_assistant.persona_repository import PersonaRepository
    return PersonaRepository(temp_db)


@pytest.fixture
def owner_user_id(temp_db):
    """Get the test owner user ID."""
    cursor = temp_db.execute("SELECT id FROM app_users WHERE username = ?", ("test_owner",))
    return cursor.fetchone()["id"]


class TestPersonaRepository:
    """Tests for PersonaRepository."""

    def test_seed_builtin_personas_idempotent(self, repo):
        """Seed builtin personas and verify they can be re-seeded without duplicates."""
        count1 = repo.seed_builtin_personas()
        assert count1 == 3, f"Expected 3 builtin personas seeded, got {count1}"

        count2 = repo.seed_builtin_personas()
        assert count2 == 0, f"Expected 0 new personas on re-seed, got {count2}"

    def test_list_personas_returns_all_builtin(self, repo):
        """list_personas should return ai_companion, life_manager, intern."""
        repo.seed_builtin_personas()
        personas = repo.list_personas()

        keys = [p["persona_key"] for p in personas]
        assert "ai_companion" in keys
        assert "life_manager" in keys
        assert "intern" in keys
        assert len(personas) == 3

    def test_get_persona_by_key(self, repo):
        """get_persona should return the correct persona by key."""
        repo.seed_builtin_personas()

        p = repo.get_persona("intern")
        assert p is not None
        assert p["persona_key"] == "intern"
        assert p["display_name"] != ""
        assert p["description"] != ""

    def test_get_persona_nonexistent_returns_none(self, repo):
        """get_persona should return None for nonexistent key."""
        p = repo.get_persona("nonexistent")
        assert p is None

    def test_set_default_persona(self, repo, owner_user_id):
        """set_default_persona should create or update default preference."""
        repo.seed_builtin_personas()
        result = repo.set_default_persona(owner_user_id, "intern")
        assert result["is_default"] == 1
        assert result["persona_key"] == "intern"

    def test_set_default_persona_only_one_default(self, repo, owner_user_id):
        """Setting a new default should remove default from previous."""
        repo.seed_builtin_personas()

        repo.set_default_persona(owner_user_id, "ai_companion")
        repo.set_default_persona(owner_user_id, "intern")

        pref = repo.get_default_persona(owner_user_id)
        assert pref["persona_key"] == "intern"

    def test_get_default_persona_returns_none_when_not_set(self, repo, owner_user_id):
        """get_default_persona should return None when no default is set."""
        repo.seed_builtin_personas()
        p = repo.get_default_persona(owner_user_id)
        assert p is None

    def test_set_session_persona(self, repo, owner_user_id):
        """set_session_persona should store session persona state."""
        repo.seed_builtin_personas()
        result = repo.set_session_persona(
            owner_user_id=owner_user_id,
            session_id="test-session-1",
            persona_key="intern",
        )
        assert result["persona_key"] == "intern"
        assert result["session_id"] == "test-session-1"

    def test_get_session_persona(self, repo, owner_user_id):
        """get_session_persona should retrieve stored session persona."""
        repo.seed_builtin_personas()
        repo.set_session_persona(owner_user_id, "test-session-1", "life_manager")

        result = repo.get_session_persona(owner_user_id, "test-session-1")
        assert result is not None
        assert result["persona_key"] == "life_manager"

    def test_get_session_persona_nonexistent_returns_none(self, repo, owner_user_id):
        """get_session_persona should return None for nonexistent session."""
        result = repo.get_session_persona(owner_user_id, "no-such-session")
        assert result is None

    def test_get_effective_persona_session_overrides_default(self, repo, owner_user_id):
        """Session persona should override default persona."""
        repo.seed_builtin_personas()
        repo.set_default_persona(owner_user_id, "ai_companion")
        repo.set_session_persona(owner_user_id, "session-1", "intern")

        effective = repo.get_effective_persona(owner_user_id, "session-1")
        assert effective["persona_key"] == "intern"

    def test_get_effective_persona_falls_back_to_default(self, repo, owner_user_id):
        """Without a session record, effective persona should be default."""
        repo.seed_builtin_personas()
        repo.set_default_persona(owner_user_id, "life_manager")

        effective = repo.get_effective_persona(owner_user_id, "no-session")
        assert effective["persona_key"] == "life_manager"

    def test_get_effective_persona_returns_none_when_no_default(self, repo, owner_user_id):
        """Without session or default, effective persona should be None."""
        repo.seed_builtin_personas()
        effective = repo.get_effective_persona(owner_user_id, "no-session")
        assert effective is None

    def test_update_style_overrides(self, repo, owner_user_id):
        """update_style_overrides should save overrides merged with defaults."""
        repo.seed_builtin_personas()
        repo.set_default_persona(owner_user_id, "ai_companion")

        overrides = {"user_address": "阿策", "tone": "温柔、俏皮"}
        result = repo.update_style_overrides(owner_user_id, "ai_companion", overrides)
        assert result["persona_key"] == "ai_companion"

        stored = json.loads(result["style_overrides_json"])
        assert stored.get("user_address") == "阿策"
        assert stored.get("tone") == "温柔、俏皮"

    def test_update_style_overrides_merges(self, repo, owner_user_id):
        """Second override update should merge with existing overrides."""
        repo.seed_builtin_personas()
        repo.set_default_persona(owner_user_id, "ai_companion")

        repo.update_style_overrides(owner_user_id, "ai_companion", {"user_address": "阿策"})
        repo.update_style_overrides(owner_user_id, "ai_companion", {"tone": "俏皮"})

        result = repo.get_persona_preferences(owner_user_id, "ai_companion")
        stored = json.loads(result["style_overrides_json"])
        assert stored.get("user_address") == "阿策"
        assert stored.get("tone") == "俏皮"

    def test_invalid_persona_key_rejected(self, repo):
        """persona_key with invalid format should raise ValueError."""
        invalid_keys = ["", "InvalidKey", "has space", "UPPERCASE", "a" * 65]
        for key in invalid_keys:
            with pytest.raises(ValueError, match="persona_key"):
                repo.validate_persona_key(key)

    def test_valid_persona_key_accepted(self, repo):
        """Valid persona_keys should pass validation."""
        valid_keys = ["ai_companion", "life_manager", "intern", "custom_123", "a", "a_b"]
        for key in valid_keys:
            repo.validate_persona_key(key)  # should not raise

    def test_damaged_json_degradation(self, temp_db, repo, owner_user_id):
        """Damaged JSON in style_overrides_json should degrade gracefully."""
        repo.seed_builtin_personas()
        repo.set_default_persona(owner_user_id, "ai_companion")

        temp_db.execute(
            "UPDATE user_persona_preferences SET style_overrides_json = '{invalid json' "
            "WHERE owner_user_id = ? AND persona_key = ?",
            (owner_user_id, "ai_companion"),
        )
        temp_db.commit()

        overrides = repo.get_style_overrides(owner_user_id, "ai_companion")
        assert overrides == {}

    def test_list_personas_with_preferences(self, repo, owner_user_id):
        """list_personas should include is_default and style info."""
        repo.seed_builtin_personas()
        repo.set_default_persona(owner_user_id, "intern")

        personas = repo.list_personas(owner_user_id=owner_user_id)
        intern_data = next(p for p in personas if p["persona_key"] == "intern")
        assert intern_data.get("is_default") == 1

    def test_set_session_persona_updates_existing(self, repo, owner_user_id):
        """Setting session persona again should update existing record."""
        repo.seed_builtin_personas()
        repo.set_session_persona(owner_user_id, "session-1", "intern")
        repo.set_session_persona(owner_user_id, "session-1", "life_manager")

        result = repo.get_session_persona(owner_user_id, "session-1")
        assert result["persona_key"] == "life_manager"

    def test_session_persona_with_requested_switch(self, repo, owner_user_id):
        """set_session_persona should support requested_switch_key."""
        repo.seed_builtin_personas()
        repo.set_session_persona(
            owner_user_id=owner_user_id,
            session_id="session-1",
            persona_key="intern",
            requested_switch_key="ai_companion",
        )

        result = repo.get_session_persona(owner_user_id, "session-1")
        assert result.get("requested_switch_key") == "ai_companion"

    def test_get_persona_preferences_nonexistent_returns_none(self, repo, owner_user_id):
        """get_persona_preferences should return None when no row exists."""
        pref = repo.get_persona_preferences(owner_user_id, "ai_companion")
        assert pref is None

    # ---- Reset ----

    def test_reset_builtin_persona_clears_preferences(self, repo, owner_user_id):
        """Reset builtin persona should clear all user preferences."""
        repo.seed_builtin_personas()
        repo.set_default_persona(owner_user_id, "ai_companion")
        repo.update_style_overrides(owner_user_id, "ai_companion", {"user_address": "小马"})

        result = repo.reset_persona(owner_user_id, "ai_companion")
        assert result["success"] is True
        assert result["action"] == "reset"
        assert result["is_builtin"] is True

        pref = repo.get_persona_preferences(owner_user_id, "ai_companion")
        assert pref is None

    def test_reset_custom_persona_deletes_it(self, repo, owner_user_id):
        """Reset custom persona should delete it entirely."""
        repo.create_persona(
            persona_key="test_custom",
            display_name="Test Custom",
            description="A test custom persona",
        )

        result = repo.reset_persona(owner_user_id, "test_custom")
        assert result["success"] is True
        assert result["action"] == "deleted"
        assert result["is_builtin"] is False

        persona = repo.get_persona("test_custom")
        assert persona is None

    def test_reset_nonexistent_persona_raises(self, repo, owner_user_id):
        """Reset nonexistent persona should raise ValueError."""
        with pytest.raises(ValueError, match="not found"):
            repo.reset_persona(owner_user_id, "nonexistent")

    # ---- Create ----

    def test_create_custom_persona(self, repo):
        """create_persona should insert a non-builtin persona."""
        result = repo.create_persona(
            persona_key="my_custom",
            display_name="My Custom",
            description="A custom persona for testing",
            base_prompt="You are a custom test persona.",
            tone="friendly",
            verbosity="verbose",
            initiative="action_oriented",
        )
        assert result["persona_key"] == "my_custom"
        assert result["display_name"] == "My Custom"
        assert result["is_builtin"] == 0
        assert result["is_active"] == 1

        persona = repo.get_persona("my_custom")
        assert persona is not None
        assert persona["base_prompt"] == "You are a custom test persona."

    def test_create_duplicate_persona_raises(self, repo):
        """create_persona with existing key should raise ValueError."""
        repo.create_persona(
            persona_key="my_custom",
            display_name="My Custom",
        )
        with pytest.raises(ValueError, match="already exists"):
            repo.create_persona(
                persona_key="my_custom",
                display_name="My Custom Again",
            )

    def test_create_custom_persona_default_style(self, repo):
        """create_persona with default style values should work."""
        result = repo.create_persona(
            persona_key="minimal",
            display_name="Minimal",
        )
        persona = repo.get_persona("minimal")
        style = json.loads(persona["style_defaults_json"])
        assert style["tone"] == "neutral"
        assert style["verbosity"] == "medium"
        assert style["user_address"] == "你"
