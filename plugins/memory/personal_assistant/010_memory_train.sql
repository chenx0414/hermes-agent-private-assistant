-- 010_memory_train.sql
-- Train Batch Memory Training System Schema
-- Spec: docx/spec/Train功能_spec.md section 7

CREATE TABLE IF NOT EXISTS memory_train_runs (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    run_id TEXT NOT NULL UNIQUE,
    owner_user_id INTEGER NOT NULL,
    source_path TEXT NOT NULL,
    source_type TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'draft',
    dry_run INTEGER NOT NULL DEFAULT 1,
    config_json TEXT NOT NULL DEFAULT '{}',
    summary_json TEXT NOT NULL DEFAULT '{}',
    created_at TEXT NOT NULL DEFAULT (datetime('now')),
    started_at TEXT,
    finished_at TEXT,
    error_message TEXT,
    FOREIGN KEY (owner_user_id) REFERENCES app_users(id)
);

CREATE INDEX IF NOT EXISTS idx_memory_train_runs_run_id
ON memory_train_runs(run_id);

CREATE INDEX IF NOT EXISTS idx_memory_train_runs_status
ON memory_train_runs(status);

CREATE INDEX IF NOT EXISTS idx_memory_train_runs_owner
ON memory_train_runs(owner_user_id);

CREATE TABLE IF NOT EXISTS memory_train_sources (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    run_id TEXT NOT NULL,
    source_uri TEXT NOT NULL,
    source_kind TEXT NOT NULL,
    source_hash TEXT,
    source_mtime TEXT,
    source_time TEXT,
    parser_type TEXT NOT NULL,
    metadata_json TEXT NOT NULL DEFAULT '{}',
    created_at TEXT NOT NULL DEFAULT (datetime('now')),
    FOREIGN KEY (run_id) REFERENCES memory_train_runs(run_id) ON DELETE CASCADE
);

CREATE INDEX IF NOT EXISTS idx_memory_train_sources_run
ON memory_train_sources(run_id);

CREATE INDEX IF NOT EXISTS idx_memory_train_sources_kind
ON memory_train_sources(source_kind);

CREATE TABLE IF NOT EXISTS memory_train_evidence (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    run_id TEXT NOT NULL,
    source_id INTEGER NOT NULL,
    evidence_hash TEXT NOT NULL,
    evidence_text TEXT NOT NULL,
    occurred_at TEXT,
    observed_at TEXT NOT NULL DEFAULT (datetime('now')),
    locator_json TEXT NOT NULL DEFAULT '{}',
    sensitivity TEXT NOT NULL DEFAULT 'normal',
    created_at TEXT NOT NULL DEFAULT (datetime('now')),
    FOREIGN KEY (run_id) REFERENCES memory_train_runs(run_id) ON DELETE CASCADE,
    FOREIGN KEY (source_id) REFERENCES memory_train_sources(id) ON DELETE CASCADE
);

CREATE INDEX IF NOT EXISTS idx_memory_train_evidence_run
ON memory_train_evidence(run_id);

CREATE INDEX IF NOT EXISTS idx_memory_train_evidence_hash
ON memory_train_evidence(evidence_hash);

CREATE INDEX IF NOT EXISTS idx_memory_train_evidence_source
ON memory_train_evidence(source_id);

CREATE TABLE IF NOT EXISTS memory_train_person_candidates (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    run_id TEXT NOT NULL,
    evidence_id INTEGER NOT NULL,
    raw_reference TEXT NOT NULL,
    normalized_reference TEXT NOT NULL,
    relation_hint TEXT,
    name_hint TEXT,
    pronoun_hint TEXT,
    workplace_hint TEXT,
    role_hint TEXT,
    candidate_type TEXT NOT NULL,
    resolution_status TEXT NOT NULL,
    resolved_person_id INTEGER,
    confidence REAL NOT NULL DEFAULT 0.0,
    decision_reason TEXT NOT NULL DEFAULT '',
    candidates_json TEXT NOT NULL DEFAULT '[]',
    created_at TEXT NOT NULL DEFAULT (datetime('now')),
    FOREIGN KEY (run_id) REFERENCES memory_train_runs(run_id) ON DELETE CASCADE,
    FOREIGN KEY (evidence_id) REFERENCES memory_train_evidence(id) ON DELETE CASCADE,
    FOREIGN KEY (resolved_person_id) REFERENCES persons(id)
);

CREATE INDEX IF NOT EXISTS idx_train_person_candidates_run
ON memory_train_person_candidates(run_id);

CREATE INDEX IF NOT EXISTS idx_train_person_candidates_status
ON memory_train_person_candidates(resolution_status);

CREATE TABLE IF NOT EXISTS memory_train_memory_candidates (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    run_id TEXT NOT NULL,
    evidence_id INTEGER NOT NULL,
    subject_kind TEXT,
    subject_key TEXT,
    subject_person_id INTEGER,
    memory_subject_id INTEGER,
    related_person_id INTEGER,
    category_code TEXT NOT NULL,
    content_json TEXT NOT NULL,
    tags_json TEXT NOT NULL DEFAULT '[]',
    occurred_at TEXT,
    valid_from TEXT,
    valid_to TEXT,
    confidence REAL NOT NULL DEFAULT 0.0,
    temporal_status TEXT NOT NULL DEFAULT 'current_candidate',
    write_action TEXT NOT NULL,
    target_stream_id INTEGER,
    decision_status TEXT NOT NULL DEFAULT 'planned',
    decision_reason TEXT NOT NULL DEFAULT '',
    risk_flags_json TEXT NOT NULL DEFAULT '[]',
    created_at TEXT NOT NULL DEFAULT (datetime('now')),
    FOREIGN KEY (run_id) REFERENCES memory_train_runs(run_id) ON DELETE CASCADE,
    FOREIGN KEY (evidence_id) REFERENCES memory_train_evidence(id) ON DELETE CASCADE,
    FOREIGN KEY (subject_person_id) REFERENCES persons(id),
    FOREIGN KEY (memory_subject_id) REFERENCES memory_subjects(id),
    FOREIGN KEY (target_stream_id) REFERENCES memory_streams(id)
);

CREATE INDEX IF NOT EXISTS idx_train_memory_candidates_run
ON memory_train_memory_candidates(run_id);

CREATE INDEX IF NOT EXISTS idx_train_memory_candidates_status
ON memory_train_memory_candidates(decision_status);

CREATE INDEX IF NOT EXISTS idx_train_memory_candidates_action
ON memory_train_memory_candidates(write_action);

CREATE TABLE IF NOT EXISTS memory_train_imports (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    run_id TEXT NOT NULL,
    candidate_id INTEGER,
    action TEXT NOT NULL,
    stream_id INTEGER,
    version_id INTEGER,
    person_id INTEGER,
    subject_id INTEGER,
    alias_id INTEGER,
    applied_at TEXT NOT NULL DEFAULT (datetime('now')),
    rollback_status TEXT NOT NULL DEFAULT 'active',
    rollback_reason TEXT,
    FOREIGN KEY (run_id) REFERENCES memory_train_runs(run_id) ON DELETE CASCADE,
    FOREIGN KEY (candidate_id) REFERENCES memory_train_memory_candidates(id)
);

CREATE INDEX IF NOT EXISTS idx_memory_train_imports_run
ON memory_train_imports(run_id);

CREATE INDEX IF NOT EXISTS idx_memory_train_imports_rollback
ON memory_train_imports(rollback_status);

INSERT OR IGNORE INTO schema_migrations (version, description)
VALUES (10, '010_memory_train');
