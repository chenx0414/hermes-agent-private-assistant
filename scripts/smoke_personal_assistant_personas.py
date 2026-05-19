#!/usr/bin/env python3
"""Smoke test for Personal Assistant Persona System.

Per spec section 20.3 and Phase 8: validates the full persona flow
from provider init through persona injection into system prompt.

Usage:
    python3 scripts/smoke_personal_assistant_personas.py
"""

import json
import os
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))


def run_smoke_test():
    """Run the persona system smoke test."""
    temp_dir = tempfile.mkdtemp(prefix="hermes_persona_smoke_")
    original_hermes_home = os.environ.get("HERMES_HOME")

    passed = 0
    failed = 0

    try:
        os.environ["HERMES_HOME"] = temp_dir

        from plugins.memory.personal_assistant.provider import PersonalAssistantProvider

        provider = PersonalAssistantProvider(
            storage_path=str(Path(temp_dir) / "plugins" / "personal_assistant" / "profile.db")
        )
        provider.initialize(session_id="smoke_persona_session", hermes_home=temp_dir, locale="zh")

        print("=" * 60)
        print("Personal Assistant Persona System Smoke Test")
        print("=" * 60)

        # Test 1: Builtin personas seeded
        print("\n[TEST 1] Builtin personas seeded...")
        cursor = provider._conn.execute("SELECT COUNT(*) as cnt FROM assistant_personas")
        count = cursor.fetchone()["cnt"]
        assert count == 3, f"Expected 3 personas, got {count}"
        print(f"    PASS: {count} builtin personas seeded")
        passed += 1

        # Test 2: System prompt contains persona context
        print("\n[TEST 2] System prompt contains persona context...")
        block = provider.system_prompt_block()
        assert "<persona-context>" in block
        print("    PASS: persona-context in system prompt")
        passed += 1

        # Test 3: System prompt contains baseline memory
        print("\n[TEST 3] System prompt contains baseline memory...")
        assert "<persona-baseline-memory>" in block
        print("    PASS: persona-baseline-memory in system prompt")
        passed += 1

        # Test 4: Tool: persona_list
        print("\n[TEST 4] Tool: persona_list...")
        result = provider.handle_tool_call("memory", {"action": "persona_list"})
        data = json.loads(result)
        assert data.get("success"), f"persona_list failed: {data}"
        assert len(data["personas"]) == 3
        keys = [p["key"] for p in data["personas"]]
        assert "life_manager" in keys
        print(f"    PASS: {len(data['personas'])} personas: {', '.join(keys)}")
        passed += 1

        # Test 5: Tool: persona_get
        print("\n[TEST 5] Tool: persona_get intern...")
        result = provider.handle_tool_call("memory", {
            "action": "persona_get", "persona_key": "intern",
        })
        data = json.loads(result)
        assert data.get("success")
        assert data["persona"]["key"] == "intern"
        print(f"    PASS: Got {data['persona']['key']}")
        passed += 1

        # Test 6: Tool: persona_set default
        print("\n[TEST 6] Tool: persona_set default = intern...")
        result = provider.handle_tool_call("memory", {
            "action": "persona_set", "persona_key": "intern", "persona_scope": "default",
        })
        data = json.loads(result)
        assert data.get("success")
        print(f"    PASS: Default persona set to {data['persona_key']}")
        passed += 1

        # Test 7: Tool: persona_update_style
        print("\n[TEST 7] Tool: persona_update_style...")
        result = provider.handle_tool_call("memory", {
            "action": "persona_update_style",
            "persona_key": "ai_companion",
            "style": {"user_address": "阿策"},
        })
        data = json.loads(result)
        assert data.get("success")
        print(f"    PASS: Style updated: {data['updated_fields']}")
        passed += 1

        # Test 8: Tool: persona_preview
        print("\n[TEST 8] Tool: persona_preview intern...")
        result = provider.handle_tool_call("memory", {
            "action": "persona_preview", "persona_key": "intern", "limit": 5,
        })
        data = json.loads(result)
        assert data.get("success")
        assert "rendered" in data
        print("    PASS: Preview generated")
        passed += 1

        # Test 9: System prompt reflects intern persona
        print("\n[TEST 9] System prompt with intern persona...")
        block = provider.system_prompt_block()
        assert "Intern" in block or "实习生" in block
        print("    PASS: System prompt reflects intern")
        passed += 1

        # Test 10: Memory write still works with persona
        print("\n[TEST 10] Memory write with persona active...")
        result = provider.handle_tool_call("memory", {
            "action": "add",
            "content_zh": "测试记忆写入",
            "content_en": "Test memory write",
            "category_code": "personal_basic",
        })
        data = json.loads(result)
        assert data.get("success")
        print("    PASS: Memory write works")
        passed += 1

        print("\n" + "=" * 60)
        total = passed + failed
        print(f"Smoke Test Results: {passed}/{total} passed")
        if failed:
            print(f"FAILURES: {failed}")
        print("=" * 60)

        return failed == 0

    except Exception as e:
        print(f"\nSMOKE TEST FAILED: {e}", file=sys.stderr)
        import traceback
        traceback.print_exc()
        return False
    finally:
        if original_hermes_home is not None:
            os.environ["HERMES_HOME"] = original_hermes_home
        else:
            os.environ.pop("HERMES_HOME", None)
        import shutil
        shutil.rmtree(temp_dir, ignore_errors=True)


if __name__ == "__main__":
    success = run_smoke_test()
    sys.exit(0 if success else 1)
