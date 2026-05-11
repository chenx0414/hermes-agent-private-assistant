"""Tests for MemorySubjectRepository and MemorySubjectAliasRepository.

Per 通用记忆系统定位升级_spec.md section 8.2.
"""

import json
import tempfile
from pathlib import Path

import pytest

from plugins.memory.personal_assistant.repositories import AppUserRepository
from plugins.memory.personal_assistant.subject_repositories import (
    MemorySubjectAliasRepository,
    MemorySubjectRepository,
    normalize_subject_alias,
    normalize_subject_key,
)


@pytest.fixture
def db_path():
    """Provide a temporary database path that is cleaned up after test."""
    with tempfile.NamedTemporaryFile(suffix=".db", delete=False) as f:
        yield Path(f.name)
    Path(f.name).unlink(missing_ok=True)


@pytest.fixture
def conn(db_path):
    """Provide a database connection with foreign keys enabled."""
    import sqlite3
    conn = sqlite3.connect(db_path)
    conn.execute("PRAGMA foreign_keys = ON")
    yield conn
    conn.close()


@pytest.fixture
def schema_sql():
    """Read the combined schema SQL."""
    schema_path = Path(__file__).parent.parent.parent.parent / "plugins" / "memory" / "personal_assistant" / "001_init_memory_schema.sql"
    migration_003 = Path(__file__).parent.parent.parent.parent / "plugins" / "memory" / "personal_assistant" / "003_person_aliases.sql"
    migration_005 = Path(__file__).parent.parent.parent.parent / "plugins" / "memory" / "personal_assistant" / "005_general_memory_subjects.sql"

    sql = schema_path.read_text() + "\n" + migration_003.read_text() + "\n" + migration_005.read_text()
    return sql


@pytest.fixture
def init_schema(conn, schema_sql):
    """Initialize the database with schema."""
    conn.executescript(schema_sql)
    conn.commit()


@pytest.fixture
def owner(conn, init_schema):
    """Create a test owner."""
    repo = AppUserRepository(conn)
    return repo.get_or_create("test_owner", "Test Owner")


# =============================================================================
# Normalization Tests
# =============================================================================

class TestSubjectAliasNormalization:
    """Test subject alias normalization."""

    def test_normalize_alias_lowercase(self):
        """Lowercase ASCII letters."""
        assert normalize_subject_alias("Hermes Agent") == "hermes agent"
        assert normalize_subject_alias("HERMES-AGENT") == "hermes-agent"

    def test_normalize_alias_preserves_chinese(self):
        """Chinese characters unchanged."""
        assert normalize_subject_alias("当前项目") == "当前项目"
        assert normalize_subject_alias("测试脚本") == "测试脚本"

    def test_normalize_alias_preserves_path(self):
        """Path structure preserved."""
        assert normalize_subject_alias("scripts/run_tests.sh") == "scripts/run_tests.sh"
        assert normalize_subject_alias("./scripts/test.sh") == "scripts/test.sh"

    def test_normalize_alias_strips_whitespace(self):
        """Leading/trailing whitespace stripped."""
        assert normalize_subject_alias("  Hermes Agent  ") == "hermes agent"
        assert normalize_subject_alias("\tproject\t") == "project"

    def test_normalize_subject_key(self):
        """Subject key normalization."""
        assert normalize_subject_key("hermes-agent") == "hermes-agent"
        assert normalize_subject_key("Hermes Agent") == "hermes_agent"
        assert normalize_subject_key("scripts/run_tests.sh") == "scripts/run_tests.sh"


# =============================================================================
# MemorySubjectRepository Tests
# =============================================================================

class TestMemorySubjectRepository:
    """Test MemorySubjectRepository."""

    def test_create_subject(self, conn, init_schema, owner):
        """Create a new subject."""
        repo = MemorySubjectRepository(conn)

        subject = repo.create(
            owner_user_id=owner["id"],
            subject_type="project",
            subject_key="hermes-agent",
            display_name="Hermes Agent",
            description="The main Hermes agent project",
        )

        assert subject["id"] is not None
        assert subject["subject_type"] == "project"
        assert subject["subject_key"] == "hermes-agent"
        assert subject["display_name"] == "Hermes Agent"
        assert subject["status"] == "active"
        assert subject["confidence"] == 1.0

    def test_get_or_create_is_idempotent(self, conn, init_schema, owner):
        """get_or_create returns same subject on repeated calls."""
        repo = MemorySubjectRepository(conn)

        subject1 = repo.get_or_create(
            owner_user_id=owner["id"],
            subject_type="project",
            subject_key="hermes-agent",
            display_name="Hermes Agent",
        )

        subject2 = repo.get_or_create(
            owner_user_id=owner["id"],
            subject_type="project",
            subject_key="hermes-agent",
            display_name="Hermes Agent",
        )

        assert subject1["id"] == subject2["id"]

    def test_get_or_create_with_metadata(self, conn, init_schema, owner):
        """get_or_create with metadata JSON."""
        repo = MemorySubjectRepository(conn)

        metadata = {"repo_path": "/Users/xzc/hermes-agent", "language": "python"}
        subject = repo.get_or_create(
            owner_user_id=owner["id"],
            subject_type="project",
            subject_key="hermes-agent",
            display_name="Hermes Agent",
            metadata_json=json.dumps(metadata),
        )

        loaded = repo.get_by_id(subject["id"])
        assert json.loads(loaded["metadata_json"]) == metadata

    def test_find_by_key(self, conn, init_schema, owner):
        """Find subject by key."""
        repo = MemorySubjectRepository(conn)

        created = repo.get_or_create(
            owner_user_id=owner["id"],
            subject_type="project",
            subject_key="hermes-agent",
            display_name="Hermes Agent",
        )

        found = repo.find_by_key(owner["id"], "project", "hermes-agent")
        assert found is not None
        assert found["id"] == created["id"]

    def test_find_by_key_not_found(self, conn, init_schema, owner):
        """Find non-existent key returns None."""
        repo = MemorySubjectRepository(conn)
        found = repo.find_by_key(owner["id"], "project", "non-existent")
        assert found is None

    def test_list_by_owner(self, conn, init_schema, owner):
        """List subjects for owner."""
        repo = MemorySubjectRepository(conn)

        repo.get_or_create(owner["id"], "project", "hermes-agent", "Hermes Agent")
        repo.get_or_create(owner["id"], "tool", "scripts/run_tests.sh", "Test Runner")
        repo.get_or_create(owner["id"], "environment", "hermes.home", "Hermes Home")

        subjects = repo.list_by_owner(owner["id"])
        assert len(subjects) == 3

        # Filter by type
        projects = repo.list_by_owner(owner["id"], subject_type="project")
        assert len(projects) == 1
        assert projects[0]["subject_key"] == "hermes-agent"

    def test_soft_delete(self, conn, init_schema, owner):
        """Soft delete marks status as deleted."""
        repo = MemorySubjectRepository(conn)

        subject = repo.get_or_create(
            owner["id"], "project", "temp-project", "Temp Project"
        )

        repo.soft_delete(subject["id"])

        found = repo.find_by_key(owner["id"], "project", "temp-project")
        assert found is None  # Default find_by_key uses status='active'


# =============================================================================
# MemorySubjectAliasRepository Tests
# =============================================================================

class TestMemorySubjectAliasRepository:
    """Test MemorySubjectAliasRepository."""

    def _create_subject(self, conn, init_schema, owner, subject_type, subject_key):
        """Helper to create a subject."""
        subject_repo = MemorySubjectRepository(conn)
        return subject_repo.get_or_create(
            owner_user_id=owner["id"],
            subject_type=subject_type,
            subject_key=subject_key,
            display_name=f"{subject_type} {subject_key}",
        )

    def test_create_alias(self, conn, init_schema, owner):
        """Create a new alias."""
        subject = self._create_subject(conn, init_schema, owner, "project", "hermes-agent")
        repo = MemorySubjectAliasRepository(conn)

        alias = repo.create(
            owner_user_id=owner["id"],
            memory_subject_id=subject["id"],
            alias="当前 repo",
            alias_type="manual",
        )

        assert alias["id"] is not None
        assert alias["alias"] == "当前 repo"
        assert alias["alias_norm"] == "当前 repo"
        assert alias["alias_type"] == "manual"

    def test_alias_normalization(self, conn, init_schema, owner):
        """Alias is normalized on create."""
        subject = self._create_subject(conn, init_schema, owner, "project", "hermes-agent")
        repo = MemorySubjectAliasRepository(conn)

        alias = repo.create(
            owner_user_id=owner["id"],
            memory_subject_id=subject["id"],
            alias="Hermes Agent",
            alias_type="display_name",
        )

        assert alias["alias_norm"] == "hermes agent"

    def test_get_or_create_alias_idempotent(self, conn, init_schema, owner):
        """get_or_create returns same alias on repeated calls."""
        subject = self._create_subject(conn, init_schema, owner, "project", "hermes-agent")
        repo = MemorySubjectAliasRepository(conn)

        alias1 = repo.get_or_create(
            owner["id"], subject["id"], "当前 repo", "manual"
        )
        alias2 = repo.get_or_create(
            owner["id"], subject["id"], "当前 repo", "manual"
        )

        assert alias1["id"] == alias2["id"]

    def test_resolve_alias(self, conn, init_schema, owner):
        """Resolve alias to subject."""
        subject = self._create_subject(conn, init_schema, owner, "project", "hermes-agent")
        repo = MemorySubjectAliasRepository(conn)

        repo.create(owner["id"], subject["id"], "当前 repo", "manual")
        repo.create(owner["id"], subject["id"], "Hermes Agent", "display_name")

        resolved = repo.resolve(owner["id"], "当前 repo")
        assert len(resolved) == 1
        assert resolved[0]["subject_key"] == "hermes-agent"

    def test_resolve_alias_case_insensitive(self, conn, init_schema, owner):
        """Alias resolution is case insensitive."""
        subject = self._create_subject(conn, init_schema, owner, "project", "hermes-agent")
        repo = MemorySubjectAliasRepository(conn)

        repo.create(owner["id"], subject["id"], "Hermes Agent", "display_name")

        resolved = repo.resolve(owner["id"], "HERMES AGENT")
        assert len(resolved) == 1

    def test_resolve_alias_multiple_candidates(self, conn, init_schema, owner):
        """Alias resolves to multiple subjects returns candidates."""
        subject1 = self._create_subject(conn, init_schema, owner, "project", "hermes-agent")
        subject2 = self._create_subject(conn, init_schema, owner, "project", "other-project")
        repo = MemorySubjectAliasRepository(conn)

        # Same alias for different subjects
        repo.create(owner["id"], subject1["id"], "Project", "manual")
        repo.create(owner["id"], subject2["id"], "Project", "manual")

        resolved = repo.resolve(owner["id"], "Project")
        assert len(resolved) == 2

    def test_list_aliases(self, conn, init_schema, owner):
        """List all aliases for a subject."""
        subject = self._create_subject(conn, init_schema, owner, "project", "hermes-agent")
        repo = MemorySubjectAliasRepository(conn)

        repo.create(owner["id"], subject["id"], "当前 repo", "manual")
        repo.create(owner["id"], subject["id"], "Hermes Agent", "display_name")

        aliases = repo.list_aliases(owner["id"], subject["id"])
        assert len(aliases) == 2

    def test_deactivate_alias(self, conn, init_schema, owner):
        """Deactivate alias removes from active resolution."""
        subject = self._create_subject(conn, init_schema, owner, "project", "hermes-agent")
        repo = MemorySubjectAliasRepository(conn)

        alias = repo.create(owner["id"], subject["id"], "当前 repo", "manual")
        repo.deactivate(alias["id"])

        resolved = repo.resolve(owner["id"], "当前 repo")
        assert len(resolved) == 0


# =============================================================================
# Integration Tests
# =============================================================================

class TestSubjectRepositoryIntegration:
    """Integration tests for subject + alias workflow."""

    def test_create_project_with_aliases(self, conn, init_schema, owner):
        """Create project subject and add aliases."""
        subject_repo = MemorySubjectRepository(conn)
        alias_repo = MemorySubjectAliasRepository(conn)

        # Create project
        subject = subject_repo.get_or_create(
            owner_user_id=owner["id"],
            subject_type="project",
            subject_key="hermes-agent",
            display_name="Hermes Agent",
        )

        # Add aliases
        alias_repo.get_or_create(owner["id"], subject["id"], "当前 repo", "manual")
        alias_repo.get_or_create(owner["id"], subject["id"], "这个项目", "manual")

        # Verify resolution
        resolved = alias_repo.resolve(owner["id"], "当前 repo")
        assert len(resolved) == 1
        assert resolved[0]["subject_key"] == "hermes-agent"

        # List all aliases
        aliases = alias_repo.list_aliases(owner["id"], subject["id"])
        assert len(aliases) == 2

    def test_multiple_subject_types(self, conn, init_schema, owner):
        """Create subjects of different types."""
        subject_repo = MemorySubjectRepository(conn)

        project = subject_repo.get_or_create(owner["id"], "project", "my-repo", "My Repo")
        tool = subject_repo.get_or_create(owner["id"], "tool", "scripts/test.sh", "Test Script")
        env = subject_repo.get_or_create(owner["id"], "environment", "hermes.home", "Hermes Home")

        assert project["subject_type"] == "project"
        assert tool["subject_type"] == "tool"
        assert env["subject_type"] == "environment"

        # List by type
        projects = subject_repo.list_by_owner(owner["id"], subject_type="project")
        tools = subject_repo.list_by_owner(owner["id"], subject_type="tool")

        assert len(projects) == 1
        assert len(tools) == 1
