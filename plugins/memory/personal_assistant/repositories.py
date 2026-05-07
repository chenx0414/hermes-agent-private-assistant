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
        importance: int = 0,
        sensitivity: str = "normal",
        valid_from: str | None = None,
        source_type: str = "user_input",
    ) -> dict:
        """Create a new memory stream with its first version.

        This creates both the stream and version 1 in a single transaction.
        """
        if valid_from is None:
            from datetime import datetime, timezone

            valid_from = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S%z")

        cursor = self.conn.execute(
            """
            INSERT INTO memory_streams (
                owner_user_id, subject_person_id, related_person_id,
                category_id, stream_key, title, importance, sensitivity
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                owner_user_id,
                subject_person_id,
                related_person_id,
                category_id,
                stream_key,
                title,
                importance,
                sensitivity,
            ),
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
