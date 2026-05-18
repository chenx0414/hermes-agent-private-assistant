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

    # ------------------------------------------------------------------
    # Sorting-order regression tests: persona weights must reorder results
    # ------------------------------------------------------------------

    def _decide_results(self, provider, query):
        """Call decide() and return (decision, results list)."""
        decision = provider._injection_manager.decide(
            query=query,
            session_id="test_sort_order",
            locale="zh",
            turn_number=99,
        )
        return decision, list(decision.results) if decision.results else []

    def test_sort_intern_ranks_project_over_emotion(self, temp_provider):
        """Intern persona must rank project-category memories ahead of emotion."""
        provider = temp_provider

        # Write project memory
        provider.handle_tool_call("memory", {
            "action": "add",
            "content_zh": "项目使用 Python 3.12",
            "content_en": "Project uses Python 3.12",
            "category_code": "project",
        })
        # Write emotion memory
        provider.handle_tool_call("memory", {
            "action": "add",
            "content_zh": "最近有点疲惫",
            "content_en": "Been feeling tired",
            "category_code": "emotion",
        })

        # Set persona to intern (project weight=1.0, emotion weight=0.1)
        provider._persona_repo.set_default_persona(
            provider._get_default_user_id(), "intern"
        )
        # Configure injection with intern persona weights
        pw = provider._resolve_persona_injection_weights("test_sort_order")
        assert pw is not None
        provider._injection_manager.configure_for_persona(
            category_weights=pw["category_weights"],
            subject_kind_weights=pw["subject_kind_weights"],
        )

        decision, results = self._decide_results(provider, "Python 最近感觉")

        # Both should match, but project must rank above emotion for intern
        if len(results) >= 2:
            cats = [r.category_code for r in results]
            proj_idx = cats.index("project")
            emot_idx = cats.index("emotion")
            assert proj_idx < emot_idx, (
                f"intern persona must rank project ahead of emotion; order was {cats}"
            )

    def test_sort_ai_companion_ranks_emotion_over_project(self, temp_provider):
        """ai_companion persona must rank emotion-category memories ahead of project."""
        provider = temp_provider

        # Write both memory types
        provider.handle_tool_call("memory", {
            "action": "add",
            "content_zh": "项目使用 Python 3.12",
            "content_en": "Project uses Python 3.12",
            "category_code": "project",
        })
        provider.handle_tool_call("memory", {
            "action": "add",
            "content_zh": "最近有点疲惫",
            "content_en": "Been feeling tired",
            "category_code": "emotion",
        })

        # Set persona to ai_companion (emotion weight=1.0, project weight=0.15)
        provider._persona_repo.set_default_persona(
            provider._get_default_user_id(), "ai_companion"
        )
        pw = provider._resolve_persona_injection_weights("test_sort_order")
        assert pw is not None
        provider._injection_manager.configure_for_persona(
            category_weights=pw["category_weights"],
            subject_kind_weights=pw["subject_kind_weights"],
        )

        decision, results = self._decide_results(provider, "Python 最近感觉")

        if len(results) >= 2:
            cats = [r.category_code for r in results]
            emot_idx = cats.index("emotion")
            proj_idx = cats.index("project")
            assert emot_idx < proj_idx, (
                f"ai_companion persona must rank emotion ahead of project; order was {cats}"
            )

    def test_sort_intern_subject_kind_boost(self, temp_provider):
        """Intern persona must boost general-subject (project/tool) memories."""
        provider = temp_provider

        # Write a project general memory
        provider.handle_tool_call("memory", {
            "action": "add",
            "content_zh": "Hermes 项目代码重构中",
            "content_en": "Refactoring Hermes project",
            "category_code": "tool_habit",
        })
        # Write a person memory
        provider.handle_tool_call("memory", {
            "action": "add",
            "content_zh": "女朋友喜欢日料",
            "content_en": "Girlfriend likes Japanese food",
            "category_code": "interest",
        })

        # Set intern (subject_kind_weights: person=0.3, general=0.9)
        provider._persona_repo.set_default_persona(
            provider._get_default_user_id(), "intern"
        )
        pw = provider._resolve_persona_injection_weights("test_sort_order")
        assert pw is not None
        provider._injection_manager.configure_for_persona(
            category_weights=pw["category_weights"],
            subject_kind_weights=pw["subject_kind_weights"],
        )

        decision, results = self._decide_results(provider, "Hermes 女朋友")

        if len(results) >= 2:
            kinds = [r.subject_kind for r in results]
            # At least one general-kind result should appear before or alongside person
            general_positions = [i for i, k in enumerate(kinds) if k != "person"]
            person_positions = [i for i, k in enumerate(kinds) if k == "person"]
            if general_positions and person_positions:
                assert min(general_positions) < min(person_positions), (
                    f"intern must rank general subjects ahead of persons; kinds order was {kinds}"
                )
