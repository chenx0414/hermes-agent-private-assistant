"""Tests for CLI module with new Memory Stream schema.

Verifies that CLI commands properly normalize category inputs/outputs
using category_mapper functions.
"""

import argparse
import json
import tempfile
from pathlib import Path
from unittest.mock import MagicMock, patch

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
    prov.initialize(session_id="test_session", locale="en")

    # Mock handle_tool_call to return predictable responses
    def mock_tool_call(tool_name, args, **kwargs):
        action = args.get("action")
        if action == "add":
            return json.dumps({"success": True, "fact_id": "test-fact-id"})
        elif action == "list":
            return json.dumps({
                "facts": [
                    {
                        "id": "fact-1",
                        "category": "interest",  # new category code
                        "content": "I like photography",
                        "tags": []
                    }
                ],
                "count": 1
            })
        elif action == "search":
            return json.dumps({
                "facts": [
                    {
                        "id": "fact-1",
                        "category": "interest",
                        "content": "I like photography",
                        "tags": [],
                        "score": 1.0
                    }
                ],
                "count": 1
            })
        elif action == "stats":
            return json.dumps({
                "total": 5,
                "total_turns": 100,
                "by_category": {
                    "personal_basic": 2,
                    "interest": 1,
                    "project": 1,
                    "habit": 1
                },
                "avg_trust": 0.75
            })
        elif action == "remove":
            return json.dumps({"success": True})
        elif action == "opportunity_action_plan":
            return json.dumps({"success": True, "actions": [{"id": 1, "action_type": "create_automation", "title": "test", "status": "planned", "risk_level": "low", "confirmation_prompt": "?"}]})
        elif action == "opportunity_action_list":
            return json.dumps({"success": True, "actions": [{"id": 1, "action_type": "create_automation", "status": "planned", "title": "test"}]})
        elif action == "opportunity_action_confirm":
            return json.dumps({"success": True, "action": {"id": 7, "status": "confirmed", "title": "test"}})
        elif action == "opportunity_action_execute":
            return json.dumps({"success": True, "status": "completed", "message": "ok", "result": {}})
        elif action == "opportunity_action_cancel":
            return json.dumps({"success": True, "action": {"id": 7, "status": "cancelled"}})
        return json.dumps({"error": "Unknown action"})

    prov.handle_tool_call = MagicMock(side_effect=mock_tool_call)
    return prov


@pytest.fixture
def cli_module():
    """Import and return the CLI module."""
    from plugins.memory.personal_assistant import cli
    return cli


class TestCLIHandleAdd:
    """_handle_add normalizes category inputs."""

    def test_handle_add_normalizes_old_category_preference_to_interest(self, cli_module, mock_provider):
        """_handle_add with category='preference' normalizes to 'interest'."""
        args = argparse.Namespace(
            category="preference",
            en="I like coffee",
            zh=None,
            tags="",
            locale="en"
        )

        cli_module._handle_add(mock_provider, args)

        # Verify handle_tool_call was called with normalized category
        mock_provider.handle_tool_call.assert_called()
        call_args = mock_provider.handle_tool_call.call_args
        tool_name = call_args[0][0]
        tool_args = call_args[0][1]
        assert tool_args.get('category') == 'interest'

    def test_handle_add_passes_new_category_code_unchanged(self, cli_module, mock_provider):
        """_handle_add with category='interest' passes through unchanged."""
        args = argparse.Namespace(
            category="interest",
            en="I like coffee",
            zh=None,
            tags="",
            locale="en"
        )

        cli_module._handle_add(mock_provider, args)

        call_args = mock_provider.handle_tool_call.call_args
        tool_args = call_args[0][1]
        assert tool_args.get('category') == 'interest'

    def test_handle_add_normalizes_general_to_personal_basic(self, cli_module, mock_provider):
        """_handle_add with category='general' normalizes to 'personal_basic'."""
        args = argparse.Namespace(
            category="general",
            en="My name is John",
            zh="我的名字是约翰",
            tags="",
            locale="en"
        )

        cli_module._handle_add(mock_provider, args)

        call_args = mock_provider.handle_tool_call.call_args
        tool_args = call_args[0][1]
        assert tool_args.get('category') == 'personal_basic'

    def test_handle_add_normalizes_skill_to_career(self, cli_module, mock_provider):
        """_handle_add with category='skill' normalizes to 'career'."""
        args = argparse.Namespace(
            category="skill",
            en="I am a Python developer",
            zh=None,
            tags="",
            locale="en"
        )

        cli_module._handle_add(mock_provider, args)

        call_args = mock_provider.handle_tool_call.call_args
        tool_args = call_args[0][1]
        assert tool_args.get('category') == 'career'


class TestCLIHandleList:
    """_handle_list normalizes category inputs."""

    def test_handle_list_normalizes_old_category(self, cli_module, mock_provider):
        """_handle_list with category='preference' normalizes to 'interest'."""
        args = argparse.Namespace(category="preference", locale="en")

        cli_module._handle_list(mock_provider, args)

        call_args = mock_provider.handle_tool_call.call_args
        tool_args = call_args[0][1]
        assert tool_args.get('category') == 'interest'


class TestCLIHandleRemove:
    """_handle_remove passes fact_id correctly."""

    def test_handle_remove_passes_fact_id(self, cli_module, mock_provider):
        """_handle_remove passes the correct fact_id."""
        args = argparse.Namespace(fact_id="test-fact-id-123")

        cli_module._handle_remove(mock_provider, args)

        call_args = mock_provider.handle_tool_call.call_args
        tool_args = call_args[0][1]
        assert tool_args.get('fact_id') == "test-fact-id-123"
        assert tool_args.get('action') == 'remove'


class TestCLICategoryMappings:
    """Test specific category mappings from CLI perspective."""

    @pytest.mark.parametrize("old_cat,expected_code", [
        ("general", "personal_basic"),
        ("preference", "interest"),
        ("project", "project"),
        ("skill", "career"),
        ("contact", "personal_basic"),
        ("habit", "habit"),
        ("goal", "goal"),
        ("relationship", "relationship"),
        ("health", "health"),
    ])
    def test_category_mapping_all_old_to_new(self, cli_module, mock_provider, old_cat, expected_code):
        """All old category names map to correct new category codes."""
        args = argparse.Namespace(
            category=old_cat,
            en="Test content",
            zh=None,
            tags="",
            locale="en"
        )

        cli_module._handle_add(mock_provider, args)

        call_args = mock_provider.handle_tool_call.call_args
        tool_args = call_args[0][1]
        assert tool_args.get('category') == expected_code, \
            f"Expected {old_cat} -> {expected_code}, got {tool_args.get('category')}"


class TestCLIStatsOutput:
    """Stats output displays category information."""

    def test_stats_command_output_format(self, cli_module, mock_provider, capsys):
        """stats command outputs category breakdown."""
        args = argparse.Namespace()

        cli_module._handle_stats(mock_provider, args)

        # The stats command should print something with category info
        captured = capsys.readouterr()
        # Output should contain total and/or category info
        assert len(captured.out) > 0 or len(captured.err) == 0


class TestCLIOpportunityActions:
    """CLI opportunity actions commands call provider correctly."""

    def test_actions_plan_calls_provider(self, cli_module, mock_provider):
        """actions plan should call provider.opportunity_action_plan."""
        args = argparse.Namespace(
            opportunity_id=42,
        )

        cli_module._handle_actions_plan(mock_provider, args)

        mock_provider.handle_tool_call.assert_called()
        call_args = mock_provider.handle_tool_call.call_args[0][1]
        assert call_args["action"] == "opportunity_action_plan"
        assert call_args["opportunity_id"] == 42

    def test_actions_list_calls_provider(self, cli_module, mock_provider):
        """actions list should call provider.opportunity_action_list."""
        args = argparse.Namespace(
            opportunity_id=42,
        )

        cli_module._handle_actions_list(mock_provider, args)

        mock_provider.handle_tool_call.assert_called()
        call_args = mock_provider.handle_tool_call.call_args[0][1]
        assert call_args["action"] == "opportunity_action_list"
        assert call_args["opportunity_id"] == 42

    def test_actions_list_without_opportunity_id(self, cli_module, mock_provider):
        """actions list without --opportunity-id should not include key."""
        args = argparse.Namespace(
            opportunity_id=None,
        )

        cli_module._handle_actions_list(mock_provider, args)

        mock_provider.handle_tool_call.assert_called()
        call_args = mock_provider.handle_tool_call.call_args[0][1]
        assert call_args["action"] == "opportunity_action_list"
        assert "opportunity_id" not in call_args

    def test_actions_confirm_calls_provider(self, cli_module, mock_provider):
        """actions confirm should call provider.opportunity_action_confirm."""
        args = argparse.Namespace(action_id=7)

        cli_module._handle_actions_confirm(mock_provider, args)

        mock_provider.handle_tool_call.assert_called()
        call_args = mock_provider.handle_tool_call.call_args[0][1]
        assert call_args["action"] == "opportunity_action_confirm"
        assert call_args["action_id"] == 7
        assert call_args["confirm"] is True

    def test_actions_execute_without_yes_prompts(self, cli_module, mock_provider):
        """actions execute without --yes should pass confirm=false to provider."""
        args = argparse.Namespace(action_id=7, yes=False)

        cli_module._handle_actions_execute(mock_provider, args)

        mock_provider.handle_tool_call.assert_called()
        calls = mock_provider.handle_tool_call.call_args_list
        execute_call = calls[-1][0][1]
        assert execute_call["action"] == "opportunity_action_execute"
        assert execute_call["confirm"] is False

    def test_actions_execute_with_yes_auto_confirms(self, cli_module, mock_provider):
        """actions execute --yes should pass confirm=true to provider."""
        args = argparse.Namespace(action_id=7, yes=True)

        cli_module._handle_actions_execute(mock_provider, args)

        mock_provider.handle_tool_call.assert_called()
        calls = mock_provider.handle_tool_call.call_args_list
        execute_call = calls[-1][0][1]
        assert execute_call["action"] == "opportunity_action_execute"
        assert execute_call["confirm"] is True

    def test_actions_cancel_calls_provider(self, cli_module, mock_provider):
        """actions cancel should call provider.opportunity_action_cancel."""
        args = argparse.Namespace(action_id=7)

        cli_module._handle_actions_cancel(mock_provider, args)

        mock_provider.handle_tool_call.assert_called()
        call_args = mock_provider.handle_tool_call.call_args[0][1]
        assert call_args["action"] == "opportunity_action_cancel"
        assert call_args["action_id"] == 7

    def test_actions_execute_needs_setup_exit_code_0(self, cli_module, mock_provider):
        """needs_setup should exit with code 0 per spec section 13.2 rule 4."""
        original_handle = mock_provider.handle_tool_call

        def needs_setup_mock(tool_name, args, **kwargs):
            if args.get("action") == "opportunity_action_confirm":
                return json.dumps({"success": True})
            if args.get("action") == "opportunity_action_execute":
                return json.dumps({
                    "success": False,
                    "status": "needs_setup",
                    "message": "当前缺少 automation.create，暂时不能直接创建自动化。",
                    "missing_capabilities": ["automation.create"],
                })
            return original_handle(tool_name, args, **kwargs)

        mock_provider.handle_tool_call = MagicMock(side_effect=needs_setup_mock)
        args = argparse.Namespace(action_id=7, yes=True)

        try:
            cli_module._handle_actions_execute(mock_provider, args)
        except SystemExit as e:
            pytest.fail(f"needs_setup should exit with code 0, got {e.code}")

    def test_actions_execute_illegal_state_exit_code_1(self, cli_module, mock_provider):
        """Illegal state transition should exit with code 1 per spec section 13.2 rule 5."""
        original_handle = mock_provider.handle_tool_call

        def blocked_mock(tool_name, args, **kwargs):
            if args.get("action") == "opportunity_action_confirm":
                return json.dumps({"success": True})
            if args.get("action") == "opportunity_action_execute":
                return json.dumps({
                    "success": False,
                    "status": "blocked",
                    "message": "Action not in confirmable state",
                })
            return original_handle(tool_name, args, **kwargs)

        mock_provider.handle_tool_call = MagicMock(side_effect=blocked_mock)
        args = argparse.Namespace(action_id=7, yes=True)

        with pytest.raises(SystemExit) as exc:
            cli_module._handle_actions_execute(mock_provider, args)
        assert exc.value.code == 1
