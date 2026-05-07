-- 003_person_aliases.sql
-- Person Aliases Migration
-- Spec: docx/spec/人物别名与关系别名解析_spec.md section 6

-- =============================================================================
-- Table: person_aliases
-- =============================================================================

CREATE TABLE IF NOT EXISTS person_aliases (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    owner_user_id INTEGER NOT NULL,
    person_id INTEGER NOT NULL,
    alias TEXT NOT NULL,
    alias_norm TEXT NOT NULL,
    alias_type TEXT NOT NULL,
    relation_type TEXT,
    confidence REAL NOT NULL DEFAULT 1.0,
    source_type TEXT,
    source_ref TEXT,
    is_active INTEGER NOT NULL DEFAULT 1,
    created_at TEXT NOT NULL DEFAULT (datetime('now')),
    updated_at TEXT NOT NULL DEFAULT (datetime('now')),

    FOREIGN KEY (owner_user_id) REFERENCES app_users(id) ON DELETE CASCADE,
    FOREIGN KEY (person_id) REFERENCES persons(id) ON DELETE CASCADE,

    CHECK (alias_type IN (
        'display_name',
        'nickname',
        'relation',
        'mention',
        'manual',
        'inferred'
    )),
    CHECK (confidence >= 0 AND confidence <= 1),
    CHECK (is_active IN (0, 1))
);

-- =============================================================================
-- Indexes
-- =============================================================================

-- Allow same alias to point to multiple persons (for conflict detection)
-- but prevent duplicate alias for same person
CREATE UNIQUE INDEX IF NOT EXISTS ux_person_alias_identity
ON person_aliases (
    owner_user_id,
    person_id,
    alias_norm,
    alias_type,
    COALESCE(relation_type, '')
)
WHERE is_active = 1;

-- Primary lookup index
CREATE INDEX IF NOT EXISTS idx_person_alias_lookup
ON person_aliases(owner_user_id, alias_norm, is_active, confidence DESC);

-- Person -> aliases index
CREATE INDEX IF NOT EXISTS idx_person_alias_person
ON person_aliases(owner_user_id, person_id, is_active);

-- Relation type -> aliases index
CREATE INDEX IF NOT EXISTS idx_person_alias_relation
ON person_aliases(owner_user_id, relation_type, is_active);

-- =============================================================================
-- Trigger: updated_at
-- =============================================================================

CREATE TRIGGER IF NOT EXISTS trg_person_aliases_updated_at
AFTER UPDATE ON person_aliases
FOR EACH ROW
BEGIN
    UPDATE person_aliases
    SET updated_at = datetime('now')
    WHERE id = OLD.id;
END;
