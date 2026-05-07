-- 002_memory_search_fts.sql
-- FTS5 Full-Text Search Index for Memory Streams
-- Spec: docx/spec/FTS5记忆流检索增强_spec.md section 6
--
-- Creates: memory_search_fts virtual table using FTS5
-- Fields: title, summary, content_text, tags_text, person_text,
--          relation_text, category_text, cjk_text
-- Plus UNINDEXED structural filter fields: stream_id, version_id,
--          owner_user_id, subject_person_id, related_person_id,
--          category_code, recorded_at, valid_from
--
-- Tokenizer: unicode61 remove_diacritics 2 with prefix index 2 3 4

-- =============================================================================
-- FTS5 Virtual Table
-- =============================================================================

CREATE VIRTUAL TABLE IF NOT EXISTS memory_search_fts USING fts5(
    title,
    summary,
    content_text,
    tags_text,
    person_text,
    relation_text,
    category_text,
    cjk_text,

    stream_id UNINDEXED,
    version_id UNINDEXED,
    owner_user_id UNINDEXED,
    subject_person_id UNINDEXED,
    related_person_id UNINDEXED,
    category_code UNINDEXED,
    recorded_at UNINDEXED,
    valid_from UNINDEXED,

    tokenize = 'unicode61 remove_diacritics 2',
    prefix = '2 3 4'
);
