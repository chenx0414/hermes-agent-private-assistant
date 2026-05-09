"""Tests for CLI person add/list/show commands.

TDD RED phase: tests define expected CLI handler behavior.
"""

import argparse
import json
import tempfile
from pathlib import Path
from unittest.mock import MagicMock

import pytest


@pytest.fixture
def temp_storage_path():
    """Provide a temporary storage path for the provider."""
    with tempfile.TemporaryDirectory() as tmpdir:
        yield Path(tmpdir) / "test_profile.db"


@pytest.fixture
def mock_provider(temp_storage_path):
    """Provide a mock provider for CLI testing."""
    from plugins.memory.personal_assistant.provider import PersonalAssistantProvider

    prov = PersonalAssistantProvider(storage_path=str(temp_storage_path))
    prov.initialize(session_id="test_session", locale="zh")

    # Mock handle_tool_call to return predictable responses
    def mock_tool_call(tool_name, args, **kwargs):
        action = args.get("action")
        if action == "person_add":
            name = args.get("name", "")
            if name == "段勇":
                return json.dumps({
                    "success": True,
                    "action": "person_add",
                    "person": {
                        "id": "2",
                        "display_name": "段勇",
                        "is_primary": False,
                        "is_new": True,
                    },
                    "relation": {
                        "relation_type": "colleague",
                        "relation_alias": "leader",
                        "relationship_stream_id": "1",
                        "is_new": True,
                    },
                    "aliases": [
                        {"alias": "段勇", "alias_type": "display_name"},
                        {"alias": "leader", "alias_type": "relation", "relation_type": "colleague"},
                    ],
                    "basic_memory": {
                        "stream_id": "3",
                        "version_id": "4",
                        "is_new": True,
                    },
                    "warnings": [],
                })
            elif name == "Emma Chen":
                return json.dumps({
                    "success": True,
                    "action": "person_add",
                    "person": {
                        "id": "3",
                        "display_name": "Emma Chen",
                        "is_primary": False,
                        "is_new": False,
                    },
                    "relation": {
                        "relation_type": "colleague",
                        "relation_alias": "colleague",
                        "relationship_stream_id": "2",
                        "is_new": False,
                    },
                    "aliases": [
                        {"alias": "Emma Chen", "alias_type": "display_name"},
                    ],
                    "warnings": [],
                })
            return json.dumps({"success": False, "error": "unknown_name"})
        elif action == "person_list":
            return json.dumps({
                "success": True,
                "persons": [
                    {
                        "id": "2",
                        "display_name": "段勇",
                        "relation_type": "colleague",
                        "relation_aliases": ["leader"],
                        "latest_basic_summary": "工作在搜狐",
                        "memory_count": 1,
                    }
                ],
                "count": 1,
            })
        elif action == "person_show":
            name = args.get("name", "")
            if name == "段勇":
                return json.dumps({
                    "success": True,
                    "person": {
                        "id": "2",
                        "display_name": "段勇",
                        "is_primary": False,
                    },
                    "aliases": [
                        {"alias": "段勇", "alias_type": "display_name"},
                    ],
                    "relationships": [
                        {
                            "stream_id": "1",
                            "subject_person": "Owner",
                            "related_person": "段勇",
                            "relation_type": "colleague",
                            "status": "active",
                        }
                    ],
                    "memories": [
                        {
                            "stream_id": "3",
                            "version_id": "4",
                            "category": "personal_basic",
                            "content": "工作在搜狐",
                        }
                    ],
                })
            elif name == "ambiguous":
                return json.dumps({
                    "success": False,
                    "needs_clarification": True,
                    "clarification_prompt": '"ambiguous" could refer to multiple people',
                    "candidates": [
                        {"person_id": "5", "display_name": "Person A", "matched_alias": "ambiguous"},
                        {"person_id": "6", "display_name": "Person B", "matched_alias": "ambiguous"},
                    ],
                })
            return json.dumps({
                "success": True,
                "person": {
                    "id": "3",
                    "display_name": "Emma Chen",
                    "is_primary": False,
                },
                "aliases": [{"alias": "Emma Chen", "alias_type": "display_name"}],
                "relationships": [],
                "memories": [],
            })
        return json.dumps({"error": "Unknown action"})

    prov.handle_tool_call = MagicMock(side_effect=mock_tool_call)
    return prov


@pytest.fixture
def cli_module():
    """Import and return the CLI module."""
    from plugins.memory.personal_assistant import cli
    return cli


class TestCLIRegisterPersonSubcommands:
    """Tests for CLI registration of person subcommands."""

    def test_register_cli_adds_person_subcommands(self, cli_module):
        """register_cli should add person subparser with add, list, show commands."""
        import argparse

        # Create a parser that mimics hermes CLI structure
        # hermes <plugin> <command> <subcommand>
        parser = argparse.ArgumentParser()
        subparsers = parser.add_subparsers(dest="command", help="Plugin commands")

        # register_cli should add person subparser
        cli_module.register_cli(subparsers)

        # Parse 'person add' - this goes through: hermes personal_assistant person add
        # The CLI structure has: plugin_subparsers -> "person" -> add/list/show
        args = parser.parse_args(["person", "add", "--name", "test", "--relation", "friend"])
        assert args.command == "person"
        assert args.person_command == "add"
        assert args.name == "test"
        assert args.relation == "friend"

    def test_register_cli_person_add_arguments(self, cli_module):
        """person add should accept --name, --relation, --alias, --note, --json, --dry-run."""
        import argparse

        parser = argparse.ArgumentParser()
        subparsers = parser.add_subparsers(dest="command")
        cli_module.register_cli(subparsers)

        args = parser.parse_args([
            "person", "add",
            "--name", "段勇",
            "--relation", "leader",
            "--alias", "老段",
            "--alias", "Duan",
            "--note", "工作在搜狐",
            "--locale", "zh",
            "--dry-run",
        ])
        assert args.person_command == "add"
        assert args.name == "段勇"
        assert args.relation == "leader"
        assert args.alias == ["老段", "Duan"]
        assert args.note == "工作在搜狐"
        assert args.locale == "zh"
        assert args.dry_run is True

    def test_register_cli_person_list_arguments(self, cli_module):
        """person list should accept --relation, --query, --include-aliases, --limit, --json."""
        import argparse

        parser = argparse.ArgumentParser()
        subparsers = parser.add_subparsers(dest="command")
        cli_module.register_cli(subparsers)

        args = parser.parse_args([
            "person", "list",
            "--relation", "colleague",
            "--query", "Emma",
            "--include-aliases",
            "--limit", "20",
            "--locale", "zh",
        ])
        assert args.person_command == "list"
        assert args.relation == "colleague"
        assert args.query == "Emma"
        assert args.include_aliases is True
        assert args.limit == "20"
        assert args.locale == "zh"

    def test_register_cli_person_show_arguments(self, cli_module):
        """person show should accept --name or --id, --include-memories, --include-history, --json."""
        import argparse

        parser = argparse.ArgumentParser()
        subparsers = parser.add_subparsers(dest="command")
        cli_module.register_cli(subparsers)

        # With --name
        args = parser.parse_args([
            "person", "show",
            "--name", "段勇",
            "--include-memories",
            "--include-history",
            "--locale", "zh",
        ])
        assert args.person_command == "show"
        assert args.name == "段勇"
        assert args.include_memories is True
        assert args.include_history is True

        # With --id
        args2 = parser.parse_args([
            "person", "show",
            "--id", "12",
        ])
        assert args2.person_command == "show"
        assert args2.id == "12"


class TestCLIPersonAdd:
    """Tests for _handle_person_add."""

    def test_handle_person_add_calls_provider_action(self, cli_module, mock_provider):
        """_handle_person_add should call provider with person_add action."""
        args = argparse.Namespace(
            person_command="add",
            name="段勇",
            relation="leader",
            alias=[],
            note=None,
            locale="zh",
            dry_run=False,
            json=False,
        )

        cli_module._handle_person_add(mock_provider, args)

        mock_provider.handle_tool_call.assert_called_once()
        call_args = mock_provider.handle_tool_call.call_args[0]
        assert call_args[1].get("action") == "person_add"
        assert call_args[1].get("name") == "段勇"
        assert call_args[1].get("relation") == "leader"

    def test_handle_person_add_passes_aliases(self, cli_module, mock_provider):
        """_handle_person_add should pass --alias values as aliases list."""
        args = argparse.Namespace(
            person_command="add",
            name="段勇",
            relation="leader",
            alias=["老段", "Duan"],
            note="工作在搜狐",
            locale="zh",
            dry_run=False,
            json=False,
        )

        cli_module._handle_person_add(mock_provider, args)

        call_args = mock_provider.handle_tool_call.call_args[0]
        assert call_args[1].get("aliases") == ["老段", "Duan"]
        assert call_args[1].get("note") == "工作在搜狐"

    def test_handle_person_add_prints_human_summary(self, cli_module, mock_provider, capsys):
        """_handle_person_add should print human-readable summary on success."""
        args = argparse.Namespace(
            person_command="add",
            name="段勇",
            relation="leader",
            alias=[],
            note="工作在搜狐",
            locale="zh",
            dry_run=False,
            json=False,
        )

        cli_module._handle_person_add(mock_provider, args)

        captured = capsys.readouterr()
        assert "段勇" in captured.out

    def test_handle_person_add_json_prints_raw_payload(self, cli_module, mock_provider, capsys):
        """_handle_person_add with --json should print raw JSON."""
        args = argparse.Namespace(
            person_command="add",
            name="段勇",
            relation="leader",
            alias=[],
            note="工作在搜狐",
            locale="zh",
            dry_run=False,
            json=True,
        )

        cli_module._handle_person_add(mock_provider, args)

        captured = capsys.readouterr()
        output = json.loads(captured.out)
        assert output.get("success") is True
        assert output.get("action") == "person_add"


class TestCLIPersonList:
    """Tests for _handle_person_list."""

    def test_handle_person_list_calls_provider_action(self, cli_module, mock_provider):
        """_handle_person_list should call provider with person_list action."""
        args = argparse.Namespace(
            person_command="list",
            relation=None,
            query=None,
            include_aliases=False,
            limit="50",
            locale="zh",
            json=False,
        )

        cli_module._handle_person_list(mock_provider, args)

        mock_provider.handle_tool_call.assert_called_once()
        call_args = mock_provider.handle_tool_call.call_args[0]
        assert call_args[1].get("action") == "person_list"

    def test_handle_person_list_passes_filters(self, cli_module, mock_provider):
        """_handle_person_list should pass --relation, --query, --include-aliases."""
        args = argparse.Namespace(
            person_command="list",
            relation="colleague",
            query="Emma",
            include_aliases=True,
            limit="20",
            locale="zh",
            json=False,
        )

        cli_module._handle_person_list(mock_provider, args)

        call_args = mock_provider.handle_tool_call.call_args[0]
        assert call_args[1].get("relation") == "colleague"
        assert call_args[1].get("query") == "Emma"
        assert call_args[1].get("include_aliases") is True
        assert call_args[1].get("limit") == "20"


class TestCLIPersonShow:
    """Tests for _handle_person_show."""

    def test_handle_person_show_by_name(self, cli_module, mock_provider):
        """_handle_person_show with --name should pass name to provider."""
        args = argparse.Namespace(
            person_command="show",
            name="段勇",
            id=None,
            include_memories=True,
            include_history=False,
            locale="zh",
            json=False,
        )

        cli_module._handle_person_show(mock_provider, args)

        call_args = mock_provider.handle_tool_call.call_args[0]
        assert call_args[1].get("action") == "person_show"
        assert call_args[1].get("name") == "段勇"
        assert call_args[1].get("include_memories") is True

    def test_handle_person_show_by_id(self, cli_module, mock_provider):
        """_handle_person_show with --id should pass id to provider."""
        args = argparse.Namespace(
            person_command="show",
            name=None,
            id="12",
            include_memories=False,
            include_history=False,
            locale="zh",
            json=False,
        )

        cli_module._handle_person_show(mock_provider, args)

        call_args = mock_provider.handle_tool_call.call_args[0]
        assert call_args[1].get("action") == "person_show"
        assert call_args[1].get("id") == "12"

    def test_handle_person_show_prints_aliases_and_memories(self, cli_module, mock_provider, capsys):
        """_handle_person_show should print aliases and memories."""
        args = argparse.Namespace(
            person_command="show",
            name="段勇",
            id=None,
            include_memories=True,
            include_history=False,
            locale="zh",
            json=False,
        )

        cli_module._handle_person_show(mock_provider, args)

        captured = capsys.readouterr()
        output = captured.out
        assert "段勇" in output
        assert "工作在搜狐" in output

    def test_handle_person_show_json_prints_raw_payload(self, cli_module, mock_provider, capsys):
        """_handle_person_show with --json should print raw JSON."""
        args = argparse.Namespace(
            person_command="show",
            name="段勇",
            id=None,
            include_memories=True,
            include_history=False,
            locale="zh",
            json=True,
        )

        cli_module._handle_person_show(mock_provider, args)

        captured = capsys.readouterr()
        output = json.loads(captured.out)
        assert output.get("success") is True
        assert output.get("person", {}).get("display_name") == "段勇"


class TestCLIPersonDispatch:
    """Tests for CLI dispatch to person handlers."""

    def test_dispatch_person_add(self, cli_module, mock_provider, monkeypatch):
        """CLI dispatch should call _handle_person_add for 'person add'."""
        import argparse

        parser = argparse.ArgumentParser()
        subparsers = parser.add_subparsers(dest="command")
        cli_module.register_cli(subparsers)
        args = parser.parse_args(["person", "add", "--name", "test", "--relation", "friend"])

        called_handler = []

        def mock_handle_person_add(provider, a):
            called_handler.append(("person_add", a))

        monkeypatch.setattr(cli_module, "_handle_person_add", mock_handle_person_add)

        cli_module._handle_person(mock_provider, args)

        assert called_handler == [("person_add", args)]

    def test_dispatch_person_list(self, cli_module, mock_provider, monkeypatch):
        """CLI dispatch should call _handle_person_list for 'person list'."""
        import argparse

        parser = argparse.ArgumentParser()
        subparsers = parser.add_subparsers(dest="command")
        cli_module.register_cli(subparsers)
        args = parser.parse_args(["person", "list"])

        called_handler = []

        def mock_handle_person_list(provider, a):
            called_handler.append(("person_list", a))

        monkeypatch.setattr(cli_module, "_handle_person_list", mock_handle_person_list)

        cli_module._handle_person(mock_provider, args)

        assert called_handler == [("person_list", args)]

    def test_dispatch_person_show(self, cli_module, mock_provider, monkeypatch):
        """CLI dispatch should call _handle_person_show for 'person show'."""
        import argparse

        parser = argparse.ArgumentParser()
        subparsers = parser.add_subparsers(dest="command")
        cli_module.register_cli(subparsers)
        args = parser.parse_args(["person", "show", "--name", "test"])

        called_handler = []

        def mock_handle_person_show(provider, a):
            called_handler.append(("person_show", a))

        monkeypatch.setattr(cli_module, "_handle_person_show", mock_handle_person_show)

        cli_module._handle_person(mock_provider, args)

        assert called_handler == [("person_show", args)]
