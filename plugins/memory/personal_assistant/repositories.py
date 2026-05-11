"""Repository layer for Personal Assistant memory system.

This module provides CRUD operations for the memory stream schema per
sqlite设计_spec.md section 20.
"""

import json
from typing import Any


class AppUserRepository:
    """Repository for app_users table."""

    def __init__(self, conn: Any) -> None:
        self.conn = conn

    def create(
        self,
        username: str,
        display_name: str | None = None,
        timezone: str = "Asia/Shanghai",
    ) -> dict:
        """Create a new app user."""
        cursor = self.conn.execute(
            """
            INSERT INTO app_users (username, display_name, timezone)
            VALUES (?, ?, ?)
            """,
            (username, display_name, timezone),
        )
        self.conn.commit()
        return self.get_by_id(cursor.lastrowid)

    def get_by_id(self, user_id: int) -> dict | None:
        """Get app user by ID."""
        cursor = self.conn.execute(
            "SELECT * FROM app_users WHERE id = ?", (user_id,)
        )
        row = cursor.fetchone()
        if row is None:
            return None
        columns = [desc[0] for desc in cursor.description]
        return dict(zip(columns, row))

    def get_by_username(self, username: str) -> dict | None:
        """Get app user by username."""
        cursor = self.conn.execute(
            "SELECT * FROM app_users WHERE username = ?", (username,)
        )
        row = cursor.fetchone()
        if row is None:
            return None
        columns = [desc[0] for desc in cursor.description]
        return dict(zip(columns, row))

    def get_or_create(
        self,
        username: str,
        display_name: str | None = None,
        timezone: str = "Asia/Shanghai",
    ) -> dict:
        """Get existing user or create new one if not exists.

        This implements the SELECT-before-INSERT pattern with IntegrityError
        handling for concurrency safety. If two sessions both SELECT and find
        no row, the second INSERT will fail with IntegrityError, and we'll
        just re-select the now-existing row.
        """
        existing = self.get_by_username(username)
        if existing is not None:
            return existing

        try:
            return self.create(
                username=username,
                display_name=display_name or username,
                timezone=timezone,
            )
        except Exception as e:
            # Handle race condition: another session created the user between
            # our SELECT and INSERT. Re-select to get the existing user.
            if "UNIQUE constraint" in str(e) or "IntegrityError" in type(e).__name__:
                existing = self.get_by_username(username)
                if existing is not None:
                    return existing
            raise


class PersonRepository:
    """Repository for persons table."""

    def __init__(self, conn: Any) -> None:
        self.conn = conn

    def create(
        self,
        owner_user_id: int,
        display_name: str,
        is_primary: bool = False,
        nickname: str | None = None,
        avatar_uri: str | None = None,
        notes: str | None = None,
    ) -> dict:
        """Create a new person."""
        cursor = self.conn.execute(
            """
            INSERT INTO persons (owner_user_id, display_name, nickname, avatar_uri, is_primary, notes)
            VALUES (?, ?, ?, ?, ?, ?)
            """,
            (owner_user_id, display_name, nickname, avatar_uri, 1 if is_primary else 0, notes),
        )
        self.conn.commit()
        return self.get_by_id(cursor.lastrowid)

    def get_by_id(self, person_id: int) -> dict | None:
        """Get person by ID."""
        cursor = self.conn.execute("SELECT * FROM persons WHERE id = ?", (person_id,))
        row = cursor.fetchone()
        if row is None:
            return None
        columns = [desc[0] for desc in cursor.description]
        return dict(zip(columns, row))

    def get_primary(self, owner_user_id: int) -> dict | None:
        """Get the primary person for an owner."""
        cursor = self.conn.execute(
            "SELECT * FROM persons WHERE owner_user_id = ? AND is_primary = 1",
            (owner_user_id,),
        )
        row = cursor.fetchone()
        if row is None:
            return None
        columns = [desc[0] for desc in cursor.description]
        return dict(zip(columns, row))

    def list_by_owner(self, owner_user_id: int) -> list[dict]:
        """List all persons for an owner."""
        cursor = self.conn.execute(
            "SELECT * FROM persons WHERE owner_user_id = ? ORDER BY is_primary DESC, display_name",
            (owner_user_id,),
        )
        columns = [desc[0] for desc in cursor.description]
        return [dict(zip(columns, row)) for row in cursor.fetchall()]

    def update(
        self,
        person_id: int,
        display_name: str | None = None,
        nickname: str | None = None,
        avatar_uri: str | None = None,
        notes: str | None = None,
    ) -> dict | None:
        """Update person attributes."""
        updates = []
        params = []

        if display_name is not None:
            updates.append("display_name = ?")
            params.append(display_name)
        if nickname is not None:
            updates.append("nickname = ?")
            params.append(nickname)
        if avatar_uri is not None:
            updates.append("avatar_uri = ?")
            params.append(avatar_uri)
        if notes is not None:
            updates.append("notes = ?")
            params.append(notes)

        if not updates:
            return self.get_by_id(person_id)

        params.append(person_id)
        self.conn.execute(
            f"UPDATE persons SET {', '.join(updates)} WHERE id = ?",
            params,
        )
        self.conn.commit()
        return self.get_by_id(person_id)

    def find_by_reference(
        self,
        owner_user_id: int,
        reference: str,
    ) -> dict | None:
        """Find a person by display_name or nickname within one owner.

        Uses exact match (case-insensitive) for both display_name and nickname.
        Does NOT search across owners.
        """
        ref_lower = reference.lower()
        cursor = self.conn.execute(
            """
            SELECT * FROM persons
            WHERE owner_user_id = ?
              AND (
                lower(display_name) = ?
                OR lower(nickname) = ?
              )
            LIMIT 1
            """,
            (owner_user_id, ref_lower, ref_lower),
        )
        row = cursor.fetchone()
        if row is None:
            return None
        columns = [desc[0] for desc in cursor.description]
        return dict(zip(columns, row))


class MemoryCategoryRepository:
    """Repository for memory_categories table."""

    def __init__(self, conn: Any) -> None:
        self.conn = conn

    def get_by_id(self, category_id: int) -> dict | None:
        """Get category by ID."""
        cursor = self.conn.execute(
            "SELECT * FROM memory_categories WHERE id = ?", (category_id,)
        )
        row = cursor.fetchone()
        if row is None:
            return None
        columns = [desc[0] for desc in cursor.description]
        return dict(zip(columns, row))

    def get_by_code(self, code: str) -> dict | None:
        """Get category by code."""
        cursor = self.conn.execute(
            "SELECT * FROM memory_categories WHERE code = ?", (code,)
        )
        row = cursor.fetchone()
        if row is None:
            return None
        columns = [desc[0] for desc in cursor.description]
        return dict(zip(columns, row))

    def list_all(self) -> list[dict]:
        """List all categories sorted by sort_order."""
        cursor = self.conn.execute(
            "SELECT * FROM memory_categories ORDER BY sort_order"
        )
        columns = [desc[0] for desc in cursor.description]
        return [dict(zip(columns, row)) for row in cursor.fetchall()]


class MemoryStreamRepository:
    """Repository for memory_streams and memory_versions tables."""

    def __init__(self, conn: Any) -> None:
        self.conn = conn

    def create(
        self,
        owner_user_id: int,
        subject_person_id: int,
        category_id: int,
        stream_key: str,
        title: str,
        value_json: dict,
        summary: str,
        related_person_id: int | None = None,
        memory_subject_id: int | None = None,
        subject_kind: str = "person",
        importance: int = 0,
        sensitivity: str = "normal",
        valid_from: str | None = None,
        source_type: str = "user_input",
    ) -> dict:
        """Create a new memory stream with its first version.

        This creates both the stream and version 1 in a single transaction.
        memory_subject_id and subject_kind are used for general (non-person) memories.
        """
        if valid_from is None:
            from datetime import datetime, timezone

            valid_from = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S%z")

        # Build INSERT statement dynamically based on available columns
        # This supports both schemas with and without memory_subject_id/subject_kind
        base_columns = [
            "owner_user_id", "subject_person_id", "related_person_id",
            "category_id", "stream_key", "title", "importance", "sensitivity",
        ]
        base_values = [
            owner_user_id, subject_person_id, related_person_id,
            category_id, stream_key, title, importance, sensitivity,
        ]

        # Check existing columns
        cursor = self.conn.execute("PRAGMA table_info(memory_streams)")
        existing_columns = {row[1] for row in cursor.fetchall()}

        if "memory_subject_id" in existing_columns:
            columns = base_columns + ["memory_subject_id", "subject_kind"]
            values = base_values + [memory_subject_id, subject_kind]
        else:
            columns = base_columns
            values = base_values

        placeholders = ", ".join(["?"] * len(columns))
        columns_sql = ", ".join(columns)

        cursor = self.conn.execute(
            f"INSERT INTO memory_streams ({columns_sql}) VALUES ({placeholders})",
            tuple(values),
        )
        stream_id = cursor.lastrowid

        # Create version 1
        self.conn.execute(
            """
            INSERT INTO memory_versions (
                stream_id, version_no, valid_from, operation, summary, value_json, source_type
            )
            VALUES (?, 1, ?, 'set', ?, ?, ?)
            """,
            (stream_id, valid_from, summary, json.dumps(value_json), source_type),
        )
        self.conn.commit()

        return self.get_by_id(stream_id)

    def get_by_id(self, stream_id: int) -> dict | None:
        """Get memory stream by ID."""
        cursor = self.conn.execute(
            "SELECT * FROM memory_streams WHERE id = ?", (stream_id,)
        )
        row = cursor.fetchone()
        if row is None:
            return None
        columns = [desc[0] for desc in cursor.description]
        return dict(zip(columns, row))

    def get_current_memories(
        self,
        owner_user_id: int,
        subject_person_id: int,
        category_code: str | None = None,
    ) -> list[dict]:
        """Get current memories for a person, optionally filtered by category."""
        if category_code:
            cursor = self.conn.execute(
                """
                SELECT m.*, c.code as category_code, c.name as category_name
                FROM current_memory_versions m
                JOIN memory_categories c ON c.id = m.category_id
                WHERE m.owner_user_id = ?
                  AND m.subject_person_id = ?
                  AND c.code = ?
                ORDER BY m.importance DESC, m.title
                """,
                (owner_user_id, subject_person_id, category_code),
            )
        else:
            cursor = self.conn.execute(
                """
                SELECT m.*, c.code as category_code, c.name as category_name
                FROM current_memory_versions m
                JOIN memory_categories c ON c.id = m.category_id
                WHERE m.owner_user_id = ?
                  AND m.subject_person_id = ?
                ORDER BY m.importance DESC, m.title
                """,
                (owner_user_id, subject_person_id),
            )

        columns = [desc[0] for desc in cursor.description]
        return [dict(zip(columns, row)) for row in cursor.fetchall()]

    def get_current_memories_for_owner(
        self,
        owner_user_id: int,
        *,
        category_code: str | None = None,
        subject_person_id: int | None = None,
        related_person_id: int | None = None,
        memory_subject_id: int | None = None,
        limit: int | None = None,
    ) -> list[dict]:
        """Get current memories for an owner across all persons and general subjects.

        Optionally filtered by category, subject_person, related_person, or memory_subject.
        Returns results with subject and related person display names.
        For general memories, subject_display_name comes from memory_subjects table.
        """
        # Check if memory_subjects table exists (for backward compatibility)
        cursor = self.conn.execute(
            "SELECT name FROM sqlite_master WHERE type='table' AND name='memory_subjects'"
        )
        has_memory_subjects = cursor.fetchone() is not None

        if has_memory_subjects:
            sql = """
                SELECT
                    m.*,
                    CASE
                        WHEN m.memory_subject_id IS NOT NULL THEN sub.display_name
                        ELSE sp.display_name
                    END AS subject_display_name,
                    sp.nickname AS subject_nickname,
                    rp.display_name AS related_display_name,
                    rp.nickname AS related_nickname,
                    c.code AS category_code,
                    c.name AS category_name,
                    sub.subject_type AS subject_kind,
                    sub.subject_key AS subject_key
                FROM current_memory_versions m
                LEFT JOIN persons sp ON sp.id = m.subject_person_id
                LEFT JOIN persons rp ON rp.id = m.related_person_id
                LEFT JOIN memory_subjects sub ON sub.id = m.memory_subject_id
                JOIN memory_categories c ON c.id = m.category_id
                WHERE m.owner_user_id = ?
                  AND (? IS NULL OR c.code = ?)
                  AND (? IS NULL OR m.subject_person_id = ?)
                  AND (? IS NULL OR m.related_person_id = ?)
                  AND (? IS NULL OR m.memory_subject_id = ?)
                ORDER BY
                    sp.is_primary DESC,
                    m.importance DESC,
                    m.recorded_at DESC,
                    m.title ASC
            """
        else:
            sql = """
                SELECT
                    m.*,
                    sp.display_name AS subject_display_name,
                    sp.nickname AS subject_nickname,
                    rp.display_name AS related_display_name,
                    rp.nickname AS related_nickname,
                    c.code AS category_code,
                    c.name AS category_name,
                    NULL AS subject_kind,
                    NULL AS subject_key
                FROM current_memory_versions m
                LEFT JOIN persons sp ON sp.id = m.subject_person_id
                LEFT JOIN persons rp ON rp.id = m.related_person_id
                JOIN memory_categories c ON c.id = m.category_id
                WHERE m.owner_user_id = ?
                  AND (? IS NULL OR c.code = ?)
                  AND (? IS NULL OR m.subject_person_id = ?)
                  AND (? IS NULL OR m.related_person_id = ?)
                ORDER BY
                    sp.is_primary DESC,
                    m.importance DESC,
                    m.recorded_at DESC,
                    m.title ASC
            """

        params: list[Any] = [
            owner_user_id,
            category_code, category_code,
            subject_person_id, subject_person_id,
            related_person_id, related_person_id,
        ]
        if has_memory_subjects:
            params.extend([memory_subject_id, memory_subject_id])
        if limit is not None:
            sql += " LIMIT ?"
            params.append(limit)

        cursor = self.conn.execute(sql, params)
        columns = [desc[0] for desc in cursor.description]
        return [dict(zip(columns, row)) for row in cursor.fetchall()]

    def get_memory_at_time(
        self,
        owner_user_id: int,
        subject_person_id: int,
        target_time: str,
    ) -> list[dict]:
        """Get memory state at a specific point in time."""
        cursor = self.conn.execute(
            """
            SELECT
                s.title,
                v.summary,
                v.value_json,
                v.confidence,
                v.valid_from,
                v.valid_to
            FROM memory_streams s
            JOIN memory_versions v ON v.stream_id = s.id
            WHERE s.owner_user_id = ?
              AND s.subject_person_id = ?
              AND s.status = 'active'
              AND v.valid_from <= ?
              AND (v.valid_to IS NULL OR v.valid_to > ?)
              AND v.operation != 'delete'
            ORDER BY s.importance DESC, s.title
            """,
            (owner_user_id, subject_person_id, target_time, target_time),
        )
        columns = [desc[0] for desc in cursor.description]
        return [dict(zip(columns, row)) for row in cursor.fetchall()]

    def get_relationship_memories(
        self,
        owner_user_id: int,
        person_a: int,
        person_b: int,
    ) -> list[dict]:
        """Find relationship memories between two people."""
        cursor = self.conn.execute(
            """
            SELECT
                m.*
            FROM current_memory_versions m
            JOIN memory_categories c ON c.id = m.category_id
            WHERE m.owner_user_id = ?
              AND c.code = 'relationship'
              AND (
                  (m.subject_person_id = ? AND m.related_person_id = ?)
                  OR
                  (m.subject_person_id = ? AND m.related_person_id = ?)
              )
            """,
            (owner_user_id, person_a, person_b, person_b, person_a),
        )
        columns = [desc[0] for desc in cursor.description]
        return [dict(zip(columns, row)) for row in cursor.fetchall()]

    def find_persons_by_relation(
        self,
        owner_user_id: int,
        relation_type: str,
    ) -> list[dict]:
        """Find persons that have a specific relationship type.

        Finds persons via relationship memories that have the given relation_type
        in their value_json.
        """
        cursor = self.conn.execute(
            """
            SELECT DISTINCT
                p.*
            FROM persons p
            JOIN current_memory_versions m ON m.related_person_id = p.id
            JOIN memory_categories c ON c.id = m.category_id
            WHERE m.owner_user_id = ?
              AND c.code = 'relationship'
              AND m.value_json LIKE ?
              AND p.is_primary = 0
            """,
            (owner_user_id, f'%"{relation_type}"%'),
        )
        columns = [desc[0] for desc in cursor.description]
        return [dict(zip(columns, row)) for row in cursor.fetchall()]

    def get_stream_with_context(
        self,
        owner_user_id: int,
        stream_id: int,
    ) -> dict | None:
        """Get one stream with subject, related person, category and current version.

        Returns None if stream not found or belongs to different owner.
        """
        cursor = self.conn.execute(
            """
            SELECT
                m.id AS stream_id,
                m.owner_user_id,
                m.subject_person_id,
                m.related_person_id,
                m.category_id,
                m.stream_key,
                m.title,
                m.description,
                m.importance,
                m.sensitivity,
                m.status AS stream_status,
                m.created_at,
                m.updated_at,
                sp.display_name AS subject_display_name,
                sp.nickname AS subject_nickname,
                sp.is_primary AS subject_is_primary,
                rp.display_name AS related_display_name,
                rp.nickname AS related_nickname,
                c.code AS category_code,
                c.name AS category_name
            FROM memory_streams m
            JOIN persons sp ON sp.id = m.subject_person_id
            LEFT JOIN persons rp ON rp.id = m.related_person_id
            JOIN memory_categories c ON c.id = m.category_id
            WHERE m.id = ? AND m.owner_user_id = ?
            LIMIT 1
            """,
            (stream_id, owner_user_id),
        )
        row = cursor.fetchone()
        if row is None:
            return None
        columns = [desc[0] for desc in cursor.description]
        return dict(zip(columns, row))

    def get_stream_history_with_context(
        self,
        owner_user_id: int,
        stream_id: int,
    ) -> list[dict]:
        """Get all versions for a stream with stream/person/category context.

        Returns empty list if stream not found or belongs to different owner.
        """
        # First verify stream belongs to owner
        check = self.conn.execute(
            "SELECT id FROM memory_streams WHERE id = ? AND owner_user_id = ?",
            (stream_id, owner_user_id),
        ).fetchone()
        if check is None:
            return []

        cursor = self.conn.execute(
            """
            SELECT
                v.id AS version_id,
                v.stream_id,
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
                v.source_ref,
                sp.display_name AS subject_display_name,
                sp.nickname AS subject_nickname,
                rp.display_name AS related_display_name,
                rp.nickname AS related_nickname,
                c.code AS category_code,
                c.name AS category_name,
                m.stream_key,
                m.title,
                m.importance
            FROM memory_versions v
            JOIN memory_streams m ON m.id = v.stream_id
            JOIN persons sp ON sp.id = m.subject_person_id
            LEFT JOIN persons rp ON rp.id = m.related_person_id
            JOIN memory_categories c ON c.id = m.category_id
            WHERE v.stream_id = ?
            ORDER BY v.valid_from ASC, v.version_no ASC
            """,
            (stream_id,),
        )
        columns = [desc[0] for desc in cursor.description]
        return [dict(zip(columns, row)) for row in cursor.fetchall()]

    def search_current_memories(
        self,
        owner_user_id: int,
        *,
        query: str,
        category_code: str | None = None,
        subject_person_id: int | None = None,
        related_person_id: int | None = None,
        limit: int = 50,
    ) -> list[dict]:
        """Return current memory candidates for non-vector text search.

        Uses LIKE with escaped wildcards for safe substring matching on:
        title, summary, value_json, subject/related display names, category.
        """
        import re

        # Escape LIKE wildcards in user query
        escaped_query = re.sub(r"([%_])", r"\\\1", query)

        # Build search pattern
        search_pattern = f"%{escaped_query}%"

        sql = """
            SELECT
                m.*,
                sp.display_name AS subject_display_name,
                sp.nickname AS subject_nickname,
                rp.display_name AS related_display_name,
                rp.nickname AS related_nickname,
                c.code AS category_code,
                c.name AS category_name,
                m.stream_key,
                m.title,
                m.summary
            FROM current_memory_versions m
            JOIN persons sp ON sp.id = m.subject_person_id
            LEFT JOIN persons rp ON rp.id = m.related_person_id
            JOIN memory_categories c ON c.id = m.category_id
            WHERE m.owner_user_id = ?
              AND (
                  m.title LIKE ?
                  OR m.summary LIKE ?
                  OR m.value_json LIKE ?
                  OR sp.display_name LIKE ?
                  OR COALESCE(rp.display_name, '') LIKE ?
                  OR c.code LIKE ?
                  OR c.name LIKE ?
              )
              AND (? IS NULL OR c.code = ?)
              AND (? IS NULL OR m.subject_person_id = ?)
              AND (? IS NULL OR m.related_person_id = ?)
            ORDER BY
                sp.is_primary DESC,
                m.importance DESC,
                m.recorded_at DESC
            LIMIT ?
        """
        params: list[Any] = [
            owner_user_id,
            search_pattern,
            search_pattern,
            search_pattern,
            search_pattern,
            search_pattern,
            search_pattern,
            search_pattern,
            category_code, category_code,
            subject_person_id, subject_person_id,
            related_person_id, related_person_id,
            limit,
        ]

        cursor = self.conn.execute(sql, params)
        columns = [desc[0] for desc in cursor.description]
        return [dict(zip(columns, row)) for row in cursor.fetchall()]

    def delete(self, stream_id: int) -> None:
        """Soft delete a memory stream."""
        from datetime import datetime, timezone

        deleted_at = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S%z")

        # Close current version
        self.conn.execute(
            """
            UPDATE memory_versions
            SET valid_to = ?
            WHERE stream_id = ?
              AND valid_to IS NULL
              AND operation != 'delete'
            """,
            (deleted_at, stream_id),
        )

        # Insert delete version
        cursor = self.conn.execute(
            "SELECT MAX(version_no) FROM memory_versions WHERE stream_id = ?",
            (stream_id,),
        )
        max_version = cursor.fetchone()[0] or 0

        self.conn.execute(
            """
            INSERT INTO memory_versions (stream_id, version_no, valid_from, operation, summary, value_json)
            VALUES (?, ?, ?, 'delete', 'This memory was deleted.', '{}')
            """,
            (stream_id, max_version + 1, deleted_at),
        )

        # Update stream status
        self.conn.execute(
            "UPDATE memory_streams SET status = 'deleted' WHERE id = ?",
            (stream_id,),
        )

        self.conn.commit()


class MemoryVersionRepository:
    """Repository for memory_versions table."""

    def __init__(self, conn: Any) -> None:
        self.conn = conn

    def add(
        self,
        stream_id: int,
        operation: str,
        value_json: dict,
        summary: str,
        valid_from: str | None = None,
        confidence: float = 1.0,
        source_type: str | None = None,
        source_ref: str | None = None,
        observed_at: str | None = None,
    ) -> dict:
        """Add a new version to a stream.

        This closes the previous current version and creates a new one.
        If valid_from is earlier than the previous version's valid_from,
        the previous version is not closed (to handle backdated corrections).
        """
        from datetime import datetime, timezone

        if valid_from is None:
            valid_from = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S%z")

        # Get next version number and current version's valid_from
        cursor = self.conn.execute(
            "SELECT COALESCE(MAX(version_no), 0) + 1 FROM memory_versions WHERE stream_id = ?",
            (stream_id,),
        )
        next_version_no = cursor.fetchone()[0]

        cursor = self.conn.execute(
            """
            SELECT valid_from FROM memory_versions
            WHERE stream_id = ? AND valid_to IS NULL AND operation != 'delete'
            ORDER BY valid_from DESC LIMIT 1
            """,
            (stream_id,),
        )
        row = cursor.fetchone()
        current_valid_from = row[0] if row else None

        # Only close previous version if valid_from is at or after current valid_from
        # This handles backdated corrections where valid_from < current_valid_from
        if current_valid_from is not None and valid_from >= current_valid_from:
            self.conn.execute(
                """
                UPDATE memory_versions
                SET valid_to = ?
                WHERE stream_id = ?
                  AND valid_to IS NULL
                  AND operation != 'delete'
                """,
                (valid_from, stream_id),
            )

        # Insert new version
        cursor = self.conn.execute(
            """
            INSERT INTO memory_versions (
                stream_id, version_no, valid_from, operation, summary,
                value_json, confidence, source_type, source_ref, observed_at
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                stream_id,
                next_version_no,
                valid_from,
                operation,
                summary,
                json.dumps(value_json),
                confidence,
                source_type,
                source_ref,
                observed_at,
            ),
        )
        self.conn.commit()

        return self.get_by_id(cursor.lastrowid)

    def get_by_id(self, version_id: int) -> dict | None:
        """Get version by ID."""
        cursor = self.conn.execute(
            "SELECT * FROM memory_versions WHERE id = ?", (version_id,)
        )
        row = cursor.fetchone()
        if row is None:
            return None
        columns = [desc[0] for desc in cursor.description]
        return dict(zip(columns, row))

    def get_current(self, stream_id: int) -> dict | None:
        """Get the current version for a stream."""
        cursor = self.conn.execute(
            """
            SELECT * FROM memory_versions
            WHERE stream_id = ?
              AND valid_to IS NULL
              AND operation != 'delete'
            """,
            (stream_id,),
        )
        row = cursor.fetchone()
        if row is None:
            return None
        columns = [desc[0] for desc in cursor.description]
        return dict(zip(columns, row))

    def get_history(self, stream_id: int) -> list[dict]:
        """Get full version history for a stream, ordered by valid_from."""
        cursor = self.conn.execute(
            """
            SELECT * FROM memory_versions
            WHERE stream_id = ?
            ORDER BY valid_from ASC, version_no ASC
            """,
            (stream_id,),
        )
        columns = [desc[0] for desc in cursor.description]
        return [dict(zip(columns, row)) for row in cursor.fetchall()]

    def get_at_time(self, stream_id: int, target_time: str) -> dict | None:
        """Get the version that was current at a specific time."""
        cursor = self.conn.execute(
            """
            SELECT * FROM memory_versions
            WHERE stream_id = ?
              AND valid_from <= ?
              AND (valid_to IS NULL OR valid_to > ?)
              AND operation != 'delete'
            ORDER BY valid_from DESC, version_no DESC
            LIMIT 1
            """,
            (stream_id, target_time, target_time),
        )
        row = cursor.fetchone()
        if row is None:
            return None
        columns = [desc[0] for desc in cursor.description]
        return dict(zip(columns, row))


# =============================================================================
# Alias Normalization
# =============================================================================


def normalize_alias(alias: str) -> str:
    """Normalize an alias for consistent matching.

    Per spec section 7:
    - Strips leading/trailing whitespace
    - Folds multiple whitespace to single space
    - Converts full-width space to half-width
    - Converts smart quotes to ASCII
    - Strips trailing punctuation
    - Lowercases ASCII letters
    - Strips possessive 's / '
    """
    import re

    if not alias:
        return ""

    result = alias

    # Normalize smart quotes
    result = result.replace("‘", "'").replace("’", "'")  # ' '
    result = result.replace("“", '"').replace("”", '"')  # " "

    # Normalize full-width space to half-width
    result = result.replace("　", " ")

    # Strip leading/trailing whitespace
    result = result.strip()

    # Fold multiple whitespace to single space
    result = re.sub(r"\s+", " ", result)

    # Lowercase ASCII letters only (Chinese unchanged)
    lower_parts = []
    for char in result:
        code = ord(char)
        if 0x41 <= code <= 0x5A:  # A-Z
            lower_parts.append(chr(code + 0x20))
        else:
            lower_parts.append(char)
    result = "".join(lower_parts)

    # Strip trailing punctuation (common sentence endings)
    result = result.rstrip("，。！？,.!?")

    # Strip possessive: Emma's / Emma' -> emma (but NOT bare trailing s from names like James)
    result = re.sub(r"['’]s?$", "", result, flags=re.IGNORECASE)

    return result


# =============================================================================
# Person Alias Repository
# =============================================================================


class PersonAliasRepository:
    """Repository for person_aliases table."""

    def __init__(self, conn: Any) -> None:
        self.conn = conn
        self._alias_table_cached: bool | None = None

    def _has_table(self) -> bool:
        """Check if person_aliases table exists (graceful degradation)."""
        if self._alias_table_cached is None:
            cursor = self.conn.execute(
                "SELECT name FROM sqlite_master WHERE type='table' AND name='person_aliases'"
            )
            self._alias_table_cached = cursor.fetchone() is not None
        return self._alias_table_cached

    def create(
        self,
        owner_user_id: int,
        person_id: int,
        alias: str,
        alias_type: str,
        *,
        relation_type: str | None = None,
        confidence: float = 1.0,
        source_type: str | None = None,
        source_ref: str | None = None,
    ) -> dict:
        """Create a new person alias.

        Raises IntegrityError if duplicate (same person + same alias_norm + same alias_type).
        """
        alias_norm = normalize_alias(alias)
        cursor = self.conn.execute(
            """
            INSERT INTO person_aliases (
                owner_user_id, person_id, alias, alias_norm, alias_type,
                relation_type, confidence, source_type, source_ref
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                owner_user_id,
                person_id,
                alias,
                alias_norm,
                alias_type,
                relation_type,
                confidence,
                source_type,
                source_ref,
            ),
        )
        self.conn.commit()
        return self.get_by_id(cursor.lastrowid)

    def get_or_create(
        self,
        owner_user_id: int,
        person_id: int,
        alias: str,
        alias_type: str,
        *,
        relation_type: str | None = None,
        confidence: float = 1.0,
        source_type: str | None = None,
        source_ref: str | None = None,
    ) -> dict:
        """Get existing alias or create if not exists.

        Idempotent: returns existing record if same person + alias_norm + alias_type exists.
        """
        alias_norm = normalize_alias(alias)
        # Try to find existing
        cursor = self.conn.execute(
            """
            SELECT * FROM person_aliases
            WHERE owner_user_id = ?
              AND person_id = ?
              AND alias_norm = ?
              AND alias_type = ?
              AND COALESCE(relation_type, '') = COALESCE(?, '')
            LIMIT 1
            """,
            (owner_user_id, person_id, alias_norm, alias_type, relation_type),
        )
        row = cursor.fetchone()
        if row is not None:
            columns = [desc[0] for desc in cursor.description]
            return dict(zip(columns, row))

        return self.create(
            owner_user_id=owner_user_id,
            person_id=person_id,
            alias=alias,
            alias_type=alias_type,
            relation_type=relation_type,
            confidence=confidence,
            source_type=source_type,
            source_ref=source_ref,
        )

    def get_by_id(self, alias_id: int) -> dict | None:
        """Get alias by ID."""
        cursor = self.conn.execute(
            "SELECT * FROM person_aliases WHERE id = ?", (alias_id,)
        )
        row = cursor.fetchone()
        if row is None:
            return None
        columns = [desc[0] for desc in cursor.description]
        return dict(zip(columns, row))

    def find_by_alias(
        self,
        owner_user_id: int,
        alias: str,
        *,
        active_only: bool = True,
    ) -> list[dict]:
        """Find all aliases matching the given normalized alias for an owner.

        Returns list of alias records (potentially multiple persons).
        Gracefully returns empty list if table does not exist.
        """
        if not self._has_table():
            return []

        alias_norm = normalize_alias(alias)
        if active_only:
            cursor = self.conn.execute(
                """
                SELECT * FROM person_aliases
                WHERE owner_user_id = ?
                  AND alias_norm = ?
                  AND is_active = 1
                ORDER BY confidence DESC, id ASC
                """,
                (owner_user_id, alias_norm),
            )
        else:
            cursor = self.conn.execute(
                """
                SELECT * FROM person_aliases
                WHERE owner_user_id = ?
                  AND alias_norm = ?
                ORDER BY confidence DESC, id ASC
                """,
                (owner_user_id, alias_norm),
            )
        columns = [desc[0] for desc in cursor.description]
        return [dict(zip(columns, row)) for row in cursor.fetchall()]

    def list_by_person(
        self,
        owner_user_id: int,
        person_id: int,
        *,
        active_only: bool = True,
    ) -> list[dict]:
        """List all aliases for a person. Returns empty list if table does not exist."""
        if not self._has_table():
            return []
        if active_only:
            cursor = self.conn.execute(
                """
                SELECT * FROM person_aliases
                WHERE owner_user_id = ?
                  AND person_id = ?
                  AND is_active = 1
                ORDER BY alias_type, id
                """,
                (owner_user_id, person_id),
            )
        else:
            cursor = self.conn.execute(
                """
                SELECT * FROM person_aliases
                WHERE owner_user_id = ?
                  AND person_id = ?
                ORDER BY alias_type, id
                """,
                (owner_user_id, person_id),
            )
        columns = [desc[0] for desc in cursor.description]
        return [dict(zip(columns, row)) for row in cursor.fetchall()]

    def list_by_relation_type(
        self,
        owner_user_id: int,
        relation_type: str,
        *,
        active_only: bool = True,
    ) -> list[dict]:
        """List all aliases of alias_type=relation for a given relation_type.

        Returns empty list if table does not exist.
        """
        if not self._has_table():
            return []
        if active_only:
            cursor = self.conn.execute(
                """
                SELECT * FROM person_aliases
                WHERE owner_user_id = ?
                  AND alias_type = 'relation'
                  AND relation_type = ?
                  AND is_active = 1
                ORDER BY confidence DESC, id ASC
                """,
                (owner_user_id, relation_type),
            )
        else:
            cursor = self.conn.execute(
                """
                SELECT * FROM person_aliases
                WHERE owner_user_id = ?
                  AND alias_type = 'relation'
                  AND relation_type = ?
                ORDER BY confidence DESC, id ASC
                """,
                (owner_user_id, relation_type),
            )
        columns = [desc[0] for desc in cursor.description]
        return [dict(zip(columns, row)) for row in cursor.fetchall()]

    def deactivate(self, alias_id: int) -> None:
        """Mark an alias as inactive (soft delete)."""
        self.conn.execute(
            "UPDATE person_aliases SET is_active = 0 WHERE id = ?",
            (alias_id,),
        )
        self.conn.commit()
