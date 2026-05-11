"""Tests for MemorySubjectResolver.

Per 通用记忆系统定位升级_spec.md section 8.1.
"""

import tempfile
from pathlib import Path

import pytest

from plugins.memory.personal_assistant.general_taxonomy import (
    build_stream_key,
    detect_query_intent,
    detect_subject_type_from_text,
    is_generic_request,
    normalize_subject_key,
    parse_stream_key,
)
from plugins.memory.personal_assistant.repositories import AppUserRepository
from plugins.memory.personal_assistant.subject_repositories import (
    MemorySubjectAliasRepository,
    MemorySubjectRepository,
)
from plugins.memory.personal_assistant.subject_resolver import MemorySubjectResolver


@pytest.fixture
def db_path():
    """Provide a temporary database path."""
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


@pytest.fixture
def subject_repo(conn):
    """Provide MemorySubjectRepository."""
    return MemorySubjectRepository(conn)


@pytest.fixture
def alias_repo(conn):
    """Provide MemorySubjectAliasRepository."""
    return MemorySubjectAliasRepository(conn)


@pytest.fixture
def resolver(conn):
    """Provide MemorySubjectResolver."""
    return MemorySubjectResolver(conn)


# =============================================================================
# Taxonomy Function Tests
# =============================================================================

class TestBuildStreamKey:
    """Test stream key generation."""

    def test_person_stream_key(self):
        """Person memories use simple category key."""
        key = build_stream_key("person", None, "interest")
        assert key == "interest"

    def test_project_stream_key(self):
        """Project memories encode project:key:category."""
        key = build_stream_key("project", "hermes-agent", "project_convention")
        assert key == "project:hermes-agent:project_convention"

    def test_tool_stream_key(self):
        """Tool memories encode tool:key:category."""
        key = build_stream_key("tool", "scripts/run_tests.sh", "tool_habit")
        assert key == "tool:scripts/run_tests.sh:tool_habit"

    def test_environment_stream_key(self):
        """Environment memories encode environment:key:category."""
        key = build_stream_key("environment", "hermes.home", "environment_config")
        assert key == "environment:hermes.home:environment_config"

    def test_workflow_stream_key(self):
        """Workflow memories encode workflow:key:category."""
        key = build_stream_key("workflow", "hermes.collaboration", "workflow_preference")
        assert key == "workflow:hermes.collaboration:workflow_preference"


class TestParseStreamKey:
    """Test stream key parsing."""

    def test_parse_person_key(self):
        """Parse person stream key."""
        result = parse_stream_key("interest")
        assert result["subject_kind"] == "person"
        assert result["category_code"] == "interest"

    def test_parse_project_key(self):
        """Parse project stream key."""
        result = parse_stream_key("project:hermes-agent:project_convention")
        assert result["subject_kind"] == "project"
        assert result["subject_key"] == "hermes-agent"
        assert result["category_code"] == "project_convention"

    def test_parse_tool_key(self):
        """Parse tool stream key."""
        result = parse_stream_key("tool:scripts/run_tests.sh:tool_habit")
        assert result["subject_kind"] == "tool"
        assert result["subject_key"] == "scripts/run_tests.sh"
        assert result["category_code"] == "tool_habit"


class TestDetectSubjectType:
    """Test subject type detection from text."""

    def test_detect_project(self):
        """Detect project subject type."""
        assert detect_subject_type_from_text("这个 repo 提交前要注意什么") == "project"
        assert detect_subject_type_from_text("hermes-agent 项目") == "project"

    def test_detect_tool(self):
        """Detect tool subject type."""
        assert detect_subject_type_from_text("scripts/run_tests.sh") == "tool"
        assert detect_subject_type_from_text("测试脚本") == "tool"

    def test_detect_environment(self):
        """Detect environment subject type."""
        assert detect_subject_type_from_text("HERMES_HOME 路径") == "environment"
        assert detect_subject_type_from_text("数据库路径") == "environment"

    def test_detect_workflow(self):
        """Detect workflow subject type."""
        assert detect_subject_type_from_text("先写 spec 再 TDD") == "workflow"
        assert detect_subject_type_from_text("review 代码时") == "workflow"

    def test_detect_unknown(self):
        """Unknown type returns None."""
        assert detect_subject_type_from_text("随便写点什么") is None


class TestDetectQueryIntent:
    """Test query intent detection."""

    def test_detect_project_query(self):
        """Detect project query intent."""
        intents = detect_query_intent("这个 repo 怎么跑测试")
        assert "project_query" in intents

    def test_detect_tool_query(self):
        """Detect tool query intent."""
        intents = detect_query_intent("怎么运行这个命令")
        assert "tool_query" in intents

    def test_detect_environment_query(self):
        """Detect environment query intent."""
        intents = detect_query_intent("数据库在哪")
        assert "environment_query" in intents

    def test_detect_person_query(self):
        """Detect person query intent."""
        intents = detect_query_intent("段勇是谁")
        assert "person_query" in intents

    def test_detect_multiple_intents(self):
        """Query can have multiple intents."""
        intents = detect_query_intent("这个 repo 提交前怎么跑测试")
        assert "project_query" in intents


class TestIsGenericRequest:
    """Test generic request detection."""

    def test_generic_requests(self):
        """Generic requests should be flagged."""
        assert is_generic_request("帮我写个脚本")
        assert is_generic_request("随便写点什么")
        assert is_generic_request("how are you")

    def test_non_generic_requests(self):
        """Non-generic requests should not be flagged."""
        assert not is_generic_request("这个 repo 怎么跑测试")
        assert not is_generic_request("帮我看看提交前要注意什么")


# =============================================================================
# MemorySubjectResolver Tests
# =============================================================================

class TestResolveForWrite:
    """Test resolve_for_write method."""

    def test_resolve_from_extracted_fact(self, conn, init_schema, owner, resolver):
        """Resolve subject from extracted fact with subject_type and subject_key."""
        fact = {
            "subject_type": "project",
            "subject_key": "hermes-agent",
            "subject_name": "Hermes Agent",
            "category": "project_convention",
        }

        resolution = resolver.resolve_for_write(owner["id"], "提交前用 scripts/run_tests.sh", fact)

        assert resolution.subject_kind == "project"
        assert resolution.subject_type == "project"
        assert resolution.subject_key == "hermes-agent"
        assert resolution.display_name == "Hermes Agent"
        assert resolution.category_code == "project_convention"
        assert resolution.stream_key_hint == "project:hermes-agent:project_convention"

    def test_resolve_detects_type_from_text(self, conn, init_schema, owner, resolver):
        """Detect subject type from input text."""
        resolution = resolver.resolve_for_write(
            owner["id"],
            "hermes-agent 项目提交前要用 scripts/run_tests.sh",
            {},
        )

        assert resolution.subject_kind == "project"
        assert resolution.subject_key == "hermes-agent"

    def test_resolve_creates_subject_in_repo(self, conn, init_schema, owner, resolver, subject_repo):
        """resolve_for_write doesn't create, just resolves."""
        fact = {
            "subject_type": "project",
            "subject_key": "new-project",
            "subject_name": "New Project",
        }

        resolution = resolver.resolve_for_write(owner["id"], "new-project 相关", fact)

        # Subject should NOT be created yet (only by get_or_create_subject)
        found = subject_repo.find_by_key(owner["id"], "project", "new-project")
        assert found is None
        assert resolution.memory_subject_id is None

    def test_resolve_with_existing_subject(self, conn, init_schema, owner, resolver, subject_repo):
        """Resolve finds existing subject."""
        # Pre-create subject
        subject_repo.get_or_create(
            owner["id"], "project", "hermes-agent", "Hermes Agent"
        )

        fact = {"subject_type": "project", "subject_key": "hermes-agent"}
        resolution = resolver.resolve_for_write(owner["id"], "hermes-agent 相关", fact)

        assert resolution.memory_subject_id is not None
        assert resolution.confidence == 1.0


class TestResolveForQuery:
    """Test resolve_for_query method."""

    def test_resolve_generic_request(self, conn, init_schema, owner, resolver):
        """Generic requests return zero confidence."""
        resolution = resolver.resolve_for_query(
            owner["id"],
            "帮我写个脚本",
        )

        assert resolution.confidence == 0.0
        assert resolution.needs_clarification is False

    def test_resolve_with_alias_match(self, conn, init_schema, owner, resolver, subject_repo, alias_repo):
        """Query alias resolves to subject."""
        # Create subject with alias
        subject = subject_repo.get_or_create(
            owner["id"], "project", "hermes-agent", "Hermes Agent"
        )
        alias_repo.create(owner["id"], subject["id"], "当前 repo", "manual")

        resolution = resolver.resolve_for_query(
            owner["id"],
            "当前 repo 怎么跑测试",
        )

        assert resolution.memory_subject_id == subject["id"]
        assert resolution.subject_key == "hermes-agent"

    def test_resolve_detects_project_from_query(self, conn, init_schema, owner, resolver):
        """Query text is analyzed for subject type."""
        resolution = resolver.resolve_for_query(
            owner["id"],
            "这个 repo 怎么跑测试",
        )

        assert resolution.subject_kind == "project"

    def test_resolve_with_explicit_subject(self, conn, init_schema, owner, resolver, subject_repo):
        """Explicit subject name provided."""
        subject_repo.get_or_create(owner["id"], "project", "hermes-agent", "Hermes Agent")

        resolution = resolver.resolve_for_query(
            owner["id"],
            "hermes-agent 相关",
            explicit_subject_type="project",
            explicit_subject_name="hermes-agent",
        )

        assert resolution.subject_key == "hermes-agent"
        assert resolution.memory_subject_id is not None


class TestGetOrCreateSubject:
    """Test get_or_create_subject method."""

    def test_get_or_create_new_subject(self, conn, init_schema, owner, resolver, subject_repo):
        """Create new subject when not exists."""
        subject, created = resolver.get_or_create_subject(
            owner["id"],
            "project",
            "new-project",
            "New Project",
        )

        assert created is True
        assert subject["subject_key"] == "new-project"

        # Verify it exists
        found = subject_repo.find_by_key(owner["id"], "project", "new-project")
        assert found is not None

    def test_get_or_create_existing_subject(self, conn, init_schema, owner, resolver, subject_repo):
        """Return existing subject without creating."""
        # Pre-create
        subject_repo.get_or_create(owner["id"], "project", "hermes-agent", "Hermes Agent")

        subject, created = resolver.get_or_create_subject(
            owner["id"],
            "project",
            "hermes-agent",
            "Hermes Agent",
        )

        assert created is False
        assert subject["subject_key"] == "hermes-agent"


class TestAddAlias:
    """Test add_alias method."""

    def test_add_alias_to_subject(self, conn, init_schema, owner, resolver, subject_repo, alias_repo):
        """Add alias to existing subject."""
        subject = subject_repo.get_or_create(
            owner["id"], "project", "hermes-agent", "Hermes Agent"
        )

        alias = resolver.add_alias(
            owner["id"],
            subject["id"],
            "当前 repo",
            "inferred",
        )

        assert alias["alias"] == "当前 repo"
        assert alias["memory_subject_id"] == subject["id"]

        # Verify it resolves
        resolved = alias_repo.resolve(owner["id"], "当前 repo")
        assert len(resolved) == 1
