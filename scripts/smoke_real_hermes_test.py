#!/usr/bin/env python3
"""Real Hermes + Real Model Dialog Test for Personal Assistant Memory System.

Tests the full memory pipeline with a real LLM API:
1. Provider initialization
2. Memory addition and retrieval
3. LLM-powered semantic extraction (Minimax/DeepSeek)
4. Persona injection with custom style
5. System prompt block generation

Usage:
    export MINIMAX_API_KEY="sk-cp-..."
    python scripts/smoke_real_hermes_test.py
"""

import json
import os
import sys
import tempfile
from pathlib import Path

# Ensure project root is in path
_project_root = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(_project_root))


def test_provider_init():
    """Test 1: Provider initializes successfully."""
    print("=== Test 1: Provider Initialization ===")
    tmpdir = tempfile.mkdtemp()
    hermes_home = Path(tmpdir)
    storage_path = str(hermes_home / "plugins" / "personal_assistant" / "profile.db")

    from plugins.memory.personal_assistant.provider import PersonalAssistantProvider
    prov = PersonalAssistantProvider(storage_path=storage_path)
    prov.initialize(session_id="real-hermes-test", hermes_home=str(hermes_home), locale="zh")

    assert prov._initialized, "Provider should be initialized"
    print(f"  OK - Initialized at {storage_path}")
    return prov


def test_memory_add_list(prov):
    """Test 2: Add and list memories."""
    print("\n=== Test 2: Memory Add & List ===")

    r = json.loads(prov.handle_tool_call("memory", {
        "action": "add",
        "content_en": "User is an AI researcher",
        "content_zh": "用户是AI研究员",
        "category_code": "personal_basic",
    }))
    assert r["success"], f"Add failed: {r}"
    print(f"  OK - Added memory: {r['fact_id']}")

    r = json.loads(prov.handle_tool_call("personal_assistant", {
        "action": "list", "locale": "zh",
    }))
    facts = r.get("facts", [])
    assert len(facts) >= 1, "Should have at least 1 fact"
    print(f"  OK - Listed {len(facts)} facts")


def test_llm_semantic_extraction():
    """Test 3: Real LLM semantic extraction with Minimax/DeepSeek."""
    print("\n=== Test 3: LLM Semantic Extraction ===")

    api_key = os.environ.get("MINIMAX_API_KEY") or os.environ.get("DEEPSEEK_API_KEY")
    if not api_key:
        print("  SKIP - No API key configured (set MINIMAX_API_KEY or DEEPSEEK_API_KEY)")
        return

    from plugins.memory.personal_assistant.llm_client import AnthropicCompatibleClient
    from plugins.memory.personal_assistant.llm_extractor import LLMExtractor

    base_url = os.environ.get("LLM_BASE_URL", "https://api.minimaxi.com/anthropic")
    model = os.environ.get("LLM_MODEL", "MiniMax-M2.7-highspeed")

    client = AnthropicCompatibleClient(base_url=base_url, model=model, api_key=api_key)
    extractor = LLMExtractor(client)

    text = "我叫张三，今年25岁，是一名在北京工作的软件工程师。我喜欢喝咖啡，每天早上都要喝一杯。"
    facts = extractor.extract_facts(text, locale="zh", max_facts=5)

    assert len(facts) > 0, f"LLM should extract at least 1 fact, got {len(facts)}"
    print(f"  OK - LLM extracted {len(facts)} facts:")
    for f in facts:
        print(f"    [{f.get('category_code', '?')}] {f.get('content_zh', f.get('content_en', '?'))} (confidence: {f.get('confidence', 0):.2f})")


def test_persona_injection(prov):
    """Test 4: Persona injection with custom style."""
    print("\n=== Test 4: Persona Injection ===")

    r = json.loads(prov.handle_tool_call("memory", {
        "action": "persona_set",
        "persona_key": "ai_companion",
        "persona_scope": "default",
    }))
    assert r["success"], f"Persona set failed: {r}"
    print(f"  OK - Set persona to ai_companion")

    r = json.loads(prov.handle_tool_call("memory", {
        "action": "persona_update_style",
        "persona_key": "ai_companion",
        "style": {"user_address": "小马"},
    }))
    assert r["success"], f"Style update failed: {r}"
    print(f"  OK - Updated user_address to 小马")

    block = prov.system_prompt_block()
    assert "小马" in block, f"Persona block should contain '小马', got:\n{block[:200]}"
    print(f"  OK - Persona block contains custom address '小马'")
    print(f"  Block length: {len(block)} chars")


def test_hybrid_search(prov):
    """Test 5: Hybrid search with RRF fusion."""
    print("\n=== Test 5: Hybrid Search ===")

    from plugins.memory.personal_assistant.hybrid_retriever import HybridRetriever
    hr = HybridRetriever(prov)

    results = hr.search("researcher", locale="zh", limit=5)
    assert len(results) > 0, "Hybrid search should find results"
    print(f"  OK - Hybrid search found {len(results)} results")


def main():
    print("Hermes Personal Assistant - Real Model Dialog Test")
    print("=" * 60)

    prov = test_provider_init()
    test_memory_add_list(prov)
    test_llm_semantic_extraction()
    test_persona_injection(prov)
    test_hybrid_search(prov)

    print("\n" + "=" * 60)
    print("ALL REAL HERMES TESTS PASSED")
    print("=" * 60)

    try:
        prov._conn.close()
    except Exception:
        pass


if __name__ == "__main__":
    main()
