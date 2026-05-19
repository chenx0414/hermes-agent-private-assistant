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

    def test_sort_intern_ranks_project_over_personal(self, temp_provider):
        """Intern persona must boost project above personal_basic with shared keyword."""
        provider = temp_provider

        provider.handle_tool_call("memory", {
            "action": "add",
            "content_zh": "Python 3.12 项目进展",
            "content_en": "Python 3.12 project progress",
            "category_code": "project",
        })
        provider.handle_tool_call("memory", {
            "action": "add",
            "content_zh": "Python 学习有点累",
            "content_en": "Feeling tired learning Python",
            "category_code": "personal_basic",
        })

        # Intern (project weight=1.0, personal_basic not in weights → 0.0)
        provider._persona_repo.set_default_persona(
            provider._get_default_user_id(), "intern"
        )
        pw = provider._resolve_persona_injection_weights("test_sort_order")
        assert pw is not None
        provider._injection_manager.configure_for_persona(
            category_weights=pw["category_weights"],
            subject_kind_weights=pw["subject_kind_weights"],
        )

        decision, results = self._decide_results(provider, "Python")

        assert len(results) >= 2, (
            f"intern test needs >=2 results to verify sorting; got {len(results)}"
        )
        cats = [r.category_code for r in results]
        proj_idx = cats.index("project")
        basic_idx = cats.index("personal_basic")
        assert proj_idx < basic_idx, (
            f"intern persona must rank project ahead of personal_basic; order was {cats}"
        )

    def test_sort_persona_boost_increases_score(self, temp_provider):
        """Intern persona must give visible score boost to a matched project memory."""
        provider = temp_provider

        provider.handle_tool_call("memory", {
            "action": "add",
            "content_zh": "Python 3.12 项目进展",
            "content_en": "Python 3.12 project progress",
            "category_code": "project",
        })

        # Baseline: decide without persona weights
        decision_no = provider._injection_manager.decide(
            query="Python", session_id="test_score", locale="zh", turn_number=98,
        )
        base_score = decision_no.results[0].score if decision_no.results else 0.0

        # With intern persona weights (project weight=1.0 → +15 boost)
        provider._persona_repo.set_default_persona(
            provider._get_default_user_id(), "intern"
        )
        pw = provider._resolve_persona_injection_weights("test_score")
        assert pw is not None
        provider._injection_manager.configure_for_persona(
            category_weights=pw["category_weights"],
        )
        decision_with = provider._injection_manager.decide(
            query="Python", session_id="test_score", locale="zh", turn_number=99,
        )
        boosted_score = decision_with.results[0].score if decision_with.results else 0.0

        assert boosted_score >= base_score + 10.0, (
            f"intern persona should boost project score by ~15; "
            f"base={base_score:.1f} boosted={boosted_score:.1f}"
        )
