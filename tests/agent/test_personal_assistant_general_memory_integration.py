"""Integration smoke tests for AIAgent with general memory.

Per spec: Section Phase 6 - Hermes Real Path Smoke
Verifies that AIAgent.run_conversation can use general memory through
the PersonalAssistantProvider + MemoryManager integration.
"""

import tempfile
from pathlib import Path
import os

import pytest


@pytest.fixture
def temp_hermes_home():
    """Create a temporary HERMES_HOME directory."""
    with tempfile.TemporaryDirectory() as tmpdir:
        yield Path(tmpdir)


@pytest.fixture
def personal_assistant_provider_general(temp_hermes_home):
    """Create a PersonalAssistantProvider with general memories for smoke test."""
    os.environ["HERMES_EMBEDDING_ENABLED"] = "true"
    os.environ["HERMES_EMBEDDING_PROVIDER"] = "fake"

    from plugins.memory.personal_assistant.provider import PersonalAssistantProvider

    db_path = temp_hermes_home / "test_general_memory.db"
    prov = PersonalAssistantProvider(storage_path=str(db_path))
    prov.initialize(
        session_id="test_general_memory_session",
        platform="test",
        hermes_home=str(temp_hermes_home),
        locale="zh",
    )

    # Add a project convention memory
    prov.handle_tool_call(
        "personal_assistant",
        {
            "action": "add",
            "content_zh": "以后 hermes-agent 提交前都用 scripts/run_tests.sh",
            "category": "project_convention",
            "subject_type": "project",
            "subject_key": "hermes-agent",
            "subject_name": "Hermes Agent",
        },
    )

    # Add a tool habit memory
    prov.handle_tool_call(
        "personal_assistant",
        {
            "action": "add",
            "content_zh": "我习惯用 pnpm test 来跑测试",
            "category": "tool_habit",
            "subject_type": "tool",
            "subject_key": "pnpm",
            "subject_name": "pnpm",
        },
    )

    # Add an environment config memory
    prov.handle_tool_call(
        "personal_assistant",
        {
            "action": "add",
            "content_zh": "私人助理数据库路径为 /Users/xzc/.hermes/plugins/personal_assistant/profile.db",
            "category": "environment_config",
            "subject_type": "environment",
            "subject_key": "hermes.home",
            "subject_name": "Hermes Home",
        },
    )

    # Add a workflow preference memory
    prov.handle_tool_call(
        "personal_assistant",
        {
            "action": "add",
            "content_zh": "我习惯先写 spec，再 TDD，再提交",
            "category": "workflow_preference",
            "subject_type": "workflow",
            "subject_key": "general",
            "subject_name": "General Workflow",
        },
    )

    yield prov

    os.environ.pop("HERMES_EMBEDDING_ENABLED", None)
    os.environ.pop("HERMES_EMBEDDING_PROVIDER", None)


@pytest.fixture
def memory_manager_general(personal_assistant_provider_general):
    """Create a MemoryManager with PersonalAssistantProvider registered."""
    from agent.memory_manager import MemoryManager

    mgr = MemoryManager()
    mgr.add_provider(personal_assistant_provider_general)
    return mgr


class TestGeneralMemoryIntegration:
    """Smoke tests for general memory through AIAgent integration."""

    def test_prefetch_general_project_memory(self, memory_manager_general):
        """prefetch_all returns context containing project convention memory."""
        raw = memory_manager_general.prefetch_all("hermes-agent 提交前要注意什么")
        # Should contain project convention
        assert "hermes-agent" in raw or "scripts/run_tests.sh" in raw or "提交" in raw

    def test_prefetch_general_tool_memory(self, memory_manager_general):
        """prefetch_all returns context containing tool habit memory."""
        raw = memory_manager_general.prefetch_all("跑测试用什么命令")
        # Should contain tool habit
        assert "pnpm" in raw or "test" in raw or "测试" in raw

    def test_prefetch_general_environment_memory(self, memory_manager_general):
        """prefetch_all returns context containing environment config memory."""
        raw = memory_manager_general.prefetch_all("数据库路径在哪")
        # Should contain environment config
        assert "数据库" in raw or "path" in raw or "profile.db" in raw

    def test_prefetch_general_workflow_memory(self, memory_manager_general):
        """prefetch_all returns context containing workflow preference memory."""
        raw = memory_manager_general.prefetch_all("先写 spec 再 TDD 提交")
        # Should contain workflow preference - the query matches the stored content
        assert "spec" in raw or "TDD" in raw or "提交" in raw or "流程" in raw

    def test_build_memory_context_block_for_general_memory(self, memory_manager_general):
        """build_memory_context_block correctly wraps general memory context."""
        from agent.memory_manager import build_memory_context_block

        raw_context = "Relevant memories:\n- [Hermes Agent / project.project_convention] 使用 TDD"
        block = build_memory_context_block(raw_context)

        assert "<memory-context>" in block
        assert "</memory-context>" in block
        assert "Hermes Agent" in block

    def test_provider_prefetch_returns_raw_for_general_query(self, personal_assistant_provider_general):
        """PersonalAssistantProvider.prefetch returns raw text for general memory queries."""
        raw = personal_assistant_provider_general.prefetch(
            "hermes-agent 提交前要注意什么",
            session_id="test"
        )
        # Provider returns raw context - not wrapped in <memory-context>
        assert "<memory-context>" not in raw


class TestGeneralMemoryNoRegression:
    """Ensure person memory still works alongside general memory."""

    def test_prefetch_person_memory_still_works(self, personal_assistant_provider_general):
        """Person memory retrieval still works with general memory provider."""
        # First create a person via relationship
        personal_assistant_provider_general.handle_tool_call(
            "personal_assistant",
            {
                "action": "add",
                "content_zh": "女朋友",
                "category": "relationship",
                "person_name": "小美",
                "relation": "女朋友",
            },
        )
        # Then add her interest
        personal_assistant_provider_general.handle_tool_call(
            "personal_assistant",
            {
                "action": "add",
                "content_zh": "小美喜欢摄影",
                "category": "interest",
                "person_name": "小美",
            },
        )

        # Person query should still work
        raw = personal_assistant_provider_general.prefetch("小美有什么爱好", session_id="test")
        assert "小美" in raw or "摄影" in raw or "喜欢" in raw
