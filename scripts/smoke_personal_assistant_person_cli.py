#!/usr/bin/env python3
"""Smoke test for Personal Assistant Person CLI.

Usage:
    HERMES_HOME="$(mktemp -d)" python scripts/smoke_personal_assistant_person_cli.py

This script tests the person CLI via the provider API:
1. hermes personal_assistant person add
2. hermes personal_assistant person list
3. hermes personal_assistant person show
4. search and prefetch retrieval

Note: Tests via provider API for reliability. Real CLI integration
testing would require hermes binary in PATH.
"""

import json
import os
import sys
import tempfile
from pathlib import Path

# Add project root to path
sys.path.insert(0, "/Users/xzc/Downloads/hermes-agent")

from plugins.memory.personal_assistant.provider import PersonalAssistantProvider


def main():
    # Create temp hermes home
    with tempfile.TemporaryDirectory() as tmpdir:
        storage_path = Path(tmpdir) / "test_profile.db"

        print("=== Personal Assistant Person CLI Smoke Test ===\n")

        # Initialize provider
        prov = PersonalAssistantProvider(storage_path=str(storage_path))
        prov.initialize(session_id="smoke_test", locale="zh")

        # Test 1: person add
        print("1. Testing person add...")
        result = prov.handle_tool_call("personal_assistant", {
            "action": "person_add",
            "name": "段勇",
            "relation": "leader",
            "note": "工作在搜狐",
            "locale": "zh",
        })
        data = json.loads(result)
        if not data.get("success"):
            print(f"   FAIL: person add failed: {data}")
            return 1
        if data.get("person", {}).get("display_name") == "段勇":
            print(f"   PASS: person add succeeded")
        else:
            print(f"   WARN: person add unclear: {data}")

        # Test 2: person list
        print("\n2. Testing person list...")
        result = prov.handle_tool_call("personal_assistant", {
            "action": "person_list",
            "locale": "zh",
        })
        data = json.loads(result)
        if not data.get("success"):
            print(f"   FAIL: person list failed: {data}")
            return 1
        persons = data.get("persons", [])
        display_names = [p.get("display_name") for p in persons]
        if "段勇" in display_names:
            print(f"   PASS: person list shows 段勇")
        else:
            print(f"   FAIL: person list doesn't show 段勇: {display_names}")
            return 1

        # Test 3: person show
        print("\n3. Testing person show...")
        result = prov.handle_tool_call("personal_assistant", {
            "action": "person_show",
            "name": "段勇",
            "include_memories": True,
            "locale": "zh",
        })
        data = json.loads(result)
        if not data.get("success"):
            print(f"   FAIL: person show failed: {data}")
            return 1
        person = data.get("person", {})
        memories = data.get("memories", [])
        if person.get("display_name") == "段勇" and any("搜狐" in m.get("content", "") for m in memories):
            print(f"   PASS: person show shows name and memory")
        else:
            print(f"   FAIL: person show incomplete")
            print(f"   person: {person}")
            print(f"   memories: {memories}")
            return 1

        # Test 4: search
        print("\n4. Testing search...")
        result = prov.handle_tool_call("personal_assistant", {
            "action": "search",
            "query": "段勇",
            "locale": "zh",
        })
        data = json.loads(result)
        facts = data.get("facts", [])
        if any("搜狐" in f.get("content", "") or "段勇" in f.get("content", "") for f in facts):
            print(f"   PASS: search finds person")
        else:
            print(f"   FAIL: search didn't find person facts: {[f.get('content') for f in facts]}")
            return 1

        # Test 5: prefetch
        print("\n5. Testing prefetch...")
        result = prov.prefetch("段勇是谁", session_id="smoke_test")
        content = str(result)
        if "段勇" in content or "搜狐" in content:
            print(f"   PASS: prefetch returns relevant content")
        else:
            print(f"   FAIL: prefetch didn't return relevant content: {content[:100]}")
            return 1

        # Test 6: JSON output
        print("\n6. Testing JSON output...")
        result = prov.handle_tool_call("personal_assistant", {
            "action": "person_add",
            "name": "Emma Chen",
            "relation": "colleague",
            "locale": "en",
        })
        data = json.loads(result)
        if data.get("success"):
            print(f"   PASS: JSON output valid and successful")
        else:
            print(f"   FAIL: JSON add not successful: {data}")
            return 1

        prov.shutdown()

        print("\n=== All smoke tests passed ===")
        return 0


if __name__ == "__main__":
    sys.exit(main())
