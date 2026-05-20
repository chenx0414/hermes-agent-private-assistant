-- Migration 013: Add content_hash column for Claude-Mem style dedup
-- Enables O(1) exact dedup before the O(n*m) Jaccard similarity check.

ALTER TABLE memory_versions ADD COLUMN content_hash TEXT DEFAULT '';

CREATE INDEX IF NOT EXISTS idx_memory_versions_content_hash
    ON memory_versions(content_hash);
