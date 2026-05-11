-- 006_general_memory_view_columns.sql
-- Add memory_subject_id and subject_kind to current_memory_versions view
-- Spec: docx/spec/通用记忆系统定位升级_spec.md section 6
--
-- This migration updates the current_memory_versions view to include
-- columns needed for general memory subject queries.

-- Recreate current_memory_versions view with new columns
-- Note: SQLite doesn't support ALTER VIEW, so we drop and recreate

-- Drop existing view
DROP VIEW IF EXISTS current_memory_versions;

-- Create view with memory_subject_id and subject_kind
CREATE VIEW IF NOT EXISTS current_memory_versions AS
SELECT
    s.id AS stream_id,
    s.owner_user_id,
    s.subject_person_id,
    s.related_person_id,
    s.category_id,
    s.stream_key,
    s.title,
    s.description,
    s.status AS stream_status,
    s.importance,
    s.sensitivity,
    s.memory_subject_id,
    s.subject_kind,
    v.id AS version_id,
    v.version_no,
    v.valid_from,
    v.valid_to,
    v.recorded_at,
    v.observed_at,
    v.operation,
    v.summary,
    v.value_json,
    v.confidence,
    v.source_type,
    v.source_ref
FROM memory_streams s
JOIN memory_versions v ON v.stream_id = s.id
WHERE
    s.status = 'active'
    AND v.valid_to IS NULL
    AND v.operation != 'delete';
