"""Search Index for Structured Memory Stream Full-Text Search.

This module manages the FTS5 full-text search index for memory streams.

Per spec: docx/spec/FTS5记忆流检索增强_spec.md
"""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any

# =============================================================================
# Availability
# =============================================================================


def _check_fts5_available(conn: "Any") -> bool:
    """Check if FTS5 is available in this SQLite build.

    Tries to create a temp virtual table. Returns True if successful.
    """
    try:
        cursor = conn.execute(
            "CREATE VIRTUAL TABLE temp.fts5_probe USING fts5(content)"
        )
        cursor.close()
        conn.execute("DROP TABLE IF EXISTS temp.fts5_probe")
        return True
    except Exception:
        return False


# =============================================================================
# Helper Functions
# =============================================================================


def extract_content_text(value_json: dict) -> str:
    """Extract searchable text from value_json dict.

    Per spec section 7.2:
    - If content dict with language keys (en, zh), extract all language values
    - If tags list, skip (goes to tags_text)
    - Recursively extract scalar values from nested dicts (max depth 3)
    - Include relation_type from relationship memories
    """
    if not isinstance(value_json, dict):
        return ""

    parts: list[str] = []

    # content field: may be dict with language keys or plain string
    content = value_json.get("content")
    if content is None:
        # Try extracting other scalar values
        content = value_json

    if isinstance(content, dict):
        for lang_value in content.values():
            if isinstance(lang_value, str) and lang_value.strip():
                parts.append(lang_value.strip())
    elif isinstance(content, str) and content.strip():
        parts.append(content.strip())

    # relation_type from relationship memories
    rel_type = value_json.get("relation_type")
    if isinstance(rel_type, str) and rel_type.strip():
        parts.append(rel_type.strip())

    # relationship status
    status = value_json.get("status")
    if isinstance(status, str) and status.strip():
        parts.append(status.strip())

    # Recursively extract scalar values (depth 3)
    def _extract_scalars(obj: Any, depth: int = 0) -> None:
        if depth >= 3:
            return
        if isinstance(obj, dict):
            for v in obj.values():
                _extract_scalars(v, depth + 1)
        elif isinstance(obj, list):
            for item in obj:
                _extract_scalars(item, depth + 1)
        elif isinstance(obj, (int, float, bool)):
            parts.append(str(obj))

    _extract_scalars(value_json)

    return " ".join(parts)


def extract_tags_text(value_json: dict) -> str:
    """Extract tags list into space-joined text."""
    if not isinstance(value_json, dict):
        return ""
    tags = value_json.get("tags")
    if isinstance(tags, list):
        return " ".join(str(t) for t in tags if isinstance(t, str))
    return ""


def build_cjk_ngrams(text: str, *, min_n: int = 1, max_n: int = 4) -> str:
    """Generate CJK n-grams for short-term search.

    Per spec section 8.1:
    - Extracts continuous CJK character sequences
    - Generates n-grams of length min_n to max_n
    - Also includes original sequences (up to 8 chars) for exact matching
    - Used to ensure short Chinese terms like '日料' are searchable

    Improvement per Item 5: include 1-grams and original sequences.
    """
    # Find all CJK character sequences (1 or more consecutive CJK chars)
    cjk_seqs = re.findall(r"[一-鿿]+", text)

    ngrams: list[str] = []
    for seq in cjk_seqs:
        seq_len = len(seq)
        # Include the original sequence as a whole token (up to 8 chars)
        if seq_len <= 8:
            ngrams.append(seq)
        # Generate n-grams from 1 to max_n
        for n in range(min_n, min(max_n + 1, seq_len + 1)):
            for i in range(seq_len - n + 1):
                ngrams.append(seq[i : i + n])

    return " ".join(ngrams)


def build_fts_query(query: str) -> str | None:
    """Build a safe FTS5 MATCH query from user input.

    Per spec section 9 - token whitelist:
    - Only allow alphanumeric tokens and CJK characters
    - Reject FTS operators injected by user (", ', NEAR, AND, OR, NOT, etc.)
    - Prefix matching for English tokens
    - CJK n-gram expansion for short-term Chinese matching

    Improvement per Item 5:
    - Reduced stop words for better Chinese matching
    - Original CJK tokens preserved alongside n-grams
    - More CJK Unicode ranges covered
    """
    if not query or not query.strip():
        return None

    # Minimal stop words - only filter truly uninformative particles
    stop_words: set[str] = {"吗", "呢", "的", "了", "吧", "啊", "呀"}

    # Characters to strip (FTS operators and punctuation)
    strip_chars = re.compile(r'["\'():\*\^]|NEAR|AND|OR|NOT|NOT', re.IGNORECASE)

    cleaned = strip_chars.sub(" ", query)
    # Split on whitespace
    tokens = cleaned.split()

    valid_tokens: list[str] = []
    for token in tokens:
        token = token.strip()
        if not token:
            continue
        # Check if token is valid: alphanumeric + CJK mix
        is_valid = bool(re.search(r"[\w一-鿿]", token))
        if not is_valid:
            continue

        # Filter minimal stop words
        if token in stop_words:
            continue

        # Prefix match for ASCII tokens (English words)
        if token.isascii():
            valid_tokens.append(f'"{token}"*')
        else:
            # Chinese token: preserver original for exact match + generate n-grams
            cjk_ngrams = build_cjk_ngrams(token, min_n=1, max_n=4)
            if cjk_ngrams:
                gram_list = cjk_ngrams.split()
                # Sort: longer grams first (more specific), then shorter
                gram_list.sort(key=lambda g: (len(g), g), reverse=True)
                # Add original token first for exact match
                seen = set()
                for gram in gram_list:
                    if gram not in seen:
                        seen.add(gram)
                        valid_tokens.append(f'"{gram}"')
            else:
                valid_tokens.append(f'"{token}"')

    if not valid_tokens:
        return None

    return " OR ".join(valid_tokens)


# =============================================================================
# Memory Search Index Repository
# =============================================================================


class MemorySearchIndexRepository:
    """Manages FTS5 search index for memory streams.

    Handles schema creation, document building, upsert/delete,
    and FTS search queries.
    """

    def __init__(self, conn: "Any") -> None:
        self.conn = conn
        self._available: bool | None = None
        self._has_alias_table: bool | None = None

    def _has_person_aliases_table(self) -> bool:
        """Check if person_aliases table exists (graceful degradation)."""
        if self._has_alias_table is None:
            cursor = self.conn.execute(
                "SELECT name FROM sqlite_master WHERE type='table' AND name='person_aliases'"
            )
            self._has_alias_table = cursor.fetchone() is not None
        return self._has_alias_table

    def is_available(self) -> bool:
        """Return True if FTS5 is available in this SQLite build.

        Result is cached after first call.
        """
        if self._available is None:
            self._available = _check_fts5_available(self.conn)
        return self._available

    def ensure_schema(self) -> bool:
        """Create the memory_search_fts FTS5 virtual table.

        Returns True if table was created or already exists.
        Returns False if FTS5 is not available.

        Idempotent: safe to call multiple times.
        """
        if not self.is_available():
            return False

        fts_sql_path = Path(__file__).parent / "002_memory_search_fts.sql"
        if fts_sql_path.exists():
            self.conn.executescript(fts_sql_path.read_text())
        else:
            self.conn.execute(
                "CREATE VIRTUAL TABLE IF NOT EXISTS memory_search_fts USING fts5("
                "title, summary, content_text, tags_text, person_text, "
                "relation_text, category_text, cjk_text, "
                "stream_id UNINDEXED, version_id UNINDEXED, "
                "owner_user_id UNINDEXED, subject_person_id UNINDEXED, "
                "related_person_id UNINDEXED, category_code UNINDEXED, "
                "recorded_at UNINDEXED, valid_from UNINDEXED, "
                "tokenize = 'unicode61 remove_diacritics 2', "
                "prefix = '2 3 4'"
                ")"
            )
        self.conn.commit()
        return True

    def _build_index_document(self, row: dict) -> dict:
        """Build an FTS index document from a memory row.

        Per spec section 7 - builds indexable text fields:
        - content_text: from value_json content + scalar values
        - tags_text: from value_json tags list
        - person_text: subject + related display_name and nicknames
        - relation_text: relation_type + relationship summary
        - category_text: category code + name
        - cjk_text: CJK n-grams for short-term search

        Returns a dict with all FTS columns.
        """
        # Parse value_json
        value_json_raw = row.get("value_json", "{}")
        if isinstance(value_json_raw, str):
            try:
                value_json = json.loads(value_json_raw)
            except json.JSONDecodeError:
                value_json = {}
        else:
            value_json = value_json_raw

        # content_text: version-level content only (NOT stream title, which is static)
        # Per spec: content.en + content.zh + selected scalar values from value_json
        # The stream title is not included because it doesn't change on version update
        content_text = extract_content_text(value_json)

        # summary is version-level (v.summary from memory_versions)
        # Include it for text matching since it reflects the current version
        summary_text = row.get("summary", "")
        if summary_text:
            content_text = f"{content_text} {summary_text}"

        # tags_text
        tags_text = extract_tags_text(value_json)

        # person_text: subject + related names + aliases
        # Per spec section 11.5: person_text includes active aliases for recall
        # Also includes general subject info (subject_kind, subject_key) for non-person memories
        person_parts: list[str] = []
        if row.get("subject_display_name"):
            person_parts.append(row["subject_display_name"])
        if row.get("subject_nickname"):
            person_parts.append(row["subject_nickname"])
        # Include active alias norms for subject person
        if row.get("subject_alias_text"):
            person_parts.append(row["subject_alias_text"])
        if row.get("related_display_name"):
            person_parts.append(row["related_display_name"])
        if row.get("related_nickname"):
            person_parts.append(row["related_nickname"])
        # Include active alias norms for related person
        if row.get("related_alias_text"):
            person_parts.append(row["related_alias_text"])
        # Include general subject info for non-person memories
        if row.get("subject_kind"):
            person_parts.append(row["subject_kind"])
        if row.get("subject_key"):
            person_parts.append(row["subject_key"])
        person_text = " ".join(person_parts)

        # relation_text
        rel_parts: list[str] = []
        rel_type = value_json.get("relation_type", "")
        if isinstance(rel_type, str) and rel_type:
            rel_parts.append(rel_type)
        status = value_json.get("status", "")
        if isinstance(status, str) and status:
            rel_parts.append(status)
        if summary_text and value_json.get("relation_type"):
            rel_parts.append(summary_text)
        relation_text = " ".join(rel_parts)

        # category_text
        cat_parts: list[str] = []
        if row.get("category_code"):
            cat_parts.append(row["category_code"])
        if row.get("category_name"):
            cat_parts.append(row["category_name"])
        category_text = " ".join(cat_parts)

        # cjk_text: generate n-grams from value_json content only (not summary)
        # Per spec: cjk_text must reflect current version content only
        # summary is NOT included because it is narrative text set at version creation
        # and does not update when content changes (would cause stale n-grams)
        # person_text and category_text are stable (don't change per stream) so safe
        content_for_ngram = extract_content_text(value_json)
        all_text = " ".join(
            filter(None, [content_for_ngram, person_text])
        )
        cjk_text = build_cjk_ngrams(all_text)

        return {
            "summary": row.get("summary", "") or "",
            "content_text": content_text,
            "tags_text": tags_text,
            "person_text": person_text,
            "relation_text": relation_text,
            "category_text": category_text,
            "cjk_text": cjk_text,
            "stream_id": row.get("stream_id"),
            "version_id": row.get("version_id"),
            "owner_user_id": row.get("owner_user_id"),
            "subject_person_id": row.get("subject_person_id"),
            "related_person_id": row.get("related_person_id"),
            "category_code": row.get("category_code"),
            "recorded_at": row.get("recorded_at"),
            "valid_from": row.get("valid_from"),
        }

    def rebuild_all(self, owner_user_id: int | None = None) -> int:
        """Rebuild the entire FTS index from current memory versions.

        Per spec section 10.3 - deletes all existing FTS rows and reindexes
        from current_memory_versions view.

        Args:
            owner_user_id: If provided, only rebuild for this owner.
                          If None, rebuild for all owners.

        Returns:
            Number of FTS rows inserted.
        """
        if not self.is_available():
            return 0

        self.ensure_schema()

        # Delete all existing FTS rows
        if owner_user_id is not None:
            self.conn.execute(
                "DELETE FROM memory_search_fts WHERE owner_user_id = ?",
                (owner_user_id,),
            )
        else:
            self.conn.execute("DELETE FROM memory_search_fts")

        # Fetch current memories from view
        # Includes active aliases for subject and related persons (per spec section 11.5)
        if self._has_person_aliases_table():
            alias_subqueries = """,COALESCE((
                    SELECT GROUP_CONCAT(DISTINCT pa.alias_norm || ' ')
                    FROM person_aliases pa
                    WHERE pa.person_id = m.subject_person_id
                      AND pa.is_active = 1
                      AND pa.owner_user_id = m.owner_user_id
                ), '') AS subject_alias_text,
                COALESCE((
                    SELECT GROUP_CONCAT(DISTINCT pa.alias_norm || ' ')
                    FROM person_aliases pa
                    WHERE pa.person_id = m.related_person_id
                      AND pa.is_active = 1
                      AND pa.owner_user_id = m.owner_user_id
                ), '') AS related_alias_text"""
        else:
            alias_subqueries = ""

        if owner_user_id is not None:
            cursor = self.conn.execute(
                f"""
                SELECT
                    m.stream_id,
                    m.version_id,
                    m.owner_user_id,
                    m.subject_person_id,
                    m.related_person_id,
                    m.title,
                    m.summary,
                    m.value_json,
                    m.recorded_at,
                    m.valid_from,
                    m.category_id,
                    m.subject_kind,
                    m.subject_key,
                    sp.display_name AS subject_display_name,
                    sp.nickname AS subject_nickname,
                    rp.display_name AS related_display_name,
                    rp.nickname AS related_nickname,
                    c.code AS category_code,
                    c.name AS category_name
                    {alias_subqueries}
                FROM current_memory_versions m
                LEFT JOIN persons sp ON sp.id = m.subject_person_id
                LEFT JOIN persons rp ON rp.id = m.related_person_id
                JOIN memory_categories c ON c.id = m.category_id
                WHERE m.owner_user_id = ?
                """,
                (owner_user_id,),
            )
        else:
            cursor = self.conn.execute(
                f"""
                SELECT
                    m.stream_id,
                    m.version_id,
                    m.owner_user_id,
                    m.subject_person_id,
                    m.related_person_id,
                    m.title,
                    m.summary,
                    m.value_json,
                    m.recorded_at,
                    m.valid_from,
                    m.category_id,
                    m.subject_kind,
                    m.subject_key,
                    sp.display_name AS subject_display_name,
                    sp.nickname AS subject_nickname,
                    rp.display_name AS related_display_name,
                    rp.nickname AS related_nickname,
                    c.code AS category_code,
                    c.name AS category_name
                    {alias_subqueries}
                FROM current_memory_versions m
                LEFT JOIN persons sp ON sp.id = m.subject_person_id
                LEFT JOIN persons rp ON rp.id = m.related_person_id
                JOIN memory_categories c ON c.id = m.category_id
                """
            )

        columns = [desc[0] for desc in cursor.description]
        rows = [dict(zip(columns, row)) for row in cursor.fetchall()]

        count = 0
        for row in rows:
            doc = self._build_index_document(row)
            self.conn.execute(
                """
                INSERT INTO memory_search_fts(
                    summary, content_text, tags_text, person_text,
                    relation_text, category_text, cjk_text,
                    stream_id, version_id, owner_user_id, subject_person_id,
                    related_person_id, category_code, recorded_at, valid_from
                ) VALUES (
                    :summary, :content_text, :tags_text, :person_text,
                    :relation_text, :category_text, :cjk_text,
                    :stream_id, :version_id, :owner_user_id, :subject_person_id,
                    :related_person_id, :category_code, :recorded_at, :valid_from
                )
                """,
                doc,
            )
            count += 1

        self.conn.commit()
        return count

    def upsert_current_stream(self, stream_id: int) -> bool:
        """Upsert the current version of a stream into FTS index.

        Per spec section 10.3 - removes old FTS row for this stream
        then inserts the current version.

        Args:
            stream_id: The stream to upsert.

        Returns:
            True if upsert succeeded, False if FTS unavailable or stream not found.
        """
        if not self.is_available():
            return False

        self.ensure_schema()

        # Get current version with context + active aliases for subject and related persons
        if self._has_person_aliases_table():
            cursor = self.conn.execute(
                """
                SELECT
                    m.stream_id,
                    m.version_id,
                    m.owner_user_id,
                    m.subject_person_id,
                    m.related_person_id,
                    m.title,
                    m.summary,
                    m.value_json,
                    m.recorded_at,
                    m.valid_from,
                    sp.display_name AS subject_display_name,
                    sp.nickname AS subject_nickname,
                    rp.display_name AS related_display_name,
                    rp.nickname AS related_nickname,
                    c.code AS category_code,
                    c.name AS category_name,
                    COALESCE((
                        SELECT GROUP_CONCAT(DISTINCT pa.alias_norm || ' ')
                        FROM person_aliases pa
                        WHERE pa.person_id = m.subject_person_id
                          AND pa.is_active = 1
                          AND pa.owner_user_id = m.owner_user_id
                    ), '') AS subject_alias_text,
                    COALESCE((
                        SELECT GROUP_CONCAT(DISTINCT pa.alias_norm || ' ')
                        FROM person_aliases pa
                        WHERE pa.person_id = m.related_person_id
                          AND pa.is_active = 1
                          AND pa.owner_user_id = m.owner_user_id
                    ), '') AS related_alias_text
                FROM current_memory_versions m
                JOIN persons sp ON sp.id = m.subject_person_id
                LEFT JOIN persons rp ON rp.id = m.related_person_id
                JOIN memory_categories c ON c.id = m.category_id
                WHERE m.stream_id = ?
                """,
                (stream_id,),
            )
        else:
            cursor = self.conn.execute(
                """
                SELECT
                    m.stream_id,
                    m.version_id,
                    m.owner_user_id,
                    m.subject_person_id,
                    m.related_person_id,
                    m.title,
                    m.summary,
                    m.value_json,
                    m.recorded_at,
                    m.valid_from,
                    sp.display_name AS subject_display_name,
                    sp.nickname AS subject_nickname,
                    rp.display_name AS related_display_name,
                    rp.nickname AS related_nickname,
                    c.code AS category_code,
                    c.name AS category_name,
                    '' AS subject_alias_text,
                    '' AS related_alias_text
                FROM current_memory_versions m
                JOIN persons sp ON sp.id = m.subject_person_id
                LEFT JOIN persons rp ON rp.id = m.related_person_id
                JOIN memory_categories c ON c.id = m.category_id
                WHERE m.stream_id = ?
                """,
                (stream_id,),
            )
        columns = [desc[0] for desc in cursor.description]
        row = cursor.fetchone()
        if row is None:
            return False

        row_dict = dict(zip(columns, row))

        # Delete old FTS rows for this stream
        self.conn.execute(
            "DELETE FROM memory_search_fts WHERE stream_id = ?",
            (stream_id,),
        )

        # Insert new row
        doc = self._build_index_document(row_dict)
        self.conn.execute(
            """
            INSERT INTO memory_search_fts(
                summary, content_text, tags_text, person_text,
                relation_text, category_text, cjk_text,
                stream_id, version_id, owner_user_id, subject_person_id,
                related_person_id, category_code, recorded_at, valid_from
            ) VALUES (
                :summary, :content_text, :tags_text, :person_text,
                :relation_text, :category_text, :cjk_text,
                :stream_id, :version_id, :owner_user_id, :subject_person_id,
                :related_person_id, :category_code, :recorded_at, :valid_from
            )
            """,
            doc,
        )
        self.conn.commit()
        return True

    def delete_stream(self, stream_id: int) -> None:
        """Remove a stream's FTS rows.

        Per spec section 10.6.
        """
        if not self.is_available():
            return
        self.conn.execute(
            "DELETE FROM memory_search_fts WHERE stream_id = ?",
            (stream_id,),
        )
        self.conn.commit()

    def search(
        self,
        owner_user_id: int,
        query: str,
        *,
        category_code: str | None = None,
        subject_person_id: int | None = None,
        related_person_id: int | None = None,
        limit: int = 50,
    ) -> list[dict]:
        """Search the FTS index and return matching rows.

        Per spec section 11.4 - FTS candidates are always filtered
        by structural fields (owner, category, subject, related).

        Args:
            owner_user_id: Owner filter (required).
            query: User query text.
            category_code: Optional category filter.
            subject_person_id: Optional subject person filter.
            related_person_id: Optional related person filter.
            limit: Maximum results to return.

        Returns:
            List of FTS result dicts with stream context.
        """
        if not self.is_available():
            return []

        # Check if the FTS table actually exists (not just that FTS5 is available)
        cursor = self.conn.execute(
            "SELECT name FROM sqlite_master WHERE type='table' AND name='memory_search_fts'"
        )
        if cursor.fetchone() is None:
            return []

        fts_query = build_fts_query(query)
        if fts_query is None:
            return []

        # Build WHERE clause with structural filters
        conditions = ["owner_user_id = ?"]
        params: list[Any] = [owner_user_id]

        if category_code is not None:
            conditions.append("category_code = ?")
            params.append(category_code)
        if subject_person_id is not None:
            conditions.append("subject_person_id = ?")
            params.append(subject_person_id)
        if related_person_id is not None:
            conditions.append("related_person_id = ?")
            params.append(related_person_id)

        where_clause = " AND ".join(conditions)

        sql = f"""
            SELECT
                stream_id, version_id, owner_user_id,
                subject_person_id, related_person_id, category_code,
                title, summary, content_text, tags_text, person_text,
                relation_text, category_text, cjk_text,
                recorded_at, valid_from,
                bm25(memory_search_fts) AS fts_rank
            FROM memory_search_fts
            WHERE {where_clause}
              AND memory_search_fts MATCH ?
            ORDER BY fts_rank ASC
            LIMIT ?
        """
        params.extend([fts_query, limit])

        cursor = self.conn.execute(sql, params)
        columns = [desc[0] for desc in cursor.description]
        return [dict(zip(columns, row)) for row in cursor.fetchall()]
