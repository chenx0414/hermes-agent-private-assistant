"""Persona slash command parsing and formatting for Hermes CLI.

Per spec section 7: parses ``/persona`` arguments into provider actions
and formats the JSON results for CLI display.

Usage:
    from hermes_cli.persona_cmd import parse_persona_command, format_persona_result

    action, args = parse_persona_command("set intern --next")
    # -> ("persona_set", {"persona_key": "intern", "persona_scope": "next_session"})
"""

from __future__ import annotations

import logging
import shlex
from typing import Any

logger = logging.getLogger(__name__)

# Subcommand -> provider action mapping
_SUBCOMMAND_ACTION: dict[str, str] = {
    "list": "persona_list",
    "get": "persona_get",
    "status": "persona_status",
    "set": "persona_set",
    "style": "persona_update_style",
    "preview": "persona_preview",
    "reset": "persona_reset",
    "create": "persona_create",
    "delete": "persona_delete",
}


def parse_persona_command(args_str: str) -> dict[str, Any]:
    """Parse a ``/persona`` command string into a provider action and args.

    Args:
        args_str: The raw argument string after ``/persona``.
                  e.g. ``"set intern --next"`` or ``"status"``

    Returns:
        dict with keys:
          - ``action``: provider action string (e.g. ``"persona_status"``)
          - ``args``: dict of arguments for the action
          - ``error``: (optional) error message if parsing failed
    """
    if not args_str or not args_str.strip():
        return {"action": "persona_status", "args": {}}

    try:
        tokens = shlex.split(args_str.strip())
    except ValueError as e:
        return {"action": "", "error": f"Invalid arguments: {e}"}

    if not tokens:
        return {"action": "persona_status", "args": {}}

    subcommand = tokens[0].lower()
    remaining = tokens[1:]

    if subcommand not in _SUBCOMMAND_ACTION:
        known = ", ".join(sorted(_SUBCOMMAND_ACTION))
        return {
            "action": "",
            "error": f"Unknown subcommand '{subcommand}'. Available: {known}",
        }

    action = _SUBCOMMAND_ACTION[subcommand]
    args: dict[str, Any] = {}

    if action == "persona_get":
        if not remaining:
            return {"action": "", "error": "Persona key required. Usage: /persona get <key>"}
        args["persona_key"] = remaining[0]
        if len(remaining) > 1:
            args["limit"] = _try_int(remaining[1])

    elif action == "persona_status":
        for token in remaining:
            if token == "--weights" or token == "--include-weights":
                args["include_weights"] = True
            elif token == "--style" or token == "--include-style":
                args["include_style"] = True

    elif action == "persona_set":
        if not remaining:
            return {"action": "", "error": "Persona key required. Usage: /persona set <key> [--next|--session|--now]"}
        args["persona_key"] = remaining[0]
        args["persona_scope"] = "default"
        args["apply_now"] = False

        flags = remaining[1:]
        for token in flags:
            if token in ("--next", "--next-session"):
                args["persona_scope"] = "next_session"
            elif token == "--session":
                args["persona_scope"] = "session"
            elif token == "--now":
                args["apply_now"] = True

    elif action == "persona_list":
        for token in remaining:
            if token == "--all" or token == "--include-inactive":
                args["include_inactive"] = True

    elif action == "persona_update_style":
        if not remaining:
            return {"action": "", "error": "Persona key required. Usage: /persona style <key> --tone ..."}
        persona_key = remaining[0]
        args["persona_key"] = persona_key
        style_flags = remaining[1:]

        style: dict[str, str] = {}
        i = 0
        while i < len(style_flags):
            flag = style_flags[i]
            if flag.startswith("--") and i + 1 < len(style_flags):
                value = style_flags[i + 1]
                key = flag.lstrip("-").replace("-", "_")
                style[key] = value
                i += 2
            else:
                i += 1
        args["style"] = style

        if not style:
            return {
                "action": "",
                "error": "No style attributes specified. Usage: /persona style <key> --tone <value> [--verbosity ...]",
            }

        # Validate style fields against allowed set (spec section 7.4)
        _ALLOWED_STYLE_FIELDS = {
            "tone", "verbosity", "initiative", "user_address",
            "closeness", "custom_instructions",
        }
        unknown = [k for k in style if k not in _ALLOWED_STYLE_FIELDS]
        if unknown:
            return {
                "action": "",
                "error": (
                    f"Unsupported style field(s): {', '.join(unknown)}. "
                    f"Allowed: {', '.join(sorted(_ALLOWED_STYLE_FIELDS))}"
                ),
            }

    elif action == "persona_preview":
        if not remaining:
            return {"action": "", "error": "Persona key required. Usage: /persona preview <key> [--limit N]"}
        args["persona_key"] = remaining[0]
        flags = remaining[1:]
        for i, token in enumerate(flags):
            if token == "--limit" and i + 1 < len(flags):
                args["limit"] = _try_int(flags[i + 1], default=8)

    elif action == "persona_reset":
        if not remaining:
            return {"action": "", "error": "Persona key required. Usage: /persona reset <key>"}
        args["persona_key"] = remaining[0]

    elif action == "persona_create":
        i = 0
        while i < len(remaining):
            flag = remaining[i]
            if flag == "--key" and i + 1 < len(remaining):
                args["persona_key"] = remaining[i + 1]
                i += 2
            elif flag == "--name" and i + 1 < len(remaining):
                args["display_name"] = remaining[i + 1]
                i += 2
            elif flag == "--description" and i + 1 < len(remaining):
                args["description"] = remaining[i + 1]
                i += 2
            elif flag == "--base-prompt" and i + 1 < len(remaining):
                args["base_prompt"] = remaining[i + 1]
                i += 2
            elif flag == "--tone" and i + 1 < len(remaining):
                args["tone"] = remaining[i + 1]
                i += 2
            elif flag in ("--verbosity", "--initiative") and i + 1 < len(remaining):
                args[flag.lstrip("-")] = remaining[i + 1]
                i += 2
            else:
                i += 1
        if "persona_key" not in args or "display_name" not in args:
            return {"action": "", "error": "--key and --name required. Usage: /persona create --key <key> --name <name>"}

    elif action == "persona_delete":
        if not remaining:
            return {"action": "", "error": "Persona key required. Usage: /persona delete <key>"}
        args["persona_key"] = remaining[0]

    return {"action": action, "args": args}


def format_persona_result(action: str, data: dict[str, Any]) -> str:
    """Format a provider action result dict into human-readable text.

    Args:
        action: The action that was called (e.g., ``"persona_status"``).
        data: The result dict from the provider (must have ``success`` key).

    Returns:
        Formatted text string for CLI display.
    """
    if not data.get("success"):
        error = data.get("error", "unknown_error")
        message = data.get("message", "")
        lines = [f"Persona error: {error}"]
        if message:
            lines.append(message)
        return "\n".join(lines)

    if action == "persona_status":
        return _format_status(data)
    elif action == "persona_list":
        return _format_list(data)
    elif action == "persona_get":
        return _format_get(data)
    elif action == "persona_set":
        return _format_set(data)
    elif action == "persona_update_style":
        return _format_style(data)
    elif action == "persona_preview":
        return _format_preview(data)
    elif action in ("persona_reset", "persona_create", "persona_delete"):
        return _format_simple_result(data)

    return json_safe(data)


def _format_status(data: dict[str, Any]) -> str:
    """Format persona_status result."""
    key = data.get("persona_key", "none")
    source = data.get("source", "unknown")
    session_id = data.get("session_id", "")
    effective_now = data.get("effective_now", False)

    lines = ["Current persona"]
    lines.append("")
    lines.append(f"  persona: {key}")
    lines.append(f"  source: {source}")
    if session_id:
        lines.append(f"  session_id: {session_id}")
    lines.append(f"  effective_now: {'true' if effective_now else 'false'}")

    style = data.get("style")
    if style:
        lines.append("")
        lines.append("  style:")
        for k, v in style.items():
            lines.append(f"    {k}: {v}")

    focus = data.get("memory_focus")
    if focus:
        lines.append("")
        lines.append("  memory focus:")
        for k, v in focus.items():
            lines.append(f"    {k}: {v}")

    note = data.get("prompt_cache_note")
    if note:
        lines.append("")
        lines.append(f"  {note}")

    return "\n".join(lines)


def _format_list(data: dict[str, Any]) -> str:
    """Format persona_list result."""
    personas = data.get("personas", [])
    if not personas:
        return "No personas configured."

    lines = ["Available personas:"]
    for p in personas:
        key = p.get("key", "?")
        name = p.get("display_name", "")
        desc = p.get("description", "")
        is_default = p.get("is_default", False)
        marker = " (default)" if is_default else ""
        lines.append(f"  - {key}: {name}{marker}")
        if desc:
            lines.append(f"      {desc}")
    return "\n".join(lines)


def _format_get(data: dict[str, Any]) -> str:
    """Format persona_get result."""
    persona = data.get("persona", {})
    key = persona.get("key", "?")
    name = persona.get("display_name", "")
    desc = persona.get("description", "")

    lines = [f"Persona: {key}"]
    if name:
        lines.append(f"  Name: {name}")
    if desc:
        lines.append(f"  Description: {desc}")

    is_default = persona.get("is_default", False)
    if is_default:
        lines.append("  (default)")

    style = persona.get("style")
    if style:
        lines.append("  Style:")
        for k, v in style.items():
            if v:
                lines.append(f"    {k}: {v}")

    return "\n".join(lines)


def _format_set(data: dict[str, Any]) -> str:
    """Format persona_set result."""
    key = data.get("persona_key", "?")
    scope = data.get("persona_scope", "default")
    session_id = data.get("session_id", "")

    lines = ["Persona updated"]
    lines.append("")
    lines.append(f"  persona: {key}")
    lines.append(f"  scope: {scope}")
    if session_id:
        lines.append(f"  session_id: {session_id}")

    if scope == "default" or scope == "next_session":
        lines.append("")
        lines.append("  This does not change the current cached prompt.")
        lines.append("  Start a new session to use it.")
    elif scope == "session":
        lines.append("  effective: next turn (if session is running)")

    return "\n".join(lines)


def _format_style(data: dict[str, Any]) -> str:
    """Format persona_update_style result."""
    key = data.get("persona_key", "?")
    fields = data.get("updated_fields", [])

    lines = [f"Style updated for {key}"]
    lines.append(f"  updated: {', '.join(fields)}")
    return "\n".join(lines)


def _format_preview(data: dict[str, Any]) -> str:
    """Format persona_preview result."""
    rendered = data.get("rendered", "")
    if rendered:
        return rendered
    return "No preview available."


def _format_simple_result(data: dict[str, Any]) -> str:
    """Format simple success/error result for reset/create/delete."""
    if data.get("success"):
        return data.get("message", "OK")
    return f"Error: {data.get('error', 'unknown_error')}"


def json_safe(data: Any) -> str:
    """Fallback: format data as JSON string."""
    import json
    try:
        return json.dumps(data, ensure_ascii=False, indent=2, default=str)
    except Exception:
        return str(data)


def _try_int(value: str, default: int = 5) -> int:
    """Try to parse an int, return default on failure."""
    try:
        return int(value)
    except (ValueError, TypeError):
        return default
