"""Integration tests for persona slash command per spec Phase 3.

Tests cover:
1. CommandDef("persona") exists in registry
2. resolve_command("persona") == "persona"
3. alias personality_settings works
4. persona is in COMMANDS dict
5. persona is in GATEWAY_KNOWN_COMMANDS
"""

from __future__ import annotations

from hermes_cli.commands import (
    COMMANDS,
    COMMAND_REGISTRY,
    GATEWAY_KNOWN_COMMANDS,
    resolve_command,
)


class TestPersonaCommandRegistration:
    """Tests for /persona command registration in the registry."""

    def test_persona_command_def_exists(self):
        """CommandDef('persona') should exist in COMMAND_REGISTRY."""
        found = [c for c in COMMAND_REGISTRY if c.name == "persona"]
        assert len(found) == 1, f"Expected 1 persona CommandDef, found {len(found)}"
        cmd = found[0]
        assert "persona" in cmd.description.lower() or "personality" in cmd.description.lower()

    def test_resolve_persona(self):
        """resolve_command('persona') should return the CommandDef."""
        cmd = resolve_command("persona")
        assert cmd is not None
        assert cmd.name == "persona"

    def test_resolve_persona_with_slash(self):
        """resolve_command('/persona') should also work."""
        cmd = resolve_command("/persona")
        assert cmd is not None
        assert cmd.name == "persona"

    def test_alias_personality_settings(self):
        """Alias 'personality_settings' should resolve to persona."""
        cmd = resolve_command("personality_settings")
        assert cmd is not None
        assert cmd.name == "persona"

    def test_persona_in_commands_dict(self):
        """'/persona' should be in COMMANDS dict."""
        assert "/persona" in COMMANDS

    def test_persona_args_hint(self):
        """CommandDef should include args_hint for subcommands."""
        cmd = resolve_command("persona")
        assert cmd is not None
        assert cmd.args_hint
        assert "list" in cmd.args_hint
        assert "set" in cmd.args_hint

    def test_persona_in_gateway_known(self):
        """persona should be in GATEWAY_KNOWN_COMMANDS."""
        assert "persona" in GATEWAY_KNOWN_COMMANDS
