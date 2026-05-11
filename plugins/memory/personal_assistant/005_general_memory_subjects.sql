-- 005_general_memory_subjects.sql
-- General Memory Subjects Migration
-- Spec: docx/spec/通用记忆系统定位升级_spec.md section 6
--
-- NOTE: For idempotent column additions, this migration must be applied via
-- provider.py which uses PRAGMA table_info() to check before adding columns.
-- This SQL file provides the base schema for fresh installs.

-- =============================================================================
-- New Tables: memory_subjects
-- =============================================================================

-- General-purpose subject table for non-person memories
-- Examples: projects (hermes-agent), tools (scripts/run_tests.sh),
-- environments (Hermes runtime), workflows (TDD process)
CREATE TABLE IF NOT EXISTS memory_subjects (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    owner_user_id INTEGER NOT NULL,
    subject_type TEXT NOT NULL,
    subject_key TEXT NOT NULL,
    display_name TEXT NOT NULL,
    description TEXT,
    status TEXT NOT NULL DEFAULT 'active',
    confidence REAL NOT NULL DEFAULT 1.0,
    source_type TEXT,
    source_ref TEXT,
    metadata_json TEXT NOT NULL DEFAULT '{}',
    created_at TEXT NOT NULL DEFAULT (datetime('now')),
    updated_at TEXT NOT NULL DEFAULT (datetime('now')),

    FOREIGN KEY (owner_user_id) REFERENCES app_users(id) ON DELETE CASCADE,

    CHECK (subject_type IN (
        'person',
        'project',
        'tool',
        'environment',
        'workflow',
        'resource',
        'organization',
        'concept',
        'general'
    )),
    CHECK (status IN ('active', 'archived', 'deleted')),
    CHECK (confidence >= 0 AND confidence <= 1),
    CHECK (json_valid(metadata_json))
);

-- Unique identity: one active subject per (owner, type, key)
CREATE UNIQUE INDEX IF NOT EXISTS ux_memory_subject_identity
ON memory_subjects(owner_user_id, subject_type, subject_key)
WHERE status = 'active';

-- Index for owner + type queries
CREATE INDEX IF NOT EXISTS idx_memory_subjects_owner_type
ON memory_subjects(owner_user_id, subject_type, status);

-- Index for subject key lookups
CREATE INDEX IF NOT EXISTS idx_memory_subjects_key
ON memory_subjects(subject_type, subject_key);

-- =============================================================================
-- New Tables: memory_subject_aliases
-- =============================================================================

-- Aliases for general subjects (similar to person_aliases)
-- Examples:
--   subject: project/hermes-agent -> aliases: "当前 repo", "Hermes Agent", "这个 repo"
--   subject: tool/scripts/run_tests.sh -> aliases: "跑测试命令", "测试 wrapper"
CREATE TABLE IF NOT EXISTS memory_subject_aliases (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    owner_user_id INTEGER NOT NULL,
    memory_subject_id INTEGER NOT NULL,
    alias TEXT NOT NULL,
    alias_norm TEXT NOT NULL,
    alias_type TEXT NOT NULL,
    confidence REAL NOT NULL DEFAULT 1.0,
    source_type TEXT,
    source_ref TEXT,
    is_active INTEGER NOT NULL DEFAULT 1,
    created_at TEXT NOT NULL DEFAULT (datetime('now')),
    updated_at TEXT NOT NULL DEFAULT (datetime('now')),

    FOREIGN KEY (owner_user_id) REFERENCES app_users(id) ON DELETE CASCADE,
    FOREIGN KEY (memory_subject_id) REFERENCES memory_subjects(id) ON DELETE CASCADE,

    CHECK (alias_type IN (
        'display_name',
        'repo_name',
        'path',
        'command',
        'env_var',
        'manual',
        'inferred'
    )),
    CHECK (confidence >= 0 AND confidence <= 1),
    CHECK (is_active IN (0, 1))
);

-- Unique identity index for aliases
CREATE UNIQUE INDEX IF NOT EXISTS ux_memory_subject_alias_identity
ON memory_subject_aliases(
    owner_user_id,
    memory_subject_id,
    alias_norm,
    alias_type
)
WHERE is_active = 1;

-- Lookup index for alias resolution
CREATE INDEX IF NOT EXISTS idx_memory_subject_alias_lookup
ON memory_subject_aliases(owner_user_id, alias_norm, is_active, confidence DESC);

-- Index for subject -> aliases queries
CREATE INDEX IF NOT EXISTS idx_memory_subject_alias_subject
ON memory_subject_aliases(owner_user_id, memory_subject_id, is_active);

-- =============================================================================
-- memory_streams extended columns (for fresh install)
-- These columns are added via provider.py for existing databases
-- subject_kind: defaults to 'person' for backward compatibility
-- memory_subject_id: NULL for person memories, references memory_subjects.id for general
-- context_json: JSON for additional subject context
-- =============================================================================

-- =============================================================================
-- Triggers: updated_at
-- =============================================================================

CREATE TRIGGER IF NOT EXISTS trg_memory_subjects_updated_at
AFTER UPDATE ON memory_subjects
FOR EACH ROW
BEGIN
    UPDATE memory_subjects
    SET updated_at = datetime('now')
    WHERE id = OLD.id;
END;

CREATE TRIGGER IF NOT EXISTS trg_memory_subject_aliases_updated_at
AFTER UPDATE ON memory_subject_aliases
FOR EACH ROW
BEGIN
    UPDATE memory_subject_aliases
    SET updated_at = datetime('now')
    WHERE id = OLD.id;
END;

-- =============================================================================
-- New Memory Categories (General Purpose)
-- =============================================================================

INSERT OR IGNORE INTO memory_categories (code, name, description, sort_order) VALUES
    ('project_convention', 'Project Convention', 'Stable rules and conventions for a project or repository.', 90),
    ('tool_habit', 'Tool Habit', 'Preferred commands, tools, and operational habits.', 100),
    ('environment_config', 'Environment Configuration', 'Local paths, configuration, runtime and profile details.', 110),
    ('workflow_preference', 'Workflow Preference', 'User-preferred ways of working with Hermes or coding agents.', 120),
    ('decision', 'Decision', 'Durable decisions and rationale.', 130),
    ('troubleshooting', 'Troubleshooting', 'Known errors, fixes, recovery steps, and debugging notes.', 140),
    ('resource', 'Resource', 'Important files, docs, URLs, commands, and references.', 150),
    ('implementation_note', 'Implementation Note', 'Durable technical notes about implementation state.', 160);

-- =============================================================================
-- schema_migrations table (for tracking applied migrations)
-- =============================================================================

CREATE TABLE IF NOT EXISTS schema_migrations (
    version INTEGER PRIMARY KEY,
    description TEXT,
    applied_at TEXT NOT NULL DEFAULT (datetime('now'))
);

INSERT OR IGNORE INTO schema_migrations (version, description)
VALUES (5, '005_general_memory_subjects');
