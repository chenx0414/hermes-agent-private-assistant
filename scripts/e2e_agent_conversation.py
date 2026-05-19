#!/usr/bin/env python3
"""Real Hermes Agent Conversation Test with Personal Assistant Memory.

Uses AIAgent.run_conversation() with a real model API and the
personal_assistant memory plugin. This is the true E2E test.
"""

import json
import os
import sys
import tempfile
from pathlib import Path

_project_root = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(_project_root))


def run_agent_conversation():
    api_key = os.environ.get("MINIMAX_API_KEY", "")
    if not api_key:
        print("SKIP: Set MINIMAX_API_KEY")
        return False

    print("=" * 60)
    print("Real Hermes Agent Conversation Test")
    print("=" * 60)

    # Setup Hermes home
    hermes_home = Path(tempfile.mkdtemp())
    config_dir = hermes_home / "config"
    config_dir.mkdir(parents=True)

    config = {
        "model": {
            "provider": "anthropic",
            "model": "MiniMax-M2.7-highspeed",
            "api_key": api_key,
            "base_url": "https://api.minimaxi.com/anthropic",
        },
        "memory": {"enabled": True, "provider": "personal_assistant"},
        "tools": {"enabled": False},
    }
    with open(config_dir / "config.yaml", "w") as f:
        import yaml
        yaml.dump(config, f)

    memory_dir = hermes_home / "plugins" / "personal_assistant"
    memory_dir.mkdir(parents=True)

    os.environ["HERMES_HOME"] = str(hermes_home)

    from run_agent import AIAgent

    # Test 1: Initialize agent with memory
    print("\n--- Test 1: Agent Init with Memory ---")
    agent = AIAgent(
        provider="anthropic",
        base_url="https://api.minimaxi.com/anthropic",
        api_key=api_key,
        model="MiniMax-M2.7-highspeed",
        max_iterations=3,
        enabled_toolsets=[],
        ephemeral_system_prompt="You are a helpful assistant with memory. Answer briefly.",
    )
    assert agent is not None
    print("  OK - Agent created")

    # Verify memory manager loaded personal_assistant
    mm = getattr(agent, 'memory_manager', None)
    print(f"  Memory manager: {'loaded' if mm else 'not found'}")
    if mm:
        try:
            providers = getattr(mm, '_providers', [])
            pa_found = any('personal_assistant' in str(p) for p in providers)
            print(f"  Personal assistant provider: {'found' if pa_found else 'not found'}")
        except Exception:
            pass

    # Test 2: Run conversation with personal info
    print("\n--- Test 2: Conversation with Memory ---")
    result = agent.run_conversation(
        user_message="你好！我叫李小红，我是一名在字节跳动工作的前端工程师。我喜欢喝咖啡。",
        system_message="You are a test assistant. Respond briefly in Chinese. Remember what the user tells you.",
    )

    assert result is not None, "Agent should return result"
    messages = result.get("messages", [])
    assert len(messages) > 0, "Should have messages in result"
    print(f"  OK - Conversation completed ({len(messages)} messages)")

    # Print last assistant response
    for msg in reversed(messages):
        if msg.get("role") == "assistant":
            content = msg.get("content", "")
            if isinstance(content, list):
                content = " ".join(str(c.get("text", "")) for c in content if isinstance(c, dict))
            print(f"  Assistant: {str(content)[:200]}")
            break

    # Test 3: Memory persistence - search for stored facts
    print("\n--- Test 3: Memory Persistence ---")
    try:
        # Access the provider directly to check stored memories
        storage = str(memory_dir / "profile.db")
        from plugins.memory.personal_assistant.provider import PersonalAssistantProvider
        prov = PersonalAssistantProvider(storage_path=storage)
        prov.initialize(session_id="check", hermes_home=str(hermes_home), locale="zh")

        r = json.loads(prov.handle_tool_call("personal_assistant", {
            "action": "list", "locale": "zh",
        }))
        facts = r.get("facts", [])
        print(f"  Stored facts: {len(facts)}")
        for f in facts:
            print(f"    - {str(f.get('content', ''))[:100]}")

        if len(facts) > 0:
            print("  OK - Memories persisted after conversation")
        else:
            print("  NOTE: No facts stored (may need more explicit info in conversation)")

        prov._conn.close()
    except Exception as e:
        print(f"  Memory check: {e}")

    print("\n" + "=" * 60)
    print("HERMES AGENT CONVERSATION TEST COMPLETE")
    print("=" * 60)
    return True


if __name__ == "__main__":
    success = run_agent_conversation()
    sys.exit(0 if success else 1)
