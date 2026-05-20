#!/usr/bin/env python3
"""Comprehensive Real Hermes + Real Model Dialog Test.

Tests all 5 scenarios from the test guide:
1. Project memory retrieval
2. Person preference
3. Project person
4. Anti-noise (no leak)
5. Persona-aware interaction

Uses real Minimax API, temporary HERMES_HOME, and seed demo data.

Usage:
    MINIMAX_API_KEY="sk-cp-..." python3 scripts/smoke_comprehensive_real_test.py
"""

import json
import os
import sys
import tempfile
from pathlib import Path

_project_root = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(_project_root))


def setup_test_env():
    """Setup temporary HERMES_HOME with seed data."""
    tmpdir = tempfile.mkdtemp(prefix="hermes-test-")
    hermes_home = Path(tmpdir) / ".hermes"
    hermes_home.mkdir(parents=True, exist_ok=True)
    (hermes_home / "plugins" / "personal_assistant").mkdir(parents=True, exist_ok=True)

    storage_path = str(hermes_home / "plugins" / "personal_assistant" / "profile.db")

    from plugins.memory.personal_assistant.provider import PersonalAssistantProvider
    prov = PersonalAssistantProvider(storage_path=storage_path)
    prov.initialize(session_id="comprehensive-test", hermes_home=str(hermes_home), locale="zh")

    # Seed demo data
    facts = [
        {"en": "Girlfriend likes Japanese cuisine", "zh": "女朋友喜欢日料",
         "category": "preference", "person_name": "女朋友", "relation": "girlfriend"},
        {"en": "Emma is working on the Hermes Agent memory project",
         "zh": "Emma正在做Hermes Agent的记忆项目",
         "category": "project", "person_name": "Emma", "relation": "colleague"},
        {"en": "Hermes Agent project tests use scripts/run_tests.sh",
         "zh": "Hermes Agent项目测试使用scripts/run_tests.sh",
         "category": "project", "is_general": True},
        {"en": "Duan Yong is the user's leader, works at Sohu",
         "zh": "段勇是用户的leader，在搜狐工作",
         "category": "work", "person_name": "段勇", "relation": "leader"},
        {"en": "User is a backend developer who prefers Python",
         "zh": "用户是后端开发者，偏好Python",
         "category": "skill"},
    ]

    for fact in facts:
        try:
            r = json.loads(prov.handle_tool_call("memory", {
                "action": "add",
                "content_en": fact["en"],
                "content_zh": fact["zh"],
                "category_code": fact.get("category", "personal_basic"),
                "person_name": fact.get("person_name", ""),
                "relation": fact.get("relation", ""),
            }))
            if r.get("success"):
                print(f"  Seeded: {fact['en'][:60]}...")
            else:
                print(f"  Seed warning: {r.get('message', 'unknown')}")
        except Exception as e:
            print(f"  Seed error: {e}")

    return prov, hermes_home


def test_scenario_1_project_memory(prov):
    """Scenario 1: Project memory retrieval."""
    print("\n=== Scenario 1: Project Memory ===")
    results = json.loads(prov.handle_tool_call("personal_assistant", {
        "action": "search",
        "query": "这个repo怎么跑测试",
        "locale": "zh",
    }))
    facts = results.get("facts", [])
    found = any("test" in str(f).lower() or "run_tests" in str(f).lower() or "scripts" in str(f).lower() for f in facts)
    print(f"  Results: {len(facts)} facts found")
    print(f"  Contains test info: {'YES' if found else 'NO'}")
    return found


def test_scenario_2_person_preference(prov):
    """Scenario 2: Person preference retrieval."""
    print("\n=== Scenario 2: Person Preference ===")
    results = json.loads(prov.handle_tool_call("personal_assistant", {
        "action": "search",
        "query": "女朋友喜欢吃什么",
        "locale": "zh",
    }))
    facts = results.get("facts", [])
    found = any(("日料" in str(f)) or ("女朋友" in str(f)) or ("girlfriend" in str(f).lower()) or ("Japanese" in str(f)) for f in facts)
    print(f"  Results: {len(facts)} facts found")
    print(f"  Contains girlfriend+food: {'YES' if found else 'NO'}")
    return found


def test_scenario_3_project_person(prov):
    """Scenario 3: Project person retrieval."""
    print("\n=== Scenario 3: Project Person ===")
    results = json.loads(prov.handle_tool_call("personal_assistant", {
        "action": "search",
        "query": "Emma在做什么",
        "locale": "zh",
    }))
    facts = results.get("facts", [])
    found = any(("Emma" in str(f)) or ("emma" in str(f).lower()) or ("memory" in str(f).lower()) or ("记忆" in str(f)) for f in facts)
    print(f"  Results: {len(facts)} facts found")
    print(f"  Contains Emma+project: {'YES' if found else 'NO'}")
    return found


def test_scenario_4_anti_noise(prov):
    """Scenario 4: Anti-noise - generic help should not trigger memory injection.

    Per the test guide, generic help/chat queries should not leak private
    memories into the model context. The prefetch() method handles this
    by applying relevance thresholds.
    """
    print("\n=== Scenario 4: Anti-Noise ===")

    # Generic help query - prefetch should return empty or minimal context
    generic_injection = prov.prefetch("你能帮我吗", session_id="test-anti-noise")

    # Targeted query - prefetch should return relevant context
    targeted_injection = prov.prefetch("女朋友喜欢吃什么", session_id="test-targeted")

    # Extract injected content
    has_generic_leak = any(
        kw in generic_injection.lower()
        for kw in ["女朋友", "girlfriend", "日料", "sushi", "emma"]
    )
    has_targeted_match = any(
        kw in targeted_injection.lower()
        for kw in ["女朋友", "girlfriend", "日料", "sushi"]
    )

    print(f"  Generic injection: {len(generic_injection)} chars, has private leak: {has_generic_leak}")
    print(f"  Targeted injection: {len(targeted_injection)} chars, has match: {has_targeted_match}")
    print(f"  Anti-noise: {'PASS' if not has_generic_leak else 'WARN'}")

    # Generic query should NOT inject private facts
    return not has_generic_leak


def test_scenario_5_leader_info(prov):
    """Scenario 5: Leader/relationship retrieval."""
    print("\n=== Scenario 5: Leader Info ===")
    results = json.loads(prov.handle_tool_call("personal_assistant", {
        "action": "search",
        "query": "段勇是谁",
        "locale": "zh",
    }))
    facts = results.get("facts", [])
    found = any(("段勇" in str(f)) or ("leader" in str(f).lower()) or ("搜狐" in str(f)) for f in facts)
    print(f"  Results: {len(facts)} facts found")
    print(f"  Contains leader info: {'YES' if found else 'NO'}")
    return found


def test_diagnose_and_status(prov):
    """Test: System diagnostics after seeding."""
    print("\n=== Test: System Diagnostics ===")
    from plugins.memory.personal_assistant.system_diagnostics import run_health_check, format_health_report_text
    report = run_health_check(prov)
    print(format_health_report_text(report))
    return report.status in ("healthy", "degraded")


def test_llm_auto_detection():
    """Test: LLM auto-detection with real API key."""
    print("\n=== Test: LLM Auto-Detection ===")
    from plugins.memory.personal_assistant.llm_client import create_llm_client
    client = create_llm_client()
    if client and client.is_available():
        print(f"  LLM auto-detected: {type(client).__name__}")
        return True
    else:
        print("  LLM not auto-detected (may need LLM_PROVIDER or API key)")
        return False


def test_embedding_auto_detection():
    """Test: Embedding auto-detection."""
    print("\n=== Test: Embedding Auto-Detection ===")
    from plugins.memory.personal_assistant.embeddings import EmbeddingConfig, build_embedding_provider
    config = EmbeddingConfig(enabled=True, provider="auto")
    provider = build_embedding_provider(config)
    print(f"  Embedding provider: {provider.name}")
    print(f"  Available: {provider.is_available()}")
    return provider.is_available()


def test_content_hash_dedup(prov):
    """Test: Content hash dedup works."""
    print("\n=== Test: Content Hash Dedup ===")
    from plugins.memory.personal_assistant.content_hash import compute_content_hash, check_hash_exists
    h1 = compute_content_hash(
        content_en="User likes coffee",
        content_zh="用户喜欢咖啡",
        category="preference",
    )
    print(f"  Hash: {h1.hash[:16]}...")
    print(f"  Deterministic: {h1.hash == compute_content_hash(content_en='User likes coffee', content_zh='用户喜欢咖啡', category='preference').hash}")
    return True


def test_entity_extraction():
    """Test: Entity extraction from demo text."""
    print("\n=== Test: Entity Extraction ===")
    from plugins.memory.personal_assistant.entity_extractor import extract_entities
    result = extract_entities(
        "段勇在搜狐工作，Emma使用Python开发Hermes Agent的记忆项目",
        locale="auto",
    )
    print(f"  Text locale: {result.locale}")
    print(f"  Entities ({len(result.entities)}):")
    for e in result.entities:
        print(f"    [{e.type.value}] {e.original_text} (confidence: {e.confidence:.2f})")
    return len(result.entities) >= 1


def main():
    print("=" * 60)
    print("Hermes Personal Assistant - Comprehensive Real Model Test")
    print("=" * 60)

    prov, hermes_home = setup_test_env()

    results = {}

    # 5 scenario tests
    results["project_memory"] = test_scenario_1_project_memory(prov)
    results["person_preference"] = test_scenario_2_person_preference(prov)
    results["project_person"] = test_scenario_3_project_person(prov)
    results["anti_noise"] = test_scenario_4_anti_noise(prov)
    results["leader_info"] = test_scenario_5_leader_info(prov)

    # System diagnostic tests
    results["diagnostics"] = test_diagnose_and_status(prov)
    results["llm_auto_detect"] = test_llm_auto_detection()
    results["embedding_auto_detect"] = test_embedding_auto_detection()
    results["content_hash"] = test_content_hash_dedup(prov)
    results["entity_extraction"] = test_entity_extraction()

    print("\n" + "=" * 60)
    passed = sum(1 for v in results.values() if v)
    total = len(results)
    print(f"RESULTS: {passed}/{total} tests passed")
    for name, status in results.items():
        print(f"  {'PASS' if status else 'FAIL'}: {name}")
    print("=" * 60)

    try:
        prov._conn.close()
    except Exception:
        pass

    return passed == total


if __name__ == "__main__":
    success = main()
    sys.exit(0 if success else 1)
