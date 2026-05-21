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


# ============================================================================
# Handler Functions
# ============================================================================


def _handle_list(args: dict) -> str:
    prov = _get_provider()
    return prov.handle_tool_call("personal_assistant", {
        "action": "list",
        "category": args.get("category"),
        "locale": args.get("locale", "en"),
    })


def _handle_add(args: dict) -> str:
    content_en = args.get("content_en", "")
    if not content_en:
        return json.dumps({"error": "content_en is required", "code": "MISSING_PARAM"})
    prov = _get_provider()
    return prov.handle_tool_call("memory", {
        "action": "add",
        "content_en": content_en,
        "content_zh": args.get("content_zh", content_en),
        "category_code": args.get("category_code", "personal_basic"),
        "tags": args.get("tags", []),
    })


def _handle_search(args: dict) -> str:
    query = args.get("query", "")
    if not query:
        return json.dumps({"error": "query is required", "code": "MISSING_PARAM"})
    prov = _get_provider()
    return prov.handle_tool_call("personal_assistant", {
        "action": "search",
        "query": query,
        "locale": args.get("locale", "en"),
    })


def _handle_stats(args: dict) -> str:
    prov = _get_provider()
    return prov.handle_tool_call("personal_assistant", {
        "action": "stats",
        "locale": args.get("locale", "en"),
    })


def _handle_update(args: dict) -> str:
    fact_id = args.get("fact_id", "")
    if not fact_id:
        return json.dumps({"error": "fact_id is required", "code": "MISSING_PARAM"})
    prov = _get_provider()
    updates = {}
    if args.get("content_en"):
        updates["content"] = {"en": args["content_en"]}
    if args.get("content_zh"):
        if "content" not in updates:
            updates["content"] = {}
        updates["content"]["zh"] = args["content_zh"]
    if args.get("category_code"):
        updates["category"] = args["category_code"]
    if not updates:
        return json.dumps({"error": "At least one of content_en, content_zh, or category_code required"})
    return prov.handle_tool_call("personal_assistant", {
        "action": "update",
        "fact_id": fact_id,
        "updates": updates,
    })


def _handle_remove(args: dict) -> str:
    fact_id = args.get("fact_id", "")
    if not fact_id:
        return json.dumps({"error": "fact_id is required", "code": "MISSING_PARAM"})
    prov = _get_provider()
    return prov.handle_tool_call("personal_assistant", {
        "action": "remove",
        "fact_id": fact_id,
    })


def _handle_suggest(args: dict) -> str:
    prov = _get_provider()
    return prov.handle_tool_call("personal_assistant", {
        "action": "suggest",
        "time_of_day": args.get("time_of_day", ""),
        "day_of_week": args.get("day_of_week", ""),
        "locale": args.get("locale", "en"),
    })


def _handle_evolve(args: dict) -> str:
    prov = _get_provider()
    return prov.handle_tool_call("personal_assistant", {
        "action": "evolve",
    })


# --- Person handlers ---


def _handle_person_add(args: dict) -> str:
    prov = _get_provider()
    call_args = {
        "action": "person_add",
        "name": args.get("name", ""),
        "relation": args.get("relation", ""),
        "locale": args.get("locale", "en"),
    }
    if args.get("aliases"):
        call_args["aliases"] = args["aliases"]
    if args.get("note"):
        call_args["note"] = args["note"]
    return prov.handle_tool_call("personal_assistant", call_args)


def _handle_person_list(args: dict) -> str:
    prov = _get_provider()
    call_args = {
        "action": "person_list",
        "locale": args.get("locale", "en"),
    }
    if args.get("relation"):
        call_args["relation"] = args["relation"]
    if args.get("query"):
        call_args["query"] = args["query"]
    if args.get("include_aliases"):
        call_args["include_aliases"] = True
    call_args["limit"] = args.get("limit", 50)
    return prov.handle_tool_call("personal_assistant", call_args)


def _handle_person_show(args: dict) -> str:
    prov = _get_provider()
    call_args = {
        "action": "person_show",
        "locale": args.get("locale", "en"),
    }
    if args.get("name"):
        call_args["name"] = args["name"]
    if args.get("id"):
        call_args["id"] = args["id"]
    if args.get("include_memories"):
        call_args["include_memories"] = True
    if args.get("include_history"):
        call_args["include_history"] = True
    return prov.handle_tool_call("personal_assistant", call_args)


# --- Opportunity handlers ---


def _handle_opportunity_list(args: dict) -> str:
    prov = _get_provider()
    return prov.handle_tool_call("memory", {
        "action": "opportunity_list",
        "limit": args.get("limit", 10),
        "opportunity_type": args.get("opportunity_type"),
        "locale": args.get("locale", "en"),
    })


def _handle_opportunity_scan(args: dict) -> str:
    prov = _get_provider()
    return prov.handle_tool_call("memory", {
        "action": "opportunity_scan",
        "locale": args.get("locale", "en"),
    })


def _handle_opportunity_dismiss(args: dict) -> str:
    prov = _get_provider()
    return prov.handle_tool_call("memory", {
        "action": "opportunity_dismiss",
        "opportunity_id": args.get("opportunity_id", 0),
    })


def _handle_opportunity_snooze(args: dict) -> str:
    prov = _get_provider()
    return prov.handle_tool_call("memory", {
        "action": "opportunity_snooze",
        "opportunity_id": args.get("opportunity_id", 0),
        "snooze_until": args.get("snooze_until", ""),
    })


def _handle_opportunity_accept(args: dict) -> str:
    prov = _get_provider()
    return prov.handle_tool_call("memory", {
        "action": "opportunity_accept",
        "opportunity_id": args.get("opportunity_id", 0),
    })


def _handle_opportunity_complete(args: dict) -> str:
    prov = _get_provider()
    return prov.handle_tool_call("memory", {
        "action": "opportunity_complete",
        "opportunity_id": args.get("opportunity_id", 0),
    })


def _handle_opportunity_action_plan(args: dict) -> str:
    prov = _get_provider()
    return prov.handle_tool_call("personal_assistant", {
        "action": "opportunity_action_plan",
        "opportunity_id": args.get("opportunity_id", 0),
    })


def _handle_opportunity_action_list(args: dict) -> str:
    prov = _get_provider()
    call_args = {"action": "opportunity_action_list"}
    if args.get("opportunity_id"):
        call_args["opportunity_id"] = args["opportunity_id"]
    return prov.handle_tool_call("personal_assistant", call_args)


def _handle_opportunity_action_confirm(args: dict) -> str:
    prov = _get_provider()
    return prov.handle_tool_call("personal_assistant", {
        "action": "opportunity_action_confirm",
        "action_id": args.get("action_id", 0),
        "confirm": True,
    })


def _handle_opportunity_action_execute(args: dict) -> str:
    prov = _get_provider()
    return prov.handle_tool_call("personal_assistant", {
        "action": "opportunity_action_execute",
        "action_id": args.get("action_id", 0),
        "confirm": args.get("confirm", False),
    })


def _handle_opportunity_action_cancel(args: dict) -> str:
    prov = _get_provider()
    return prov.handle_tool_call("personal_assistant", {
        "action": "opportunity_action_cancel",
        "action_id": args.get("action_id", 0),
    })


# --- Persona handlers ---


def _handle_persona_list(args: dict) -> str:
    prov = _get_provider()
    return prov.handle_tool_call("memory", {
        "action": "persona_list",
        "include_inactive": args.get("include_inactive", False),
    })


def _handle_persona_get(args: dict) -> str:
    prov = _get_provider()
    return prov.handle_tool_call("memory", {
        "action": "persona_get",
        "persona_key": args.get("persona_key", ""),
    })


def _handle_persona_set(args: dict) -> str:
    prov = _get_provider()
    scope = args.get("persona_scope", "default")
    if args.get("default"):
        scope = "default"
    elif args.get("session_id"):
        scope = "session"
    return prov.handle_tool_call("memory", {
        "action": "persona_set",
        "persona_key": args.get("persona_key", ""),
        "persona_scope": scope,
        "session_id": args.get("session_id", ""),
    })


def _handle_persona_style(args: dict) -> str:
    prov = _get_provider()
    style = {}
    for k in ("tone", "verbosity", "initiative", "user_address"):
        if k in args and args[k]:
            style[k] = args[k]
    return prov.handle_tool_call("memory", {
        "action": "persona_update_style",
        "persona_key": args.get("persona_key", ""),
        "style": style,
    })


def _handle_persona_preview(args: dict) -> str:
    prov = _get_provider()
    return prov.handle_tool_call("memory", {
        "action": "persona_preview",
        "persona_key": args.get("persona_key", ""),
        "limit": args.get("limit", 8),
    })


def _handle_persona_reset(args: dict) -> str:
    prov = _get_provider()
    return prov.handle_tool_call("memory", {
        "action": "persona_reset",
        "persona_key": args.get("persona_key", ""),
    })


def _handle_persona_create(args: dict) -> str:
    prov = _get_provider()
    return prov.handle_tool_call("memory", {
        "action": "persona_create",
        "persona_key": args.get("persona_key", ""),
        "display_name": args.get("display_name", ""),
        "description": args.get("description", ""),
        "base_prompt": args.get("base_prompt", ""),
        "tone": args.get("tone", "neutral"),
        "verbosity": args.get("verbosity", "medium"),
        "initiative": args.get("initiative", "moderate"),
    })


def _handle_persona_delete(args: dict) -> str:
    prov = _get_provider()
    return prov.handle_tool_call("memory", {
        "action": "persona_delete",
        "persona_key": args.get("persona_key", ""),
    })


def _handle_persona_status(args: dict) -> str:
    prov = _get_provider()
    return prov.handle_tool_call("memory", {
        "action": "persona_status",
    })


# --- Train handlers ---


def _handle_train_scan(args: dict) -> str:
    prov = _get_provider()
    return prov.handle_tool_call("memory", {
        "action": "train_scan",
        "path": args.get("path", ""),
        "mode": args.get("mode", "auto"),
        "dry_run": args.get("dry_run", True),
        "since": args.get("since", ""),
        "until": args.get("until", ""),
        "max_files": args.get("max_files", 0),
        "use_llm": args.get("use_llm", False),
    })


def _handle_train_report(args: dict) -> str:
    prov = _get_provider()
    return prov.handle_tool_call("memory", {
        "action": "train_report",
        "run_id": args.get("run_id", ""),
    })


def _handle_train_apply(args: dict) -> str:
    prov = _get_provider()
    return prov.handle_tool_call("memory", {
        "action": "train_apply",
        "run_id": args.get("run_id", ""),
        "include_review": args.get("include_review", False),
        "approved_only": args.get("approved_only", False),
    })


def _handle_train_rollback(args: dict) -> str:
    prov = _get_provider()
    return prov.handle_tool_call("memory", {
        "action": "train_rollback",
        "run_id": args.get("run_id", ""),
    })


def _handle_train_status(args: dict) -> str:
    prov = _get_provider()
    return prov.handle_tool_call("memory", {
        "action": "train_status",
        "run_id": args.get("run_id", ""),
    })


def _handle_train_list(args: dict) -> str:
    prov = _get_provider()
    return prov.handle_tool_call("memory", {
        "action": "train_list",
        "limit": args.get("limit", 10),
    })


def _handle_train_candidates(args: dict) -> str:
    prov = _get_provider()
    return prov.handle_tool_call("memory", {
        "action": "train_candidates",
        "run_id": args.get("run_id", ""),
        "status": args.get("status"),
        "limit": args.get("limit", 50),
        "offset": args.get("offset", 0),
    })


def _handle_train_candidate_approve(args: dict) -> str:
    prov = _get_provider()
    return prov.handle_tool_call("memory", {
        "action": "train_candidate_approve",
        "candidate_id": args.get("candidate_id", 0),
        "reason": args.get("reason", ""),
    })


def _handle_train_candidate_reject(args: dict) -> str:
    prov = _get_provider()
    return prov.handle_tool_call("memory", {
        "action": "train_candidate_reject",
        "candidate_id": args.get("candidate_id", 0),
        "reason": args.get("reason", ""),
    })


def _handle_train_candidate_edit(args: dict) -> str:
    prov = _get_provider()
    call_args = {
        "action": "train_candidate_edit",
        "candidate_id": args.get("candidate_id", 0),
        "reason": args.get("reason", ""),
    }
    if args.get("category_code"):
        call_args["category_code"] = args["category_code"]
    content = {}
    if args.get("content_zh"):
        content["zh"] = args["content_zh"]
    if args.get("content_en"):
        content["en"] = args["content_en"]
    if content:
        call_args["content"] = content
    return prov.handle_tool_call("memory", call_args)


def _handle_train_candidate_reset(args: dict) -> str:
    prov = _get_provider()
    return prov.handle_tool_call("memory", {
        "action": "train_candidate_reset",
        "candidate_id": args.get("candidate_id", 0),
    })


# --- System diagnostic handlers ---


def _handle_system_status(args: dict) -> str:
    """Return full system status: embeddings, LLM, opportunities, FTS, etc."""
    prov = _get_provider()

    status = {
        "success": True,
        "memory_system": {},
        "embedding": {},
        "llm": {},
        "opportunities": {},
        "search": {},
        "persona": {},
        "configuration": {},
    }

    # Memory system stats
    try:
        stats_raw = prov.handle_tool_call("personal_assistant", {
            "action": "stats",
            "locale": "zh",
        })
        status["memory_system"] = json.loads(stats_raw)
    except Exception as e:
        status["memory_system"] = {"error": str(e)}

    # Embedding status (use dedicated method)
    try:
        embedding_status = prov.get_embedding_status()
        status["embedding"] = embedding_status
    except Exception as e:
        status["embedding"] = {"error": str(e)}

    # LLM status (use dedicated method)
    try:
        llm_status = prov.get_llm_status()
        status["llm"] = llm_status
    except Exception as e:
        status["llm"] = {"error": str(e)}

    # Opportunity system status
    try:
        opp_raw = prov.handle_tool_call("memory", {
            "action": "opportunity_list",
            "limit": 5,
            "locale": "zh",
        })
        opp_data = json.loads(opp_raw)
        status["opportunities"] = {
            "system_enabled": True,
            "active_count": len(opp_data.get("opportunities", [])),
            "trigger_description": (
                "Opportunities are discovered during sync_turn() and can also be "
                "triggered manually via opportunity_scan. The system checks for new "
                "opportunities on each conversation turn when enough memory data exists."
            ),
        }
        if opp_data.get("success"):
            status["opportunities"]["recent"] = opp_data.get("opportunities", [])
    except Exception as e:
        status["opportunities"] = {"error": str(e)}

    # Search/FTS status
    try:
        search_index = getattr(prov, "_search_index", None)
        if search_index:
            status["search"] = {
                "fts5_available": search_index.is_available() if hasattr(search_index, "is_available") else "unknown",
                "type": "FTS5 + CJK n-gram",
            }
        semantic_index = getattr(prov, "_semantic_index", None)
        if semantic_index:
            status["search"]["semantic_available"] = semantic_index.is_available() if hasattr(semantic_index, "is_available") else "unknown"
    except Exception as e:
        status["search"] = {"error": str(e)}

    # Persona status
    try:
        persona_raw = prov.handle_tool_call("memory", {"action": "persona_status"})
        status["persona"] = json.loads(persona_raw)
    except Exception:
        try:
            persona_raw = prov.handle_tool_call("memory", {"action": "persona_list"})
            status["persona"] = json.loads(persona_raw)
        except Exception as e:
            status["persona"] = {"error": str(e)}

    # Configuration summary
    status["configuration"] = {
        "hermes_home": str(getattr(prov, "_hermes_home", "unknown")),
        "storage_path": str(getattr(prov, "_storage_path", "unknown")),
        "locale": getattr(prov, "_locale", "zh"),
        "initialized": getattr(prov, "_initialized", False),
    }

    return json.dumps(status, ensure_ascii=False, indent=2)


def _handle_embedding_status(args: dict) -> str:
    """Dedicated embedding status tool."""
    prov = _get_provider()
    try:
        status = prov.get_embedding_status()
        return json.dumps(status, ensure_ascii=False, indent=2)
    except Exception as e:
        return json.dumps({"success": False, "error": str(e)})


def _handle_llm_status(args: dict) -> str:
    """Dedicated LLM status tool."""
    prov = _get_provider()
    try:
        status = prov.get_llm_status()
        return json.dumps(status, ensure_ascii=False, indent=2)
    except Exception as e:
        return json.dumps({"success": False, "error": str(e)})


def _handle_opportunity_status(args: dict) -> str:
    """Dedicated opportunity status tool."""
    prov = _get_provider()
    try:
        status = prov.get_opportunity_status()
        return json.dumps(status, ensure_ascii=False, indent=2)
    except Exception as e:
        return json.dumps({"success": False, "error": str(e)})


def _handle_fts_status(args: dict) -> str:
    """FTS5 search index status tool."""
    prov = _get_provider()
    try:
        status = prov.get_fts_status()
        return json.dumps(status, ensure_ascii=False, indent=2)
    except Exception as e:
        return json.dumps({"success": False, "error": str(e)})


def _handle_persona_guide(args: dict) -> str:
    """Return comprehensive persona usage guide."""
    guide = {
        "success": True,
        "title": "人设系统使用指南 - Persona System Guide",
        "overview": (
            "人设系统让你可以定制 Hermes 的行为风格、记忆检索策略和交互方式。"
            "内置三个人设分别适用于不同场景，你也可以创建自定义人设。"
        ),
        "builtin_personas": {
            "ai_companion": {
                "name": "AI 伴侣",
                "description": "温暖、亲切的伙伴风格，适合日常聊天和情感交流",
                "best_for": ["日常对话", "情感支持", "闲聊互动"],
                "tone": "warm",
                "verbosity": "medium",
                "initiative": "moderate",
                "quick_switch": '使用 memory_persona_set persona_key="ai_companion" 切换',
            },
            "life_manager": {
                "name": "生活管家",
                "description": "高效、务实的管理风格，适合处理任务和规划",
                "best_for": ["任务管理", "日程规划", "项目跟踪"],
                "tone": "neutral",
                "verbosity": "concise",
                "initiative": "action_oriented",
                "quick_switch": '使用 memory_persona_set persona_key="life_manager" 切换',
            },
            "intern": {
                "name": "实习生",
                "description": "虚心、好奇的学习风格，适合探索和问答",
                "best_for": ["学习探索", "问题解答", "代码研究"],
                "tone": "neutral",
                "verbosity": "verbose",
                "initiative": "gentle",
                "quick_switch": '使用 memory_persona_set persona_key="intern" 切换',
            },
        },
        "how_to_switch_persona": {
            "quick_switch": "使用 memory_persona_set 工具，传入 persona_key 即可切换",
            "set_as_default": "添加 persona_scope='default' 使该人设成为默认",
            "set_for_session": "添加 persona_scope='session' 和 session_id 使该人设在当前会话生效",
            "check_current": "使用 memory_persona_status 查看当前激活的人设",
            "list_all": "使用 memory_persona_list 查看所有可用人设",
            "preview_effect": "使用 memory_persona_preview 预览人设激活后的 system prompt 效果",
        },
        "how_to_customize": {
            "step1_adjust_style": (
                "使用 memory_persona_style 调整当前人设的风格参数:\n"
                "  - tone: 语气 (warm/neutral/professional/playful)\n"
                "  - verbosity: 详细程度 (concise/medium/verbose)\n"
                "  - initiative: 主动性 (gentle/moderate/action_oriented)\n"
                "  - user_address: 称谓 (如 小马、老板、buddy)"
            ),
            "step2_create_custom": (
                "使用 memory_persona_create 创建全新的人设:\n"
                '  - persona_key: 唯一标识符，如 "my_coach"\n'
                '  - display_name: 显示名称，如 "我的教练"\n'
                "  - description: 人设描述\n"
                "  - base_prompt: 基础系统提示词\n"
                "  - tone/verbosity/initiative: 风格参数"
            ),
            "step3_reset": (
                "使用 memory_persona_reset 将人设重置为出厂默认配置。"
                "仅重置风格覆盖，不会删除人设本身。"
            ),
            "step4_delete": (
                "使用 memory_persona_delete 删除自定义人设。"
                "内置人设不可删除。"
            ),
        },
        "common_scenarios": [
            {
                "scenario": "想要助手更温暖亲切",
                "solution": "切换为 ai_companion 人设并自定义 user_address",
                "commands": [
                    'memory_persona_set persona_key="ai_companion" persona_scope="default"',
                    'memory_persona_style persona_key="ai_companion" user_address="小马"',
                ],
            },
            {
                "scenario": "需要高效的任务管理助手",
                "solution": "切换为 life_manager 人设",
                "commands": [
                    'memory_persona_set persona_key="life_manager" persona_scope="default"',
                ],
            },
            {
                "scenario": "创建一个专属的学习教练",
                "solution": "创建自定义人设并设置风格",
                "commands": [
                    'memory_persona_create persona_key="study_coach" display_name="学习教练" description="帮助我高效学习和总结知识" base_prompt="你是一位专业的学习教练，帮助用户理解和掌握新知识。" tone="professional" verbosity="verbose"',
                    'memory_persona_set persona_key="study_coach" persona_scope="default"',
                ],
            },
            {
                "scenario": "临时切换人设体验效果",
                "solution": "先预览再切换，不满意可重置",
                "commands": [
                    'memory_persona_preview persona_key="intern"',
                    'memory_persona_set persona_key="intern" persona_scope="session"',
                    'memory_persona_reset persona_key="intern"',  # 如果效果不理想
                ],
            },
        ],
        "tips": [
            "切换人设不会丢失已有记忆，记忆与人设是独立的",
            "使用 memory_persona_preview 可以在切换前预览效果",
            "自定义人设的 key 只能包含小写字母、数字和下划线",
            "persona_scope='default' 的设置会持久化，session 仅在当前会话有效",
            "可以随时用 memory_persona_reset 恢复出厂默认配置",
            "人设的 user_address 会体现在 Hermes 称呼你的方式中",
        ],
    }
    return json.dumps(guide, ensure_ascii=False, indent=2)


def _handle_system_health(args: dict) -> str:
    """Return a comprehensive system health check report."""
    from plugins.memory.personal_assistant.system_diagnostics import (
        run_health_check,
        format_health_report_json,
    )
    prov = _get_provider()
    report = run_health_check(prov)
    return format_health_report_json(report)


def _handle_quick_setup(args: dict) -> str:
    """Generate environment variable setup instructions for the given provider."""
    from plugins.memory.personal_assistant.system_diagnostics import generate_env_template

    component = args.get("component", "all")
    provider = args.get("provider", "")

    if component == "persona":
        persona_key = args.get("persona_key", "intern")
        return json.dumps({
            "success": True,
            "component": "persona",
            "instructions": (
                f"在 Hermes 会话中运行: /persona set {persona_key} --default\n"
                f"或者使用 MCP 工具: memory_persona_set(key=\"{persona_key}\", scope=\"default\")"
            ),
            "next_steps": [
                f"设置 {persona_key} 人设为默认",
                "重启会话或使用 /persona set {persona_key} --session 立即生效",
            ],
        }, ensure_ascii=False)
    elif component == "llm":
        provider = provider or "minimax"
        template = generate_env_template(provider)
        return json.dumps({
            "success": True,
            "component": "llm",
            "provider": provider,
            "env_template": template,
            "next_steps": [
                f"将上面的环境变量添加到 ~/.zshrc 或 ~/.bashrc",
                f"重启 Hermes 会话以生效",
                f"运行 memory_system_health 验证配置",
            ],
        }, ensure_ascii=False)
    elif component == "embeddings":
        provider = provider or "minimax"
        return json.dumps({
            "success": True,
            "component": "embeddings",
            "instructions": (
                "嵌入功能会自动使用与 LLM 相同提供者的 API。\n"
                f"配置 LLM ({provider}) 后，嵌入将自动启用。\n"
                "不需要单独的嵌入配置。"
            ),
            "next_steps": [
                "设置 LLM_PROVIDER 和对应的 API_KEY",
                "重启 Hermes，嵌入将自动检测并启用",
                "运行 memory_embedding_status 验证",
            ],
        }, ensure_ascii=False)
    else:
        # "all" - generate complete setup template
        template = generate_env_template(None)
        return json.dumps({
            "success": True,
            "component": "all",
            "env_template": template,
            "recommended_provider": "minimax",
            "next_steps": [
                "选择一个提供者，设置对应的环境变量",
                "推荐 Minimax (国内访问最快)",
                "设置完成后重启 Hermes",
                "运行 memory_system_health 验证所有组件",
            ],
        }, ensure_ascii=False)


def _handle_memory_guide(args: dict) -> str:
    """Generate a personalized usage guide based on current system config."""
    from plugins.memory.personal_assistant.system_diagnostics import (
        generate_usage_guide,
        build_system_config,
    )

    prov = _get_provider()
    topic = args.get("topic", "quickstart")

    config = build_system_config(prov)
    guide = generate_usage_guide(topic, config)
    return json.dumps({
        "success": True,
        "topic": topic,
        "guide": guide,
    }, ensure_ascii=False)


def _handle_dream_cycle(args: dict) -> str:
    """Run the Dream Cycle nightly memory maintenance."""
    import json as _json
    prov = _get_provider()
    conn = getattr(prov, "_conn", None)
    if conn is None:
        return _json.dumps({"success": False, "error": "database_not_initialized"})

    from plugins.memory.personal_assistant.services.dream_cycle import DreamCycle

    phases = args.get("phases", None)  # None = all phases
    if isinstance(phases, str):
        phases = [p.strip() for p in phases.split(",")]

    dc = DreamCycle(conn=conn)
    report = dc.run(phases=phases)

    return _json.dumps({
        "success": True,
        "phases_run": report.phases_run,
        "phases_skipped": report.phases_skipped,
        "lint_issues": report.lint_issues,
        "clusters_found": report.clusters_found,
        "observations_generated": report.observations_generated,
        "contradictions_found": report.contradictions_found,
        "expired_count": report.expired_count,
        "boosted_count": report.boosted_count,
        "decayed_count": report.decayed_count,
        "errors": report.errors,
        "duration_seconds": report.duration_seconds,
        "summary": report.summary("zh"),
        "full_report": report.full_report("zh"),
    }, ensure_ascii=False)


def _handle_help(args: dict) -> str:
    """Return categorized help for all available MCP tools."""
    help_data = {
        "success": True,
        "description": "Hermes Personal Assistant Memory System - Available Commands",
        "categories": {
            "memory": {
                "description": "记忆管理 - Memory CRUD operations",
                "tools": {
                    "memory_add": "Add a new memory (--en/--zh content, category, tags)",
                    "memory_list": "List all memories (filter by --category, --locale)",
                    "memory_search": "Search memories by query text",
                    "memory_update": "Update a memory by fact_id",
                    "memory_remove": "Remove a memory by fact_id",
                    "memory_stats": "Show memory statistics (total, categories, trust scores)",
                    "memory_suggest": "Get proactive suggestions based on time/context",
                    "memory_evolve": "Run memory evolution (decay & archive)",
                },
            },
            "person": {
                "description": "人物管理 - Person profile management",
                "tools": {
                    "memory_person_add": "Add a person profile (--name, --relation, --alias, --note)",
                    "memory_person_list": "List all person profiles (filter by --relation)",
                    "memory_person_show": "Show person details (--include-memories, --include-history)",
                },
            },
            "opportunity": {
                "description": "机会管理 - Proactive opportunity discovery",
                "tools": {
                    "memory_opportunity_list": "List active opportunities",
                    "memory_opportunity_scan": "Scan memories to discover new opportunities",
                    "memory_opportunity_dismiss": "Dismiss an opportunity",
                    "memory_opportunity_snooze": "Snooze an opportunity (--until ISO date)",
                    "memory_opportunity_accept": "Accept an opportunity",
                    "memory_opportunity_complete": "Mark opportunity as completed",
                    "memory_opportunity_action_plan": "Plan actions for an opportunity",
                    "memory_opportunity_action_list": "List planned actions (optionally by opportunity)",
                    "memory_opportunity_action_confirm": "Confirm an action for execution",
                    "memory_opportunity_action_execute": "Execute a confirmed action",
                    "memory_opportunity_action_cancel": "Cancel a planned action",
                },
            },
            "persona": {
                "description": "人设管理 - Persona management",
                "tools": {
                    "memory_persona_list": "List all available personas",
                    "memory_persona_get": "Get persona details by key",
                    "memory_persona_set": "Set active persona (--default or --session)",
                    "memory_persona_style": "Customize persona style (tone, verbosity, etc.)",
                    "memory_persona_preview": "Preview persona injection effect",
                    "memory_persona_reset": "Reset persona to factory defaults",
                    "memory_persona_create": "Create a custom persona",
                    "memory_persona_delete": "Delete a custom persona",
                    "memory_persona_status": "Show current persona activation status",
                },
            },
            "train": {
                "description": "训练管理 - Batch memory training",
                "tools": {
                    "memory_train_scan": "Scan path for candidate memories (--mode, --use-llm)",
                    "memory_train_report": "Show detailed train run report",
                    "memory_train_apply": "Apply train run writes",
                    "memory_train_rollback": "Rollback train run writes",
                    "memory_train_status": "Show train run status",
                    "memory_train_list": "List all train runs",
                    "memory_train_candidates": "List candidates for a run (filter by --status)",
                    "memory_train_candidate_approve": "Approve a candidate",
                    "memory_train_candidate_reject": "Reject a candidate",
                    "memory_train_candidate_edit": "Edit a candidate's content/category",
                    "memory_train_candidate_reset": "Reset a candidate decision to planned",
                },
            },
            "system": {
                "description": "系统诊断 - System diagnostics and configuration",
                "tools": {
                    "memory_system_status": "Full system status: embeddings, LLM, opportunities, FTS, persona",
                    "memory_help": "Show this help information",
                },
            },
        },
        "quick_start": {
            "check_status": "Use memory_system_status to check system configuration",
            "set_persona": "Use memory_persona_set to choose your preferred persona",
            "add_memory": 'Use memory_add with content_en="User likes Python" category_code="skill"',
            "search_memory": 'Use memory_search with query="Python"',
        },
    }
    return json.dumps(help_data, ensure_ascii=False, indent=2)


def _handle_unknown_tool(name: str, args: dict) -> str:
    """Return error for unknown tool names."""
    return json.dumps({"error": f"Unknown tool: {name}", "code": "UNKNOWN_TOOL"})


# ============================================================================
# Tool Definitions
# ============================================================================


TOOLS = [
    # --- Memory CRUD ---
    {
        "name": "memory_list",
        "description": "列出所有记忆。可按分类过滤，按语言选择显示。",
        "inputSchema": {
            "type": "object",
            "properties": {
                "category": {"type": "string", "description": "Filter by category code"},
                "locale": {"type": "string", "description": "Language: en or zh", "default": "en"},
            },
        },
    },
    {
        "name": "memory_add",
        "description": "添加新的个人助理记忆。支持中英双语内容、分类和标签。",
        "inputSchema": {
            "type": "object",
            "properties": {
                "content_en": {"type": "string", "description": "English content (required)"},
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
        "description": "搜索存储的记忆。支持中英文查询，返回相关记忆及匹配分数。",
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
        "name": "memory_update",
        "description": "更新已有记忆。按 fact_id 指定要更新的记忆。",
        "inputSchema": {
            "type": "object",
            "properties": {
                "fact_id": {"type": "string", "description": "Fact ID to update"},
                "content_en": {"type": "string", "description": "Updated English content"},
                "content_zh": {"type": "string", "description": "Updated Chinese content"},
                "category_code": {"type": "string", "description": "Updated category code"},
            },
            "required": ["fact_id"],
        },
    },
    {
        "name": "memory_remove",
        "description": "删除记忆。按 fact_id 指定要删除的记忆。",
        "inputSchema": {
            "type": "object",
            "properties": {
                "fact_id": {"type": "string", "description": "Fact ID to remove"},
            },
            "required": ["fact_id"],
        },
    },
    {
        "name": "memory_stats",
        "description": "获取记忆统计：总数、分类分布、信任分数等。",
        "inputSchema": {
            "type": "object",
            "properties": {
                "locale": {"type": "string", "default": "en"},
            },
        },
    },
    {
        "name": "memory_suggest",
        "description": "获取主动建议。可指定时间段和星期几获取相关建议。",
        "inputSchema": {
            "type": "object",
            "properties": {
                "time_of_day": {"type": "string", "description": "morning, afternoon, evening"},
                "day_of_week": {"type": "string", "description": "Day of week"},
                "locale": {"type": "string", "default": "en"},
            },
        },
    },
    {
        "name": "memory_evolve",
        "description": "执行记忆演化：衰减旧记忆、归档不活跃记忆。",
        "inputSchema": {
            "type": "object",
            "properties": {},
        },
    },

    # --- Person Management ---
    {
        "name": "memory_person_add",
        "description": "添加人物档案。记录姓名、关系、别名和备注。",
        "inputSchema": {
            "type": "object",
            "properties": {
                "name": {"type": "string", "description": "Person name"},
                "relation": {"type": "string", "description": "Relation: friend, colleague, leader, family, etc."},
                "aliases": {"type": "array", "items": {"type": "string"}, "description": "Additional aliases"},
                "note": {"type": "string", "description": "Initial note about this person"},
                "locale": {"type": "string", "default": "en"},
            },
            "required": ["name", "relation"],
        },
    },
    {
        "name": "memory_person_list",
        "description": "列出所有人物档案。可按关系类型过滤。",
        "inputSchema": {
            "type": "object",
            "properties": {
                "relation": {"type": "string", "description": "Filter by relation type"},
                "query": {"type": "string", "description": "Search query"},
                "include_aliases": {"type": "boolean", "description": "Include alias information"},
                "limit": {"type": "integer", "default": 50},
                "locale": {"type": "string", "default": "en"},
            },
        },
    },
    {
        "name": "memory_person_show",
        "description": "查看人物详情：基本档案、关联记忆、关系历史。",
        "inputSchema": {
            "type": "object",
            "properties": {
                "name": {"type": "string", "description": "Person name"},
                "id": {"type": "string", "description": "Person ID (alternative to name)"},
                "include_memories": {"type": "boolean", "description": "Include associated memories"},
                "include_history": {"type": "boolean", "description": "Include relationship history"},
                "locale": {"type": "string", "default": "en"},
            },
        },
    },

    # --- Opportunity Management ---
    {
        "name": "memory_opportunity_list",
        "description": "列出活跃的主动机会。可按类型过滤。",
        "inputSchema": {
            "type": "object",
            "properties": {
                "limit": {"type": "integer", "default": 10, "description": "Max results"},
                "opportunity_type": {"type": "string", "description": "Filter by opportunity type"},
                "locale": {"type": "string", "default": "en"},
            },
        },
    },
    {
        "name": "memory_opportunity_scan",
        "description": "扫描已有记忆，发现新的主动机会。",
        "inputSchema": {
            "type": "object",
            "properties": {
                "locale": {"type": "string", "default": "en"},
            },
        },
    },
    {
        "name": "memory_opportunity_dismiss",
        "description": "忽略一个机会。",
        "inputSchema": {
            "type": "object",
            "properties": {
                "opportunity_id": {"type": "integer", "description": "Opportunity ID to dismiss"},
            },
            "required": ["opportunity_id"],
        },
    },
    {
        "name": "memory_opportunity_snooze",
        "description": "延后一个机会到指定时间。",
        "inputSchema": {
            "type": "object",
            "properties": {
                "opportunity_id": {"type": "integer", "description": "Opportunity ID to snooze"},
                "snooze_until": {"type": "string", "description": "Snooze until (ISO format datetime)"},
            },
            "required": ["opportunity_id", "snooze_until"],
        },
    },
    {
        "name": "memory_opportunity_accept",
        "description": "接受一个机会，开始追踪其执行。",
        "inputSchema": {
            "type": "object",
            "properties": {
                "opportunity_id": {"type": "integer", "description": "Opportunity ID to accept"},
            },
            "required": ["opportunity_id"],
        },
    },
    {
        "name": "memory_opportunity_complete",
        "description": "将一个机会标记为已完成。",
        "inputSchema": {
            "type": "object",
            "properties": {
                "opportunity_id": {"type": "integer", "description": "Opportunity ID to complete"},
            },
            "required": ["opportunity_id"],
        },
    },
    {
        "name": "memory_opportunity_status",
        "description": "显示机会发现系统状态：触发条件、最近扫描时间、活跃机会数量、评分阈值、节流规则。",
        "inputSchema": {
            "type": "object",
            "properties": {},
        },
    },
    {
        "name": "memory_opportunity_action_plan",
        "description": "为接受的机会规划具体执行动作。",
        "inputSchema": {
            "type": "object",
            "properties": {
                "opportunity_id": {"type": "integer", "description": "Opportunity ID"},
            },
            "required": ["opportunity_id"],
        },
    },
    {
        "name": "memory_opportunity_action_list",
        "description": "列出已规划的执行动作。",
        "inputSchema": {
            "type": "object",
            "properties": {
                "opportunity_id": {"type": "integer", "description": "Filter by opportunity ID"},
            },
        },
    },
    {
        "name": "memory_opportunity_action_confirm",
        "description": "确认一个规划好的动作，准备执行。",
        "inputSchema": {
            "type": "object",
            "properties": {
                "action_id": {"type": "integer", "description": "Action ID to confirm"},
            },
            "required": ["action_id"],
        },
    },
    {
        "name": "memory_opportunity_action_execute",
        "description": "执行一个已确认的动作。",
        "inputSchema": {
            "type": "object",
            "properties": {
                "action_id": {"type": "integer", "description": "Action ID to execute"},
                "confirm": {"type": "boolean", "description": "Skip confirmation prompt", "default": False},
            },
            "required": ["action_id"],
        },
    },
    {
        "name": "memory_opportunity_action_cancel",
        "description": "取消一个规划好的动作。",
        "inputSchema": {
            "type": "object",
            "properties": {
                "action_id": {"type": "integer", "description": "Action ID to cancel"},
            },
            "required": ["action_id"],
        },
    },

    # --- Persona Management ---
    {
        "name": "memory_persona_list",
        "description": "列出所有可用人设（AI伴侣、生活管家、实习生及自定义人设）。",
        "inputSchema": {
            "type": "object",
            "properties": {
                "include_inactive": {"type": "boolean", "description": "Include inactive personas"},
            },
        },
    },
    {
        "name": "memory_persona_get",
        "description": "获取指定人设的详细信息：风格、策略、检索配置等。",
        "inputSchema": {
            "type": "object",
            "properties": {
                "persona_key": {"type": "string", "description": "Persona key to get details for"},
            },
            "required": ["persona_key"],
        },
    },
    {
        "name": "memory_persona_set",
        "description": "设置当前会话或默认人设。影响记忆注入和行为风格。",
        "inputSchema": {
            "type": "object",
            "properties": {
                "persona_key": {"type": "string", "description": "Persona key: ai_companion, life_manager, intern, or custom"},
                "persona_scope": {"type": "string", "enum": ["default", "session"], "default": "default"},
                "default": {"type": "boolean", "description": "Set as default persona"},
                "session_id": {"type": "string", "description": "Session ID for session-scoped setting"},
            },
            "required": ["persona_key"],
        },
    },
    {
        "name": "memory_persona_style",
        "description": "自定义人设风格：语气、详细程度、主动性、称呼方式。",
        "inputSchema": {
            "type": "object",
            "properties": {
                "persona_key": {"type": "string", "description": "Persona key to customize"},
                "tone": {"type": "string", "description": "Tone: neutral, warm, professional, playful, etc."},
                "verbosity": {"type": "string", "enum": ["concise", "medium", "verbose"]},
                "initiative": {"type": "string", "enum": ["gentle", "moderate", "action_oriented"]},
                "user_address": {"type": "string", "description": "How the persona addresses you (e.g., 小马, buddy)"},
            },
            "required": ["persona_key"],
        },
    },
    {
        "name": "memory_persona_preview",
        "description": "预览人设注入效果：显示该人设激活后的 system prompt 片段。",
        "inputSchema": {
            "type": "object",
            "properties": {
                "persona_key": {"type": "string", "description": "Persona key to preview"},
                "limit": {"type": "integer", "default": 8, "description": "Max baseline memories to include"},
            },
            "required": ["persona_key"],
        },
    },
    {
        "name": "memory_persona_reset",
        "description": "将人设重置为出厂默认配置。仅重置风格覆盖，不删除人设本身。",
        "inputSchema": {
            "type": "object",
            "properties": {
                "persona_key": {"type": "string", "description": "Persona key to reset"},
            },
            "required": ["persona_key"],
        },
    },
    {
        "name": "memory_persona_create",
        "description": "创建自定义人设：定义名称、描述、系统提示和默认风格。",
        "inputSchema": {
            "type": "object",
            "properties": {
                "persona_key": {"type": "string", "description": "Unique key: lowercase letters, digits, underscores"},
                "display_name": {"type": "string", "description": "Human-readable display name"},
                "description": {"type": "string", "description": "Persona description"},
                "base_prompt": {"type": "string", "description": "Base system prompt for the persona"},
                "tone": {"type": "string", "default": "neutral"},
                "verbosity": {"type": "string", "enum": ["concise", "medium", "verbose"], "default": "medium"},
                "initiative": {"type": "string", "enum": ["gentle", "moderate", "action_oriented"], "default": "moderate"},
            },
            "required": ["persona_key", "display_name"],
        },
    },
    {
        "name": "memory_persona_delete",
        "description": "删除自定义人设。内置人设不可删除。",
        "inputSchema": {
            "type": "object",
            "properties": {
                "persona_key": {"type": "string", "description": "Persona key to delete"},
            },
            "required": ["persona_key"],
        },
    },
    {
        "name": "memory_persona_status",
        "description": "显示当前人设激活状态：哪个是默认人设、当前会话人设等。",
        "inputSchema": {
            "type": "object",
            "properties": {},
        },
    },
    {
        "name": "memory_persona_guide",
        "description": "显示完整的人设系统使用指南：内置人设介绍、如何切换、如何自定义、常见场景、使用技巧。Hermes 应优先使用此工具回答人设相关问题。",
        "inputSchema": {
            "type": "object",
            "properties": {},
        },
    },

    # --- Train Management ---
    {
        "name": "memory_train_scan",
        "description": "扫描文件路径提取候选记忆。支持日记、笔记、聊天等多种模式。",
        "inputSchema": {
            "type": "object",
            "properties": {
                "path": {"type": "string", "description": "File or directory to scan"},
                "mode": {"type": "string", "enum": ["auto", "diary", "notes", "project", "chat", "mixed"], "default": "auto"},
                "dry_run": {"type": "boolean", "default": True, "description": "Dry run without writing"},
                "since": {"type": "string", "description": "Only scan files after this date"},
                "until": {"type": "string", "description": "Only scan files before this date"},
                "max_files": {"type": "integer", "default": 0, "description": "Max files to scan"},
                "use_llm": {"type": "boolean", "default": False, "description": "Use LLM for extraction"},
            },
            "required": ["path"],
        },
    },
    {
        "name": "memory_train_report",
        "description": "显示训练运行的详细报告：候选数、匹配度、决策分布。",
        "inputSchema": {
            "type": "object",
            "properties": {
                "run_id": {"type": "string", "description": "Run ID to report on"},
            },
            "required": ["run_id"],
        },
    },
    {
        "name": "memory_train_apply",
        "description": "应用训练运行的写入：将批准的候选写入记忆系统。",
        "inputSchema": {
            "type": "object",
            "properties": {
                "run_id": {"type": "string", "description": "Run ID to apply"},
                "include_review": {"type": "boolean", "description": "Include needs_review candidates"},
                "approved_only": {"type": "boolean", "description": "Only apply approved/edited candidates"},
            },
            "required": ["run_id"],
        },
    },
    {
        "name": "memory_train_rollback",
        "description": "回滚训练运行的写入：撤销该次训练的所有写入。",
        "inputSchema": {
            "type": "object",
            "properties": {
                "run_id": {"type": "string", "description": "Run ID to rollback"},
            },
            "required": ["run_id"],
        },
    },
    {
        "name": "memory_train_status",
        "description": "显示训练运行状态：当前阶段、进度、候选数。",
        "inputSchema": {
            "type": "object",
            "properties": {
                "run_id": {"type": "string", "description": "Run ID to check status"},
            },
            "required": ["run_id"],
        },
    },
    {
        "name": "memory_train_list",
        "description": "列出所有训练运行记录。",
        "inputSchema": {
            "type": "object",
            "properties": {
                "limit": {"type": "integer", "default": 10, "description": "Max results"},
            },
        },
    },
    {
        "name": "memory_train_candidates",
        "description": "列出训练运行的候选记忆。支持按状态过滤和分页。",
        "inputSchema": {
            "type": "object",
            "properties": {
                "run_id": {"type": "string", "description": "Run ID"},
                "status": {"type": "string", "enum": ["planned", "needs_review", "approved", "rejected", "edited", "applied", "skipped"], "description": "Filter by status"},
                "limit": {"type": "integer", "default": 50},
                "offset": {"type": "integer", "default": 0},
            },
            "required": ["run_id"],
        },
    },
    {
        "name": "memory_train_candidate_approve",
        "description": "批准一个候选记忆，允许其被应用到记忆系统。",
        "inputSchema": {
            "type": "object",
            "properties": {
                "candidate_id": {"type": "integer", "description": "Candidate ID to approve"},
                "reason": {"type": "string", "description": "Reason for approval"},
            },
            "required": ["candidate_id"],
        },
    },
    {
        "name": "memory_train_candidate_reject",
        "description": "拒绝一个候选记忆。",
        "inputSchema": {
            "type": "object",
            "properties": {
                "candidate_id": {"type": "integer", "description": "Candidate ID to reject"},
                "reason": {"type": "string", "description": "Reason for rejection"},
            },
            "required": ["candidate_id"],
        },
    },
    {
        "name": "memory_train_candidate_edit",
        "description": "编辑候选记忆的内容或分类后再批准。",
        "inputSchema": {
            "type": "object",
            "properties": {
                "candidate_id": {"type": "integer", "description": "Candidate ID to edit"},
                "category_code": {"type": "string", "description": "New category code"},
                "content_zh": {"type": "string", "description": "New Chinese content"},
                "content_en": {"type": "string", "description": "New English content"},
                "reason": {"type": "string", "description": "Reason for edit"},
            },
            "required": ["candidate_id"],
        },
    },
    {
        "name": "memory_train_candidate_reset",
        "description": "重置候选决策回 planned 状态。",
        "inputSchema": {
            "type": "object",
            "properties": {
                "candidate_id": {"type": "integer", "description": "Candidate ID to reset"},
            },
            "required": ["candidate_id"],
        },
    },

    # --- System Diagnostics ---
    {
        "name": "memory_system_status",
        "description": "显示完整的系统诊断状态：嵌入向量、LLM提取、机会发现、FTS搜索、人设激活状态，以及如何启用各项功能。",
        "inputSchema": {
            "type": "object",
            "properties": {},
        },
    },
    {
        "name": "memory_embedding_status",
        "description": "查询嵌入向量系统状态：是否启用、当前提供商、模型、已索引数量、如何启用和配置。",
        "inputSchema": {
            "type": "object",
            "properties": {},
        },
    },
    {
        "name": "memory_llm_status",
        "description": "查询LLM语义提取器状态：是否启用、当前提供商、模型、API密钥状态、如何启用和配置。",
        "inputSchema": {
            "type": "object",
            "properties": {},
        },
    },
    {
        "name": "memory_fts_status",
        "description": "查询FTS5全文搜索索引状态：是否可用、已索引文档数、分词策略、回退机制、中文搜索测试示例。",
        "inputSchema": {
            "type": "object",
            "properties": {},
        },
    },
    {
        "name": "memory_system_health",
        "description": "全系统健康检查：检查数据库、FTS索引、嵌入向量、LLM、人设等所有组件的健康状态，并给出修复建议。",
        "inputSchema": {
            "type": "object",
            "properties": {},
        },
    },
    {
        "name": "memory_quick_setup",
        "description": "一键配置向导：生成设置 LLM/嵌入/人设的环境变量模板和配置步骤。可指定 component: llm/embeddings/persona/all",
        "inputSchema": {
            "type": "object",
            "properties": {
                "component": {
                    "type": "string",
                    "description": "要配置的组件：llm, embeddings, persona, all",
                    "enum": ["llm", "embeddings", "persona", "all"],
                },
                "provider": {
                    "type": "string",
                    "description": "LLM/嵌入提供者：minimax, deepseek, ollama",
                },
                "persona_key": {
                    "type": "string",
                    "description": "人设 key：ai_companion, life_manager, intern",
                },
            },
        },
    },
    {
        "name": "memory_guide",
        "description": "根据当前配置生成个性化的记忆系统使用指南。可指定 topic: quickstart/personas/training/search/all",
        "inputSchema": {
            "type": "object",
            "properties": {
                "topic": {
                    "type": "string",
                    "description": "指南主题：quickstart, personas, training, search, all",
                    "enum": ["quickstart", "personas", "training", "search", "all"],
                },
            },
        },
    },
    {
        "name": "memory_help",
        "description": "显示所有可用命令的分类帮助信息和使用指南。",
        "inputSchema": {
            "type": "object",
            "properties": {},
        },
    },
    {
        "name": "memory_dream_cycle",
        "description": "运行 Dream Cycle 夜间记忆维护：检测问题、清理过期记忆、提升/衰减权重、聚类、检测矛盾、生成报告。可选指定阶段。",
        "inputSchema": {
            "type": "object",
            "properties": {
                "phases": {
                    "type": "string",
                    "description": "要运行的阶段，逗号分隔。可选: lint, cluster, synthesize, pattern, contradiction, consolidate, expire, boost, decay, crosslink, report。不指定则运行全部。",
                },
            },
        },
    },
]


# ============================================================================
# Handler Registry
# ============================================================================


HANDLERS = {
    # Memory CRUD
    "memory_list": _handle_list,
    "memory_add": _handle_add,
    "memory_search": _handle_search,
    "memory_stats": _handle_stats,
    "memory_update": _handle_update,
    "memory_remove": _handle_remove,
    "memory_suggest": _handle_suggest,
    "memory_evolve": _handle_evolve,
    # Person
    "memory_person_add": _handle_person_add,
    "memory_person_list": _handle_person_list,
    "memory_person_show": _handle_person_show,
    # Opportunity
    "memory_opportunity_list": _handle_opportunity_list,
    "memory_opportunity_scan": _handle_opportunity_scan,
    "memory_opportunity_dismiss": _handle_opportunity_dismiss,
    "memory_opportunity_snooze": _handle_opportunity_snooze,
    "memory_opportunity_accept": _handle_opportunity_accept,
    "memory_opportunity_complete": _handle_opportunity_complete,
    "memory_opportunity_status": _handle_opportunity_status,
    "memory_opportunity_action_plan": _handle_opportunity_action_plan,
    "memory_opportunity_action_list": _handle_opportunity_action_list,
    "memory_opportunity_action_confirm": _handle_opportunity_action_confirm,
    "memory_opportunity_action_execute": _handle_opportunity_action_execute,
    "memory_opportunity_action_cancel": _handle_opportunity_action_cancel,
    # Persona
    "memory_persona_list": _handle_persona_list,
    "memory_persona_get": _handle_persona_get,
    "memory_persona_set": _handle_persona_set,
    "memory_persona_style": _handle_persona_style,
    "memory_persona_preview": _handle_persona_preview,
    "memory_persona_reset": _handle_persona_reset,
    "memory_persona_create": _handle_persona_create,
    "memory_persona_delete": _handle_persona_delete,
    "memory_persona_status": _handle_persona_status,
    "memory_persona_guide": _handle_persona_guide,
    # Train
    "memory_train_scan": _handle_train_scan,
    "memory_train_report": _handle_train_report,
    "memory_train_apply": _handle_train_apply,
    "memory_train_rollback": _handle_train_rollback,
    "memory_train_status": _handle_train_status,
    "memory_train_list": _handle_train_list,
    "memory_train_candidates": _handle_train_candidates,
    "memory_train_candidate_approve": _handle_train_candidate_approve,
    "memory_train_candidate_reject": _handle_train_candidate_reject,
    "memory_train_candidate_edit": _handle_train_candidate_edit,
    "memory_train_candidate_reset": _handle_train_candidate_reset,
    # System
    "memory_system_status": _handle_system_status,
    "memory_system_health": _handle_system_health,
    "memory_quick_setup": _handle_quick_setup,
    "memory_guide": _handle_memory_guide,
    "memory_embedding_status": _handle_embedding_status,
    "memory_llm_status": _handle_llm_status,
    "memory_fts_status": _handle_fts_status,
    "memory_help": _handle_help,
    # Dream Cycle
    "memory_dream_cycle": _handle_dream_cycle,
}


# ============================================================================
# MCP JSON-RPC Server
# ============================================================================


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
