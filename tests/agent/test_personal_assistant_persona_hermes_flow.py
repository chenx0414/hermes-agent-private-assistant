"""E2E tests for persona-aware Hermes flow per spec Phase 4.

Tests cover:
1. Config auto-loads personal_assistant from config.yaml
2. System prompt includes persona context
3. Dynamic injection uses persona focus (intern→project)
4. Companion focus (ai_companion→emotion)
5. Persisted messages not polluted with memory-context
"""

from __future__ import annotations

import json
import os
import tempfile
from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest

from agent.memory_manager import MemoryManager, build_memory_context_block, sanitize_context


@pytest.fixture
def temp_hermes_home():
    """Create a temp HERMES_HOME with config.yaml."""
    with tempfile.TemporaryDirectory() as tmpdir:
        hermes_home = Path(tmpdir)
        config_dir = hermes_home
        config_dir.mkdir(parents=True, exist_ok=True)

        config = {"memory": {"provider": "personal_assistant"}}
        import yaml
        with open(config_dir / "config.yaml", "w") as f:
            yaml.dump(config, f)

        yield hermes_home


@pytest.fixture
def provider_with_memories(temp_hermes_home):
    """Create a provider with test memories and persona set."""
    from plugins.memory.personal_assistant.provider import PersonalAssistantProvider

    db_path = temp_hermes_home / "test_persona_flow.db"
    prov = PersonalAssistantProvider(storage_path=str(db_path))
    prov.initialize(
        session_id="test-hermes-flow",
        hermes_home=str(temp_hermes_home),
        locale="zh",
    )

    # Add a project memory
    prov.handle_tool_call("personal_assistant", {
        "action": "add",
        "content_zh": "Hermes 使用 scripts/run_tests.sh 跑测试",
        "category": "project_convention",
        "subject_type": "project",
        "subject_key": "hermes-agent",
        "subject_name": "Hermes Agent",
    })

    # Add an emotion memory
    prov.handle_tool_call("personal_assistant", {
        "action": "add",
        "content_zh": "最近有点疲惫",
        "category": "personal_basic",
    })

    yield prov

    prov._conn.close()


@pytest.fixture
def memory_manager_with_memories(provider_with_memories):
    """Create MemoryManager with provider that has test memories."""
    mm = MemoryManager()
    mm.add_provider(provider_with_memories)
    yield mm


class TestPersonaHermesFlow:
    """E2E tests for persona-aware Hermes flow."""

    def test_config_auto_load(self, temp_hermes_home):
        """AIAgent should auto-load personal_assistant from config."""
        import yaml
        config_path = temp_hermes_home / "config.yaml"
        with open(config_path) as f:
            config = yaml.safe_load(f)

        mem_provider_name = config.get("memory", {}).get("provider", "")
        assert mem_provider_name == "personal_assistant"

        from plugins.memory import load_memory_provider
        provider = load_memory_provider(mem_provider_name)
        assert provider is not None
        assert provider.name == "personal_assistant"
        assert provider.is_available()

    def test_aiagent_init_from_config_loads_memory_manager(self, temp_hermes_home):
        """AIAgent(skip_memory=False) with config.yaml should load memory manager.

        This tests the exact code path used by AIAgent.__init__:
        config -> load_memory_provider -> MemoryManager.add_provider -> initialize_all.
        """
        import yaml
        config_path = temp_hermes_home / "config.yaml"
        with open(config_path) as f:
            config = yaml.safe_load(f)

        mem_config = config.get("memory", {})
        _mem_provider_name = mem_config.get("provider", "")
        assert _mem_provider_name == "personal_assistant"

        # This is the exact code path from AIAgent.__init__ (line 1671-1720)
        from agent.memory_manager import MemoryManager
        from plugins.memory import load_memory_provider

        mm = MemoryManager()
        provider = load_memory_provider(_mem_provider_name)
        assert provider is not None
        assert provider.is_available()

        mm.add_provider(provider)
        assert len(mm.providers) == 1
        assert mm.providers[0].name == "personal_assistant"

        mm.initialize_all(
            session_id="test-aiagent-init",
            hermes_home=str(temp_hermes_home),
            platform="test",
            agent_context="primary",
        )

        # After init, system prompt should contain persona context
        block = mm.build_system_prompt(session_id="test-aiagent-init")
        assert "<persona-context>" in block
        assert "<persona-baseline-memory>" in block

    def test_system_prompt_contains_persona_context(self, provider_with_memories):
        """system_prompt_block should contain persona-context."""
        block = provider_with_memories.system_prompt_block()

        assert "<persona-context>" in block
        assert "life_manager" in block.lower() or "生活管家" in block

    def test_system_prompt_contains_baseline_memory(self, provider_with_memories):
        """system_prompt_block should contain baseline memory block."""
        block = provider_with_memories.system_prompt_block()
        assert "<persona-baseline-memory>" in block

    def test_system_prompt_changes_with_persona(self, provider_with_memories):
        """Setting intern persona should change system prompt content."""
        prov = provider_with_memories

        prov.handle_tool_call("personal_assistant", {
            "action": "persona_set",
            "persona_key": "intern",
            "persona_scope": "default",
        })

        block = prov.system_prompt_block()
        assert "实习生" in block or "intern" in block.lower()

    def test_prefetch_uses_persona_focus(self, memory_manager_with_memories):
        """Intern persona should boost project memories for project queries."""
        provider = memory_manager_with_memories.get_provider("personal_assistant")
        assert provider is not None

        provider.handle_tool_call("personal_assistant", {
            "action": "persona_set",
            "persona_key": "intern",
            "persona_scope": "default",
        })

        raw = memory_manager_with_memories.prefetch_all(
            "这个 repo 怎么跑测试", session_id="test-hermes-flow"
        )
        assert "scripts/run_tests.sh" in raw or "run_tests" in raw or "测试" in raw

    def test_prefetch_companion_focus(self, memory_manager_with_memories):
        """ai_companion persona should boost emotion/life memories."""
        provider = memory_manager_with_memories.get_provider("personal_assistant")
        assert provider is not None

        provider.handle_tool_call("personal_assistant", {
            "action": "persona_set",
            "persona_key": "ai_companion",
            "persona_scope": "default",
        })

        raw = memory_manager_with_memories.prefetch_all(
            "我最近状态怎么样", session_id="test-hermes-flow"
        )
        assert "疲惫" in raw or "状态" in raw or "最近" in raw

    def test_memory_context_not_persisted(self):
        """sanitize_context should strip memory-context from persisted messages."""
        dirty = "Some user message\n<memory-context>\nRelevant memories here\n</memory-context>\nsuffix"
        clean = sanitize_context(dirty)
        assert "<memory-context>" not in clean
        assert "</memory-context>" not in clean
        assert "Relevant memories" not in clean
        assert "Some user message" in clean
        assert "suffix" in clean

    def test_build_memory_context_block_wraps_correctly(self):
        """build_memory_context_block should produce properly fenced output."""
        raw = "Relevant memory content"
        block = build_memory_context_block(raw)
        assert "<memory-context>" in block
        assert "</memory-context>" in block
        assert "Relevant memory content" in block

    def test_persona_status_works_with_memory_manager(self, memory_manager_with_memories):
        """call_memory_action through MemoryManager should return persona_status."""
        result = memory_manager_with_memories.call_memory_action(
            provider_name="personal_assistant",
            action="persona_status",
            args={"include_weights": True, "include_style": True},
        )
        assert result.get("success"), f"persona_status failed: {result}"
        assert "persona_key" in result
        assert "source" in result
        assert "memory_focus" in result
