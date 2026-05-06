"""CLI commands for Personal Assistant memory management.

Handles: hermes personal_assistant list | add | remove | stats | suggest
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

from plugins.memory import load_memory_provider
from plugins.memory.personal_assistant.category_mapper import normalize_category


def register_cli(subparsers) -> None:
    """Register personal_assistant CLI subcommands.

    Args:
        subparsers: The 'personal_assistant' subparser from hermes CLI.
    """
    # Create subparsers with proper dest to capture the subcommand name
    sub = subparsers.add_subparsers(dest="personal_assistant_command", help="Memory actions")

    # hermes personal_assistant list
    list_cmd = sub.add_parser("list", help="List all memories")
    list_cmd.add_argument("--category", "-c", help="Filter by category")
    list_cmd.add_argument("--locale", "-l", default="en", help="Language (en/zh)")

    # hermes personal_assistant add
    add_cmd = sub.add_parser("add", help="Add a new memory")
    add_cmd.add_argument("--en", "-e", required=True, help="English content")
    add_cmd.add_argument("--zh", "-z", help="Chinese content")
    add_cmd.add_argument("--category", "-c", default="general", help="Category")
    add_cmd.add_argument("--tags", "-t", help="Comma-separated tags")

    # hermes personal_assistant remove
    rm_cmd = sub.add_parser("remove", help="Remove a memory")
    rm_cmd.add_argument("fact_id", help="Fact ID to remove")

    # hermes personal_assistant stats
    sub.add_parser("stats", help="Show memory statistics")

    # hermes personal_assistant suggest
    suggest_cmd = sub.add_parser("suggest", help="Get proactive suggestions")
    suggest_cmd.add_argument("--time", "-t", default="", help="Time of day (morning/afternoon/evening)")
    suggest_cmd.add_argument("--day", "-d", default="", help="Day of week")
    suggest_cmd.add_argument("--locale", "-l", default="en", help="Language")

    # hermes personal_assistant search
    search_cmd = sub.add_parser("search", help="Search memories")
    search_cmd.add_argument("--query", "-q", required=True, help="Search query")
    search_cmd.add_argument("--locale", "-l", default="en", help="Language")

    # hermes personal_assistant evolve
    sub.add_parser("evolve", help="Apply memory evolution (decay & archive)")

    # hermes personal_assistant update
    update_cmd = sub.add_parser("update", help="Update a memory")
    update_cmd.add_argument("--id", "-i", required=True, help="Fact ID to update")
    update_cmd.add_argument("--en", "-e", help="English content")
    update_cmd.add_argument("--zh", "-z", help="Chinese content")
    update_cmd.add_argument("--category", "-c", help="Category")


def personal_assistant_command(args) -> None:
    """Handler for hermes personal_assistant CLI command."""
    from beatles_constants import get_hermes_home

    hermes_home = get_hermes_home()
    provider = load_memory_provider("personal_assistant")

    if provider is None:
        print("Error: personal_assistant provider not available", file=sys.stderr)
        sys.exit(1)

    provider.initialize(
        session_id="cli-memory",
        hermes_home=str(hermes_home),
        platform="cli",
        locale=get_locale_from_args(args),
    )

    action = getattr(args, "personal_assistant_command", None)

    if action == "list":
        _handle_list(provider, args)
    elif action == "add":
        _handle_add(provider, args)
    elif action == "remove":
        _handle_remove(provider, args)
    elif action == "stats":
        _handle_stats(provider, args)
    elif action == "suggest":
        _handle_suggest(provider, args)
    elif action == "search":
        _handle_search(provider, args)
    elif action == "evolve":
        _handle_evolve(provider, args)
    elif action == "update":
        _handle_update(provider, args)
    else:
        print("Usage: hermes personal_assistant [list|add|remove|stats|suggest|search|evolve|update]")
        print("Run 'hermes personal_assistant list --help' for more options")


def get_locale_from_args(args) -> str:
    """Get locale from args."""
    locale = getattr(args, "locale", "en")
    return locale if locale in ("en", "zh") else "en"


def _handle_list(provider, args) -> None:
    """Handle memory list command."""
    category_input = getattr(args, "category", None)
    category = normalize_category(category_input) if category_input else None
    locale = get_locale_from_args(args)

    if category:
        result = provider.handle_tool_call("personal_assistant", {
            "action": "list",
            "category": category,
            "locale": locale,
        })
    else:
        result = provider.handle_tool_call("personal_assistant", {
            "action": "list",
            "locale": locale,
        })

    data = json.loads(result)
    facts = data.get("facts", [])

    if not facts:
        print("(No memories yet)")
        return

    print(f"\n=== Personal Assistant Memory ({len(facts)} facts) ===\n")

    for i, fact in enumerate(facts, 1):
        cat = fact.get("category", "unknown")
        content = fact.get("content", "")
        tags = fact.get("tags", [])
        tag_str = f" [Tags: {', '.join(tags)}]" if tags else ""
        print(f"{i}. [{cat.upper()}]{tag_str}")
        print(f"   {content}")
        print()


def _handle_add(provider, args) -> None:
    """Handle memory add command."""
    content_en = getattr(args, "en", "")
    content_zh = getattr(args, "zh", "") or content_en
    category = normalize_category(getattr(args, "category", "general"))
    tags_str = getattr(args, "tags", "")
    tags = [t.strip() for t in tags_str.split(",")] if tags_str else []

    content = {}
    if content_en:
        content["en"] = content_en
    if content_zh:
        content["zh"] = content_zh

    if not content:
        print("Error: --en required", file=sys.stderr)
        sys.exit(1)

    result = provider.handle_tool_call("personal_assistant", {
        "action": "add",
        "content_en": content.get("en"),
        "content_zh": content.get("zh"),
        "category": category,
        "tags": tags,
    })

    data = json.loads(result)
    if data.get("success"):
        fact_id = data.get("fact_id", "unknown")
        print(f"Added memory: {fact_id}")
    else:
        print(f"Error adding memory: {data}", file=sys.stderr)
        sys.exit(1)


def _handle_remove(provider, args) -> None:
    """Handle memory remove command."""
    fact_id = getattr(args, "fact_id", "")
    if not fact_id:
        print("Error: fact_id required", file=sys.stderr)
        sys.exit(1)

    result = provider.handle_tool_call("personal_assistant", {
        "action": "remove",
        "fact_id": fact_id,
    })

    data = json.loads(result)
    if data.get("success"):
        print(f"Removed memory: {fact_id}")
    else:
        print(f"Error removing memory: {data}", file=sys.stderr)
        sys.exit(1)


def _handle_stats(provider, args) -> None:
    """Handle memory stats command."""
    locale = get_locale_from_args(args)

    result = provider.handle_tool_call("personal_assistant", {
        "action": "stats",
        "locale": locale,
    })

    data = json.loads(result)
    total = data.get("total", 0)
    turns = data.get("total_turns", 0)
    avg_trust = data.get("avg_trust", 0)
    by_category = data.get("by_category", {})

    print(f"\n=== Memory Statistics ===")
    print(f"Total active facts: {total}")
    print(f"Total conversation turns: {turns}")
    print(f"Average trust score: {avg_trust:.2f}")
    print(f"\nBy category:")
    for cat, count in sorted(by_category.items()):
        print(f"  {cat}: {count}")
    print()


def _handle_suggest(provider, args) -> None:
    """Handle memory suggest command."""
    time_of_day = getattr(args, "time", "") or ""
    day_of_week = getattr(args, "day", "") or ""
    locale = get_locale_from_args(args)

    result = provider.handle_tool_call("personal_assistant", {
        "action": "suggest",
        "time_of_day": time_of_day,
        "day_of_week": day_of_week,
        "locale": locale,
    })

    data = json.loads(result)
    suggestion = data.get("suggestion", "")

    if suggestion:
        print(f"\n[Suggestion] {suggestion}\n")
    else:
        print("\n(No suggestions yet - keep chatting to build your profile!)\n")


def _handle_search(provider, args) -> None:
    """Handle memory search command."""
    query = getattr(args, "query", "")
    locale = get_locale_from_args(args)

    if not query:
        print("Error: --query required", file=sys.stderr)
        sys.exit(1)

    result = provider.handle_tool_call("personal_assistant", {
        "action": "search",
        "query": query,
        "locale": locale,
    })

    data = json.loads(result)
    facts = data.get("facts", [])

    if not facts:
        print(f"(No memories found for '{query}')")
        return

    print(f"\n=== Search Results for '{query}' ({len(facts)} found) ===\n")
    for i, fact in enumerate(facts, 1):
        cat = fact.get("category", "unknown")
        content = fact.get("content", "")
        score = fact.get("score", 0)
        print(f"{i}. [{cat.upper()}] (score: {score:.2f})")
        print(f"   {content}")
        print()


def _handle_evolve(provider, args) -> None:
    """Handle memory evolve command."""
    result = provider.handle_tool_call("personal_assistant", {
        "action": "evolve"
    })

    data = json.loads(result)
    evolved = data.get("evolved_count", 0)
    archived = data.get("archived_count", 0)
    decayed = data.get("decayed_count", 0)

    print(f"\n=== Memory Evolution ===")
    print(f"Facts evolved: {evolved}")
    print(f"Facts archived: {archived}")
    print(f"Facts decayed: {decayed}")
    print()


def _handle_update(provider, args) -> None:
    """Handle memory update command."""
    fact_id = getattr(args, "id", "")
    content_en = getattr(args, "en", "")
    content_zh = getattr(args, "zh", "")
    category = getattr(args, "category", "")

    if not fact_id:
        print("Error: --id required", file=sys.stderr)
        sys.exit(1)

    updates = {}
    if content_en:
        updates["content"] = {"en": content_en}
    if content_zh:
        if "content" not in updates:
            updates["content"] = {}
        updates["content"]["zh"] = content_zh
    if category:
        updates["category"] = category

    if not updates:
        print("Error: --en, --zh, or --category required", file=sys.stderr)
        sys.exit(1)

    result = provider.handle_tool_call("personal_assistant", {
        "action": "update",
        "fact_id": fact_id,
        "updates": updates,
    })

    data = json.loads(result)
    if data.get("success"):
        print(f"Updated memory: {fact_id}")
    else:
        print(f"Error updating memory: {data}", file=sys.stderr)
        sys.exit(1)
