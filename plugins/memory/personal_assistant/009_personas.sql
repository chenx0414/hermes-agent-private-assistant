-- 009_personas.sql
-- Persona System Schema for Personal Assistant Personality System
-- Spec: docx/spec/私人助理人格系统_spec.md section 7

-- Table for storing builtin and custom persona templates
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

-- Table for user preferences and overrides per persona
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

-- Table for tracking session-level persona state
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

-- Index for user_persona_preferences lookup
CREATE INDEX IF NOT EXISTS idx_user_persona_prefs_owner
ON user_persona_preferences(owner_user_id);

-- Index for finding active personas
CREATE INDEX IF NOT EXISTS idx_assistant_personas_active
ON assistant_personas(is_active);

-- Index for session persona lookup
CREATE INDEX IF NOT EXISTS idx_session_persona_owner_session
ON session_persona_state(owner_user_id, session_id);
