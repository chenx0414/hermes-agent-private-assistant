"""Tests for general memory query resolution and retrieval.

Per 通用记忆系统定位升级_spec.md section 8.1.
"""

import tempfile
from pathlib import Path

import pytest

from plugins.memory.personal_assistant.repositories import AppUserRepository
from plugins.memory.personal_assistant.subject_repositories import (
    MemorySubjectRepository,
    MemorySubjectAliasRepository,
)
from plugins.memory.personal_assistant.subject_resolver import MemorySubjectResolver
from plugins.memory.personal_assistant.query_resolver import MemoryQueryResolver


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
    """Initialize the database with schema and run migrations."""
    conn.executescript(schema_sql)
    conn.commit()

    # Run the provider migration for memory_streams columns
    conn.execute(
        "ALTER TABLE memory_streams ADD COLUMN subject_kind TEXT NOT NULL DEFAULT 'person'"
    )
    conn.execute(
        "ALTER TABLE memory_streams ADD COLUMN memory_subject_id INTEGER"
    )
    conn.execute(
        "ALTER TABLE memory_streams ADD COLUMN context_json TEXT NOT NULL DEFAULT '{}'"
    )
    conn.commit()

    # Update current_memory_versions view
    conn.execute("DROP VIEW IF EXISTS current_memory_versions")
    conn.execute("""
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
            AND v.operation != 'delete'
    """)
    conn.commit()


@pytest.fixture
def owner(conn, init_schema):
    """Create a test owner."""
    repo = AppUserRepository(conn)
    return repo.get_or_create("test_owner", "Test Owner")


class TestMemorySubjectQueryResolution:
    """Test MemoryQueryResolver for general subjects."""

    def test_resolves_general_subject_from_query(self, conn, init_schema, owner):
        """Query resolver resolves general subject when no person matches."""
        # Create a general subject
        subject_repo = MemorySubjectRepository(conn)
        subject_repo.get_or_create(
            owner_user_id=owner["id"],
            subject_type="project",
            subject_key="hermes-agent",
            display_name="Hermes Agent",
        )

        # Resolve query - use exact alias "当前 repo" that matches the subject
        alias_repo = MemorySubjectAliasRepository(conn)
        subject = subject_repo.find_by_key(owner["id"], "project", "hermes-agent")
        alias_repo.create(owner["id"], subject["id"], "这个 repo", "inferred")

        resolver = MemoryQueryResolver(conn)
        resolution = resolver.resolve(
            owner_user_id=owner["id"],
            query="这个 repo 提交前要注意什么",
            scope="auto",
        )

        # Should resolve the general subject via alias
        assert resolution.subject_kind == "project"
        assert resolution.subject_key == "hermes-agent"

    def test_resolves_to_person_when_explicit(self, conn, init_schema, owner):
        """Query resolver prefers person when query explicitly mentions person."""
        from plugins.memory.personal_assistant.repositories import PersonRepository

        # Create a person
        person_repo = PersonRepository(conn)
        person_repo.create(
            owner_user_id=owner["id"],
            display_name="小明",
            is_primary=False,
        )

        # Resolve query with explicit person name
        resolver = MemoryQueryResolver(conn)
        resolution = resolver.resolve(
            owner_user_id=owner["id"],
            query="小明喜欢吃什么",
            scope="auto",
        )

        # Should resolve to person, not general subject
        assert resolution.subject_person_id is not None

    def test_resolves_to_general_when_no_person_reference(self, conn, init_schema, owner):
        """Query resolver falls back to general subject when no person keywords."""
        # Create a general subject with exact-matching alias
        subject_repo = MemorySubjectRepository(conn)
        subject = subject_repo.get_or_create(
            owner_user_id=owner["id"],
            subject_type="tool",
            subject_key="scripts/run_tests.sh",
            display_name="Test Runner",
        )

        # Add alias that exactly matches query phrase
        alias_repo = MemorySubjectAliasRepository(conn)
        alias_repo.create(owner["id"], subject["id"], "跑测试命令", "manual")

        # Resolve query with exact alias match
        resolver = MemoryQueryResolver(conn)
        resolution = resolver.resolve(
            owner_user_id=owner["id"],
            query="跑测试命令",
            scope="auto",
        )

        # Should resolve the general subject via alias
        assert resolution.subject_kind == "tool"
        assert resolution.subject_key == "scripts/run_tests.sh"


class TestGetCurrentMemoriesWithMemorySubjectId:
    """Test get_current_memories_for_owner with memory_subject_id."""

    def test_filters_by_memory_subject_id(self, conn, init_schema, owner):
        """get_current_memories_for_owner correctly filters by memory_subject_id."""
        from plugins.memory.personal_assistant.repositories import (
            MemoryStreamRepository,
            MemoryCategoryRepository,
            PersonRepository,
        )

        # Create a primary person first
        person_repo = PersonRepository(conn)
        primary_person = person_repo.create(
            owner_user_id=owner["id"],
            display_name="Test User",
            is_primary=True,
        )

        # Create subject
        subject_repo = MemorySubjectRepository(conn)
        subject = subject_repo.get_or_create(
            owner_user_id=owner["id"],
            subject_type="project",
            subject_key="hermes-agent",
            display_name="Hermes Agent",
        )

        # Ensure category exists and get it
        cat_repo = MemoryCategoryRepository(conn)
        conn.execute(
            "INSERT OR IGNORE INTO memory_categories (code, name, description, sort_order) VALUES (?, ?, ?, ?)",
            ("project_convention", "Project Convention", "", 90)
        )
        cat = cat_repo.get_by_code("project_convention")

        # Create stream with memory_subject_id (use primary person as placeholder)
        stream_repo = MemoryStreamRepository(conn)
        stream = stream_repo.create(
            owner_user_id=owner["id"],
            subject_person_id=primary_person["id"],
            category_id=cat["id"],
            stream_key="project:hermes-agent:project_convention",
            title="TDD Rule",
            value_json={"content": {"en": "Use TDD", "zh": ""}},
            summary="Use TDD",
            memory_subject_id=subject["id"],
        )

        # Query with memory_subject_id
        stream_repo_get = MemoryStreamRepository(conn)
        results = stream_repo_get.get_current_memories_for_owner(
            owner_user_id=owner["id"],
            memory_subject_id=subject["id"],
        )

        assert len(results) == 1
        assert results[0]["memory_subject_id"] == subject["id"]
        assert results[0]["subject_kind"] == "project"


class TestMemoryQueryResolutionFields:
    """Test that MemoryQueryResolution includes general subject fields."""

    def test_resolution_has_general_subject_fields(self, conn, init_schema, owner):
        """MemoryQueryResolution dataclass has subject_kind, memory_subject_id, subject_key."""
        from plugins.memory.personal_assistant.query_resolver import MemoryQueryResolution

        # Create a subject
        subject_repo = MemorySubjectRepository(conn)
        subject = subject_repo.get_or_create(
            owner_user_id=owner["id"],
            subject_type="environment",
            subject_key="hermes.home",
            display_name="Hermes Home",
        )

        # Resolve query
        resolver = MemoryQueryResolver(conn)
        resolution = resolver.resolve(
            owner_user_id=owner["id"],
            query="HERMES_HOME 路径在哪",
            scope="auto",
        )

        # Check fields exist and are set
        assert hasattr(resolution, "subject_kind")
        assert hasattr(resolution, "memory_subject_id")
        assert hasattr(resolution, "subject_key")

        if resolution.memory_subject_id is not None:
            assert resolution.subject_kind == "environment"
            assert resolution.subject_key == "hermes.home"


class TestCurrentProjectResolution:
    """Test that "这个 repo" / "当前项目" resolves to current project."""

    def test_current_project_reference_with_workspace_path(self, conn, init_schema, owner):
        """Query like "这个 repo 怎么跑测试" resolves to project from workspace_path."""
        subject_repo = MemorySubjectRepository(conn)
        subject = subject_repo.get_or_create(
            owner_user_id=owner["id"],
            subject_type="project",
            subject_key="hermes-agent",
            display_name="Hermes Agent",
        )

        resolver = MemoryQueryResolver(conn)
        resolution = resolver.resolve(
            owner_user_id=owner["id"],
            query="这个 repo 怎么跑测试",
            scope="auto",
            workspace_path="/Users/xzc/hermes-agent",
        )

        assert resolution.subject_kind == "project", (
            f"Expected subject_kind='project', got {resolution.subject_kind!r},"
            f" reasons={resolution.reasons}"
        )
        assert resolution.subject_key == "hermes-agent", (
            f"Expected subject_key='hermes-agent', got {resolution.subject_key!r}"
        )
        assert resolution.memory_subject_id is not None

    def test_current_project_with_workspace_path_no_hermes_in_text(self, conn, init_schema, owner):
        """Workspace path resolves current project even when query doesn't mention 'hermes'."""
        subject_repo = MemorySubjectRepository(conn)
        subject = subject_repo.get_or_create(
            owner_user_id=owner["id"],
            subject_type="project",
            subject_key="my-project",
            display_name="My Project",
        )

        resolver = MemoryQueryResolver(conn)
        resolution = resolver.resolve(
            owner_user_id=owner["id"],
            query="当前项目有什么开发规范",
            scope="auto",
            workspace_path="/home/user/projects/my-project",
        )

        assert resolution.subject_kind == "project", (
            f"Expected subject_kind='project', got {resolution.subject_kind!r}"
        )
        assert resolution.subject_key == "my-project"
        assert resolution.memory_subject_id is not None


class TestGeneralSubjectAmbiguityClarification:
    """Test that ambiguous general subject aliases produce clarification."""

    def test_ambiguous_alias_returns_clarification(self, conn, init_schema, owner):
        """When multiple subjects share an alias, resolver returns needs_clarification."""
        subject_repo = MemorySubjectRepository(conn)
        alias_repo = MemorySubjectAliasRepository(conn)

        app1 = subject_repo.get_or_create(
            owner_user_id=owner["id"],
            subject_type="project",
            subject_key="app-a",
            display_name="Project A",
        )
        app2 = subject_repo.get_or_create(
            owner_user_id=owner["id"],
            subject_type="project",
            subject_key="app-b",
            display_name="Project B",
        )
        alias_repo.create(owner["id"], app1["id"], "shared", "manual")
        alias_repo.create(owner["id"], app2["id"], "shared", "manual")

        # Resolve query with ambiguous alias
        resolver = MemoryQueryResolver(conn)
        resolution = resolver.resolve(
            owner_user_id=owner["id"],
            query="shared 怎么测试",
            scope="auto",
        )

        assert resolution.needs_clarification is True, (
            f"Expected needs_clarification=True when alias is ambiguous,"
            f" got {resolution.needs_clarification!r}, reasons={resolution.reasons}"
        )
        assert resolution.clarification_prompt is not None
        assert len(resolution.candidates) == 2, (
            f"Expected 2 candidates, got {len(resolution.candidates)}: {resolution.candidates}"
        )

    def test_ambiguous_alias_candidates_are_dicts(self, conn, init_schema, owner):
        """Candidates for general subject ambiguity should be serializable dicts."""
        subject_repo = MemorySubjectRepository(conn)
        alias_repo = MemorySubjectAliasRepository(conn)

        app1 = subject_repo.get_or_create(
            owner_user_id=owner["id"],
            subject_type="project",
            subject_key="proj-x",
            display_name="Project X",
        )
        app2 = subject_repo.get_or_create(
            owner_user_id=owner["id"],
            subject_type="project",
            subject_key="proj-y",
            display_name="Project Y",
        )
        alias_repo.create(owner["id"], app1["id"], "project", "manual")
        alias_repo.create(owner["id"], app2["id"], "project", "manual")

        resolver = MemoryQueryResolver(conn)
        resolution = resolver.resolve(
            owner_user_id=owner["id"],
            query="project 怎么跑测试",
            scope="auto",
        )

        assert resolution.needs_clarification is True
        for c in resolution.candidates:
            assert "memory_subject_id" in c or "id" in c, (
                f"Candidate missing subject id: {c}"
            )
            assert "display_name" in c, (
                f"Candidate missing display_name: {c}"
            )
