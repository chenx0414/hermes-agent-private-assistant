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
    # subparsers may be an ArgumentParser (from hermes_cli/main.py plugin registration)
    # or a _SubParsersAction (from nested subparsers). Handle both cases.
    if hasattr(subparsers, 'add_subparsers'):
        sub = subparsers.add_subparsers(dest="personal_assistant_command", help="Memory actions")
    else:
        # Already a subparsers action
        sub = subparsers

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

    # hermes personal_assistant person
    person_sub = sub.add_parser("person", help="Manage person profiles")
    person_subparsers = person_sub.add_subparsers(dest="person_command", help="Person commands")

    # hermes personal_assistant person add
    person_add = person_subparsers.add_parser("add", help="Add a person profile")
    person_add.add_argument("--name", "-n", required=True, help="Person name")
    person_add.add_argument("--relation", "-r", required=True, help="Relation type (friend/colleague/leader/family/etc)")
    person_add.add_argument("--alias", "-a", action="append", default=[], help="Additional aliases")
    person_add.add_argument("--note", help="Initial note about this person")
    person_add.add_argument("--locale", "-l", default="en", help="Language (en/zh)")
    person_add.add_argument("--dry-run", action="store_true", help="Dry run")
    person_add.add_argument("--json", action="store_true", help="Output raw JSON")

    # hermes personal_assistant person list
    person_list = person_subparsers.add_parser("list", help="List person profiles")
    person_list.add_argument("--relation", help="Filter by relation type")
    person_list.add_argument("--query", "-q", help="Search query")
    person_list.add_argument("--include-aliases", action="store_true", help="Include alias information")
    person_list.add_argument("--limit", type=int, default=50, help="Max results")
    person_list.add_argument("--locale", "-l", default="en", help="Language (en/zh)")
    person_list.add_argument("--json", action="store_true", help="Output raw JSON")

    # hermes personal_assistant person show
    person_show = person_subparsers.add_parser("show", help="Show person profile")
    person_show.add_argument("--name", help="Person name")
    person_show.add_argument("--id", help="Person ID")
    person_show.add_argument("--include-memories", action="store_true", help="Include memories")
    person_show.add_argument("--include-history", action="store_true", help="Include relationship history")
    person_show.add_argument("--locale", "-l", default="en", help="Language (en/zh)")
    person_show.add_argument("--json", action="store_true", help="Output raw JSON")

    # hermes personal_assistant opportunities
    opportunities_sub = sub.add_parser("opportunities", help="Manage proactive opportunities")
    opp_subparsers = opportunities_sub.add_subparsers(dest="opportunities_command", help="Opportunity commands")

    # hermes personal_assistant opportunities list
    opp_list = opp_subparsers.add_parser("list", help="List active opportunities")
    opp_list.add_argument("--limit", type=int, default=5, help="Max results")
    opp_list.add_argument("--type", "-t", help="Filter by opportunity type")
    opp_list.add_argument("--locale", "-l", default="en", help="Language (en/zh)")

    # hermes personal_assistant opportunities scan
    opp_subparsers.add_parser("scan", help="Scan memories for new opportunities")

    # hermes personal_assistant opportunities dismiss
    opp_dismiss = opp_subparsers.add_parser("dismiss", help="Dismiss an opportunity")
    opp_dismiss.add_argument("opportunity_id", type=int, help="Opportunity ID to dismiss")

    # hermes personal_assistant opportunities snooze
    opp_snooze = opp_subparsers.add_parser("snooze", help="Snooze an opportunity")
    opp_snooze.add_argument("opportunity_id", type=int, help="Opportunity ID to snooze")
    opp_snooze.add_argument("--until", "-u", required=True, help="Snooze until (ISO format)")

    # hermes personal_assistant opportunities accept
    opp_accept = opp_subparsers.add_parser("accept", help="Accept an opportunity")
    opp_accept.add_argument("opportunity_id", type=int, help="Opportunity ID to accept")

    # hermes personal_assistant opportunities complete
    opp_complete = opp_subparsers.add_parser("complete", help="Mark opportunity as completed")
    opp_complete.add_argument("opportunity_id", type=int, help="Opportunity ID to complete")


def personal_assistant_command(args) -> None:
    """Handler for hermes personal_assistant CLI command."""
    from hermes_constants import get_hermes_home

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
    elif action == "person":
        _handle_person(provider, args)
    elif action == "opportunities":
        _handle_opportunities(provider, args)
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


def _handle_person(provider, args) -> None:
    """Dispatch to person subcommand handler."""
    person_cmd = getattr(args, "person_command", None)

    if person_cmd == "add":
        _handle_person_add(provider, args)
    elif person_cmd == "list":
        _handle_person_list(provider, args)
    elif person_cmd == "show":
        _handle_person_show(provider, args)
    else:
        print("Usage: hermes personal_assistant person [add|list|show]")
        print("Run 'hermes personal_assistant person add --help' for more options")


def _handle_opportunities(provider, args) -> None:
    """Dispatch to opportunities subcommand handler."""
    opp_cmd = getattr(args, "opportunities_command", None)
    locale = get_locale_from_args(args)

    if opp_cmd == "list":
        limit = getattr(args, "limit", 5)
        opp_type = getattr(args, "type", None)
        result = provider.handle_tool_call("memory", {
            "action": "opportunity_list",
            "limit": limit,
            "opportunity_type": opp_type,
            "locale": locale,
        })
        data = json.loads(result)
        if data.get("success"):
            opportunities = data.get("opportunities", [])
            if opportunities:
                print(f"Found {len(opportunities)} active opportunities:")
                print(f"{'ID':<6} {'Type':<20} {'Score':<8} {'Title'}")
                print("-" * 60)
                for opp in opportunities:
                    print(f"{opp.get('id', 0):<6} {opp.get('type', ''):<20} {opp.get('score', 0):<8.2f} {opp.get('title', '')}")
            else:
                print("No active opportunities found.")
        else:
            print(f"Error listing opportunities: {data}", file=sys.stderr)

    elif opp_cmd == "scan":
        result = provider.handle_tool_call("memory", {
            "action": "opportunity_scan",
            "locale": locale,
        })
        data = json.loads(result)
        if data.get("success"):
            print(f"Scanned {data.get('scanned_count', 0)} memories, found {data.get('opportunities_found', 0)} opportunities.")
        else:
            print(f"Error scanning: {data}", file=sys.stderr)

    elif opp_cmd == "dismiss":
        opp_id = getattr(args, "opportunity_id")
        result = provider.handle_tool_call("memory", {
            "action": "opportunity_dismiss",
            "opportunity_id": opp_id,
        })
        data = json.loads(result)
        if data.get("success"):
            print(f"Dismissed opportunity {opp_id}.")
        else:
            print(f"Error dismissing: {data}", file=sys.stderr)

    elif opp_cmd == "snooze":
        opp_id = getattr(args, "opportunity_id")
        until = getattr(args, "until", "")
        result = provider.handle_tool_call("memory", {
            "action": "opportunity_snooze",
            "opportunity_id": opp_id,
            "snooze_until": until,
        })
        data = json.loads(result)
        if data.get("success"):
            print(f"Snoozed opportunity {opp_id} until {until}.")
        else:
            print(f"Error snoozing: {data}", file=sys.stderr)

    elif opp_cmd == "accept":
        opp_id = getattr(args, "opportunity_id")
        result = provider.handle_tool_call("memory", {
            "action": "opportunity_accept",
            "opportunity_id": opp_id,
        })
        data = json.loads(result)
        if data.get("success"):
            print(f"Accepted opportunity {opp_id}.")
        else:
            print(f"Error accepting: {data}", file=sys.stderr)

    elif opp_cmd == "complete":
        opp_id = getattr(args, "opportunity_id")
        result = provider.handle_tool_call("memory", {
            "action": "opportunity_complete",
            "opportunity_id": opp_id,
        })
        data = json.loads(result)
        if data.get("success"):
            print(f"Marked opportunity {opp_id} as completed.")
        else:
            print(f"Error completing: {data}", file=sys.stderr)

    else:
        print("Usage: hermes personal_assistant opportunities [list|scan|dismiss|accept|complete]")
        print("Run 'hermes personal_assistant opportunities list --help' for more options")



def _handle_person_add(provider, args) -> None:
    """Handle person add command."""
    name = getattr(args, "name", "")
    relation = getattr(args, "relation", "")
    aliases = getattr(args, "alias", [])
    note = getattr(args, "note", None)
    locale = get_locale_from_args(args)
    dry_run = getattr(args, "dry_run", False)
    output_json = getattr(args, "json", False)

    if not name or not relation:
        print("Error: --name and --relation required", file=sys.stderr)
        sys.exit(1)

    call_args = {
        "action": "person_add",
        "name": name,
        "relation": relation,
        "locale": locale,
    }
    if aliases:
        call_args["aliases"] = aliases
    if note:
        call_args["note"] = note
    if dry_run:
        call_args["dry_run"] = True

    result = provider.handle_tool_call("personal_assistant", call_args)
    data = json.loads(result)

    if output_json:
        print(json.dumps(data, ensure_ascii=False, indent=2))
        return

    if data.get("success"):
        person = data.get("person", {})
        display_name = person.get("display_name", name)
        is_new = person.get("is_new", True)
        relation_info = data.get("relation", {})
        relation_type = relation_info.get("relation_type", relation)

        if is_new:
            print(f"Added new person: {display_name} ({relation_type})")
        else:
            print(f"Person already exists: {display_name} ({relation_type})")

        basic = data.get("basic_memory")
        if basic:
            print(f"  Basic memory created")

        warnings = data.get("warnings", [])
        for w in warnings:
            print(f"  Warning: {w}", file=sys.stderr)
    else:
        error = data.get("error", "Unknown error")
        if error == "unknown_relation":
            supported = data.get("supported_relations", [])
            print(f"Error: Unknown relation '{relation}'", file=sys.stderr)
            print(f"Supported: {', '.join(supported)}", file=sys.stderr)
        elif error == "relationship_conflict":
            print(f"Error: Person '{name}' already exists with a different relationship", file=sys.stderr)
        elif error == "needs_clarification":
            print(f"Error: Ambiguous name - candidates:", file=sys.stderr)
            for c in data.get("candidates", []):
                print(f"  - {c.get('display_name')} (ID: {c.get('person_id')})", file=sys.stderr)
        else:
            print(f"Error: {error}", file=sys.stderr)
        sys.exit(1)


def _handle_person_list(provider, args) -> None:
    """Handle person list command."""
    relation = getattr(args, "relation", None)
    query = getattr(args, "query", None)
    include_aliases = getattr(args, "include_aliases", False)
    limit = getattr(args, "limit", "50")
    locale = get_locale_from_args(args)
    output_json = getattr(args, "json", False)

    call_args = {
        "action": "person_list",
        "locale": locale,
    }
    if relation:
        call_args["relation"] = relation
    if query:
        call_args["query"] = query
    if include_aliases:
        call_args["include_aliases"] = True
    call_args["limit"] = limit

    result = provider.handle_tool_call("personal_assistant", call_args)
    data = json.loads(result)

    if output_json:
        print(json.dumps(data, ensure_ascii=False, indent=2))
        return

    if data.get("success"):
        persons = data.get("persons", [])
        count = data.get("count", 0)

        if count == 0:
            print("(No person profiles yet)")
            return

        print(f"\n=== Person Profiles ({count}) ===\n")
        for p in persons:
            display_name = p.get("display_name", "?")
            rel_type = p.get("relation_type", "?")
            rel_aliases = p.get("relation_aliases", [])
            summary = p.get("latest_basic_summary", "")
            mem_count = p.get("memory_count", 0)

            alias_str = f" [{', '.join(rel_aliases)}]" if rel_aliases else ""
            print(f"- {display_name}{alias_str}")
            print(f"  Relation: {rel_type}")
            if summary:
                print(f"  Note: {summary}")
            print(f"  Memories: {mem_count}")
            print()
    else:
        print(f"Error: {data.get('error', 'Unknown error')}", file=sys.stderr)
        sys.exit(1)


def _handle_person_show(provider, args) -> None:
    """Handle person show command."""
    name = getattr(args, "name", None)
    person_id = getattr(args, "id", None)
    include_memories = getattr(args, "include_memories", False)
    include_history = getattr(args, "include_history", False)
    locale = get_locale_from_args(args)
    output_json = getattr(args, "json", False)

    if not name and not person_id:
        print("Error: --name or --id required", file=sys.stderr)
        sys.exit(1)

    call_args = {
        "action": "person_show",
        "locale": locale,
    }
    if name:
        call_args["name"] = name
    if person_id:
        call_args["id"] = person_id
    if include_memories:
        call_args["include_memories"] = True
    if include_history:
        call_args["include_history"] = True

    result = provider.handle_tool_call("personal_assistant", call_args)
    data = json.loads(result)

    if output_json:
        print(json.dumps(data, ensure_ascii=False, indent=2))
        return

    if data.get("success"):
        person = data.get("person", {})
        display_name = person.get("display_name", name or "?")
        is_primary = person.get("is_primary", 0)

        print(f"\n=== {display_name} ===")
        if is_primary:
            print(f"(Primary user)")

        aliases = data.get("aliases", [])
        if aliases:
            alias_list = [a.get("alias") for a in aliases]
            print(f"Aliases: {', '.join(alias_list)}")

        relationships = data.get("relationships", [])
        if relationships:
            print(f"\nRelationships:")
            for rel in relationships:
                print(f"  - {rel.get('related_person')} ({rel.get('relation_type')})")

        memories = data.get("memories", [])
        if memories and include_memories:
            print(f"\nMemories:")
            for mem in memories:
                content = mem.get("content", "")
                category = mem.get("category", "")
                print(f"  [{category}] {content}")

        print()
    elif data.get("needs_clarification"):
        print(f"\n{data.get('clarification_prompt', 'Ambiguous name')}")
        for c in data.get("candidates", []):
            print(f"  - {c.get('display_name')} (ID: {c.get('person_id')})")
        print()
    else:
        print(f"Error: {data.get('error', 'Unknown error')}", file=sys.stderr)
        sys.exit(1)
