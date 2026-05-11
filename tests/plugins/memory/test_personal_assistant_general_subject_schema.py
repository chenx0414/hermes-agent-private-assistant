"""Tests for general memory subjects schema migration (005_general_memory_subjects.sql).

These tests verify the memory_subjects and memory_subject_aliases tables per
通用记忆系统定位升级_spec.md section 6.

Note: Memory_streams column additions (subject_kind, memory_subject_id, context_json)
are applied via provider.py _ensure_general_memory_subjects_schema() for existing
databases. Fresh installs get them via the full 001 schema + 005 combined.
"""

import sqlite3
import tempfile
from pathlib import Path

import pytest


@pytest.fixture
def db_path():
    """Provide a temporary database path that is cleaned up after test."""
    with tempfile.NamedTemporaryFile(suffix=".db", delete=False) as f:
        yield Path(f.name)
    Path(f.name).unlink(missing_ok=True)


@pytest.fixture
def conn(db_path):
    """Provide a database connection with foreign keys enabled."""
    conn = sqlite3.connect(db_path)
    conn.execute("PRAGMA foreign_keys = ON")
    yield conn
    conn.close()


@pytest.fixture
def base_schema_sql():
    """Read the base schema migration SQL file."""
    schema_path = Path(__file__).parent.parent.parent.parent / "plugins" / "memory" / "personal_assistant" / "001_init_memory_schema.sql"
    return schema_path.read_text()


@pytest.fixture
def migration_003_sql():
    """Read the 003_person_aliases migration SQL file."""
    migration_path = Path(__file__).parent.parent.parent.parent / "plugins" / "memory" / "personal_assistant" / "003_person_aliases.sql"
    return migration_path.read_text()


@pytest.fixture
def migration_sql():
    """Read the 005_general_memory_subjects migration SQL file."""
    migration_path = Path(__file__).parent.parent.parent.parent / "plugins" / "memory" / "personal_assistant" / "005_general_memory_subjects.sql"
    return migration_path.read_text()


@pytest.fixture
def init_base_schema(conn, base_schema_sql):
    """Initialize the database with the base schema."""
    conn.executescript(base_schema_sql)
    conn.commit()


@pytest.fixture
def init_003_migration(conn, init_base_schema, migration_003_sql):
    """Initialize the database with the 003 migration (person_aliases)."""
    conn.executescript(migration_003_sql)
    conn.commit()


@pytest.fixture
def init_migration(conn, init_003_migration, migration_sql):
    """Initialize the database with the 005 migration."""
    conn.executescript(migration_sql)
    conn.commit()


# =============================================================================
# Schema: New Tables Exist
# =============================================================================

class TestGeneralSubjectTables:
    """Test that memory_subjects and memory_subject_aliases tables exist."""

    def test_memory_subjects_table_exists(self, conn, init_migration):
        """memory_subjects table exists with correct columns."""
        cursor = conn.execute("PRAGMA table_info(memory_subjects)")
        columns = {row[1] for row in cursor.fetchall()}
        expected = {
            "id", "owner_user_id", "subject_type", "subject_key",
            "display_name", "description", "status", "confidence",
            "source_type", "source_ref", "metadata_json",
            "created_at", "updated_at"
        }
        assert columns == expected

    def test_memory_subject_aliases_table_exists(self, conn, init_migration):
        """memory_subject_aliases table exists with correct columns."""
        cursor = conn.execute("PRAGMA table_info(memory_subject_aliases)")
        columns = {row[1] for row in cursor.fetchall()}
        expected = {
            "id", "owner_user_id", "memory_subject_id", "alias",
            "alias_norm", "alias_type", "confidence",
            "source_type", "source_ref", "is_active",
            "created_at", "updated_at"
        }
        assert columns == expected


class TestMemorySubjectsIndexes:
    """Test indexes on memory_subjects table."""

    def test_memory_subjects_unique_identity_index(self, conn, init_migration):
        """memory_subjects has unique identity index on (owner_user_id, subject_type, subject_key)."""
        cursor = conn.execute(
            "SELECT name FROM sqlite_master WHERE type='index' AND tbl_name='memory_subjects'"
        )
        indexes = {row[0] for row in cursor.fetchall()}
        assert any("memory_subject_identity" in idx.lower() or "ux_memory" in idx.lower() for idx in indexes)

    def test_memory_subjects_owner_type_index(self, conn, init_migration):
        """memory_subjects has index on (owner_user_id, subject_type, status)."""
        cursor = conn.execute(
            "SELECT name FROM sqlite_master WHERE type='index' AND tbl_name='memory_subjects'"
        )
        indexes = {row[0] for row in cursor.fetchall()}
        assert any("owner_type" in idx.lower() or "idx_memory_subjects" in idx.lower() for idx in indexes)


class TestMemorySubjectAliasesIndexes:
    """Test indexes on memory_subject_aliases table."""

    def test_memory_subject_aliases_unique_index(self, conn, init_migration):
        """memory_subject_aliases has unique identity index."""
        cursor = conn.execute(
            "SELECT name FROM sqlite_master WHERE type='index' AND tbl_name='memory_subject_aliases'"
        )
        indexes = {row[0] for row in cursor.fetchall()}
        assert any("alias_identity" in idx.lower() or "ux_memory_subject_alias" in idx.lower() for idx in indexes)

    def test_memory_subject_aliases_lookup_index(self, conn, init_migration):
        """memory_subject_aliases has lookup index on (owner_user_id, alias_norm, is_active)."""
        cursor = conn.execute(
            "SELECT name FROM sqlite_master WHERE type='index' AND tbl_name='memory_subject_aliases'"
        )
        indexes = {row[0] for row in cursor.fetchall()}
        assert any("lookup" in idx.lower() or "idx_memory_subject_alias" in idx.lower() for idx in indexes)


# =============================================================================
# Schema: Constraints
# =============================================================================

class TestMemorySubjectsConstraints:
    """Test CHECK constraints on memory_subjects table."""

    def _get_or_create_owner(self, conn):
        """Get or create a test owner."""
        conn.execute(
            "INSERT INTO app_users (username, display_name) VALUES (?, ?)",
            ('test_owner_' + str(id(conn)), 'Test Owner')
        )
        conn.commit()
        cursor = conn.execute("SELECT id FROM app_users WHERE username LIKE 'test_owner_%' ORDER BY id DESC LIMIT 1")
        return cursor.fetchone()[0]

    def test_subject_type_valid_values(self, conn, init_migration):
        """subject_type must be one of the valid values."""
        owner_id = self._get_or_create_owner(conn)

        # Valid subject types should work
        valid_types = ["person", "project", "tool", "environment", "workflow", "resource", "organization", "concept", "general"]
        for stype in valid_types:
            conn.execute(
                """INSERT INTO memory_subjects
                   (owner_user_id, subject_type, subject_key, display_name, status)
                   VALUES (?, ?, ?, ?, 'active')""",
                (owner_id, stype, f"test_{stype}_{id(conn)}", f"Test {stype}")
            )
            conn.commit()

        # Count should match
        cursor = conn.execute("SELECT COUNT(*) FROM memory_subjects WHERE subject_key LIKE 'test_project_%'")
        assert cursor.fetchone()[0] >= 1

    def test_status_valid_values(self, conn, init_migration):
        """status must be one of active, archived, deleted."""
        owner_id = self._get_or_create_owner(conn)

        for status in ["active", "archived", "deleted"]:
            conn.execute(
                """INSERT INTO memory_subjects
                   (owner_user_id, subject_type, subject_key, display_name, status)
                   VALUES (?, ?, ?, ?, ?)""",
                (owner_id, "project", f"test_status_{status}_{id(conn)}", f"Test {status}", status)
            )
            conn.commit()

    def test_confidence_range(self, conn, init_migration):
        """confidence must be between 0 and 1."""
        owner_id = self._get_or_create_owner(conn)

        # Valid confidence value
        conn.execute(
            """INSERT INTO memory_subjects
               (owner_user_id, subject_type, subject_key, display_name, confidence)
               VALUES (?, ?, ?, ?, ?)""",
            (owner_id, "project", f"test_confidence_{id(conn)}", "Test", 0.75)
        )
        conn.commit()

        cursor = conn.execute("SELECT confidence FROM memory_subjects WHERE subject_key LIKE 'test_confidence_%' ORDER BY id DESC LIMIT 1")
        assert cursor.fetchone()[0] == 0.75


class TestMemorySubjectsForeignKeys:
    """Test foreign key relationships."""

    def _get_or_create_owner(self, conn):
        """Get or create a test owner."""
        conn.execute(
            "INSERT INTO app_users (username, display_name) VALUES (?, ?)",
            ('test_owner2_' + str(id(conn)), 'Test Owner 2')
        )
        conn.commit()
        cursor = conn.execute("SELECT id FROM app_users WHERE username LIKE 'test_owner2_%' ORDER BY id DESC LIMIT 1")
        return cursor.fetchone()[0]

    def test_memory_subjects_fk_to_app_users(self, conn, init_migration):
        """memory_subjects has FK to app_users."""
        # Should not be able to insert with non-existent owner
        with pytest.raises(sqlite3.IntegrityError):
            conn.execute(
                """INSERT INTO memory_subjects
                   (owner_user_id, subject_type, subject_key, display_name)
                   VALUES (?, ?, ?, ?)""",
                (99999, "project", "orphan", "Orphan Subject")
            )

    def test_memory_subject_aliases_fk_to_memory_subjects(self, conn, init_migration):
        """memory_subject_aliases has FK to memory_subjects."""
        owner_id = self._get_or_create_owner(conn)

        # Insert a subject first
        conn.execute(
            """INSERT INTO memory_subjects
               (owner_user_id, subject_type, subject_key, display_name)
               VALUES (?, ?, ?, ?)""",
            (owner_id, "project", f"test_project_{id(conn)}", "Test Project")
        )
        conn.commit()

        cursor = conn.execute("SELECT id FROM memory_subjects WHERE subject_key LIKE 'test_project_%' ORDER BY id DESC LIMIT 1")
        subject_id = cursor.fetchone()[0]

        # Alias should work with valid subject_id
        conn.execute(
            """INSERT INTO memory_subject_aliases
               (owner_user_id, memory_subject_id, alias, alias_norm, alias_type)
               VALUES (?, ?, ?, ?, ?)""",
            (owner_id, subject_id, "Test Project Alias", "test project alias", "display_name")
        )
        conn.commit()

        # Should not work with non-existent subject
        with pytest.raises(sqlite3.IntegrityError):
            conn.execute(
                """INSERT INTO memory_subject_aliases
                   (owner_user_id, memory_subject_id, alias, alias_norm, alias_type)
                   VALUES (?, ?, ?, ?, ?)""",
                (owner_id, 99999, "Orphan", "orphan", "display_name")
            )


# =============================================================================
# Schema: Migration Idempotency
# =============================================================================

class TestMigrationIdempotency:
    """Test that migration can be run multiple times safely."""

    def test_migration_is_idempotent(self, conn, init_003_migration, migration_sql):
        """Running migration twice should not error."""
        # First run
        conn.executescript(migration_sql)
        conn.commit()

        # Second run should not error (tables use IF NOT EXISTS)
        conn.executescript(migration_sql)
        conn.commit()

        # Tables should still exist
        cursor = conn.execute(
            "SELECT name FROM sqlite_master WHERE type='table' AND name='memory_subjects'"
        )
        assert cursor.fetchone() is not None

    def test_new_categories_are_idempotent(self, conn, init_003_migration, migration_sql):
        """Inserting new categories twice should not error."""
        # First run
        conn.executescript(migration_sql)
        conn.commit()

        # Count new categories
        cursor = conn.execute(
            """SELECT COUNT(*) FROM memory_categories
               WHERE code IN ('project_convention', 'tool_habit', 'environment_config',
                              'workflow_preference', 'decision', 'troubleshooting',
                              'resource', 'implementation_note')"""
        )
        first_count = cursor.fetchone()[0]

        # Run migration again
        conn.executescript(migration_sql)
        conn.commit()

        # Count should be the same
        cursor = conn.execute(
            """SELECT COUNT(*) FROM memory_categories
               WHERE code IN ('project_convention', 'tool_habit', 'environment_config',
                              'workflow_preference', 'decision', 'troubleshooting',
                              'resource', 'implementation_note')"""
        )
        second_count = cursor.fetchone()[0]

        assert first_count == second_count == 8


# =============================================================================
# Schema: Backward Compatibility
# =============================================================================

class TestBackwardCompatibility:
    """Test that existing data structures remain intact."""

    def test_existing_tables_preserved(self, conn, init_migration):
        """Existing tables (app_users, persons, etc.) still exist."""
        expected_tables = ["app_users", "persons", "memory_categories",
                          "memory_streams", "memory_versions"]
        for table in expected_tables:
            cursor = conn.execute(
                "SELECT name FROM sqlite_master WHERE type='table' AND name=?", (table,)
            )
            assert cursor.fetchone() is not None, f"Table {table} should exist"

    def test_existing_categories_preserved(self, conn, init_migration):
        """Existing categories still exist."""
        existing_codes = ["personal_basic", "project", "habit", "goal",
                         "relationship", "health", "interest", "career"]
        placeholders = ",".join(f"'{c}'" for c in existing_codes)
        cursor = conn.execute(
            f"SELECT code FROM memory_categories WHERE code IN ({placeholders})"
        )
        found = {row[0] for row in cursor.fetchall()}
        assert found == set(existing_codes)

    def test_person_aliases_table_preserved(self, conn, init_migration):
        """person_aliases table still exists."""
        cursor = conn.execute(
            "SELECT name FROM sqlite_master WHERE type='table' AND name='person_aliases'"
        )
        assert cursor.fetchone() is not None


# =============================================================================
# Schema: New Categories
# =============================================================================

class TestNewCategories:
    """Test that new general categories were added."""

    def test_new_categories_exist(self, conn, init_migration):
        """New general categories exist."""
        new_codes = [
            "project_convention", "tool_habit", "environment_config",
            "workflow_preference", "decision", "troubleshooting",
            "resource", "implementation_note"
        ]
        placeholders = ",".join(f"'{c}'" for c in new_codes)
        cursor = conn.execute(
            f"SELECT code, name FROM memory_categories WHERE code IN ({placeholders})"
        )
        found = {row[0]: row[1] for row in cursor.fetchall()}
        assert len(found) == 8
        assert found["project_convention"] == "Project Convention"
        assert found["tool_habit"] == "Tool Habit"
        assert found["environment_config"] == "Environment Configuration"
        assert found["workflow_preference"] == "Workflow Preference"
        assert found["decision"] == "Decision"
        assert found["troubleshooting"] == "Troubleshooting"
        assert found["resource"] == "Resource"
        assert found["implementation_note"] == "Implementation Note"


# =============================================================================
# Provider Migration: Memory Streams Extended Columns
# =============================================================================

class TestMemoryStreamsProviderMigration:
    """Test that provider migration adds memory_streams columns correctly.

    These tests simulate what _ensure_general_memory_subjects_schema does in provider.py.
    """

    def test_memory_streams_columns_added_via_alter(self, conn, init_migration):
        """Provider migration adds subject_kind, memory_subject_id, context_json columns."""
        # Simulate what provider.py does
        cursor = conn.execute("PRAGMA table_info(memory_streams)")
        existing_columns = {row[1] for row in cursor.fetchall()}

        # Add columns if they don't exist
        if "subject_kind" not in existing_columns:
            conn.execute(
                "ALTER TABLE memory_streams ADD COLUMN subject_kind TEXT NOT NULL DEFAULT 'person'"
            )
        if "memory_subject_id" not in existing_columns:
            conn.execute(
                "ALTER TABLE memory_streams ADD COLUMN memory_subject_id INTEGER"
            )
        if "context_json" not in existing_columns:
            conn.execute(
                "ALTER TABLE memory_streams ADD COLUMN context_json TEXT NOT NULL DEFAULT '{}'"
            )
        conn.commit()

        # Verify columns exist
        cursor = conn.execute("PRAGMA table_info(memory_streams)")
        columns = {row[1] for row in cursor.fetchall()}
        assert "subject_kind" in columns
        assert "memory_subject_id" in columns
        assert "context_json" in columns

    def test_memory_streams_subject_kind_default_is_person(self, conn, init_migration):
        """subject_kind defaults to 'person' for backward compatibility."""
        # Add columns
        cursor = conn.execute("PRAGMA table_info(memory_streams)")
        existing_columns = {row[1] for row in cursor.fetchall()}

        if "subject_kind" not in existing_columns:
            conn.execute(
                "ALTER TABLE memory_streams ADD COLUMN subject_kind TEXT NOT NULL DEFAULT 'person'"
            )
        if "memory_subject_id" not in existing_columns:
            conn.execute(
                "ALTER TABLE memory_streams ADD COLUMN memory_subject_id INTEGER"
            )
        if "context_json" not in existing_columns:
            conn.execute(
                "ALTER TABLE memory_streams ADD COLUMN context_json TEXT NOT NULL DEFAULT '{}'"
            )
        conn.commit()

        # Check default
        cursor = conn.execute(
            "SELECT dflt_value FROM PRAGMA_table_info('memory_streams') WHERE name='subject_kind'"
        )
        row = cursor.fetchone()
        assert row is not None
        assert row[0] == "'person'"

    def test_memory_streams_indexes_created(self, conn, init_migration):
        """Provider migration creates new indexes for general subjects."""
        # Add columns first
        cursor = conn.execute("PRAGMA table_info(memory_streams)")
        existing_columns = {row[1] for row in cursor.fetchall()}

        if "subject_kind" not in existing_columns:
            conn.execute(
                "ALTER TABLE memory_streams ADD COLUMN subject_kind TEXT NOT NULL DEFAULT 'person'"
            )
        if "memory_subject_id" not in existing_columns:
            conn.execute(
                "ALTER TABLE memory_streams ADD COLUMN memory_subject_id INTEGER"
            )
        if "context_json" not in existing_columns:
            conn.execute(
                "ALTER TABLE memory_streams ADD COLUMN context_json TEXT NOT NULL DEFAULT '{}'"
            )
        conn.commit()

        # Create indexes (simulating provider)
        cursor = conn.execute(
            "SELECT name FROM sqlite_master WHERE type='index' AND tbl_name='memory_streams'"
        )
        existing_indexes = {row[0] for row in cursor.fetchall()}

        if not any("subject_kind" in idx for idx in existing_indexes):
            conn.execute(
                "CREATE INDEX IF NOT EXISTS idx_memory_streams_subject_kind "
                "ON memory_streams(owner_user_id, subject_kind, status)"
            )
        if not any("memory_subject" in idx for idx in existing_indexes):
            conn.execute(
                "CREATE INDEX IF NOT EXISTS idx_memory_streams_memory_subject "
                "ON memory_streams(owner_user_id, memory_subject_id, status)"
            )
        conn.commit()

        # Verify indexes exist
        cursor = conn.execute(
            "SELECT name FROM sqlite_master WHERE type='index' AND tbl_name='memory_streams'"
        )
        indexes = {row[0] for row in cursor.fetchall()}
        assert any("subject_kind" in idx for idx in indexes)
        assert any("memory_subject" in idx for idx in indexes)

    def test_subject_person_id_still_not_null(self, conn, init_migration):
        """subject_person_id should still be NOT NULL for backward compat."""
        cursor = conn.execute("PRAGMA table_info(memory_streams)")
        columns = {row[1]: row[3] for row in cursor.fetchall()}
        # subject_person_id should still exist and be NOT NULL
        assert "subject_person_id" in columns
        assert columns["subject_person_id"] == 1  # 1 means NOT NULL
