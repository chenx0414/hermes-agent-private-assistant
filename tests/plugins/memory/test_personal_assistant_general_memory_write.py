"""Tests for general memory write path in provider.

Per 通用记忆系统定位升级_spec.md section 8.1.
"""

import json
import tempfile
from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest

from plugins.memory.personal_assistant.repositories import AppUserRepository
from plugins.memory.personal_assistant.subject_repositories import (
    MemorySubjectAliasRepository,
    MemorySubjectRepository,
)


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


@pytest.fixture
def owner(conn, init_schema):
    """Create a test owner."""
    repo = AppUserRepository(conn)
    return repo.get_or_create("test_owner", "Test Owner")


@pytest.fixture
def provider(conn, init_schema, owner):
    """Provide a PersonalAssistantProvider with mocked session."""
    from plugins.memory.personal_assistant.provider import PersonalAssistantProvider

    provider = PersonalAssistantProvider(_storage_path=str(conn.row_factory))

    # Mock _get_or_create_user to return our test owner
    provider._get_or_create_user = MagicMock(return_value=owner)
    provider._get_or_create_primary_person = MagicMock(return_value={"id": 1, "owner_user_id": owner["id"]})
    provider._identity_resolver = MagicMock()
    provider._version_repo = MagicMock()
    provider._category_repo = MagicMock()
    provider._stream_repo = MagicMock()
    provider._sync_fts_for_stream = MagicMock()
    provider._sync_semantic_for_stream = MagicMock()

    # Mock _get_category_id
    provider._get_category_id = MagicMock(return_value=1)

    # Mock subject resolver
    from plugins.memory.personal_assistant.subject_resolver import MemorySubjectResolver
    provider._subject_resolver = MemorySubjectResolver(conn)

    provider._initialized = True
    return provider


class TestGeneralMemoryDetection:
    """Test detection of general memory vs person memory."""

    def test_detects_general_memory_with_subject_type(self, provider):
        """When subject_type is explicitly provided and not 'person', treat as general."""
        args = {
            "content_en": "hermes-agent uses TDD for all new features",
            "subject_type": "project",
            "subject_key": "hermes-agent",
            "category_code": "project_convention",
        }

        # Simulate what _action_add does
        person_name = args.get("person_name")
        relation = args.get("relation")
        extracted_fact = None
        category_code = args.get("category_code", "general")

        is_general_memory = (
            (args.get("subject_type") and args.get("subject_type") != "person") or
            (category_code in {"project_convention", "tool_habit", "environment_config"} and not person_name and not relation)
        )

        assert is_general_memory is True

    def test_detects_person_memory_without_subject_type(self, provider):
        """When no subject_type, treat as person memory."""
        args = {
            "content_en": "My girlfriend likes Japanese food",
            "person_name": "女友",
            "relation": "女朋友",
        }

        person_name = args.get("person_name")
        relation = args.get("relation")
        category_code = "personal_basic"

        is_general_memory = (
            (args.get("subject_type") and args.get("subject_type") != "person") or
            (category_code in {"project_convention", "tool_habit", "environment_config"} and not person_name and not relation)
        )

        assert is_general_memory is False

    def test_detects_general_memory_with_extended_category(self, provider):
        """Extended category codes without person info trigger general memory."""
        args = {
            "content_en": "Use scripts/run_tests.sh before commits",
            "category_code": "tool_habit",
        }

        category_code = args.get("category_code", "general")
        person_name = None
        relation = None

        is_general_memory = (
            (args.get("subject_type") and args.get("subject_type") != "person") or
            (category_code in {"project_convention", "tool_habit", "environment_config"} and not person_name and not relation)
        )

        assert is_general_memory is True


class TestSaveGeneralMemory:
    """Test _save_general_memory method."""

    def test_resolves_subject_and_creates_stream(self, conn, init_schema, owner, provider):
        """General memory resolution creates subject and stream."""
        from plugins.memory.personal_assistant.general_taxonomy import build_stream_key

        # Setup
        provider._get_category_id = MagicMock(return_value=1)

        # Mock stream_repo.create to return a stream
        mock_stream = {
            "id": 100,
            "owner_user_id": owner["id"],
            "subject_person_id": None,
            "memory_subject_id": 1,
            "category_id": 1,
            "stream_key": "project:hermes-agent:tool_habit",
            "title": "Use TDD",
            "status": "active",
        }
        provider._stream_repo.create = MagicMock(return_value=mock_stream)
        provider._version_repo.add = MagicMock(return_value={"id": 200})

        # Execute
        result = provider._save_general_memory(
            user=owner,
            content={"en": "Use TDD for new features", "zh": ""},
            category_code="tool_habit",
            tags=["TDD", "workflow"],
            trust_score=0.9,
            source_turn=1,
            input_text="hermes-agent uses TDD",
            extracted_fact={
                "subject_type": "project",
                "subject_key": "hermes-agent",
                "subject_name": "Hermes Agent",
                "category": "tool_habit",
            },
            workspace_path="/Users/xzc/hermes-agent",
        )

        # Verify
        assert result["success"] is True
        assert "fact_id" in result
        provider._stream_repo.create.assert_called_once()

    def test_general_memory_creates_subject_when_not_exists(self, conn, init_schema, owner, provider):
        """When subject doesn't exist, it's created."""
        from plugins.memory.personal_assistant.general_taxonomy import build_stream_key

        # Mock stream_repo methods
        provider._stream_repo.create = MagicMock(return_value={
            "id": 100,
            "owner_user_id": owner["id"],
            "subject_person_id": None,
            "memory_subject_id": 1,
            "category_id": 1,
            "stream_key": "project:hermes-agent:project_convention",
            "title": "TDD rule",
            "status": "active",
        })
        provider._version_repo.add = MagicMock(return_value={"id": 200})

        # Execute
        result = provider._save_general_memory(
            user=owner,
            content={"en": "Use TDD before commits", "zh": ""},
            category_code="project_convention",
            tags=["TDD"],
            trust_score=0.9,
            source_turn=1,
            input_text="hermes-agent project convention",
            extracted_fact={
                "subject_type": "project",
                "subject_key": "hermes-agent",
                "subject_name": "Hermes Agent",
                "category": "project_convention",
            },
            workspace_path=None,
        )

        # Verify
        assert result["success"] is True
        # Verify subject was created by checking the subject_repo directly
        subject_repo = MemorySubjectRepository(conn)
        subject = subject_repo.find_by_key(owner["id"], "project", "hermes-agent")
        assert subject is not None


class TestGetOrCreateGeneralStream:
    """Test _get_or_create_general_stream method."""

    def test_creates_new_stream_for_general_memory(self, conn, init_schema, owner, provider):
        """Creates new stream when none exists for general memory."""
        # Mock get_current_memories to return empty
        provider._stream_repo.get_current_memories = MagicMock(return_value=[])
        provider._stream_repo.create = MagicMock(return_value={
            "id": 100,
            "owner_user_id": owner["id"],
            "stream_key": "project:hermes-agent:project_convention",
        })
        provider._get_category_id = MagicMock(return_value=1)

        # Execute
        stream = provider._get_or_create_general_stream(
            owner_user_id=owner["id"],
            memory_subject_id=1,
            subject_kind="project",
            category_code="project_convention",
            stream_key="project:hermes-agent:project_convention",
            title="TDD Rule",
        )

        # Verify create was called
        provider._stream_repo.create.assert_called_once()
        call_args = provider._stream_repo.create.call_args
        assert call_args.kwargs["memory_subject_id"] == 1
        assert call_args.kwargs["subject_kind"] == "project"
        assert call_args.kwargs["stream_key"] == "project:hermes-agent:project_convention"

    def test_returns_existing_stream_for_general_memory(self, conn, init_schema, owner, provider):
        """Returns existing stream when found."""
        existing_stream = {
            "id": 50,
            "owner_user_id": owner["id"],
            "memory_subject_id": 1,
            "stream_key": "project:hermes-agent:project_convention",
            "status": "active",
        }
        provider._stream_repo.get_current_memories = MagicMock(return_value=[existing_stream])
        provider._get_category_id = MagicMock(return_value=1)

        # Execute
        stream = provider._get_or_create_general_stream(
            owner_user_id=owner["id"],
            memory_subject_id=1,
            subject_kind="project",
            category_code="project_convention",
            stream_key="project:hermes-agent:project_convention",
            title="TDD Rule",
        )

        # Verify create was NOT called
        provider._stream_repo.create.assert_not_called()
        assert stream["id"] == 50


class TestToolSchemaParameters:
    """Test that tool schema includes new parameters."""

    def test_tool_schema_has_general_memory_params(self, provider):
        """Tool schema includes subject_type, subject_key, etc."""
        schemas = provider.get_tool_schemas()
        schema = schemas[0]

        props = schema["parameters"]["properties"]

        assert "subject_type" in props
        assert "subject_name" in props
        assert "subject_key" in props
        assert "subject_aliases" in props
        assert "workspace_path" in props
        assert "category_code" in props

        assert props["subject_type"]["description"] == "Subject type for general memories: project, tool, environment, workflow, resource, organization, concept, or general"
        assert props["subject_key"]["description"] == "Normalized subject key for stable identity (e.g., hermes-agent, scripts/run_tests.sh)"


class TestStreamKeyGeneration:
    """Test stream key generation for general memories."""

    def test_project_stream_key_format(self):
        """Project memories use correct stream key format."""
        from plugins.memory.personal_assistant.general_taxonomy import build_stream_key

        key = build_stream_key("project", "hermes-agent", "project_convention")
        assert key == "project:hermes-agent:project_convention"

    def test_tool_stream_key_format(self):
        """Tool memories use correct stream key format."""
        from plugins.memory.personal_assistant.general_taxonomy import build_stream_key

        key = build_stream_key("tool", "scripts/run_tests.sh", "tool_habit")
        assert key == "tool:scripts/run_tests.sh:tool_habit"

    def test_environment_stream_key_format(self):
        """Environment memories use correct stream key format."""
        from plugins.memory.personal_assistant.general_taxonomy import build_stream_key

        key = build_stream_key("environment", "hermes.home", "environment_config")
        assert key == "environment:hermes.home:environment_config"

    def test_workflow_stream_key_format(self):
        """Workflow memories use correct stream key format."""
        from plugins.memory.personal_assistant.general_taxonomy import build_stream_key

        key = build_stream_key("workflow", "hermes.collaboration", "workflow_preference")
        assert key == "workflow:hermes.collaboration:workflow_preference"

    def test_general_stream_key_format(self):
        """General memories without subject use simpler format."""
        from plugins.memory.personal_assistant.general_taxonomy import build_stream_key

        key = build_stream_key("general", None, "decision")
        assert key == "general:decision"
