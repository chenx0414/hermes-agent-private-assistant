-- 004_memory_embeddings.sql
-- Semantic embedding index for memory recall
-- Per spec: Section 6 - memory_embeddings table

-- Memory embeddings table for semantic similarity search
-- Stores L2-normalized float32 embeddings for current memory versions
CREATE TABLE IF NOT EXISTS memory_embeddings (
    id INTEGER PRIMARY KEY AUTOINCREMENT,

    owner_user_id INTEGER NOT NULL,
    stream_id INTEGER NOT NULL,
    version_id INTEGER NOT NULL,
    subject_person_id INTEGER NOT NULL,
    related_person_id INTEGER,
    category_code TEXT NOT NULL,

    embedding_provider TEXT NOT NULL,
    embedding_model TEXT NOT NULL,
    embedding_dim INTEGER NOT NULL,
    embedding_format TEXT NOT NULL DEFAULT 'float32_l2',
    embedding BLOB NOT NULL,

    document_hash TEXT NOT NULL,
    document_kind TEXT NOT NULL DEFAULT 'current_memory',

    status TEXT NOT NULL DEFAULT 'active',
    last_error TEXT,
    created_at TEXT NOT NULL DEFAULT (datetime('now')),
    updated_at TEXT NOT NULL DEFAULT (datetime('now')),

    FOREIGN KEY (owner_user_id) REFERENCES app_users(id) ON DELETE CASCADE,
    FOREIGN KEY (stream_id) REFERENCES memory_streams(id) ON DELETE CASCADE,
    FOREIGN KEY (version_id) REFERENCES memory_versions(id) ON DELETE CASCADE,
    FOREIGN KEY (subject_person_id) REFERENCES persons(id) ON DELETE CASCADE,
    FOREIGN KEY (related_person_id) REFERENCES persons(id) ON DELETE SET NULL,

    CHECK (embedding_dim > 0),
    CHECK (embedding_format IN ('float32_l2')),
    CHECK (document_kind IN ('current_memory')),
    CHECK (status IN ('active', 'stale', 'error'))
);

-- Unique index: one embedding per stream/version/provider/model combination
CREATE UNIQUE INDEX IF NOT EXISTS ux_memory_embedding_identity
ON memory_embeddings (
    owner_user_id,
    stream_id,
    version_id,
    embedding_provider,
    embedding_model
);

-- Index for owner queries
CREATE INDEX IF NOT EXISTS idx_memory_embeddings_owner
ON memory_embeddings(owner_user_id, embedding_provider, embedding_model, status);

-- Index for subject person queries
CREATE INDEX IF NOT EXISTS idx_memory_embeddings_subject
ON memory_embeddings(owner_user_id, subject_person_id, embedding_provider, embedding_model, status);

-- Index for related person queries
CREATE INDEX IF NOT EXISTS idx_memory_embeddings_related
ON memory_embeddings(owner_user_id, related_person_id, embedding_provider, embedding_model, status);

-- Index for category queries
CREATE INDEX IF NOT EXISTS idx_memory_embeddings_category
ON memory_embeddings(owner_user_id, category_code, embedding_provider, embedding_model, status);

-- Index for stream lookup
CREATE INDEX IF NOT EXISTS idx_memory_embeddings_stream
ON memory_embeddings(stream_id);

-- Index for version lookup
CREATE INDEX IF NOT EXISTS idx_memory_embeddings_version
ON memory_embeddings(version_id);

-- Trigger to auto-update updated_at on row update
CREATE TRIGGER IF NOT EXISTS trg_memory_embeddings_updated_at
AFTER UPDATE ON memory_embeddings
FOR EACH ROW
BEGIN
    UPDATE memory_embeddings
    SET updated_at = datetime('now')
    WHERE id = OLD.id;
END;

-- Record migration in schema_migrations table if it exists
INSERT OR IGNORE INTO schema_migrations (version, description)
VALUES (4, '004_memory_embeddings');
