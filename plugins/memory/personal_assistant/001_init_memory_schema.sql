-- 001_init_memory_schema.sql
-- Memory Stream Schema Migration
-- Spec: docx/spec/sqlite设计_spec.md
--
-- This migration creates the core memory stream schema:
-- - app_users: App-level users (owner of memory database)
-- - persons: Memory subjects (owner, partner, friends, family, etc.)
-- - memory_categories: Memory categories (personal_basic, project, habit, etc.)
-- - memory_streams: Long-lived memory topics
-- - memory_versions: Time-aware states of a memory stream
--
-- Views:
-- - current_memory_versions: Current active state of all active memory streams
-- - memory_stream_overview: Memory streams with category and person names
--
-- Triggers:
-- - trg_persons_updated_at: Auto-update updated_at on persons
-- - trg_memory_streams_updated_at: Auto-update updated_at on memory_streams
-- - trg_memory_versions_insert_touch_stream: Touch stream's updated_at when version is inserted

-- =============================================================================
-- PRAGMA Settings
-- =============================================================================

PRAGMA foreign_keys = ON;
PRAGMA journal_mode = WAL;
PRAGMA busy_timeout = 5000;
PRAGMA encoding = 'UTF-8';

-- =============================================================================
-- Table: app_users
-- =============================================================================

CREATE TABLE IF NOT EXISTS app_users (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    username TEXT NOT NULL UNIQUE,
    display_name TEXT,
    timezone TEXT NOT NULL DEFAULT 'Asia/Shanghai',
    created_at TEXT NOT NULL DEFAULT (datetime('now')),
    updated_at TEXT NOT NULL DEFAULT (datetime('now'))
);

CREATE INDEX IF NOT EXISTS idx_app_users_username
ON app_users(username);

-- =============================================================================
-- Table: persons
-- =============================================================================

CREATE TABLE IF NOT EXISTS persons (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    owner_user_id INTEGER NOT NULL,
    display_name TEXT NOT NULL,
    nickname TEXT,
    avatar_uri TEXT,
    is_primary INTEGER NOT NULL DEFAULT 0,
    notes TEXT,
    created_at TEXT NOT NULL DEFAULT (datetime('now')),
    updated_at TEXT NOT NULL DEFAULT (datetime('now')),
    FOREIGN KEY (owner_user_id) REFERENCES app_users(id) ON DELETE CASCADE,
    CHECK (is_primary IN (0, 1))
);

-- Each app user can have only one primary person
CREATE UNIQUE INDEX IF NOT EXISTS ux_primary_person_per_owner
ON persons(owner_user_id)
WHERE is_primary = 1;

-- Common query index
CREATE INDEX IF NOT EXISTS idx_persons_owner_user_id
ON persons(owner_user_id);

-- =============================================================================
-- Table: memory_categories
-- =============================================================================

CREATE TABLE IF NOT EXISTS memory_categories (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    code TEXT NOT NULL UNIQUE,
    name TEXT NOT NULL,
    parent_id INTEGER,
    description TEXT,
    sort_order INTEGER NOT NULL DEFAULT 0,
    is_system INTEGER NOT NULL DEFAULT 1,
    created_at TEXT NOT NULL DEFAULT (datetime('now')),
    updated_at TEXT NOT NULL DEFAULT (datetime('now')),
    FOREIGN KEY (parent_id) REFERENCES memory_categories(id),
    CHECK (is_system IN (0, 1))
);

-- Seed data for initial categories
INSERT INTO memory_categories (code, name, description, sort_order) VALUES
    ('personal_basic', 'Personal Basic Information', 'Name, birthday, height, and basic personal information.', 10),
    ('project', 'Project', 'Personal, work, side, or long-term projects.', 20),
    ('habit', 'Habit', 'Recurring behavior patterns.', 30),
    ('goal', 'Goal', 'Desired future outcomes.', 40),
    ('relationship', 'Relationship', 'Relationships with partners, friends, family, and others.', 50),
    ('health', 'Health', 'Physical and mental health information.', 60),
    ('interest', 'Interest', 'Hobbies, preferences, and interests.', 70),
    ('career', 'Career Planning', 'Career direction, professional goals, and job preferences.', 80);

-- =============================================================================
-- Table: memory_streams
-- =============================================================================

CREATE TABLE IF NOT EXISTS memory_streams (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    owner_user_id INTEGER NOT NULL,
    subject_person_id INTEGER NOT NULL,
    related_person_id INTEGER,
    category_id INTEGER NOT NULL,
    stream_key TEXT NOT NULL,
    title TEXT NOT NULL,
    description TEXT,
    status TEXT NOT NULL DEFAULT 'active',
    importance INTEGER NOT NULL DEFAULT 0,
    sensitivity TEXT NOT NULL DEFAULT 'normal',
    created_at TEXT NOT NULL DEFAULT (datetime('now')),
    updated_at TEXT NOT NULL DEFAULT (datetime('now')),
    FOREIGN KEY (owner_user_id) REFERENCES app_users(id) ON DELETE CASCADE,
    FOREIGN KEY (subject_person_id) REFERENCES persons(id) ON DELETE CASCADE,
    FOREIGN KEY (related_person_id) REFERENCES persons(id) ON DELETE SET NULL,
    FOREIGN KEY (category_id) REFERENCES memory_categories(id),
    CHECK (status IN ('active', 'archived', 'deleted')),
    CHECK (importance >= 0 AND importance <= 100),
    CHECK (sensitivity IN ('low', 'normal', 'high', 'private'))
);

-- Unique identity index
CREATE UNIQUE INDEX IF NOT EXISTS ux_memory_stream_identity
ON memory_streams (
    owner_user_id,
    subject_person_id,
    category_id,
    stream_key,
    COALESCE(related_person_id, -1)
);

-- Common indexes
CREATE INDEX IF NOT EXISTS idx_memory_streams_owner_subject
ON memory_streams(owner_user_id, subject_person_id);

CREATE INDEX IF NOT EXISTS idx_memory_streams_category
ON memory_streams(category_id);

CREATE INDEX IF NOT EXISTS idx_memory_streams_related_person
ON memory_streams(related_person_id);

CREATE INDEX IF NOT EXISTS idx_memory_streams_status
ON memory_streams(status);

-- =============================================================================
-- Table: memory_versions
-- =============================================================================

CREATE TABLE IF NOT EXISTS memory_versions (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    stream_id INTEGER NOT NULL,
    version_no INTEGER NOT NULL,
    valid_from TEXT NOT NULL,
    valid_to TEXT,
    recorded_at TEXT NOT NULL DEFAULT (datetime('now')),
    observed_at TEXT,
    operation TEXT NOT NULL DEFAULT 'set',
    summary TEXT NOT NULL,
    value_json TEXT NOT NULL,
    confidence REAL NOT NULL DEFAULT 1.0,
    source_type TEXT,
    source_ref TEXT,
    created_at TEXT NOT NULL DEFAULT (datetime('now')),
    FOREIGN KEY (stream_id) REFERENCES memory_streams(id) ON DELETE CASCADE,
    UNIQUE (stream_id, version_no),
    CHECK (operation IN ('set', 'update', 'correct', 'delete', 'note')),
    CHECK (confidence >= 0 AND confidence <= 1),
    CHECK (valid_to IS NULL OR valid_to >= valid_from),
    CHECK (json_valid(value_json))
);

-- Indexes
CREATE INDEX IF NOT EXISTS idx_memory_versions_stream_id
ON memory_versions(stream_id);

CREATE INDEX IF NOT EXISTS idx_memory_versions_valid_range
ON memory_versions(stream_id, valid_from, valid_to);

CREATE INDEX IF NOT EXISTS idx_memory_versions_recorded_at
ON memory_versions(recorded_at);

CREATE INDEX IF NOT EXISTS idx_memory_versions_observed_at
ON memory_versions(observed_at);

-- Partial index for current version queries
CREATE INDEX IF NOT EXISTS idx_memory_versions_current
ON memory_versions(stream_id)
WHERE valid_to IS NULL AND operation != 'delete';

-- =============================================================================
-- View: current_memory_versions
-- =============================================================================

CREATE VIEW IF NOT EXISTS current_memory_versions AS
SELECT
    s.id AS stream_id,
    s.owner_user_id,
    s.subject_person_id,
    s.related_person_id,
    s.category_id,
    s.stream_key,
    s.title,
    s.description,
    s.status AS stream_status,
    s.importance,
    s.sensitivity,
    v.id AS version_id,
    v.version_no,
    v.valid_from,
    v.valid_to,
    v.recorded_at,
    v.observed_at,
    v.operation,
    v.summary,
    v.value_json,
    v.confidence,
    v.source_type,
    v.source_ref
FROM memory_streams s
JOIN memory_versions v ON v.stream_id = s.id
WHERE
    s.status = 'active'
    AND v.valid_to IS NULL
    AND v.operation != 'delete';

-- =============================================================================
-- View: memory_stream_overview
-- =============================================================================

CREATE VIEW IF NOT EXISTS memory_stream_overview AS
SELECT
    s.id AS stream_id,
    s.owner_user_id,
    s.subject_person_id,
    p.display_name AS subject_display_name,
    s.related_person_id,
    rp.display_name AS related_display_name,
    c.code AS category_code,
    c.name AS category_name,
    s.stream_key,
    s.title,
    s.status,
    s.importance,
    s.sensitivity,
    s.created_at,
    s.updated_at
FROM memory_streams s
JOIN persons p ON p.id = s.subject_person_id
LEFT JOIN persons rp ON rp.id = s.related_person_id
JOIN memory_categories c ON c.id = s.category_id;

-- =============================================================================
-- Trigger: trg_persons_updated_at
-- =============================================================================

CREATE TRIGGER IF NOT EXISTS trg_persons_updated_at
AFTER UPDATE ON persons
FOR EACH ROW
BEGIN
    UPDATE persons
    SET updated_at = datetime('now')
    WHERE id = OLD.id;
END;

-- =============================================================================
-- Trigger: trg_memory_streams_updated_at
-- =============================================================================

CREATE TRIGGER IF NOT EXISTS trg_memory_streams_updated_at
AFTER UPDATE ON memory_streams
FOR EACH ROW
BEGIN
    UPDATE memory_streams
    SET updated_at = datetime('now')
    WHERE id = OLD.id;
END;

-- =============================================================================
-- Trigger: trg_memory_versions_insert_touch_stream
-- =============================================================================

CREATE TRIGGER IF NOT EXISTS trg_memory_versions_insert_touch_stream
AFTER INSERT ON memory_versions
FOR EACH ROW
BEGIN
    UPDATE memory_streams
    SET updated_at = datetime('now')
    WHERE id = NEW.stream_id;
END;

-- =============================================================================
-- Schema Migration Tracking
-- =============================================================================

CREATE TABLE IF NOT EXISTS schema_migrations (
    version INTEGER PRIMARY KEY,
    applied_at TEXT NOT NULL DEFAULT (datetime('now')),
    description TEXT NOT NULL
);

-- Record this migration
INSERT INTO schema_migrations (version, description) VALUES (1, '001_init_memory_schema');
