-- 011_memory_train_review.sql
-- Train Review System: candidate decisions and git commits
-- Spec: docx/spec/Train原计划补齐_spec.md sections 6.2, 6.3

-- memory_train_git_commits: git commit evidence storage
CREATE TABLE IF NOT EXISTS memory_train_git_commits (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    run_id TEXT NOT NULL,
    commit_sha TEXT NOT NULL,
    short_sha TEXT NOT NULL,
    author_name TEXT,
    author_email_hash TEXT,
    authored_at TEXT,
    committed_at TEXT,
    subject TEXT NOT NULL,
    body TEXT,
    files_changed_json TEXT NOT NULL DEFAULT '[]',
    stats_json TEXT NOT NULL DEFAULT '{}',
    created_at TEXT NOT NULL DEFAULT (datetime('now')),
    UNIQUE(run_id, commit_sha)
);

CREATE INDEX IF NOT EXISTS idx_memory_train_git_commits_run
ON memory_train_git_commits(run_id);

-- memory_train_candidate_decisions: audit trail for candidate review actions
CREATE TABLE IF NOT EXISTS memory_train_candidate_decisions (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    run_id TEXT NOT NULL,
    candidate_id INTEGER NOT NULL,
    action TEXT NOT NULL,
    before_json TEXT NOT NULL DEFAULT '{}',
    after_json TEXT NOT NULL DEFAULT '{}',
    reason TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL DEFAULT (datetime('now'))
);

CREATE INDEX IF NOT EXISTS idx_memory_train_candidate_decisions_run
ON memory_train_candidate_decisions(run_id);

CREATE INDEX IF NOT EXISTS idx_memory_train_candidate_decisions_candidate
ON memory_train_candidate_decisions(candidate_id);

-- Add audit columns for candidate review tracking (idempotent via Python try/except in init)
-- Note: SQLite ADD COLUMN IF NOT EXISTS supported since 3.35.0, using PRAGMA compatibility
-- Columns: edited_content_json, edited_category_code, reviewed_at, reviewed_by

INSERT OR IGNORE INTO schema_migrations (version, description)
VALUES (11, '011_memory_train_review');
