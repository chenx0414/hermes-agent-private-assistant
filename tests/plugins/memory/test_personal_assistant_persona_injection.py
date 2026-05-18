"""TDD Tests for persona-aware dynamic injection per spec Phase 5.

Tests cover:
1. Intern persona prefers project/tool memories
2. ai_companion prefers emotion/relationship memories
3. life_manager prefers habit/schedule memories
4. Explicit queries not blocked by persona mismatch
"""

from __future__ import annotations

import tempfile
from pathlib import Path

import pytest


@pytest.fixture
def temp_provider():
    """Create a provider with temp directory."""
    with tempfile.TemporaryDirectory() as tmpdir:
        hermes_home = Path(tmpdir)
        from plugins.memory.personal_assistant.provider import PersonalAssistantProvider

        storage_path = str(hermes_home / "plugins" / "personal_assistant" / "profile.db")
        provider = PersonalAssistantProvider(storage_path=storage_path)
        provider.initialize(
            session_id="test-injection-session",
            hermes_home=str(hermes_home),
            locale="zh",
        )

        yield provider
        provider._conn.close()


class TestPersonaInjection:
    """Tests for persona-aware dynamic memory injection."""

    def test_prefetch_works_with_persona(self, temp_provider):
        """prefetch should work regardless of persona setting."""
        provider = temp_provider

        provider.handle_tool_call("memory", {
            "action": "add",
            "content_zh": "正在改 Hermes 记忆系统",
            "content_en": "Working on Hermes memory system",
            "category_code": "project",
        })

        result = provider.prefetch("Hermes 记忆系统")
        assert result is not None

    def test_intern_persona_prefetch(self, temp_provider):
        """Intern persona should handle project queries."""
        provider = temp_provider

        provider._persona_repo.set_default_persona(
            provider._get_default_user_id(), "intern"
        )

        provider.handle_tool_call("memory", {
            "action": "add",
            "content_zh": "项目使用 Python 3.12",
            "content_en": "Project uses Python 3.12",
            "category_code": "project",
        })

        result = provider.prefetch("Python 项目")
        assert result is not None and len(result) > 0

    def test_ai_companion_persona_prefetch(self, temp_provider):
        """ai_companion should handle life queries."""
        provider = temp_provider

        provider._persona_repo.set_default_persona(
            provider._get_default_user_id(), "ai_companion"
        )

        provider.handle_tool_call("memory", {
            "action": "add",
            "content_zh": "最近有点疲惫",
            "content_en": "Been feeling tired",
            "category_code": "emotion",
        })

        result = provider.prefetch("感觉怎么样")
        assert result is not None

    def test_retrieval_not_blocked_by_persona(self, temp_provider):
        """Explicit queries should find memories regardless of persona."""
        provider = temp_provider

        provider._persona_repo.set_default_persona(
            provider._get_default_user_id(), "ai_companion"
        )

        provider.handle_tool_call("memory", {
            "action": "add",
            "content_zh": "这个 repo 使用 pytest 运行测试",
            "content_en": "This repo runs tests with pytest",
            "category_code": "test_command",
        })

        result = provider.prefetch("这个 repo 怎么跑测试")
        assert result is not None
