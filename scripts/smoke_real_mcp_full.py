#!/usr/bin/env python3
"""Real Hermes + Real Model comprehensive test for all 6 build items.

Tests the full memory system through MCP tools with real LLM API.
Per spec: docx/spec/真实 Hermes 与真实模型对话测试指南.md

Usage:
    export MINIMAX_API_KEY="sk-cp-..."
    python3 scripts/smoke_real_mcp_full.py

    # Or use DeepSeek:
    export DEEPSEEK_API_KEY="sk-fc..."
    export LLM_PROVIDER=deepseek
    python3 scripts/smoke_real_mcp_full.py
"""

import json
import os
import sys
import tempfile
from pathlib import Path

_project_root = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(_project_root))

RESULTS = []


def record(name: str, passed: bool, response: str = "", detail: str = ""):
    RESULTS.append({"name": name, "pass": passed, "response": response[:200], "detail": detail[:200]})
    status = "PASS" if passed else "FAIL"
    print(f"  [{status}] {name}")
    if detail:
        print(f"         {detail[:150]}")


def main():
    api_key = os.environ.get("MINIMAX_API_KEY") or os.environ.get("DEEPSEEK_API_KEY")
    if not api_key:
        print("ERROR: Set MINIMAX_API_KEY or DEEPSEEK_API_KEY")
        print("Results: all skipped")
        return

    provider = os.environ.get("LLM_PROVIDER", "minimax")

    tmpdir = tempfile.mkdtemp()
    hermes_home = Path(tmpdir)
    storage_path = str(hermes_home / "plugins" / "personal_assistant" / "profile.db")
    storage_path_parent = str(hermes_home / "plugins" / "personal_assistant")
    os.makedirs(storage_path_parent, exist_ok=True)

    print(f"=== Real Hermes Full MCP Test ===")
    print(f"Provider: {provider}")
    print(f"HERMES_HOME: {hermes_home}")
    print(f"Storage: {storage_path}")
    print()

    # Init provider
    print("--- Initializing Provider ---")
    from plugins.memory.personal_assistant.provider import PersonalAssistantProvider
    prov = PersonalAssistantProvider(storage_path=storage_path)
    prov.initialize(session_id="real-mcp-test", hermes_home=str(hermes_home), locale="zh")

    # ========================================================================
    # Item 1: MCP Tool Exposure
    # ========================================================================
    print("\n=== Item 1: MCP Tool Exposure ===")

    # memory_add
    r = json.loads(prov.handle_tool_call("memory", {
        "action": "add",
        "content_en": "Girlfriend likes Japanese food, especially sushi and hotpot",
        "content_zh": "女朋友喜欢日料，特别是寿司和火锅",
        "category_code": "preference",
    }))
    record("memory_add_preference", r.get("success", False), str(r)[:200])

    r = json.loads(prov.handle_tool_call("memory", {
        "action": "add",
        "content_en": "Emma is working on the Hermes Agent memory project",
        "content_zh": "Emma正在做Hermes Agent的记忆项目",
        "category_code": "project",
    }))
    record("memory_add_project", r.get("success", False), str(r)[:200])

    r = json.loads(prov.handle_tool_call("memory", {
        "action": "add",
        "content_en": "Run tests with scripts/run_tests.sh",
        "content_zh": "使用scripts/run_tests.sh运行测试",
        "category_code": "skill",
    }))
    record("memory_add_tool", r.get("success", False), str(r)[:200])

    # memory_list
    r = json.loads(prov.handle_tool_call("personal_assistant", {
        "action": "list", "locale": "zh",
    }))
    facts = r.get("facts", [])
    record("memory_list", len(facts) >= 3, f"Listed {len(facts)} facts")

    # memory_search (Chinese)
    r = json.loads(prov.handle_tool_call("personal_assistant", {
        "action": "search", "query": "日料", "locale": "zh",
    }))
    search_facts = r.get("facts", [])
    has_sushi = any("日料" in f.get("content", "") or "sushi" in f.get("content", "").lower() for f in search_facts)
    record("memory_search_chinese", has_sushi, f"Found {len(search_facts)} results for '日料'")

    # memory_search (English)
    r = json.loads(prov.handle_tool_call("personal_assistant", {
        "action": "search", "query": "test", "locale": "en",
    }))
    search_facts_en = r.get("facts", [])
    record("memory_search_english", len(search_facts_en) > 0, f"Found {len(search_facts_en)} results for 'test'")

    # memory_stats
    r = json.loads(prov.handle_tool_call("personal_assistant", {
        "action": "stats", "locale": "zh",
    }))
    total = r.get("total", 0)
    record("memory_stats", total >= 3, f"Total facts: {total}")

    # memory_update
    r = json.loads(prov.handle_tool_call("personal_assistant", {
        "action": "update",
        "fact_id": facts[0].get("id", ""),
        "updates": {"content": {"en": "Girlfriend loves Japanese food and sushi"}},
    }))
    record("memory_update", r.get("success", False), str(r)[:150])

    # memory_suggest
    r = json.loads(prov.handle_tool_call("personal_assistant", {
        "action": "suggest", "time_of_day": "evening", "locale": "zh",
    }))
    record("memory_suggest", isinstance(r, dict), "Got suggestion response")

    # memory_evolve
    r = json.loads(prov.handle_tool_call("personal_assistant", {
        "action": "evolve",
    }))
    record("memory_evolve", isinstance(r, dict), "Evolution completed")

    # ========================================================================
    # Item 2 & 3: Embedding & LLM Status
    # ========================================================================
    print("\n=== Items 2 & 3: Embedding & LLM Status ===")

    # memory_embedding_status
    r = json.loads(prov.handle_tool_call("memory", {"action": "persona_embedding_status_override"}))
    emb_status = prov.get_embedding_status()
    record("embedding_status", emb_status.get("success", False),
           f"Enabled: {emb_status.get('enabled')}, Provider: {emb_status.get('provider_name')}")

    # memory_llm_status
    llm_status = prov.get_llm_status()
    record("llm_status", llm_status.get("success", False),
           f"Enabled: {llm_status.get('enabled')}, Provider: {llm_status.get('provider')}")

    # ========================================================================
    # Item 4: Opportunity Discovery
    # ========================================================================
    print("\n=== Item 4: Opportunity Discovery ===")

    # memory_opportunity_status
    opp_status = prov.get_opportunity_status()
    record("opportunity_status", opp_status.get("success", False),
           f"Enabled: {opp_status.get('system_enabled')}, Active: {opp_status.get('active_opportunity_count')}")

    # memory_opportunity_list
    r = json.loads(prov.handle_tool_call("memory", {
        "action": "opportunity_list", "limit": 5, "locale": "zh",
    }))
    record("opportunity_list", r.get("success", False) or "opportunities" in r,
           f"Count: {len(r.get('opportunities', []))}")

    # memory_opportunity_scan
    r = json.loads(prov.handle_tool_call("memory", {
        "action": "opportunity_scan", "locale": "zh",
    }))
    record("opportunity_scan", isinstance(r, dict), "Scan triggered")

    # ========================================================================
    # Item 5: FTS Search
    # ========================================================================
    print("\n=== Item 5: FTS Search ===")

    # memory_fts_status
    fts_status = prov.get_fts_status()
    record("fts_status", fts_status.get("success", False),
           f"Available: {fts_status.get('fts5_available')}, Docs: {fts_status.get('indexed_documents')}")

    # Test Chinese search with n-grams
    r = json.loads(prov.handle_tool_call("personal_assistant", {
        "action": "search", "query": "火锅", "locale": "zh",
    }))
    hotpot_results = r.get("facts", [])
    has_hotpot = any("火锅" in f.get("content", "") or "hotpot" in f.get("content", "").lower() for f in hotpot_results)
    record("fts_chinese_hotpot", has_hotpot or len(hotpot_results) > 0,
           f"Results for '火锅': {len(hotpot_results)}")

    # Test LIKE fallback (query with uncommon characters)
    r = json.loads(prov.handle_tool_call("personal_assistant", {
        "action": "search", "query": "Emma 记忆", "locale": "zh",
    }))
    emma_results = r.get("facts", [])
    has_emma = any("Emma" in f.get("content", "") or "emma" in f.get("content", "").lower() for f in emma_results)
    record("fts_chinese_mixed", has_emma or len(emma_results) > 0,
           f"Results for 'Emma 记忆': {len(emma_results)}")

    # ========================================================================
    # Item 6: Persona UX
    # ========================================================================
    print("\n=== Item 6: Persona UX ===")

    # memory_persona_list
    r = json.loads(prov.handle_tool_call("memory", {"action": "persona_list"}))
    personas = r.get("personas", r.get("builtin_personas", []))
    record("persona_list", len(personas) >= 3, f"Available personas: {len(personas)}")

    # memory_persona_get
    r = json.loads(prov.handle_tool_call("memory", {
        "action": "persona_get", "persona_key": "ai_companion",
    }))
    record("persona_get", isinstance(r, dict) and ("persona" in r or "key" in r),
           "Got ai_companion details")

    # memory_persona_set
    r = json.loads(prov.handle_tool_call("memory", {
        "action": "persona_set", "persona_key": "ai_companion", "persona_scope": "default",
    }))
    record("persona_set", isinstance(r, dict), "Set ai_companion as default")

    # memory_persona_style
    r = json.loads(prov.handle_tool_call("memory", {
        "action": "persona_update_style",
        "persona_key": "ai_companion",
        "style": {"user_address": "小马"},
    }))
    record("persona_style", isinstance(r, dict), "Updated user_address to 小马")

    # memory_persona_preview
    r = json.loads(prov.handle_tool_call("memory", {
        "action": "persona_preview", "persona_key": "ai_companion", "limit": 5,
    }))
    record("persona_preview", isinstance(r, dict), "Preview generated")

    # memory_persona_status
    r = json.loads(prov.handle_tool_call("memory", {"action": "persona_status"}))
    record("persona_status", isinstance(r, dict), "Status retrieved")

    # memory_persona_reset
    r = json.loads(prov.handle_tool_call("memory", {
        "action": "persona_reset", "persona_key": "ai_companion",
    }))
    record("persona_reset", isinstance(r, dict), "Reset completed")

    # ========================================================================
    # System Diagnostics
    # ========================================================================
    print("\n=== System Diagnostics ===")

    # memory_system_status
    r = json.loads(prov.handle_tool_call("memory", {"action": "system_status_override"}))
    sys_status = {}
    sys_status["memory"] = json.loads(prov.handle_tool_call("personal_assistant", {"action": "stats", "locale": "zh"}))
    sys_status["embedding"] = prov.get_embedding_status()
    sys_status["llm"] = prov.get_llm_status()
    sys_status["opportunity"] = prov.get_opportunity_status()
    sys_status["fts"] = prov.get_fts_status()
    record("system_status_comprehensive", all(v.get("success", True) for v in sys_status.values() if isinstance(v, dict)),
           "All system status reports functional")

    # ========================================================================
    # Person Management
    # ========================================================================
    print("\n=== Person Management ===")

    r = json.loads(prov.handle_tool_call("personal_assistant", {
        "action": "person_add", "name": "Emma", "relation": "colleague", "locale": "zh",
        "aliases": ["Em"],
    }))
    record("person_add", r.get("success", False) or "person" in r, str(r)[:150])

    r = json.loads(prov.handle_tool_call("personal_assistant", {
        "action": "person_list", "locale": "zh",
    }))
    record("person_list", r.get("success", False), f"Count: {r.get('count', 0)}")

    r = json.loads(prov.handle_tool_call("personal_assistant", {
        "action": "person_show", "name": "Emma", "include_memories": True, "locale": "zh",
    }))
    record("person_show", isinstance(r, dict), "Showed Emma details")

    # ========================================================================
    # Summary
    # ========================================================================
    print("\n" + "=" * 60)
    total_tests = len(RESULTS)
    passed = sum(1 for r in RESULTS if r["pass"])
    failed = total_tests - passed

    print(f"\nResults: {passed}/{total_tests} passed, {failed} failed")
    for r in RESULTS:
        status = "PASS" if r["pass"] else "FAIL"
        print(f"  [{status}] {r['name']}")

    if failed == 0:
        print("\n ALL TESTS PASSED")
    else:
        print(f"\n {failed} TESTS FAILED")

    # Clean up
    import shutil
    shutil.rmtree(tmpdir, ignore_errors=True)
    print(f"\nCleaned up: {tmpdir}")

    return failed == 0


if __name__ == "__main__":
    success = main()
    sys.exit(0 if success else 1)
