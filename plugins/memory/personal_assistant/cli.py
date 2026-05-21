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

    # hermes personal_assistant experience
    experience_sub = sub.add_parser("experience", help="Evaluate memory recall experience")
    experience_subparsers = experience_sub.add_subparsers(dest="experience_command", help="Experience commands")

    # hermes personal_assistant experience explain
    experience_explain = experience_subparsers.add_parser("explain", help="Explain recall for one query")
    experience_explain.add_argument("--query", "-q", required=True, help="Query to diagnose")
    experience_explain.add_argument("--session", default="", help="Session ID")
    experience_explain.add_argument("--locale", "-l", default="zh", help="Language")
    experience_explain.add_argument("--json", action="store_true", help="Output raw JSON")

    # hermes personal_assistant experience eval
    experience_eval = experience_subparsers.add_parser("eval", help="Run built-in recall experience suite")
    experience_eval.add_argument("--seed-demo", action="store_true", help="Seed demo memories before evaluation")
    experience_eval.add_argument("--session", default="experience-eval", help="Session ID")
    experience_eval.add_argument("--locale", "-l", default="zh", help="Language")
    experience_eval.add_argument("--json", action="store_true", help="Output raw JSON")

    # hermes personal_assistant diagnose
    diag_cmd = sub.add_parser("diagnose", help="Run system health diagnostics")
    diag_cmd.add_argument("--json", action="store_true", help="Output as JSON")
    diag_cmd.add_argument("--markdown", action="store_true", help="Output as Markdown")
    diag_cmd.add_argument("--verbose", action="store_true", help="Verbose output")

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

    # hermes personal_assistant opportunities actions
    actions_sub = opp_subparsers.add_parser("actions", help="Manage opportunity actions")
    actions_subparsers = actions_sub.add_subparsers(dest="actions_command", help="Action commands")

    # hermes personal_assistant opportunities actions plan <opportunity-id>
    actions_plan = actions_subparsers.add_parser("plan", help="Plan actions for an opportunity")
    actions_plan.add_argument("opportunity_id", type=int, help="Opportunity ID")

    # hermes personal_assistant opportunities actions list [--opportunity-id]
    actions_list = actions_subparsers.add_parser("list", help="List planned actions")
    actions_list.add_argument("--opportunity-id", type=int, help="Filter by opportunity ID")

    # hermes personal_assistant opportunities actions confirm <action-id>
    actions_confirm = actions_subparsers.add_parser("confirm", help="Confirm an action")
    actions_confirm.add_argument("action_id", type=int, help="Action ID to confirm")

    # hermes personal_assistant opportunities actions execute <action-id> [--yes]
    actions_execute = actions_subparsers.add_parser("execute", help="Execute a confirmed action")
    actions_execute.add_argument("action_id", type=int, help="Action ID to execute")
    actions_execute.add_argument("--yes", action="store_true", help="Skip confirmation prompt")

    # hermes personal_assistant opportunities actions cancel <action-id>
    actions_cancel = actions_subparsers.add_parser("cancel", help="Cancel a planned action")
    actions_cancel.add_argument("action_id", type=int, help="Action ID to cancel")

    # hermes personal_assistant persona
    persona_sub = sub.add_parser("persona", help="Manage personas")
    persona_subparsers = persona_sub.add_subparsers(dest="persona_command", help="Persona commands")

    # hermes personal_assistant persona list
    persona_list = persona_subparsers.add_parser("list", help="List available personas")
    persona_list.add_argument("--include-inactive", action="store_true", help="Include inactive personas")
    persona_list.add_argument("--locale", "-l", default="en", help="Language (en/zh)")

    # hermes personal_assistant persona get <key>
    persona_get = persona_subparsers.add_parser("get", help="Get persona details")
    persona_get.add_argument("persona_key", help="Persona key")
    persona_get.add_argument("--locale", "-l", default="en", help="Language (en/zh)")

    # hermes personal_assistant persona set <key>
    persona_set = persona_subparsers.add_parser("set", help="Set default or session persona")
    persona_set.add_argument("persona_key", help="Persona key")
    persona_set.add_argument("--default", action="store_true", help="Set as default persona")
    persona_set.add_argument("--session", help="Set for a specific session ID")
    persona_set.add_argument("--locale", "-l", default="en", help="Language (en/zh)")

    # hermes personal_assistant persona style <key>
    persona_style = persona_subparsers.add_parser("style", help="Update persona style")
    persona_style.add_argument("persona_key", help="Persona key")
    persona_style.add_argument("--tone", help="Tone setting")
    persona_style.add_argument("--verbosity", choices=["concise", "medium", "verbose"], help="Verbosity level")
    persona_style.add_argument("--initiative", choices=["gentle", "moderate", "action_oriented"], help="Initiative level")
    persona_style.add_argument("--user-address", help="How the persona addresses you")
    persona_style.add_argument("--locale", "-l", default="en", help="Language (en/zh)")

    # hermes personal_assistant persona preview <key>
    persona_preview = persona_subparsers.add_parser("preview", help="Preview persona injection")
    persona_preview.add_argument("persona_key", help="Persona key")
    persona_preview.add_argument("--limit", type=int, default=8, help="Max baseline memories")
    persona_preview.add_argument("--locale", "-l", default="en", help="Language (en/zh)")

    # hermes personal_assistant persona reset <key>
    persona_reset = persona_subparsers.add_parser("reset", help="Reset persona to factory defaults")
    persona_reset.add_argument("persona_key", help="Persona key to reset")
    persona_reset.add_argument("--locale", "-l", default="en", help="Language (en/zh)")

    # hermes personal_assistant persona create
    persona_create = persona_subparsers.add_parser("create", help="Create a custom persona")
    persona_create.add_argument("--key", "-k", required=True, help="Persona key (lowercase + digits/underscore)")
    persona_create.add_argument("--name", "-n", required=True, help="Display name")
    persona_create.add_argument("--description", "-d", default="", help="Persona description")
    persona_create.add_argument("--base-prompt", "-p", default="", help="Base system prompt for the persona")
    persona_create.add_argument("--tone", default="neutral", help="Tone setting")
    persona_create.add_argument("--verbosity", choices=["concise", "medium", "verbose"], default="medium", help="Verbosity level")
    persona_create.add_argument("--initiative", choices=["gentle", "moderate", "action_oriented"], default="moderate", help="Initiative level")
    persona_create.add_argument("--locale", "-l", default="en", help="Language (en/zh)")

    # hermes personal_assistant persona delete <key>
    persona_delete = persona_subparsers.add_parser("delete", help="Delete a custom persona")
    persona_delete.add_argument("persona_key", help="Persona key to delete")
    persona_delete.add_argument("--locale", "-l", default="en", help="Language (en/zh)")

    # hermes personal_assistant train
    train_sub = sub.add_parser("train", help="Batch memory training")
    train_subparsers = train_sub.add_subparsers(dest="train_command", help="Train commands")

    # hermes personal_assistant train scan <path>
    train_scan = train_subparsers.add_parser("scan", help="Scan path and extract candidate memories")
    train_scan.add_argument("path", help="File or directory to scan")
    train_scan.add_argument("--mode", default="auto", choices=["auto", "diary", "notes", "project", "chat", "mixed"], help="Scan mode")
    train_scan.add_argument("--since", help="Only scan files after this date")
    train_scan.add_argument("--until", help="Only scan files before this date")
    train_scan.add_argument("--git", action="store_true", help="Scan git history (project mode)")
    train_scan.add_argument("--max-files", type=int, default=0, help="Maximum files to scan")
    train_scan.add_argument("--max-bytes", type=int, default=0, help="Max bytes per file")
    train_scan.add_argument("--include", action="append", default=[], help="Glob patterns to include")
    train_scan.add_argument("--exclude", action="append", default=[], help="Glob patterns to exclude")
    train_scan.add_argument("--use-llm", action="store_true", help="Use LLM for semantic extraction")
    train_scan.add_argument("--dry-run", action="store_true", default=True, help="Dry run (default)")
    train_scan.add_argument("--apply", action="store_true", help="Apply safe candidates after scan")
    train_scan.add_argument("--locale", "-l", default="en", help="Language")

    # hermes personal_assistant train report <run_id>
    train_report = train_subparsers.add_parser("report", help="Show train run report")
    train_report.add_argument("run_id", help="Run ID")

    # hermes personal_assistant train apply <run_id>
    train_apply = train_subparsers.add_parser("apply", help="Apply train run writes")
    train_apply.add_argument("run_id", help="Run ID")
    train_apply.add_argument("--include-review", action="store_true", help="Include needs_review candidates")
    train_apply.add_argument("--approved-only", action="store_true", help="Only apply approved/edited candidates")

    # hermes personal_assistant train rollback <run_id>
    train_rollback = train_subparsers.add_parser("rollback", help="Rollback train run writes")
    train_rollback.add_argument("run_id", help="Run ID")

    # hermes personal_assistant train status <run_id>
    train_status = train_subparsers.add_parser("status", help="Show train run status")
    train_status.add_argument("run_id", help="Run ID")

    # hermes personal_assistant train list
    train_list = train_subparsers.add_parser("list", help="List train runs")
    train_list.add_argument("--limit", type=int, default=10, help="Max results")

    # hermes personal_assistant train candidates <run_id>
    train_candidates = train_subparsers.add_parser("candidates", help="List candidates for a run")
    train_candidates.add_argument("run_id", help="Run ID")
    train_candidates.add_argument("--status", choices=["planned", "needs_review", "approved", "rejected", "edited", "applied", "skipped"], help="Filter by decision status")
    train_candidates.add_argument("--limit", type=int, default=50, help="Max results")
    train_candidates.add_argument("--offset", type=int, default=0, help="Offset")

    # hermes personal_assistant train approve <candidate_id>
    train_approve = train_subparsers.add_parser("approve", help="Approve a candidate")
    train_approve.add_argument("candidate_id", type=int, help="Candidate ID")
    train_approve.add_argument("--reason", "-r", default="", help="Reason for approval")

    # hermes personal_assistant train reject <candidate_id>
    train_reject = train_subparsers.add_parser("reject", help="Reject a candidate")
    train_reject.add_argument("candidate_id", type=int, help="Candidate ID")
    train_reject.add_argument("--reason", "-r", default="", help="Reason for rejection")

    # hermes personal_assistant train edit <candidate_id>
    train_edit = train_subparsers.add_parser("edit", help="Edit a candidate")
    train_edit.add_argument("candidate_id", type=int, help="Candidate ID")
    train_edit.add_argument("--category", help="New category code")
    train_edit.add_argument("--content-zh", help="New Chinese content")
    train_edit.add_argument("--content-en", help="New English content")
    train_edit.add_argument("--reason", "-r", default="", help="Reason for edit")

    # hermes personal_assistant train reset <candidate_id>
    train_reset = train_subparsers.add_parser("reset", help="Reset a candidate decision to planned")
    train_reset.add_argument("candidate_id", type=int, help="Candidate ID")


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
    elif action == "persona":
        _handle_persona(provider, args)
    elif action == "train":
        _handle_train(provider, args)
    elif action == "experience":
        _handle_experience(provider, args)
    elif action == "diagnose":
        _handle_diagnose(provider, args)
    else:
        print("Usage: hermes personal_assistant [list|add|remove|stats|suggest|search|evolve|update|experience|train]")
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


def _handle_persona(provider, args) -> None:
    """Dispatch to persona subcommand handler."""
    persona_cmd = getattr(args, "persona_command", None)
    locale = get_locale_from_args(args)

    if persona_cmd == "list":
        result = provider.handle_tool_call("memory", {
            "action": "persona_list",
            "include_inactive": getattr(args, "include_inactive", False),
        })
    elif persona_cmd == "get":
        result = provider.handle_tool_call("memory", {
            "action": "persona_get",
            "persona_key": getattr(args, "persona_key", ""),
        })
    elif persona_cmd == "set":
        persona_key = getattr(args, "persona_key", "")
        is_default = getattr(args, "default", False)
        session_id = getattr(args, "session", None)
        if is_default:
            scope = "default"
        elif session_id:
            scope = "session"
        else:
            scope = "default"
        result = provider.handle_tool_call("memory", {
            "action": "persona_set",
            "persona_key": persona_key,
            "persona_scope": scope,
            "session_id": session_id or "",
        })
    elif persona_cmd == "style":
        persona_key = getattr(args, "persona_key", "")
        style = {}
        for field in ("tone", "verbosity", "initiative", "user_address"):
            val = getattr(args, field.replace("-", "_"), None)
            if val:
                style[field] = val
        result = provider.handle_tool_call("memory", {
            "action": "persona_update_style",
            "persona_key": persona_key,
            "style": style,
        })
    elif persona_cmd == "preview":
        result = provider.handle_tool_call("memory", {
            "action": "persona_preview",
            "persona_key": getattr(args, "persona_key", ""),
            "limit": getattr(args, "limit", 8),
        })
    elif persona_cmd == "reset":
        result = provider.handle_tool_call("memory", {
            "action": "persona_reset",
            "persona_key": getattr(args, "persona_key", ""),
        })
    elif persona_cmd == "create":
        result = provider.handle_tool_call("memory", {
            "action": "persona_create",
            "persona_key": getattr(args, "key", ""),
            "display_name": getattr(args, "name", ""),
            "description": getattr(args, "description", ""),
            "base_prompt": getattr(args, "base_prompt", ""),
            "tone": getattr(args, "tone", "neutral"),
            "verbosity": getattr(args, "verbosity", "medium"),
            "initiative": getattr(args, "initiative", "moderate"),
        })
    elif persona_cmd == "delete":
        result = provider.handle_tool_call("memory", {
            "action": "persona_delete",
            "persona_key": getattr(args, "persona_key", ""),
        })
    else:
        print("Usage: hermes personal_assistant persona [list|get|set|style|preview|reset|create|delete]")
        print("Run 'hermes personal_assistant persona list --help' for more options")
        return

    data = json.loads(result)
    print(json.dumps(data, ensure_ascii=False, indent=2))


def _handle_experience(provider, args) -> None:
    """Handle experience diagnostics subcommands."""
    command = getattr(args, "experience_command", None)
    locale = get_locale_from_args(args)

    if command == "explain":
        result = provider.handle_tool_call("memory", {
            "action": "diagnose_query",
            "query": getattr(args, "query", ""),
            "session_id": getattr(args, "session", "") or "cli-memory",
            "locale": locale,
        })
        data = json.loads(result)
        if getattr(args, "json", False):
            print(json.dumps(data, ensure_ascii=False, indent=2))
            return
        _print_experience_explain(data)
    elif command == "eval":
        result = provider.handle_tool_call("memory", {
            "action": "experience_eval",
            "seed_demo": bool(getattr(args, "seed_demo", False)),
            "session_id": getattr(args, "session", "") or "experience-eval",
            "locale": locale,
        })
        data = json.loads(result)
        if getattr(args, "json", False):
            print(json.dumps(data, ensure_ascii=False, indent=2))
            return
        _print_experience_eval(data)
    else:
        print("Usage: hermes personal_assistant experience [explain|eval]")
        print("Run 'hermes personal_assistant experience explain --help' for more options")


def _print_experience_explain(data: dict) -> None:
    if not data.get("success"):
        print(f"Error: {data.get('error', 'diagnosis_failed')}", file=sys.stderr)
        return

    decision = "inject" if data.get("should_inject") else "skip"
    print("\n=== Memory Recall Diagnosis ===")
    print(f"Decision: {decision} ({data.get('reason', 'unknown')})")
    print(f"Results: {data.get('result_count', 0)}")
    print(f"Context chars: {data.get('context_char_count', 0)}")

    context = str(data.get("context", "") or "").strip()
    if context:
        print("\nContext:")
        print(context)

    recommendations = data.get("recommendations", []) or []
    if recommendations:
        print("\nRecommendations:")
        for item in recommendations:
            print(f"- {item}")
    print()


def _print_experience_eval(data: dict) -> None:
    if not data.get("success"):
        print(f"Error: {data.get('error', 'experience_eval_failed')}", file=sys.stderr)
        return

    print("\n=== Memory Experience Eval ===")
    print(f"Score: {data.get('score', 0):.3f}")
    print(f"Passed: {data.get('passed_count', 0)}/{data.get('scenario_count', 0)}")

    scenarios = data.get("scenarios", []) or []
    if scenarios:
        print("\nScenarios:")
        for scenario in scenarios:
            status = "PASS" if scenario.get("passed") else "FAIL"
            print(f"- {status} {scenario.get('name', 'unknown')} ({scenario.get('reason', 'unknown')})")

    recommendations = data.get("recommendations", []) or []
    if recommendations:
        print("\nRecommendations:")
        for item in recommendations:
            print(f"- {item}")
    print()


def _handle_diagnose(provider, args) -> None:
    """Handle system health diagnostics command."""
    from plugins.memory.personal_assistant.system_diagnostics import (
        run_health_check,
        format_health_report_text,
        format_health_report_json,
        format_health_report_markdown,
    )

    try:
        report = run_health_check(provider)
    except Exception as e:
        print(f"Error: Failed to run system diagnostics: {e}", file=__import__("sys").stderr)
        __import__("sys").exit(1)

    verbose = getattr(args, "verbose", False)

    if getattr(args, "json", False):
        print(format_health_report_json(report))
    elif getattr(args, "markdown", False):
        print(format_health_report_markdown(report))
    else:
        text = format_health_report_text(report)
        if verbose:
            text += "\n\n--- Verbose Details ---"
            for name, check in report.checks.items():
                text += f"\n\n[{name}] status={check.status}"
                for k, v in check.details.items():
                    text += f"\n  {k}: {v}"
        print(text)


def _handle_train(provider, args) -> None:
    """Handle train subcommands."""
    train_cmd = getattr(args, "train_command", None)
    if train_cmd is None:
        print("Usage: hermes personal_assistant train [scan|report|apply|rollback|status|list]")
        print("Run 'hermes personal_assistant train scan --help' for more options")
        return

    if train_cmd == "scan":
        result = provider.handle_tool_call("memory", {
            "action": "train_scan",
            "path": getattr(args, "path", ""),
            "mode": getattr(args, "mode", "auto"),
            "dry_run": getattr(args, "dry_run", True),
            "since": getattr(args, "since", ""),
            "until": getattr(args, "until", ""),
            "max_files": getattr(args, "max_files", 0),
            "use_llm": getattr(args, "use_llm", False),
        })
    elif train_cmd == "report":
        result = provider.handle_tool_call("memory", {
            "action": "train_report",
            "run_id": getattr(args, "run_id", ""),
        })
    elif train_cmd == "apply":
        result = provider.handle_tool_call("memory", {
            "action": "train_apply",
            "run_id": getattr(args, "run_id", ""),
            "include_review": getattr(args, "include_review", False),
            "approved_only": getattr(args, "approved_only", False),
        })
    elif train_cmd == "rollback":
        result = provider.handle_tool_call("memory", {
            "action": "train_rollback",
            "run_id": getattr(args, "run_id", ""),
        })
    elif train_cmd == "status":
        result = provider.handle_tool_call("memory", {
            "action": "train_status",
            "run_id": getattr(args, "run_id", ""),
        })
    elif train_cmd == "list":
        result = provider.handle_tool_call("memory", {
            "action": "train_list",
            "limit": getattr(args, "limit", 10),
        })
    elif train_cmd == "candidates":
        result = provider.handle_tool_call("memory", {
            "action": "train_candidates",
            "run_id": getattr(args, "run_id", ""),
            "status": getattr(args, "status", None),
            "limit": getattr(args, "limit", 50),
            "offset": getattr(args, "offset", 0),
        })
    elif train_cmd == "approve":
        content_zh = getattr(args, "content_zh", None)
        content_en = getattr(args, "content_en", None)
        content = None
        if content_zh or content_en:
            content = {}
            if content_zh:
                content["zh"] = content_zh
            if content_en:
                content["en"] = content_en
        result = provider.handle_tool_call("memory", {
            "action": "train_candidate_approve",
            "candidate_id": getattr(args, "candidate_id", 0),
            "reason": getattr(args, "reason", ""),
        })
    elif train_cmd == "reject":
        result = provider.handle_tool_call("memory", {
            "action": "train_candidate_reject",
            "candidate_id": getattr(args, "candidate_id", 0),
            "reason": getattr(args, "reason", ""),
        })
    elif train_cmd == "edit":
        content = None
        content_zh = getattr(args, "content_zh", None)
        content_en = getattr(args, "content_en", None)
        if content_zh or content_en:
            content = {}
            if content_zh:
                content["zh"] = content_zh
            if content_en:
                content["en"] = content_en
        result = provider.handle_tool_call("memory", {
            "action": "train_candidate_edit",
            "candidate_id": getattr(args, "candidate_id", 0),
            "category_code": getattr(args, "category", None),
            "content": content,
            "reason": getattr(args, "reason", ""),
        })
    elif train_cmd == "reset":
        result = provider.handle_tool_call("memory", {
            "action": "train_candidate_reset",
            "candidate_id": getattr(args, "candidate_id", 0),
        })
    else:
        print(f"Unknown train command: {train_cmd}")
        return

    data = json.loads(result)
    print(json.dumps(data, ensure_ascii=False, indent=2))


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

    elif opp_cmd == "actions":
        _handle_opportunity_actions(provider, args)

    else:
        print("Usage: hermes personal_assistant opportunities [list|scan|dismiss|snooze|accept|complete|actions]")
        print("Run 'hermes personal_assistant opportunities list --help' for more options")



def _handle_opportunity_actions(provider, args) -> None:
    """Dispatch to opportunity action subcommands."""
    actions_cmd = getattr(args, "actions_command", None)
    locale = get_locale_from_args(args)

    if actions_cmd == "plan":
        _handle_actions_plan(provider, args)
    elif actions_cmd == "list":
        _handle_actions_list(provider, args)
    elif actions_cmd == "confirm":
        _handle_actions_confirm(provider, args)
    elif actions_cmd == "execute":
        _handle_actions_execute(provider, args)
    elif actions_cmd == "cancel":
        _handle_actions_cancel(provider, args)
    else:
        print("Usage: hermes personal_assistant opportunities actions [plan|list|confirm|execute|cancel]")
        print("Run 'hermes personal_assistant opportunities actions plan --help' for more options")


def _handle_actions_plan(provider, args) -> None:
    """Handle opportunity actions plan command."""
    opp_id = getattr(args, "opportunity_id")
    result = provider.handle_tool_call("personal_assistant", {
        "action": "opportunity_action_plan",
        "opportunity_id": opp_id,
    })
    data = json.loads(result)
    if data.get("success"):
        actions = data.get("actions", [])
        if actions:
            print(f"Planned {len(actions)} action(s) for opportunity #{opp_id}:")
            print()
            for a in actions:
                print(f"  Action #{a.get('id', '?')}: {a.get('title', '')}")
                print(f"  Status: {a.get('status', '?')}")
                print(f"  Risk: {a.get('risk_level', '?')}")
                missing = a.get('missing_capabilities', [])
                if missing:
                    print(f"  Missing: {', '.join(missing)}")
                print(f"  Prompt: {a.get('confirmation_prompt', '')}")
                print()
        else:
            print("No actions could be planned for this opportunity.")
    else:
        error = data.get("error", {})
        print(f"Error planning actions: {error.get('message', str(data))}", file=sys.stderr)
        sys.exit(1)


def _handle_actions_list(provider, args) -> None:
    """Handle opportunity actions list command."""
    opp_id = getattr(args, "opportunity_id", None)
    call_args = {
        "action": "opportunity_action_list",
    }
    if opp_id is not None:
        call_args["opportunity_id"] = opp_id

    result = provider.handle_tool_call("personal_assistant", call_args)
    data = json.loads(result)
    if data.get("success"):
        actions = data.get("actions", [])
        if not actions:
            print("No opportunity actions found.")
            return

        print(f"Found {len(actions)} action(s):")
        print(f"{'ID':<6} {'Type':<22} {'Status':<14} {'Title'}")
        print("-" * 66)
        for a in actions:
            print(f"{a.get('id', 0):<6} {a.get('action_type', ''):<22} {a.get('status', ''):<14} {a.get('title', '')}")
    else:
        error = data.get("error", {})
        print(f"Error listing actions: {error.get('message', str(data))}", file=sys.stderr)
        sys.exit(1)


def _handle_actions_confirm(provider, args) -> None:
    """Handle opportunity actions confirm command."""
    action_id = getattr(args, "action_id")
    result = provider.handle_tool_call("personal_assistant", {
        "action": "opportunity_action_confirm",
        "action_id": action_id,
        "confirm": True,
    })
    data = json.loads(result)
    if data.get("success"):
        action = data.get("action", {})
        print(f"Action #{action_id} confirmed.")
        print(f"Title: {action.get('title', '')}")
        print(f"Status: {action.get('status', '?')}")
        print(f"Run 'hermes personal_assistant opportunities actions execute {action_id} [--yes]' to execute.")
    else:
        error = data.get("error", {})
        print(f"Error confirming action: {error.get('message', str(data))}", file=sys.stderr)
        sys.exit(1)


def _handle_actions_execute(provider, args) -> None:
    """Handle opportunity actions execute command."""
    action_id = getattr(args, "action_id")
    auto_yes = getattr(args, "yes", False)

    # Execute directly — provider handles confirm logic internally
    result = provider.handle_tool_call("personal_assistant", {
        "action": "opportunity_action_execute",
        "action_id": action_id,
        "confirm": auto_yes,
    })
    data = json.loads(result)

    if data.get("success"):
        print(f"Action #{action_id} completed successfully.")
        result_data = data.get("result", {})
        if result_data:
            print(f"Result: {json.dumps(result_data, ensure_ascii=False)}")
    elif data.get("error", {}).get("code") == "opportunity_action_not_found":
        print(f"Action #{action_id} not found.", file=sys.stderr)
        sys.exit(1)
    elif data.get("status") == "needs_setup":
        missing = data.get("missing_capabilities", [])
        print(f"Needs setup: {', '.join(missing)}")
        print(data.get("message", "当前无法直接完成，启用对应能力后可继续执行该动作。"))
    elif data.get("status") == "blocked":
        print(f"Action blocked: {data.get('message', '')}")
        sys.exit(1)
    elif data.get("status") in ("planned", "confirmed"):
        print(f"Confirmation needed for action #{action_id}.")
        print(f"Prompt: {data.get('confirmation_prompt', '')}")
        print(f"Run with --yes to confirm and execute.")
    else:
        print(f"Execution failed: {data.get('message', str(data))}", file=sys.stderr)
        sys.exit(1)


def _handle_actions_cancel(provider, args) -> None:
    """Handle opportunity actions cancel command."""
    action_id = getattr(args, "action_id")
    result = provider.handle_tool_call("personal_assistant", {
        "action": "opportunity_action_cancel",
        "action_id": action_id,
    })
    data = json.loads(result)
    if data.get("success"):
        print(f"Action #{action_id} cancelled.")
        return
    else:
        error = data.get("error", {})
        print(f"Error cancelling action: {error.get('message', str(data))}", file=sys.stderr)
        sys.exit(1)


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
