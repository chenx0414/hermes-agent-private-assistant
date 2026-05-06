"""Tests for Personal Assistant SQLite schema migration.

These tests verify the memory stream schema per sqlite设计_spec.md.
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
def schema_sql():
    """Read the schema migration SQL file."""
    schema_path = Path(__file__).parent.parent.parent.parent / "plugins" / "memory" / "personal_assistant" / "001_init_memory_schema.sql"
    return schema_path.read_text()


@pytest.fixture
def init_schema(conn, schema_sql):
    """Initialize the database with the schema migration."""
    conn.executescript(schema_sql)
    conn.commit()


# =============================================================================
# Schema: Tables Exist
# =============================================================================

class TestSchemaTables:
    """Test that all required tables exist."""

    def test_app_users_table_exists(self, conn, init_schema):
        """app_users table exists with correct columns."""
        cursor = conn.execute("PRAGMA table_info(app_users)")
        columns = {row[1] for row in cursor.fetchall()}
        expected = {"id", "username", "display_name", "timezone", "created_at", "updated_at"}
        assert columns == expected

    def test_persons_table_exists(self, conn, init_schema):
        """persons table exists with correct columns."""
        cursor = conn.execute("PRAGMA table_info(persons)")
        columns = {row[1] for row in cursor.fetchall()}
        expected = {
            "id", "owner_user_id", "display_name", "nickname", "avatar_uri",
            "is_primary", "notes", "created_at", "updated_at"
        }
        assert columns == expected

    def test_memory_categories_table_exists(self, conn, init_schema):
        """memory_categories table exists with correct columns."""
        cursor = conn.execute("PRAGMA table_info(memory_categories)")
        columns = {row[1] for row in cursor.fetchall()}
        expected = {
            "id", "code", "name", "parent_id", "description",
            "sort_order", "is_system", "created_at", "updated_at"
        }
        assert columns == expected

    def test_memory_streams_table_exists(self, conn, init_schema):
        """memory_streams table exists with correct columns."""
        cursor = conn.execute("PRAGMA table_info(memory_streams)")
        columns = {row[1] for row in cursor.fetchall()}
        expected = {
            "id", "owner_user_id", "subject_person_id", "related_person_id",
            "category_id", "stream_key", "title", "description", "status",
            "importance", "sensitivity", "created_at", "updated_at"
        }
        assert columns == expected

    def test_memory_versions_table_exists(self, conn, init_schema):
        """memory_versions table exists with correct columns."""
        cursor = conn.execute("PRAGMA table_info(memory_versions)")
        columns = {row[1] for row in cursor.fetchall()}
        expected = {
            "id", "stream_id", "version_no", "valid_from", "valid_to",
            "recorded_at", "observed_at", "operation", "summary", "value_json",
            "confidence", "source_type", "source_ref", "created_at"
        }
        assert columns == expected


# =============================================================================
# Schema: Indexes
# =============================================================================

class TestSchemaIndexes:
    """Test that all required indexes exist."""

    def test_app_users_username_index(self, conn, init_schema):
        """idx_app_users_username exists on app_users(username)."""
        cursor = conn.execute(
            "SELECT name FROM sqlite_master WHERE type='index' AND tbl_name='app_users'"
        )
        index_names = {row[0] for row in cursor.fetchall()}
        assert "idx_app_users_username" in index_names

    def test_persons_owner_user_id_index(self, conn, init_schema):
        """idx_persons_owner_user_id exists on persons(owner_user_id)."""
        cursor = conn.execute(
            "SELECT name FROM sqlite_master WHERE type='index' AND tbl_name='persons'"
        )
        index_names = {row[0] for row in cursor.fetchall()}
        assert "idx_persons_owner_user_id" in index_names

    def test_persons_primary_unique_index(self, conn, init_schema):
        """ux_primary_person_per_owner partial unique index exists."""
        cursor = conn.execute(
            "SELECT name, sql FROM sqlite_master WHERE type='index' AND name='ux_primary_person_per_owner'"
        )
        row = cursor.fetchone()
        assert row is not None
        assert "WHERE is_primary = 1" in (row[1] or "")

    def test_memory_streams_indexes(self, conn, init_schema):
        """Required indexes exist on memory_streams."""
        cursor = conn.execute(
            "SELECT name FROM sqlite_master WHERE type='index' AND tbl_name='memory_streams'"
        )
        index_names = {row[0] for row in cursor.fetchall()}
        assert "idx_memory_streams_owner_subject" in index_names
        assert "idx_memory_streams_category" in index_names
        assert "idx_memory_streams_related_person" in index_names
        assert "idx_memory_streams_status" in index_names

    def test_memory_versions_indexes(self, conn, init_schema):
        """Required indexes exist on memory_versions."""
        cursor = conn.execute(
            "SELECT name FROM sqlite_master WHERE type='index' AND tbl_name='memory_versions'"
        )
        index_names = {row[0] for row in cursor.fetchall()}
        assert "idx_memory_versions_stream_id" in index_names
        assert "idx_memory_versions_valid_range" in index_names
        assert "idx_memory_versions_recorded_at" in index_names
        assert "idx_memory_versions_observed_at" in index_names
        assert "idx_memory_versions_current" in index_names

    def test_memory_versions_current_is_partial(self, conn, init_schema):
        """idx_memory_versions_current is a partial index for current versions."""
        cursor = conn.execute(
            "SELECT sql FROM sqlite_master WHERE type='index' AND name='idx_memory_versions_current'"
        )
        row = cursor.fetchone()
        assert row is not None
        sql = row[0] or ""
        assert "WHERE valid_to IS NULL" in sql
        assert "operation != 'delete'" in sql


# =============================================================================
# Schema: Views
# =============================================================================

class TestSchemaViews:
    """Test that all required views exist."""

    def test_current_memory_versions_view_exists(self, conn, init_schema):
        """current_memory_versions view exists."""
        cursor = conn.execute(
            "SELECT name FROM sqlite_master WHERE type='view' AND name='current_memory_versions'"
        )
        assert cursor.fetchone() is not None

    def test_memory_stream_overview_view_exists(self, conn, init_schema):
        """memory_stream_overview view exists."""
        cursor = conn.execute(
            "SELECT name FROM sqlite_master WHERE type='view' AND name='memory_stream_overview'"
        )
        assert cursor.fetchone() is not None

    def test_current_memory_versions_returns_correct_columns(self, conn, init_schema):
        """current_memory_versions view returns expected columns."""
        cursor = conn.execute("SELECT * FROM current_memory_versions LIMIT 0")
        columns = [desc[0] for desc in cursor.description]
        expected = [
            "stream_id", "owner_user_id", "subject_person_id", "related_person_id",
            "category_id", "stream_key", "title", "description", "stream_status",
            "importance", "sensitivity", "version_id", "version_no", "valid_from",
            "valid_to", "recorded_at", "observed_at", "operation", "summary",
            "value_json", "confidence", "source_type", "source_ref"
        ]
        assert columns == expected

    def test_memory_stream_overview_returns_correct_columns(self, conn, init_schema):
        """memory_stream_overview view returns expected columns."""
        cursor = conn.execute("SELECT * FROM memory_stream_overview LIMIT 0")
        columns = [desc[0] for desc in cursor.description]
        expected = [
            "stream_id", "owner_user_id", "subject_person_id", "subject_display_name",
            "related_person_id", "related_display_name", "category_code", "category_name",
            "stream_key", "title", "status", "importance", "sensitivity",
            "created_at", "updated_at"
        ]
        assert columns == expected


# =============================================================================
# Schema: Seed Data
# =============================================================================

class TestSchemaSeedData:
    """Test that memory_categories is seeded with initial categories."""

    def test_memory_categories_has_8_initial_categories(self, conn, init_schema):
        """memory_categories has exactly 8 rows after seed."""
        cursor = conn.execute("SELECT COUNT(*) FROM memory_categories")
        count = cursor.fetchone()[0]
        assert count == 8

    def test_memory_categories_has_expected_codes(self, conn, init_schema):
        """memory_categories has all expected category codes."""
        cursor = conn.execute("SELECT code FROM memory_categories ORDER BY sort_order")
        codes = {row[0] for row in cursor.fetchall()}
        expected = {
            "personal_basic", "project", "habit", "goal",
            "relationship", "health", "interest", "career"
        }
        assert codes == expected

    def test_memory_categories_personal_basic(self, conn, init_schema):
        """personal_basic category has correct name and description."""
        cursor = conn.execute(
            "SELECT name, description FROM memory_categories WHERE code = 'personal_basic'"
        )
        row = cursor.fetchone()
        assert row is not None
        assert row[0] == "Personal Basic Information"
        assert "personal" in row[1].lower()


# =============================================================================
# Schema: Constraints
# =============================================================================

class TestSchemaConstraints:
    """Test that table constraints are properly defined."""

    def test_persons_is_primary_check_constraint(self, conn, init_schema):
        """persons table has CHECK constraint on is_primary."""
        cursor = conn.execute(
            "SELECT sql FROM sqlite_master WHERE type='table' AND name='persons'"
        )
        sql = cursor.fetchone()[0] or ""
        assert "CHECK (is_primary IN (0, 1))" in sql

    def test_memory_streams_status_check_constraint(self, conn, init_schema):
        """memory_streams has CHECK constraint on status."""
        cursor = conn.execute(
            "SELECT sql FROM sqlite_master WHERE type='table' AND name='memory_streams'"
        )
        sql = cursor.fetchone()[0] or ""
        assert "CHECK (status IN ('active', 'archived', 'deleted'))" in sql

    def test_memory_streams_importance_range_constraint(self, conn, init_schema):
        """memory_streams has CHECK constraint on importance 0-100."""
        cursor = conn.execute(
            "SELECT sql FROM sqlite_master WHERE type='table' AND name='memory_streams'"
        )
        sql = cursor.fetchone()[0] or ""
        assert "CHECK (importance >= 0 AND importance <= 100)" in sql

    def test_memory_streams_sensitivity_check_constraint(self, conn, init_schema):
        """memory_streams has CHECK constraint on sensitivity."""
        cursor = conn.execute(
            "SELECT sql FROM sqlite_master WHERE type='table' AND name='memory_streams'"
        )
        sql = cursor.fetchone()[0] or ""
        assert "CHECK (sensitivity IN ('low', 'normal', 'high', 'private'))" in sql

    def test_memory_versions_operation_check_constraint(self, conn, init_schema):
        """memory_versions has CHECK constraint on operation."""
        cursor = conn.execute(
            "SELECT sql FROM sqlite_master WHERE type='table' AND name='memory_versions'"
        )
        sql = cursor.fetchone()[0] or ""
        assert "CHECK (operation IN ('set', 'update', 'correct', 'delete', 'note'))" in sql

    def test_memory_versions_confidence_range_constraint(self, conn, init_schema):
        """memory_versions has CHECK constraint on confidence 0-1."""
        cursor = conn.execute(
            "SELECT sql FROM sqlite_master WHERE type='table' AND name='memory_versions'"
        )
        sql = cursor.fetchone()[0] or ""
        assert "CHECK (confidence >= 0 AND confidence <= 1)" in sql

    def test_memory_versions_valid_to_check_constraint(self, conn, init_schema):
        """memory_versions has CHECK constraint valid_to >= valid_from (allows equal for adjacent versions)."""
        cursor = conn.execute(
            "SELECT sql FROM sqlite_master WHERE type='table' AND name='memory_versions'"
        )
        sql = cursor.fetchone()[0] or ""
        assert "CHECK (valid_to IS NULL OR valid_to >= valid_from)" in sql

    def test_memory_versions_value_json_check_constraint(self, conn, init_schema):
        """memory_versions has CHECK constraint json_valid(value_json)."""
        cursor = conn.execute(
            "SELECT sql FROM sqlite_master WHERE type='table' AND name='memory_versions'"
        )
        sql = cursor.fetchone()[0] or ""
        assert "CHECK (json_valid(value_json))" in sql


# =============================================================================
# Schema: Foreign Keys
# =============================================================================

class TestSchemaForeignKeys:
    """Test that foreign key constraints are properly defined."""

    def test_persons_owner_user_id_fk(self, conn, init_schema):
        """persons.owner_user_id references app_users(id) ON DELETE CASCADE."""
        cursor = conn.execute(
            "PRAGMA foreign_key_list(persons)"
        )
        fks = cursor.fetchall()
        assert len(fks) >= 1
        # PRAGMA foreign_key_list returns: (id, seq, table, from, to, on_update, on_delete, match)
        owner_fk = next((fk for fk in fks if fk[3] == "owner_user_id"), None)
        assert owner_fk is not None
        assert owner_fk[2] == "app_users"
        assert owner_fk[4] == "id"
        assert owner_fk[6] == "CASCADE"

    def test_memory_streams_owner_user_id_fk(self, conn, init_schema):
        """memory_streams.owner_user_id references app_users(id) ON DELETE CASCADE."""
        cursor = conn.execute(
            "PRAGMA foreign_key_list(memory_streams)"
        )
        fks = cursor.fetchall()
        owner_fk = next((fk for fk in fks if fk[3] == "owner_user_id"), None)
        assert owner_fk is not None
        assert owner_fk[2] == "app_users"
        assert owner_fk[4] == "id"
        assert owner_fk[6] == "CASCADE"

    def test_memory_streams_subject_person_id_fk(self, conn, init_schema):
        """memory_streams.subject_person_id references persons(id) ON DELETE CASCADE."""
        cursor = conn.execute(
            "PRAGMA foreign_key_list(memory_streams)"
        )
        fks = cursor.fetchall()
        subject_fk = next((fk for fk in fks if fk[3] == "subject_person_id"), None)
        assert subject_fk is not None
        assert subject_fk[2] == "persons"
        assert subject_fk[4] == "id"
        assert subject_fk[6] == "CASCADE"

    def test_memory_streams_related_person_id_fk(self, conn, init_schema):
        """memory_streams.related_person_id references persons(id) ON DELETE SET NULL."""
        cursor = conn.execute(
            "PRAGMA foreign_key_list(memory_streams)"
        )
        fks = cursor.fetchall()
        related_fk = next((fk for fk in fks if fk[3] == "related_person_id"), None)
        assert related_fk is not None
        assert related_fk[2] == "persons"
        assert related_fk[4] == "id"
        assert related_fk[6] == "SET NULL"

    def test_memory_versions_stream_id_fk(self, conn, init_schema):
        """memory_versions.stream_id references memory_streams(id) ON DELETE CASCADE."""
        cursor = conn.execute(
            "PRAGMA foreign_key_list(memory_versions)"
        )
        fks = cursor.fetchall()
        stream_fk = next((fk for fk in fks if fk[3] == "stream_id"), None)
        assert stream_fk is not None
        assert stream_fk[2] == "memory_streams"
        assert stream_fk[4] == "id"
        assert stream_fk[6] == "CASCADE"


# =============================================================================
# Schema: Triggers
# =============================================================================

class TestSchemaTriggers:
    """Test that required triggers exist."""

    def test_persons_updated_at_trigger_exists(self, conn, init_schema):
        """trg_persons_updated_at trigger exists."""
        cursor = conn.execute(
            "SELECT name FROM sqlite_master WHERE type='trigger' AND name='trg_persons_updated_at'"
        )
        assert cursor.fetchone() is not None

    def test_memory_streams_updated_at_trigger_exists(self, conn, init_schema):
        """trg_memory_streams_updated_at trigger exists."""
        cursor = conn.execute(
            "SELECT name FROM sqlite_master WHERE type='trigger' AND name='trg_memory_streams_updated_at'"
        )
        assert cursor.fetchone() is not None

    def test_memory_versions_insert_touch_stream_trigger_exists(self, conn, init_schema):
        """trg_memory_versions_insert_touch_stream trigger exists."""
        cursor = conn.execute(
            "SELECT name FROM sqlite_master WHERE type='trigger' AND name='trg_memory_versions_insert_touch_stream'"
        )
        assert cursor.fetchone() is not None

    def test_persons_updated_at_trigger_fires(self, conn, init_schema):
        """trg_persons_updated_at fires on UPDATE and sets updated_at."""
        # Insert a person first with a known old timestamp
        conn.execute(
            "INSERT INTO app_users (username, display_name, timezone) VALUES ('test', 'Test', 'UTC')"
        )
        conn.execute(
            "INSERT INTO persons (owner_user_id, display_name, is_primary, updated_at) "
            "VALUES (1, 'Test Person', 0, '2020-01-01 00:00:00')"
        )
        conn.commit()

        # Verify the initial updated_at is old
        cursor = conn.execute("SELECT updated_at FROM persons WHERE display_name = 'Test Person'")
        old_timestamp = cursor.fetchone()[0]
        assert old_timestamp == '2020-01-01 00:00:00'

        # Update the person - trigger should set updated_at to current time
        import time
        time.sleep(1.1)  # Sleep to ensure we get a different second
        conn.execute("UPDATE persons SET notes = 'test' WHERE display_name = 'Test Person'")
        conn.commit()

        # Check updated_at was updated by trigger (should be much newer)
        cursor = conn.execute("SELECT updated_at FROM persons WHERE display_name = 'Test Person'")
        new_timestamp = cursor.fetchone()[0]
        assert new_timestamp > old_timestamp

    def test_memory_streams_updated_at_trigger_fires(self, conn, init_schema):
        """trg_memory_streams_updated_at fires on UPDATE and sets updated_at."""
        # Setup: create user, person, category, and stream
        conn.execute(
            "INSERT INTO app_users (username, display_name, timezone) VALUES ('test', 'Test', 'UTC')"
        )
        conn.execute(
            "INSERT INTO persons (owner_user_id, display_name, is_primary) VALUES (1, 'Test Person', 0)"
        )
        conn.execute(
            "INSERT INTO memory_streams (owner_user_id, subject_person_id, category_id, stream_key, title, status, updated_at) "
            "VALUES (1, 1, 1, 'test.key', 'Test Stream', 'active', '2020-01-01 00:00:00')"
        )
        conn.commit()

        # Verify initial updated_at is old
        cursor = conn.execute("SELECT updated_at FROM memory_streams WHERE stream_key = 'test.key'")
        old_timestamp = cursor.fetchone()[0]
        assert old_timestamp == '2020-01-01 00:00:00'

        # Update the stream - trigger should set updated_at to current time
        import time
        time.sleep(1.1)
        conn.execute("UPDATE memory_streams SET title = 'Updated Title' WHERE stream_key = 'test.key'")
        conn.commit()

        # Check updated_at was set by trigger
        cursor = conn.execute("SELECT updated_at FROM memory_streams WHERE stream_key = 'test.key'")
        new_timestamp = cursor.fetchone()[0]
        assert new_timestamp > old_timestamp

    def test_version_insert_touches_stream_updated_at(self, conn, init_schema):
        """trg_memory_versions_insert_touch_stream updates stream's updated_at on version insert."""
        # Setup: create user, person, category, and stream with known old timestamp
        conn.execute(
            "INSERT INTO app_users (username, display_name, timezone) VALUES ('test', 'Test', 'UTC')"
        )
        conn.execute(
            "INSERT INTO persons (owner_user_id, display_name, is_primary) VALUES (1, 'Test Person', 0)"
        )
        conn.execute(
            "INSERT INTO memory_streams (owner_user_id, subject_person_id, category_id, stream_key, title, status, updated_at) "
            "VALUES (1, 1, 1, 'test.key', 'Test Stream', 'active', '2020-01-01 00:00:00')"
        )
        conn.commit()

        # Verify stream's initial updated_at is old
        cursor = conn.execute("SELECT updated_at FROM memory_streams WHERE stream_key = 'test.key'")
        old_timestamp = cursor.fetchone()[0]
        assert old_timestamp == '2020-01-01 00:00:00'

        # Insert a version - trigger should update stream's updated_at
        import time
        time.sleep(1.1)
        conn.execute(
            "INSERT INTO memory_versions (stream_id, version_no, valid_from, operation, summary, value_json) "
            "VALUES (1, 1, '2026-01-01', 'set', 'Initial', '{}')"
        )
        conn.commit()

        # Check stream's updated_at was updated by trigger
        cursor = conn.execute("SELECT updated_at FROM memory_streams WHERE stream_key = 'test.key'")
        new_timestamp = cursor.fetchone()[0]
        assert new_timestamp > old_timestamp


# =============================================================================
# Schema: Unique Constraints
# =============================================================================

class TestSchemaUniqueConstraints:
    """Test unique constraints."""

    def test_memory_stream_identity_unique_constraint(self, conn, init_schema):
        """Unique constraint on (owner_user_id, subject_person_id, category_id, stream_key, related_person_id)."""
        # Setup
        conn.execute(
            "INSERT INTO app_users (username, display_name, timezone) VALUES ('test', 'Test', 'UTC')"
        )
        conn.execute(
            "INSERT INTO persons (owner_user_id, display_name, is_primary) VALUES (1, 'Test Person', 0)"
        )
        conn.commit()

        # Insert first stream
        conn.execute(
            "INSERT INTO memory_streams (owner_user_id, subject_person_id, category_id, stream_key, title, status) "
            "VALUES (1, 1, 1, 'unique.key', 'First', 'active')"
        )
        conn.commit()

        # Try to insert duplicate - should fail
        with pytest.raises(sqlite3.IntegrityError):
            conn.execute(
                "INSERT INTO memory_streams (owner_user_id, subject_person_id, category_id, stream_key, title, status) "
                "VALUES (1, 1, 1, 'unique.key', 'Second', 'active')"
            )
            conn.commit()

    def test_memory_versions_stream_version_unique_constraint(self, conn, init_schema):
        """Unique constraint on (stream_id, version_no)."""
        # Setup
        conn.execute(
            "INSERT INTO app_users (username, display_name, timezone) VALUES ('test', 'Test', 'UTC')"
        )
        conn.execute(
            "INSERT INTO persons (owner_user_id, display_name, is_primary) VALUES (1, 'Test Person', 0)"
        )
        conn.execute(
            "INSERT INTO memory_streams (owner_user_id, subject_person_id, category_id, stream_key, title, status) "
            "VALUES (1, 1, 1, 'test.key', 'Test Stream', 'active')"
        )
        conn.execute(
            "INSERT INTO memory_versions (stream_id, version_no, valid_from, operation, summary, value_json) "
            "VALUES (1, 1, '2026-01-01', 'set', 'Initial', '{}')"
        )
        conn.commit()

        # Try to insert duplicate version - should fail
        with pytest.raises(sqlite3.IntegrityError):
            conn.execute(
                "INSERT INTO memory_versions (stream_id, version_no, valid_from, operation, summary, value_json) "
                "VALUES (1, 1, '2026-02-01', 'update', 'Duplicate', '{}')"
            )
            conn.commit()
