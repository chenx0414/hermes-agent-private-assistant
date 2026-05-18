"""TDD Tests for persona CLI commands per spec Phase 7.

Tests cover:
1. register_cli works with real ArgumentParser
2. CLI persona list/get/set/style/preview arguments
3. Handler-level persona_set behaviour (--session vs --default)
"""

from __future__ import annotations

import argparse
import json
import tempfile
from pathlib import Path

import pytest


class TestPersonaCLI:
    """Tests for persona CLI commands."""

    # -- argparse-only tests --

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

    # -- Handler-level tests (lock in real persona_set behaviour) --

    def _make_provider(self):
        """Create a fresh PersonalAssistantProvider for handler tests."""
        from plugins.memory.personal_assistant.provider import PersonalAssistantProvider

        tmp = tempfile.mktemp(suffix=".db")
        provider = PersonalAssistantProvider(storage_path=tmp)
        provider.initialize(session_id="cli_test_session", hermes_home=str(Path(tmp).parent), locale="zh")
        return provider

    def test_cli_persona_set_default_via_handler(self):
        """CLI persona set --default should write user_persona_preferences.default_persona_key."""
        from plugins.memory.personal_assistant.cli import _handle_persona

        provider = self._make_provider()

        class FakeArgs:
            persona_command = "set"
            persona_key = "intern"
            default = True
            session = None
            locale = "en"

        _handle_persona(provider, FakeArgs())

        owner_id = provider._get_default_user_id()
        default = provider._persona_repo.get_default_persona(owner_id)
        assert default is not None
        assert default["persona_key"] == "intern"

        # --session should NOT have been set
        session_p = provider._persona_repo.get_session_persona(owner_id, "cli_test_session")
        assert session_p is None

    def test_cli_persona_set_session_via_handler(self):
        """CLI persona set --session should write session_persona_state, NOT the default."""
        from plugins.memory.personal_assistant.cli import _handle_persona

        provider = self._make_provider()

        # First set default to ai_companion so we can detect if --session wrongly changes it
        owner_id = provider._get_default_user_id()
        provider._persona_repo.set_default_persona(owner_id, "ai_companion")

        class FakeArgs:
            persona_command = "set"
            persona_key = "intern"
            default = False
            session = "cli-test-session"
            locale = "en"

        _handle_persona(provider, FakeArgs())

        # Default should remain ai_companion (unchanged)
        default = provider._persona_repo.get_default_persona(owner_id)
        assert default is not None
        assert default["persona_key"] == "ai_companion", "--session must not change default persona"

        # Session persona should be intern
        session_p = provider._persona_repo.get_session_persona(owner_id, "cli-test-session")
        assert session_p is not None
        assert session_p["persona_key"] == "intern"

    def test_cli_persona_set_sends_persona_scope(self):
        """CLI _handle_persona must send persona_scope (not scope) to provider."""
        from plugins.memory.personal_assistant.cli import _handle_persona

        provider = self._make_provider()
        owner_id = provider._get_default_user_id()
        provider._persona_repo.set_default_persona(owner_id, "ai_companion")

        # Simulate: persona set intern --session sess-x
        called = {}

        def capture(tool_name, args, **kw):
            called.update(args)
            return '{"success": true, "persona_key": "intern", "persona_scope": "session"}'

        original = provider.handle_tool_call
        provider.handle_tool_call = capture

        class FakeArgs:
            persona_command = "set"
            persona_key = "intern"
            default = False
            session = "sess-x"
            locale = "en"

        _handle_persona(provider, FakeArgs())

        provider.handle_tool_call = original

        # Must pass persona_scope, not scope, so provider finds it
        assert "persona_scope" in called, "CLI must send persona_scope"
        assert called["persona_scope"] == "session"
        # Must NOT pass old-style 'scope' (which would set the default persona)
        assert "scope" not in called or called.get("scope") != "default"
