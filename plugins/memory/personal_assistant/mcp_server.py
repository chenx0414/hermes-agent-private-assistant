"""MCP Server for Personal Assistant Memory System.

Exposes memory operations as MCP tools for any MCP-compatible client
(Claude Code, Codex, OpenClaw, Cursor, etc.).

Usage:
    hermes personal_assistant mcp serve
    python -m plugins.memory.personal_assistant.mcp_server

MCP client config (claude_desktop_config.json):
    {
        "mcpServers": {
            "hermes-memory": {
                "command": "python",
                "args": ["-m", "plugins.memory.personal_assistant.mcp_server"]
            }
        }
    }
"""

from __future__ import annotations

import json
import logging
import sys
from typing import Any

logger = logging.getLogger(__name__)


def _get_provider() -> Any:
    """Get or create the personal assistant provider (singleton)."""
    if _get_provider._instance is not None:
        return _get_provider._instance

    from pathlib import Path
    hermes_home = Path.home() / ".hermes"
    storage_path = str(hermes_home / "plugins" / "personal_assistant" / "profile.db")

    from plugins.memory.personal_assistant.provider import PersonalAssistantProvider
    prov = PersonalAssistantProvider(storage_path=storage_path)
    prov.initialize(session_id="mcp-server", hermes_home=str(hermes_home), locale="zh")
    _get_provider._instance = prov
    return prov


_get_provider._instance = None


def _handle_list(args: dict) -> str:
    prov = _get_provider()
    return prov.handle_tool_call("personal_assistant", {
        "action": "list",
        "locale": args.get("locale", "en"),
    })


def _handle_add(args: dict) -> str:
    prov = _get_provider()
    return prov.handle_tool_call("memory", {
        "action": "add",
        "content_en": args.get("content_en", ""),
        "content_zh": args.get("content_zh", args.get("content_en", "")),
        "category_code": args.get("category_code", "personal_basic"),
        "tags": args.get("tags", []),
    })


def _handle_search(args: dict) -> str:
    prov = _get_provider()
    return prov.handle_tool_call("personal_assistant", {
        "action": "search",
        "query": args["query"],
        "locale": args.get("locale", "en"),
    })


def _handle_persona_list(args: dict) -> str:
    prov = _get_provider()
    return prov.handle_tool_call("memory", {
        "action": "persona_list",
    })


def _handle_persona_set(args: dict) -> str:
    prov = _get_provider()
    return prov.handle_tool_call("memory", {
        "action": "persona_set",
        "persona_key": args["persona_key"],
        "persona_scope": args.get("persona_scope", "default"),
    })


def _handle_persona_style(args: dict) -> str:
    prov = _get_provider()
    return prov.handle_tool_call("memory", {
        "action": "persona_update_style",
        "persona_key": args["persona_key"],
        "style": {
            k: v for k, v in args.items()
            if k in ("tone", "verbosity", "initiative", "user_address", "closeness")
        },
    })


TOOLS = [
    {
        "name": "memory_list",
        "description": "List all stored personal assistant memories. Optionally filter by category.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "locale": {"type": "string", "description": "Language: en or zh", "default": "en"},
            },
        },
    },
    {
        "name": "memory_add",
        "description": "Add a new personal assistant memory about the user.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "content_en": {"type": "string", "description": "English content"},
                "content_zh": {"type": "string", "description": "Chinese content"},
                "category_code": {
                    "type": "string",
                    "description": "Category: preference, habit, project, relationship, health, skill, etc.",
                    "default": "personal_basic",
                },
                "tags": {"type": "array", "items": {"type": "string"}, "default": []},
            },
            "required": ["content_en"],
        },
    },
    {
        "name": "memory_search",
        "description": "Search stored memories by query text.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "query": {"type": "string", "description": "Search query text"},
                "locale": {"type": "string", "default": "en"},
            },
            "required": ["query"],
        },
    },
    {
        "name": "memory_persona_list",
        "description": "List available personas (AI companion, life manager, intern, custom).",
        "inputSchema": {"type": "object", "properties": {}},
    },
    {
        "name": "memory_persona_set",
        "description": "Set the active persona for memory injection and behavior.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "persona_key": {"type": "string", "description": "Persona key: ai_companion, life_manager, intern, or custom"},
                "persona_scope": {"type": "string", "enum": ["default", "session"], "default": "default"},
            },
            "required": ["persona_key"],
        },
    },
    {
        "name": "memory_persona_style",
        "description": "Customize persona style: tone, verbosity, initiative, user address.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "persona_key": {"type": "string"},
                "tone": {"type": "string"},
                "verbosity": {"type": "string", "enum": ["concise", "medium", "verbose"]},
                "initiative": {"type": "string", "enum": ["gentle", "moderate", "action_oriented"]},
                "user_address": {"type": "string", "description": "How the persona addresses you"},
            },
            "required": ["persona_key"],
        },
    },
    {
        "name": "memory_stats",
        "description": "Get memory statistics: total facts, categories, trust scores.",
        "inputSchema": {"type": "object", "properties": {}},
    },
]

HANDLERS = {
    "memory_list": _handle_list,
    "memory_add": _handle_add,
    "memory_search": _handle_search,
    "memory_persona_list": _handle_persona_list,
    "memory_persona_set": _handle_persona_set,
    "memory_persona_style": _handle_persona_style,
    "memory_stats": _handle_stats,
}


def _handle_stats(args: dict) -> str:
    prov = _get_provider()
    return prov.handle_tool_call("personal_assistant", {
        "action": "stats",
        "locale": args.get("locale", "en"),
    })


def _run_stdio_server() -> None:
    """Run the MCP server over stdio (JSON-RPC)."""
    import select

    while True:
        # Read line from stdin
        if select.select([sys.stdin], [], [], 0.1)[0]:
            line = sys.stdin.readline()
            if not line:
                break

            try:
                request = json.loads(line)
            except json.JSONDecodeError:
                continue

            request_id = request.get("id")
            method = request.get("method", "")
            params = request.get("params", {})

            response = {"jsonrpc": "2.0", "id": request_id}

            try:
                if method == "initialize":
                    response["result"] = {
                        "protocolVersion": "2024-11-05",
                        "capabilities": {"tools": {}},
                        "serverInfo": {"name": "hermes-memory", "version": "1.0.0"},
                    }
                elif method == "tools/list":
                    response["result"] = {"tools": TOOLS}
                elif method == "tools/call":
                    tool_name = params.get("name", "")
                    tool_args = params.get("arguments", {})
                    handler = HANDLERS.get(tool_name)
                    if handler:
                        result_json = handler(tool_args)
                        result = json.loads(result_json)
                        response["result"] = {
                            "content": [{"type": "text", "text": json.dumps(result, ensure_ascii=False, indent=2)}],
                        }
                    else:
                        response["error"] = {"code": -32601, "message": f"Unknown tool: {tool_name}"}
                elif method == "notifications/initialized":
                    continue  # No response for notifications
                else:
                    response["error"] = {"code": -32601, "message": f"Unknown method: {method}"}
            except Exception as e:
                logger.error("Error handling %s: %s", method, e)
                response["error"] = {"code": -32603, "message": "Internal error"}

            sys.stdout.write(json.dumps(response, ensure_ascii=False) + "\n")
            sys.stdout.flush()


def main() -> None:
    """Entry point for MCP server."""
    logging.basicConfig(
        level=logging.WARNING,
        format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
        stream=sys.stderr,
    )
    logger.info("Starting Hermes Memory MCP server")
    _run_stdio_server()


if __name__ == "__main__":
    main()
