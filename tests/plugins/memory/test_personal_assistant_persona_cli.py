"""TDD Tests for persona CLI commands per spec Phase 7.

Tests cover:
1. register_cli works with real ArgumentParser
2. CLI persona list/get/set/style/preview arguments
"""

from __future__ import annotations

import argparse

import pytest


class TestPersonaCLI:
    """Tests for persona CLI commands."""

    def test_register_cli_persona_subcommands(self):
        """register_cli should add persona subcommands."""
        from plugins.memory.personal_assistant.cli import register_cli

        parser = argparse.ArgumentParser(prog="test")
        sub = parser.add_subparsers(dest="command")
        personal_assistant_sub = sub.add_parser("personal_assistant")
        personal_assistant_sub.add_argument("--locale", "-l", default="en")

        register_cli(personal_assistant_sub)

        test_args = personal_assistant_sub.parse_args(["persona", "list"])
        assert hasattr(test_args, "persona_command")

    def test_cli_persona_list_args(self):
        from plugins.memory.personal_assistant.cli import register_cli

        parser = argparse.ArgumentParser(prog="test")
        sub = parser.add_subparsers(dest="command")
        personal_assistant_sub = sub.add_parser("personal_assistant")
        personal_assistant_sub.add_argument("--locale", "-l", default="en")
        register_cli(personal_assistant_sub)

        test_args = personal_assistant_sub.parse_args(["persona", "list"])
        assert test_args.persona_command == "list"

    def test_cli_persona_get_args(self):
        from plugins.memory.personal_assistant.cli import register_cli

        parser = argparse.ArgumentParser(prog="test")
        sub = parser.add_subparsers(dest="command")
        personal_assistant_sub = sub.add_parser("personal_assistant")
        personal_assistant_sub.add_argument("--locale", "-l", default="en")
        register_cli(personal_assistant_sub)

        test_args = personal_assistant_sub.parse_args(["persona", "get", "intern"])
        assert test_args.persona_command == "get"
        assert test_args.persona_key == "intern"

    def test_cli_persona_set_default_args(self):
        from plugins.memory.personal_assistant.cli import register_cli

        parser = argparse.ArgumentParser(prog="test")
        sub = parser.add_subparsers(dest="command")
        personal_assistant_sub = sub.add_parser("personal_assistant")
        personal_assistant_sub.add_argument("--locale", "-l", default="en")
        register_cli(personal_assistant_sub)

        test_args = personal_assistant_sub.parse_args(["persona", "set", "intern", "--default"])
        assert test_args.persona_command == "set"
        assert test_args.persona_key == "intern"
        assert test_args.default is True

    def test_cli_persona_set_session_args(self):
        from plugins.memory.personal_assistant.cli import register_cli

        parser = argparse.ArgumentParser(prog="test")
        sub = parser.add_subparsers(dest="command")
        personal_assistant_sub = sub.add_parser("personal_assistant")
        personal_assistant_sub.add_argument("--locale", "-l", default="en")
        register_cli(personal_assistant_sub)

        test_args = personal_assistant_sub.parse_args(
            ["persona", "set", "life_manager", "--session", "sess-1"]
        )
        assert test_args.persona_command == "set"
        assert test_args.persona_key == "life_manager"
        assert test_args.session == "sess-1"

    def test_cli_persona_style_args(self):
        from plugins.memory.personal_assistant.cli import register_cli

        parser = argparse.ArgumentParser(prog="test")
        sub = parser.add_subparsers(dest="command")
        personal_assistant_sub = sub.add_parser("personal_assistant")
        personal_assistant_sub.add_argument("--locale", "-l", default="en")
        register_cli(personal_assistant_sub)

        test_args = personal_assistant_sub.parse_args(
            ["persona", "style", "ai_companion", "--user-address", "阿策", "--tone", "温柔、俏皮"]
        )
        assert test_args.persona_command == "style"
        assert test_args.persona_key == "ai_companion"
        assert test_args.user_address == "阿策"
        assert test_args.tone == "温柔、俏皮"

    def test_cli_persona_preview_args(self):
        from plugins.memory.personal_assistant.cli import register_cli

        parser = argparse.ArgumentParser(prog="test")
        sub = parser.add_subparsers(dest="command")
        personal_assistant_sub = sub.add_parser("personal_assistant")
        personal_assistant_sub.add_argument("--locale", "-l", default="en")
        register_cli(personal_assistant_sub)

        test_args = personal_assistant_sub.parse_args(["persona", "preview", "intern", "--limit", "5"])
        assert test_args.persona_command == "preview"
        assert test_args.persona_key == "intern"
        assert test_args.limit == 5
