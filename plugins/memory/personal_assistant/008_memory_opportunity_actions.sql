-- 008_memory_opportunity_actions.sql
-- Memory Opportunity Actions Schema for Proactive Opportunity Action System
-- Spec: docx/spec/主动机会动作闭环_spec.md section 7

-- Table for storing opportunity actions (execution projections)
CREATE TABLE IF NOT EXISTS memory_opportunity_actions (
    id INTEGER PRIMARY KEY AUTOINCREMENT,

    owner_user_id INTEGER NOT NULL,
    opportunity_id INTEGER NOT NULL,

    action_key TEXT NOT NULL,
    action_type TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'planned',

    title TEXT NOT NULL,
    description TEXT NOT NULL,
    confirmation_prompt TEXT NOT NULL,

    risk_level TEXT NOT NULL DEFAULT 'low',
    action_level INTEGER NOT NULL DEFAULT 1,
    execution_mode TEXT NOT NULL DEFAULT 'local_plan',

    required_capabilities_json TEXT NOT NULL DEFAULT '[]',
    available_capabilities_json TEXT NOT NULL DEFAULT '[]',
    missing_capabilities_json TEXT NOT NULL DEFAULT '[]',

    arguments_json TEXT NOT NULL DEFAULT '{}',
    result_json TEXT NOT NULL DEFAULT '{}',
    error_json TEXT NOT NULL DEFAULT '{}',

    planned_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
    confirmed_at TEXT,
    started_at TEXT,
    completed_at TEXT,
    failed_at TEXT,
    cancelled_at TEXT,

    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
    updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,

    FOREIGN KEY(owner_user_id) REFERENCES app_users(id),
    FOREIGN KEY(opportunity_id) REFERENCES memory_opportunities(id)
);

-- Unique constraint on action_key per user for upsert behavior
-- Format: <opportunity_id>:<action_type>:<payload_hash>
CREATE UNIQUE INDEX IF NOT EXISTS ux_memory_opportunity_actions_owner_key
ON memory_opportunity_actions(owner_user_id, action_key);

-- Index for querying actions by opportunity and status
CREATE INDEX IF NOT EXISTS idx_memory_opportunity_actions_opportunity_status
ON memory_opportunity_actions(opportunity_id, status);

-- Index for querying active actions by owner and status
CREATE INDEX IF NOT EXISTS idx_memory_opportunity_actions_owner_status
ON memory_opportunity_actions(owner_user_id, status, updated_at DESC);
