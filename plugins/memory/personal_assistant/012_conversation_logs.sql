-- 012_conversation_logs: Raw conversation archive (ground truth)
-- Stores original user/assistant messages + tool call results per session

CREATE TABLE IF NOT EXISTS conversation_logs (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    session_id TEXT NOT NULL,
    turn_number INTEGER NOT NULL DEFAULT 0,
    role TEXT NOT NULL CHECK(role IN ('user', 'assistant', 'tool', 'system')),
    content TEXT NOT NULL DEFAULT '',
    tool_name TEXT DEFAULT NULL,
    tool_call_id TEXT DEFAULT NULL,
    metadata_json TEXT NOT NULL DEFAULT '{}',
    created_at TEXT NOT NULL DEFAULT (datetime('now')),
    updated_at TEXT NOT NULL DEFAULT (datetime('now'))
);

CREATE INDEX IF NOT EXISTS idx_conversation_logs_session
    ON conversation_logs(session_id, turn_number);

CREATE INDEX IF NOT EXISTS idx_conversation_logs_role
    ON conversation_logs(role);

CREATE INDEX IF NOT EXISTS idx_conversation_logs_created
    ON conversation_logs(created_at);
