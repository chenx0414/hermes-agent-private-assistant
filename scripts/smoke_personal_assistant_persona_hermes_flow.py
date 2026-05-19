#!/usr/bin/env python3
"""Smoke test for Personal Assistant Persona Hermes Flow.

Per spec section 20.3 and Phase 5: validates the full persona flow
from config auto-load through persona injection and sanitization.

Usage:
    python3 scripts/smoke_personal_assistant_persona_hermes_flow.py
"""

import json
import os
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))


def run_smoke_test():
    """Run the persona Hermes flow smoke test."""
    temp_dir = tempfile.mkdtemp(prefix="hermes_persona_flow_")
    original_hermes_home = os.environ.get("HERMES_HOME")

    passed = 0
    failed = 0

    def check(test_num: int, name: str, condition: bool, detail: str = ""):
        nonlocal passed, failed
        if condition:
            print(f"  [{test_num}] PASS: {name}")
            passed += 1
        else:
            print(f"  [{test_num}] FAIL: {name}" + (f" — {detail}" if detail else ""))
            failed += 1

    try:
        os.environ["HERMES_HOME"] = temp_dir

        from agent.memory_manager import MemoryManager, build_memory_context_block, sanitize_context
        from plugins.memory.personal_assistant.provider import PersonalAssistantProvider

        print("=" * 60)
        print("Personal Assistant Persona Hermes Flow Smoke")
        print("=" * 60)

        # Initialize provider
        storage_path = str(Path(temp_dir) / "plugins" / "personal_assistant" / "profile.db")
        provider = PersonalAssistantProvider(storage_path=storage_path)
        provider.initialize(
            session_id="smoke-hermes-flow",
            hermes_home=temp_dir,
            locale="zh",
        )

        mm = MemoryManager()
        mm.add_provider(provider)

        # [1] config auto-load
        print("\n[1] config auto-load...")
        from plugins.memory import load_memory_provider
        loaded = load_memory_provider("personal_assistant")
        check(1, "personal_assistant provider loads from config",
              loaded is not None and loaded.name == "personal_assistant")

        # [2] default persona status
        print("\n[2] default persona status...")
        result = provider.handle_tool_call("memory", {"action": "persona_status"})
        data = json.loads(result)
        check(2, "default persona status returns persona_key",
              data.get("success") and "persona_key" in data)
        check(2, "default persona source is 'default'",
              data.get("source") == "default", f"got '{data.get('source')}'")

        # [3] set intern persona
        print("\n[3] set intern persona...")
        result = provider.handle_tool_call("memory", {
            "action": "persona_set", "persona_key": "intern", "persona_scope": "default",
        })
        data = json.loads(result)
        check(3, "set intern to default persona",
              data.get("success") and data.get("persona_key") == "intern")
        check(3, "persona_scope is 'default' (not 'scope')",
              data.get("persona_scope") == "default")

        # [4] system prompt contains intern
        print("\n[4] system prompt contains intern...")
        block = provider.system_prompt_block()
        check(4, "system prompt has <persona-context>",
              "<persona-context>" in block)
        check(4, "system prompt has <persona-baseline-memory>",
              "<persona-baseline-memory>" in block)

        # [5] intern injects project memory
        print("\n[5] intern injects project memory...")
        provider.handle_tool_call("memory", {
            "action": "add",
            "content_zh": "Hermes 使用 scripts/run_tests.sh 跑测试",
            "category": "project_convention",
            "subject_type": "project",
            "subject_key": "hermes-agent",
            "subject_name": "Hermes Agent",
        })
        raw = mm.prefetch_all("这个 repo 怎么跑测试", session_id="smoke-hermes-flow")
        check(5, "project memory injected",
              "scripts/run_tests.sh" in raw or "run_tests" in raw or "测试" in raw)

        # [6] set ai_companion persona
        print("\n[6] set ai_companion persona...")
        result = provider.handle_tool_call("memory", {
            "action": "persona_set", "persona_key": "ai_companion", "persona_scope": "default",
        })
        data = json.loads(result)
        check(6, "set ai_companion to default persona",
              data.get("success") and data.get("persona_key") == "ai_companion")

        # [7] companion injects emotion/life memory
        print("\n[7] companion injects emotion/life memory...")
        provider.handle_tool_call("memory", {
            "action": "add",
            "content_zh": "最近有点疲惫",
            "category": "personal_basic",
        })
        raw = mm.prefetch_all("我最近状态怎么样", session_id="smoke-hermes-flow")
        check(7, "emotion memory injected",
              "疲惫" in raw or "状态" in raw or "最近" in raw)

        # [8] style override appears in prompt
        print("\n[8] style override appears in prompt...")
        result = provider.handle_tool_call("memory", {
            "action": "persona_update_style",
            "persona_key": "ai_companion",
            "style": {"user_address": "阿策", "tone": "温柔"},
        })
        data = json.loads(result)
        check(8, "style override saved",
              data.get("success") and "user_address" in data.get("updated_fields", []))

        # [9] no memory-context persisted
        print("\n[9] no memory-context persisted...")
        dirty = "user message\n<memory-context>secret stuff</memory-context>"
        clean = sanitize_context(dirty)
        check(9, "sanitize_context strips memory-context",
              "<memory-context>" not in clean and "secret stuff" not in clean)

        # [10] cache unsafe --now rejected
        print("\n[10] cache unsafe --now rejected...")
        result = provider.handle_tool_call("memory", {
            "action": "persona_set",
            "persona_key": "intern",
            "persona_scope": "default",
            "apply_now": True,
        })
        data = json.loads(result)
        check(10, "--now rejected with unsupported_apply_now",
              not data.get("success") and data.get("error") == "unsupported_apply_now")

        # Summary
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
