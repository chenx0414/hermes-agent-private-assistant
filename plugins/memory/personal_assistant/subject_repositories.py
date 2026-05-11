"""Repository layer for General Memory Subjects.

This module provides CRUD operations for memory_subjects and memory_subject_aliases
tables per 通用记忆系统定位升级_spec.md section 8.2.

Unlike person aliases which resolve names to person_ids, general subject aliases
resolve project names, tool paths, environment identifiers to memory_subject_ids.
"""

from __future__ import annotations

import json
import re
from typing import Any

from .general_taxonomy import SUBJECT_TYPES, normalize_subject_key


def normalize_subject_alias(alias: str) -> str:
    """Normalize a subject alias for consistent matching.

    Similar to person alias normalization but with subject-specific rules:
    - Preserves path structure (scripts/run_tests.sh)
    - Normalizes separators for non-path keys
    - Strips leading/trailing whitespace
    - Converts smart quotes to ASCII
    - Lowercases ASCII letters

    Args:
        alias: The alias text to normalize

    Returns:
        Normalized alias string
    """
    if not alias:
        return ""

    result = alias

    # Normalize smart quotes
    result = result.replace("‘", "'").replace("’", "'")
    result = result.replace(""", '"').replace(""", '"')

    # Strip leading/trailing whitespace
    result = result.strip()

    # For path-like aliases, preserve structure
    if "/" in result or "\\" in result:
        result = result.replace("\\", "/")
        # Remove leading ./ or ./
        if result.startswith("./") or result.startswith(".\\"):
            result = result[2:]
        return result.lower()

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

    # Strip trailing punctuation
    result = result.rstrip("，。！？,.!?")

    return result


# =============================================================================
# Memory Subject Repository
# =============================================================================


class MemorySubjectRepository:
    """Repository for memory_subjects table.

    Handles non-person subjects like projects, tools, environments, workflows.
    Person subjects continue to use the existing persons table.
    """

    def __init__(self, conn: Any) -> None:
        self.conn = conn
        self._table_cached: bool | None = None

    def _has_table(self) -> bool:
        """Check if memory_subjects table exists (graceful degradation)."""
        if self._table_cached is None:
            cursor = self.conn.execute(
                "SELECT name FROM sqlite_master WHERE type='table' AND name='memory_subjects'"
            )
            self._table_cached = cursor.fetchone() is not None
        return self._table_cached

    def create(
        self,
        owner_user_id: int,
        subject_type: str,
        subject_key: str,
        display_name: str,
        *,
        description: str | None = None,
        status: str = "active",
        confidence: float = 1.0,
        source_type: str | None = None,
        source_ref: str | None = None,
        metadata_json: str | None = None,
    ) -> dict:
        """Create a new memory subject.

        Args:
            owner_user_id: The owner's user ID
            subject_type: Type like 'project', 'tool', 'environment'
            subject_key: Stable normalized key (e.g., 'hermes-agent')
            display_name: Human-readable display name
            description: Optional description
            status: active/archived/deleted
            confidence: Confidence score 0-1
            source_type: manual/inferred/extracted
            source_ref: Reference to source
            metadata_json: JSON string with additional metadata

        Returns:
            The created subject record

        Raises:
            IntegrityError: If duplicate (same owner + type + key + active status)
        """
        if metadata_json is None:
            metadata_json = "{}"
        elif isinstance(metadata_json, dict):
            metadata_json = json.dumps(metadata_json)

        cursor = self.conn.execute(
            """
            INSERT INTO memory_subjects (
                owner_user_id, subject_type, subject_key, display_name,
                description, status, confidence, source_type, source_ref,
                metadata_json
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                owner_user_id,
                subject_type,
                subject_key,
                display_name,
                description,
                status,
                confidence,
                source_type,
                source_ref,
                metadata_json,
            ),
        )
        self.conn.commit()
        return self.get_by_id(cursor.lastrowid)

    def get_or_create(
        self,
        owner_user_id: int,
        subject_type: str,
        subject_key: str,
        display_name: str,
        *,
        description: str | None = None,
        confidence: float = 1.0,
        source_type: str | None = None,
        source_ref: str | None = None,
        metadata_json: str | None = None,
    ) -> dict:
        """Get existing subject or create if not exists.

        Per spec section 8.2, this is idempotent.

        Args:
            owner_user_id: The owner's user ID
            subject_type: Type like 'project', 'tool', 'environment'
            subject_key: Stable normalized key
            display_name: Human-readable display name
            description: Optional description
            confidence: Confidence score
            source_type: manual/inferred/extracted
            source_ref: Reference to source
            metadata_json: JSON string with additional metadata

        Returns:
            The existing or created subject record
        """
        # Normalize key
        norm_key = normalize_subject_key(subject_key)

        # Try to find existing active subject
        existing = self.find_by_key(owner_user_id, subject_type, norm_key)
        if existing is not None:
            return existing

        try:
            return self.create(
                owner_user_id=owner_user_id,
                subject_type=subject_type,
                subject_key=norm_key,
                display_name=display_name,
                description=description,
                confidence=confidence,
                source_type=source_type,
                source_ref=source_ref,
                metadata_json=metadata_json,
            )
        except Exception as e:
            # Handle race condition
            if "UNIQUE constraint" in str(e) or "IntegrityError" in type(e).__name__:
                existing = self.find_by_key(owner_user_id, subject_type, norm_key)
                if existing is not None:
                    return existing
            raise

    def get_by_id(self, subject_id: int) -> dict | None:
        """Get subject by ID.

        Args:
            subject_id: The subject ID

        Returns:
            Subject record or None if not found
        """
        if not self._has_table():
            return None

        cursor = self.conn.execute(
            "SELECT * FROM memory_subjects WHERE id = ?", (subject_id,)
        )
        row = cursor.fetchone()
        if row is None:
            return None
        columns = [desc[0] for desc in cursor.description]
        return dict(zip(columns, row))

    def find_by_key(
        self,
        owner_user_id: int,
        subject_type: str,
        subject_key: str,
        status: str = "active",
    ) -> dict | None:
        """Find active subject by owner, type, and key.

        Args:
            owner_user_id: The owner's user ID
            subject_type: Subject type
            subject_key: Normalized subject key
            status: Status filter (default 'active')

        Returns:
            Subject record or None
        """
        if not self._has_table():
            return None

        cursor = self.conn.execute(
            """
            SELECT * FROM memory_subjects
            WHERE owner_user_id = ?
              AND subject_type = ?
              AND subject_key = ?
              AND status = ?
            LIMIT 1
            """,
            (owner_user_id, subject_type, subject_key, status),
        )
        row = cursor.fetchone()
        if row is None:
            return None
        columns = [desc[0] for desc in cursor.description]
        return dict(zip(columns, row))

    def list_by_owner(
        self,
        owner_user_id: int,
        subject_type: str | None = None,
        status: str = "active",
    ) -> list[dict]:
        """List subjects for an owner.

        Args:
            owner_user_id: The owner's user ID
            subject_type: Optional type filter
            status: Status filter

        Returns:
            List of subject records
        """
        if not self._has_table():
            return []

        if subject_type:
            cursor = self.conn.execute(
                """
                SELECT * FROM memory_subjects
                WHERE owner_user_id = ?
                  AND subject_type = ?
                  AND status = ?
                ORDER BY display_name
                """,
                (owner_user_id, subject_type, status),
            )
        else:
            cursor = self.conn.execute(
                """
                SELECT * FROM memory_subjects
                WHERE owner_user_id = ?
                  AND status = ?
                ORDER BY subject_type, display_name
                """,
                (owner_user_id, status),
            )
        rows = cursor.fetchall()
        columns = [desc[0] for desc in cursor.description]
        return [dict(zip(columns, row)) for row in rows]

    def soft_delete(self, subject_id: int) -> None:
        """Soft delete a subject by setting status to 'deleted'.

        Args:
            subject_id: The subject ID to delete
        """
        if not self._has_table():
            return

        self.conn.execute(
            "UPDATE memory_subjects SET status = 'deleted' WHERE id = ?",
            (subject_id,)
        )
        self.conn.commit()


# =============================================================================
# Memory Subject Alias Repository
# =============================================================================


class MemorySubjectAliasRepository:
    """Repository for memory_subject_aliases table.

    Resolves subject aliases (like '当前 repo', 'Hermes Agent') to memory_subject_ids.
    """

    def __init__(self, conn: Any) -> None:
        self.conn = conn
        self._table_cached: bool | None = None

    def _has_table(self) -> bool:
        """Check if memory_subject_aliases table exists (graceful degradation)."""
        if self._table_cached is None:
            cursor = self.conn.execute(
                "SELECT name FROM sqlite_master WHERE type='table' AND name='memory_subject_aliases'"
            )
            self._table_cached = cursor.fetchone() is not None
        return self._table_cached

    def create(
        self,
        owner_user_id: int,
        memory_subject_id: int,
        alias: str,
        alias_type: str,
        *,
        confidence: float = 1.0,
        source_type: str | None = None,
        source_ref: str | None = None,
    ) -> dict:
        """Create a new subject alias.

        Args:
            owner_user_id: The owner's user ID
            memory_subject_id: The subject this alias refers to
            alias: The alias text
            alias_type: display_name/repo_name/path/command/env_var/manual/inferred
            confidence: Confidence score 0-1
            source_type: manual/inferred/extracted
            source_ref: Reference to source

        Returns:
            The created alias record

        Raises:
            IntegrityError: If duplicate
        """
        alias_norm = normalize_subject_alias(alias)
        cursor = self.conn.execute(
            """
            INSERT INTO memory_subject_aliases (
                owner_user_id, memory_subject_id, alias, alias_norm, alias_type,
                confidence, source_type, source_ref
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                owner_user_id,
                memory_subject_id,
                alias,
                alias_norm,
                alias_type,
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
        memory_subject_id: int,
        alias: str,
        alias_type: str,
        *,
        confidence: float = 1.0,
        source_type: str | None = None,
        source_ref: str | None = None,
    ) -> dict:
        """Get existing alias or create if not exists.

        Idempotent operation.

        Args:
            owner_user_id: The owner's user ID
            memory_subject_id: The subject ID
            alias: The alias text
            alias_type: Type of alias
            confidence: Confidence score
            source_type: Source type
            source_ref: Source reference

        Returns:
            Existing or created alias record
        """
        alias_norm = normalize_subject_alias(alias)

        # Try to find existing
        cursor = self.conn.execute(
            """
            SELECT * FROM memory_subject_aliases
            WHERE owner_user_id = ?
              AND memory_subject_id = ?
              AND alias_norm = ?
              AND alias_type = ?
            LIMIT 1
            """,
            (owner_user_id, memory_subject_id, alias_norm, alias_type),
        )
        row = cursor.fetchone()
        if row is not None:
            columns = [desc[0] for desc in cursor.description]
            return dict(zip(columns, row))

        return self.create(
            owner_user_id=owner_user_id,
            memory_subject_id=memory_subject_id,
            alias=alias,
            alias_type=alias_type,
            confidence=confidence,
            source_type=source_type,
            source_ref=source_ref,
        )

    def get_by_id(self, alias_id: int) -> dict | None:
        """Get alias by ID.

        Args:
            alias_id: The alias ID

        Returns:
            Alias record or None
        """
        if not self._has_table():
            return None

        cursor = self.conn.execute(
            "SELECT * FROM memory_subject_aliases WHERE id = ?", (alias_id,)
        )
        row = cursor.fetchone()
        if row is None:
            return None
        columns = [desc[0] for desc in cursor.description]
        return dict(zip(columns, row))

    def resolve(
        self,
        owner_user_id: int,
        alias: str,
        *,
        active_only: bool = True,
    ) -> list[dict]:
        """Resolve an alias to subject records.

        Returns all matching subjects (can be multiple if ambiguous).

        Args:
            owner_user_id: The owner's user ID
            alias: The alias text to resolve
            active_only: Only return active aliases

        Returns:
            List of alias records with memory_subject data joined
        """
        if not self._has_table():
            return []

        alias_norm = normalize_subject_alias(alias)

        if active_only:
            cursor = self.conn.execute(
                """
                SELECT
                    msa.*,
                    ms.subject_type,
                    ms.subject_key,
                    ms.display_name,
                    ms.status as subject_status
                FROM memory_subject_aliases msa
                JOIN memory_subjects ms ON ms.id = msa.memory_subject_id
                WHERE msa.owner_user_id = ?
                  AND msa.alias_norm = ?
                  AND msa.is_active = 1
                  AND ms.status = 'active'
                ORDER BY msa.confidence DESC, msa.id ASC
                """,
                (owner_user_id, alias_norm),
            )
        else:
            cursor = self.conn.execute(
                """
                SELECT
                    msa.*,
                    ms.subject_type,
                    ms.subject_key,
                    ms.display_name,
                    ms.status as subject_status
                FROM memory_subject_aliases msa
                JOIN memory_subjects ms ON ms.id = msa.memory_subject_id
                WHERE msa.owner_user_id = ?
                  AND msa.alias_norm = ?
                ORDER BY msa.confidence DESC, msa.id ASC
                """,
                (owner_user_id, alias_norm),
            )

        rows = cursor.fetchall()
        columns = [desc[0] for desc in cursor.description]
        return [dict(zip(columns, row)) for row in rows]

    def list_aliases(
        self,
        owner_user_id: int,
        memory_subject_id: int,
        active_only: bool = True,
    ) -> list[dict]:
        """List all aliases for a subject.

        Args:
            owner_user_id: The owner's user ID
            memory_subject_id: The subject ID
            active_only: Only return active aliases

        Returns:
            List of alias records
        """
        if not self._has_table():
            return []

        if active_only:
            cursor = self.conn.execute(
                """
                SELECT * FROM memory_subject_aliases
                WHERE owner_user_id = ?
                  AND memory_subject_id = ?
                  AND is_active = 1
                ORDER BY alias_type, confidence DESC
                """,
                (owner_user_id, memory_subject_id),
            )
        else:
            cursor = self.conn.execute(
                """
                SELECT * FROM memory_subject_aliases
                WHERE owner_user_id = ?
                  AND memory_subject_id = ?
                ORDER BY alias_type, confidence DESC
                """,
                (owner_user_id, memory_subject_id),
            )

        rows = cursor.fetchall()
        columns = [desc[0] for desc in cursor.description]
        return [dict(zip(columns, row)) for row in rows]

    def deactivate(self, alias_id: int) -> None:
        """Deactivate an alias (soft delete).

        Args:
            alias_id: The alias ID to deactivate
        """
        if not self._has_table():
            return

        self.conn.execute(
            "UPDATE memory_subject_aliases SET is_active = 0 WHERE id = ?",
            (alias_id,)
        )
        self.conn.commit()
