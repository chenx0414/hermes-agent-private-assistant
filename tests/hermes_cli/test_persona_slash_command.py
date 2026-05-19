"""Tests for persona slash command parsing per spec Phase 3.

Tests cover all slash command argument parsing patterns.
Asserts use ``persona_scope`` — never ``scope``.
"""

from __future__ import annotations

from hermes_cli.persona_cmd import format_persona_result, parse_persona_command


class TestPersonaSlashCommandParsing:
    """Tests for /persona argument parsing."""

    def test_no_args_returns_status(self):
        """``/persona`` without args should resolve to persona_status."""
        result = parse_persona_command("")
        assert result["action"] == "persona_status"
        assert result["args"] == {}

    def test_whitespace_only_returns_status(self):
        """Whitespace-only args should resolve to persona_status."""
        result = parse_persona_command("   ")
        assert result["action"] == "persona_status"

    def test_status_subcommand(self):
        """``/persona status`` should resolve to persona_status."""
        result = parse_persona_command("status")
        assert result["action"] == "persona_status"

    def test_status_with_weights(self):
        """``/persona status --weights`` should include include_weights."""
        result = parse_persona_command("status --weights")
        assert result["action"] == "persona_status"
        assert result["args"].get("include_weights") is True

    def test_status_with_style(self):
        """``/persona status --style`` should include include_style."""
        result = parse_persona_command("status --style")
        assert result["action"] == "persona_status"
        assert result["args"].get("include_style") is True

    def test_list_subcommand(self):
        """``/persona list`` should resolve to persona_list."""
        result = parse_persona_command("list")
        assert result["action"] == "persona_list"

    def test_list_with_all(self):
        """``/persona list --all`` should include include_inactive."""
        result = parse_persona_command("list --all")
        assert result["action"] == "persona_list"
        assert result["args"].get("include_inactive") is True

    def test_get_subcommand(self):
        """``/persona get intern`` should resolve to persona_get with key."""
        result = parse_persona_command("get intern")
        assert result["action"] == "persona_get"
        assert result["args"]["persona_key"] == "intern"

    def test_get_missing_key(self):
        """``/persona get`` without key should return error."""
        result = parse_persona_command("get")
        assert "error" in result
        assert "Persona key required" in result["error"]

    def test_set_default(self):
        """``/persona set intern`` should use persona_scope=default."""
        result = parse_persona_command("set intern")
        assert result["action"] == "persona_set"
        assert result["args"]["persona_key"] == "intern"
        assert result["args"]["persona_scope"] == "default"
        assert result["args"]["apply_now"] is False

    def test_set_next_session(self):
        """``/persona set intern --next`` should use persona_scope=next_session."""
        result = parse_persona_command("set intern --next")
        assert result["action"] == "persona_set"
        assert result["args"]["persona_scope"] == "next_session"

    def test_set_session(self):
        """``/persona set intern --session`` should use persona_scope=session."""
        result = parse_persona_command("set intern --session")
        assert result["action"] == "persona_set"
        assert result["args"]["persona_scope"] == "session"

    def test_set_now(self):
        """``/persona set intern --now`` should set apply_now=True."""
        result = parse_persona_command("set intern --now")
        assert result["action"] == "persona_set"
        assert result["args"]["apply_now"] is True

    def test_set_missing_key(self):
        """``/persona set`` without key should return error."""
        result = parse_persona_command("set")
        assert "error" in result
        assert "Persona key required" in result["error"]

    def test_style_with_flags(self):
        """``/persona style ai_companion --tone ... --user-address ...`` should parse."""
        result = parse_persona_command(
            "style ai_companion --tone 温柔 --user-address 阿策"
        )
        assert result["action"] == "persona_update_style"
        assert result["args"]["persona_key"] == "ai_companion"
        assert result["args"]["style"]["tone"] == "温柔"
        assert result["args"]["style"]["user_address"] == "阿策"
        # Must NOT use "scope" key
        assert "scope" not in result["args"]

    def test_style_unknown_field_rejected(self):
        """Unknown style field should return error, not be silently ignored."""
        result = parse_persona_command(
            "style ai_companion --tone 温柔 --unkown_field 错误"
        )
        assert "error" in result
        assert "Unsupported style field" in result["error"]

    def test_style_unknown_fields_return_error_message(self):
        """Error for unknown style fields should list allowed fields."""
        result = parse_persona_command(
            "style ai_companion --user-adress 阿策"
        )
        assert "error" in result
        assert "user_adress" in result["error"] or "user-adress" in result["error"]

    def test_style_no_flags(self):
        """``/persona style ai_companion`` without flags should return error."""
        result = parse_persona_command("style ai_companion")
        assert "error" in result
        assert "No style attributes" in result["error"]

    def test_preview_with_key(self):
        """``/persona preview intern`` should resolve to persona_preview."""
        result = parse_persona_command("preview intern")
        assert result["action"] == "persona_preview"
        assert result["args"]["persona_key"] == "intern"

    def test_preview_with_limit(self):
        """``/persona preview intern --limit 5`` should include limit."""
        result = parse_persona_command("preview intern --limit 5")
        assert result["action"] == "persona_preview"
        assert result["args"]["limit"] == 5

    def test_unknown_subcommand(self):
        """Unknown subcommand should return friendly error."""
        result = parse_persona_command("unknown argument")
        assert "error" in result
        assert "Unknown subcommand" in result["error"]

    def test_unknown_subcommand_lists_available(self):
        """Error for unknown subcommand should list available ones."""
        result = parse_persona_command("bogus")
        assert "list" in result["error"]
        assert "set" in result["error"]


class TestPersonaResultFormatting:
    """Tests for formatting provider results to CLI text."""

    def test_format_status_default(self):
        """Status formatting should show persona details."""
        data = {
            "success": True,
            "persona_key": "life_manager",
            "source": "default",
            "effective_now": False,
            "prompt_cache_note": "Persona changes apply next session.",
        }
        text = format_persona_result("persona_status", data)
        assert "life_manager" in text
        assert "default" in text
        assert "Persona changes" in text

    def test_format_status_with_style(self):
        """Status formatting should include style block."""
        data = {
            "success": True,
            "persona_key": "ai_companion",
            "source": "session",
            "session_id": "sess-1",
            "effective_now": True,
            "style": {"tone": "warm", "user_address": "阿策"},
        }
        text = format_persona_result("persona_status", data)
        assert "tone: warm" in text
        assert "user_address: 阿策" in text

    def test_format_status_with_memory_focus(self):
        """Status formatting should include memory focus block."""
        data = {
            "success": True,
            "persona_key": "intern",
            "source": "default",
            "effective_now": False,
            "memory_focus": {"project": "high", "emotion": "low"},
        }
        text = format_persona_result("persona_status", data)
        assert "project: high" in text
        assert "emotion: low" in text

    def test_format_list_shows_personas(self):
        """List formatting should show all personas."""
        data = {
            "success": True,
            "personas": [
                {"key": "ai_companion", "display_name": "AI 伴侣", "is_default": True},
                {"key": "life_manager", "display_name": "生活管家"},
                {"key": "intern", "display_name": "实习生"},
            ],
        }
        text = format_persona_result("persona_list", data)
        assert "ai_companion" in text
        assert "AI 伴侣" in text
        assert "default" in text

    def test_format_error(self):
        """Error result should show error message."""
        data = {
            "success": False,
            "error": "persona_not_found",
            "message": "Persona 'coach' does not exist",
        }
        text = format_persona_result("persona_status", data)
        assert "persona_not_found" in text
        assert "coach" in text

    def test_format_set_default(self):
        """Set result should show scope and cache note."""
        data = {
            "success": True,
            "persona_key": "intern",
            "persona_scope": "default",
        }
        text = format_persona_result("persona_set", data)
        assert "intern" in text
        assert "default" in text
        assert "Start a new session" in text

    def test_format_set_next(self):
        """Set --next should show cache note."""
        data = {
            "success": True,
            "persona_key": "intern",
            "persona_scope": "next_session",
        }
        text = format_persona_result("persona_set", data)
        assert "next_session" in text
        assert "Start a new session" in text

    def test_format_style_updated(self):
        """Style update should show updated fields."""
        data = {
            "success": True,
            "persona_key": "ai_companion",
            "updated_fields": ["tone", "user_address"],
        }
        text = format_persona_result("persona_update_style", data)
        assert "Style updated" in text
        assert "tone, user_address" in text
