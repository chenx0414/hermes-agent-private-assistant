-- 013_compiled_truths.sql
-- Compiled Truth + Timeline: entity-page pattern inspired by GBrain.
-- Each entity (person, project, topic, tool) has one current "compiled truth"
-- (LLM-rewritten summary) and an append-only timeline of evidence changes.

CREATE TABLE IF NOT EXISTS compiled_truths (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    entity_type TEXT NOT NULL CHECK(entity_type IN ('person', 'project', 'topic', 'tool')),
    entity_key TEXT NOT NULL,
    compiled_truth TEXT NOT NULL DEFAULT '',
    compiled_at TEXT NOT NULL DEFAULT (datetime('now')),
    version INTEGER NOT NULL DEFAULT 1,
    source_memory_ids TEXT NOT NULL DEFAULT '[]',
    confidence REAL NOT NULL DEFAULT 0.5,
    UNIQUE(entity_type, entity_key)
);

CREATE INDEX IF NOT EXISTS idx_compiled_truths_type_key
    ON compiled_truths(entity_type, entity_key);

CREATE TABLE IF NOT EXISTS truth_timeline (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    truth_id INTEGER NOT NULL REFERENCES compiled_truths(id) ON DELETE CASCADE,
    source_memory_ids TEXT NOT NULL DEFAULT '[]',
    evidence TEXT NOT NULL DEFAULT '',
    change_description TEXT NOT NULL DEFAULT '',
    previous_truth TEXT NOT NULL DEFAULT '',
    new_truth TEXT NOT NULL DEFAULT '',
    recorded_at TEXT NOT NULL DEFAULT (datetime('now'))
);

CREATE INDEX IF NOT EXISTS idx_truth_timeline_truth_id
    ON truth_timeline(truth_id);

CREATE INDEX IF NOT EXISTS idx_truth_timeline_recorded_at
    ON truth_timeline(recorded_at);
