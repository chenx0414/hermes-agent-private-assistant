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
import sys
import tempfile
import types
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

import pytest

# Stub missing optional deps before importing run_agent (same pattern as
# tests/run_agent/test_anthropic_error_handling.py).
sys.modules.setdefault("fire", types.SimpleNamespace(Fire=lambda *a, **k: None))
sys.modules.setdefault("firecrawl", types.SimpleNamespace(Firecrawl=object))
sys.modules.setdefault("fal_client", types.SimpleNamespace())

import run_agent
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


# ---------------------------------------------------------------------------
# P2: Real AIAgent instantiation with mocked completion client
# ---------------------------------------------------------------------------


class TestAIAgentPersonaIntegration:
    """Tests that instantiate AIAgent(skip_memory=False) with a mocked API.

    These tests verify the full integration path from config.yaml through
    AIAgent.__init__ into the memory provider, system prompt, prefetch,
    and API-call-time memory injection.
    """

    def test_aiagent_loads_memory_manager_from_config(
        self, monkeypatch, tmp_path,
    ):
        """AIAgent(skip_memory=False) loads personal_assistant from config."""
        import yaml

        self._setup_hermes_home(tmp_path, monkeypatch)
        self._patch_heavy_deps(monkeypatch)

        agent = self._make_agent("test-mem-load")
        try:
            assert agent._memory_manager is not None
            assert agent._memory_manager.get_provider("personal_assistant") is not None
        finally:
            self._cleanup_agent(agent)

    def test_system_prompt_includes_persona_context(
        self, monkeypatch, tmp_path,
    ):
        """System prompt from AIAgent._build_system_prompt has persona-context."""
        import yaml

        self._setup_hermes_home(tmp_path, monkeypatch)
        self._patch_heavy_deps(monkeypatch)

        agent = self._make_agent("test-sys-prompt")
        try:
            agent._memory_manager.call_memory_action(
                "personal_assistant", "add", {
                    "content_zh": "跑测试使用 scripts/run_tests.sh",
                    "category": "project_convention",
                    "subject_type": "project",
                    "subject_key": "hermes-agent",
                    "subject_name": "Hermes Agent",
                },
            )
            sys_prompt = agent._build_system_prompt()
            assert "<persona-context>" in sys_prompt
            assert "<persona-baseline-memory>" in sys_prompt
        finally:
            self._cleanup_agent(agent)

    def test_api_messages_contain_memory_injection(
        self, monkeypatch, tmp_path,
    ):
        """API-call-time copy has memory injection; persisted messages don't."""
        import yaml

        self._setup_hermes_home(tmp_path, monkeypatch)
        self._patch_heavy_deps(monkeypatch)

        agent = self._make_agent("test-mem-inject")
        try:
            # Add a test memory
            result = agent._memory_manager.call_memory_action(
                "personal_assistant", "add", {
                    "content_zh": "跑测试使用 scripts/run_tests.sh",
                    "category": "project_convention",
                    "subject_type": "project",
                    "subject_key": "hermes-agent",
                    "subject_name": "Hermes Agent",
                },
            )
            assert result.get("success"), f"add memory failed: {result}"

            # Capture API kwargs
            captured: dict = {}

            def _fake_api_call(api_kwargs, **extra):
                captured["api_kwargs"] = api_kwargs
                return SimpleNamespace(
                    content=[SimpleNamespace(type="text", text="Hello!")],
                    stop_reason="end_turn",
                    usage=SimpleNamespace(input_tokens=10, output_tokens=5),
                    model="claude-sonnet-4-6-20250514",
                )

            agent._interruptible_api_call = _fake_api_call
            agent._disable_streaming = True

            agent.run_conversation("这个 repo 怎么跑测试")

            assert captured.get("api_kwargs") is not None, "API call was not intercepted"

            kw = captured["api_kwargs"]
            # The Anthropic transport puts the system prompt in the "system" key
            assert "system" in kw, f"expected 'system' key in api_kwargs, got {list(kw.keys())}"
            # The "system" field is a list of Anthropic content blocks
            system_blocks = kw["system"]
            if isinstance(system_blocks, list):
                system_text = " ".join(
                    b.get("text", "") for b in system_blocks if isinstance(b, dict)
                )
            else:
                system_text = str(system_blocks)
            assert "<persona-context>" in system_text, (
                f"system prompt missing persona-context. Got: {system_text[:300]}..."
            )

            # The user message should have <memory-context> injection
            assert "messages" in kw, f"expected 'messages' key in api_kwargs"
            user_msgs = [m for m in kw["messages"] if m.get("role") == "user"]
            assert user_msgs, f"no user messages in {kw['messages']}"
            user_content = str(user_msgs[0].get("content", ""))
            assert "<memory-context>" in user_content, (
                f"user message missing memory injection. Got: {user_content[:300]}..."
            )
        finally:
            self._cleanup_agent(agent)

    def test_persona_changes_affect_system_prompt(
        self, monkeypatch, tmp_path,
    ):
        """Changing persona via agent memory manager changes system prompt."""
        import yaml

        self._setup_hermes_home(tmp_path, monkeypatch)
        self._patch_heavy_deps(monkeypatch)

        agent = self._make_agent("test-persona-change")
        try:
            # Default persona
            sys_prompt_default = agent._build_system_prompt()
            assert "<persona-context>" in sys_prompt_default

            # Switch to intern persona
            agent._memory_manager.call_memory_action(
                "personal_assistant", "persona_set", {
                    "persona_key": "intern",
                    "persona_scope": "default",
                },
            )
            sys_prompt_intern = agent._build_system_prompt()
            assert "实习生" in sys_prompt_intern or "intern" in sys_prompt_intern.lower()
        finally:
            self._cleanup_agent(agent)

    def test_persisted_messages_clean_after_run_conversation(
        self, monkeypatch, tmp_path,
    ):
        """Messages list (persisted) should not have memory-context after run."""
        import yaml

        self._setup_hermes_home(tmp_path, monkeypatch)
        self._patch_heavy_deps(monkeypatch)

        agent = self._make_agent("test-persist-clean")
        try:
            agent._memory_manager.call_memory_action(
                "personal_assistant", "add", {
                    "content_zh": "测试记忆",
                    "category": "personal_basic",
                },
            )

            captured: dict = {}

            def _fake_api_call(api_kwargs, **extra):
                captured["api_kwargs"] = api_kwargs
                return SimpleNamespace(
                    content=[SimpleNamespace(type="text", text="ok")],
                    stop_reason="end_turn",
                    usage=SimpleNamespace(input_tokens=10, output_tokens=5),
                    model="claude-sonnet-4-6-20250514",
                )

            agent._interruptible_api_call = _fake_api_call
            agent._disable_streaming = True

            result = agent.run_conversation("你好")

            # The persisted messages (in result["messages"]) should NOT
            # contain <memory-context>. Only the API copy has injection.
            persisted = result.get("messages", [])
            persisted_text = json.dumps(persisted, ensure_ascii=False)
            assert "<memory-context>" not in persisted_text, (
                "Persisted messages contain memory injection!"
            )
        finally:
            self._cleanup_agent(agent)

    # ------------------------------------------------------------------
    # Helpers
    # ------------------------------------------------------------------

    @staticmethod
    def _setup_hermes_home(tmp_path, monkeypatch):
        """Create temp HERMES_HOME with config.yaml for personal_assistant."""
        import yaml

        hermes_home = tmp_path / "hermes"
        hermes_home.mkdir(parents=True, exist_ok=True)
        (hermes_home / "config.yaml").write_text(yaml.safe_dump({
            "memory": {"provider": "personal_assistant"},
        }))
        monkeypatch.setenv("HERMES_HOME", str(hermes_home))
        monkeypatch.setenv("HERMES_TOOL_PROGRESS", "false")
        # Provide a fake API key so the anthropic client init doesn't fail
        monkeypatch.setenv("ANTHROPIC_TOKEN", "sk-ant-api03-test-persona-e2e")

    @staticmethod
    def _patch_heavy_deps(monkeypatch):
        """Patch heavy AIAgent init dependencies."""
        monkeypatch.setattr(
            "agent.anthropic_adapter.build_anthropic_client",
            lambda *a, **kw: MagicMock(),
        )
        monkeypatch.setattr(
            run_agent, "get_tool_definitions", lambda **kw: [],
        )
        monkeypatch.setattr(
            run_agent, "check_toolset_requirements", lambda: {},
        )

    @staticmethod
    def _make_agent(session_id: str):
        """Create an AIAgent subclass with skip_memory=False."""

        class _PersonaTestAgent(run_agent.AIAgent):
            def __init__(self, *args, **kwargs):
                kwargs.setdefault("skip_context_files", True)
                kwargs.setdefault("skip_memory", False)
                kwargs.setdefault("max_iterations", 1)
                kwargs.setdefault("api_mode", "anthropic_messages")
                kwargs.setdefault("provider", "anthropic")
                kwargs.setdefault("session_id", session_id)
                kwargs.setdefault("quiet_mode", True)
                super().__init__(*args, **kwargs)
                self._cleanup_task_resources = lambda task_id: None
                self._persist_session = lambda messages, history=None: None
                self._save_trajectory = lambda messages, user_message, completed: None
                self._save_session_log = lambda messages: None

        return _PersonaTestAgent()

    @staticmethod
    def _cleanup_agent(agent):
        """Close agent's DB connections to avoid SQLite warnings."""
        try:
            if hasattr(agent, "_memory_manager") and agent._memory_manager:
                for p in agent._memory_manager.providers:
                    try:
                        conn = getattr(p, "_conn", None)
                        if conn:
                            conn.close()
                    except Exception:
                        pass
        except Exception:
            pass
