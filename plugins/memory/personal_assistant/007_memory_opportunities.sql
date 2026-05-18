-- 007_memory_opportunities.sql
-- Memory Opportunities Schema for Proactive Opportunity Discovery System
-- Spec: docx/spec/主动机会发现系统_spec.md section 7

-- Table for storing proactive opportunity suggestions
CREATE TABLE IF NOT EXISTS memory_opportunities (
    id INTEGER PRIMARY KEY AUTOINCREMENT,

    owner_user_id INTEGER NOT NULL,

    opportunity_key TEXT NOT NULL,
    opportunity_type TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'pending',

    title TEXT NOT NULL,
    reason TEXT NOT NULL,
    suggestion TEXT NOT NULL,

    subject_kind TEXT,
    subject_id TEXT,
    subject_name TEXT,

    suggested_action TEXT,
    action_level INTEGER NOT NULL DEFAULT 0,
    action_payload_json TEXT,

    source_stream_ids_json TEXT NOT NULL DEFAULT '[]',
    source_version_ids_json TEXT NOT NULL DEFAULT '[]',
    evidence_json TEXT NOT NULL DEFAULT '[]',

    required_capabilities_json TEXT NOT NULL DEFAULT '[]',
    available_capabilities_json TEXT NOT NULL DEFAULT '[]',
    missing_capabilities_json TEXT NOT NULL DEFAULT '[]',

    confidence REAL NOT NULL DEFAULT 0.0,
    utility REAL NOT NULL DEFAULT 0.0,
    urgency REAL NOT NULL DEFAULT 0.0,
    intrusiveness REAL NOT NULL DEFAULT 0.0,
    risk_level TEXT NOT NULL DEFAULT 'low',
    score REAL NOT NULL DEFAULT 0.0,

    shown_count INTEGER NOT NULL DEFAULT 0,
    accepted_count INTEGER NOT NULL DEFAULT 0,
    dismissed_count INTEGER NOT NULL DEFAULT 0,

    first_detected_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
    last_detected_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
    last_shown_at TEXT,
    snooze_until TEXT,
    expires_at TEXT,
    completed_at TEXT,
    invalidated_at TEXT,

    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
    updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,

    FOREIGN KEY(owner_user_id) REFERENCES app_users(id)
);

-- Unique constraint on opportunity_key per user for upsert behavior
CREATE UNIQUE INDEX IF NOT EXISTS ux_memory_opportunities_owner_key
ON memory_opportunities(owner_user_id, opportunity_key);

-- Index for querying active opportunities by status and score
CREATE INDEX IF NOT EXISTS idx_memory_opportunities_owner_status_score
ON memory_opportunities(owner_user_id, status, score DESC);

-- Index for querying by type and status
CREATE INDEX IF NOT EXISTS idx_memory_opportunities_type_status
ON memory_opportunities(opportunity_type, status);

-- Index for snooze filtering
CREATE INDEX IF NOT EXISTS idx_memory_opportunities_snooze
ON memory_opportunities(owner_user_id, snooze_until);

-- Index for expiration filtering
CREATE INDEX IF NOT EXISTS idx_memory_opportunities_expires
ON memory_opportunities(owner_user_id, expires_at);
