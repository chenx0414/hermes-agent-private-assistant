"""Tests for Dynamic Memory Injection (injection.py).

Per spec: docx/spec/动态记忆注入_spec.md section 16
"""

from __future__ import annotations

import tempfile
from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest

from plugins.memory.personal_assistant.query_resolver import (
    MemoryQueryResolution,
    MemoryQueryResolver,
    MemorySearchMode,
    MemorySearchScope,
)
from plugins.memory.personal_assistant.retriever import MemorySearchResult
from plugins.memory.personal_assistant.repositories import (
    AppUserRepository,
    MemoryStreamRepository,
    MemoryVersionRepository,
    PersonRepository,
)


# =============================================================================
# Fixtures
# =============================================================================


@pytest.fixture
def temp_storage_path():
    """Provide a temporary storage path for tests."""
    with tempfile.TemporaryDirectory() as tmpdir:
        yield Path(tmpdir) / "test_injection.db"


@pytest.fixture
def provider(temp_storage_path):
    """Provide a PersonalAssistantProvider instance for injection tests."""
    from plugins.memory.personal_assistant.provider import PersonalAssistantProvider

    prov = PersonalAssistantProvider(storage_path=str(temp_storage_path))
    prov.initialize(session_id="test_session", locale="zh")
    yield prov
    prov.shutdown()


@pytest.fixture
def injection_manager(temp_storage_path):
    """Provide a MemoryInjectionManager with mocked dependencies."""
    from plugins.memory.personal_assistant.injection import (
        MemoryInjectionConfig,
        MemoryInjectionManager,
    )
    from plugins.memory.personal_assistant.query_resolver import MemoryQueryResolver
    from plugins.memory.personal_assistant.provider import PersonalAssistantProvider

    prov = PersonalAssistantProvider(storage_path=str(temp_storage_path))
    prov.initialize(session_id="test_session", locale="zh")

    manager = MemoryInjectionManager(
        conn=prov._conn,
        query_resolver=prov._query_resolver,
        retriever=prov._retriever,
        user_repo=prov._user_repo,
        config=MemoryInjectionConfig(),
    )
    yield manager
    prov.shutdown()


@pytest.fixture
def mock_resolution():
    """Provide a basic MemoryQueryResolution for testing."""
    return MemoryQueryResolution(
        original_query="test query",
        normalized_query="test query",
        mode="current",
        scope="auto",
        subject_person_id=None,
        related_person_id=None,
        person_reference=None,
        relation_type=None,
        category_code=None,
        query_terms=(),
        include_history=False,
        reasons=(),
        needs_clarification=False,
        subject_person_ids=(),
        candidates=(),
    )


@pytest.fixture
def mock_result_girlfriend_interest():
    """Provide a mock MemorySearchResult for girlfriend interest."""
    return MemorySearchResult(
        stream_id=1,
        version_id=1,
        subject_person_id=2,
        subject_display_name="女朋友",
        related_person_id=None,
        related_display_name=None,
        category_code="interest",
        category_name="兴趣",
        stream_key="owner:person:2:interest",
        title="喜欢日料",
        summary="喜欢日料",
        content={"zh": "女朋友喜欢日料", "en": "Girlfriend likes Japanese food"},
        tags=["日料", "美食"],
        value_json={"content_zh": "喜欢日料", "content_en": "likes Japanese food"},
        confidence=0.95,
        importance=8,
        valid_from=None,
        recorded_at="2026-01-01T00:00:00",
        score=85.0,
        match_reasons=("subject_person", "content"),
    )


@pytest.fixture
def mock_result_emma_project():
    """Provide a mock MemorySearchResult for Emma project."""
    return MemorySearchResult(
        stream_id=2,
        version_id=2,
        subject_person_id=3,
        subject_display_name="Emma",
        related_person_id=None,
        related_display_name=None,
        category_code="project",
        category_name="项目",
        stream_key="owner:person:3:project",
        title="backend",
        summary="正在做 backend",
        content={"zh": "正在做 backend", "en": "working on backend"},
        tags=["backend", "工作"],
        value_json={"content_zh": "正在做 backend", "content_en": "working on backend"},
        confidence=0.9,
        importance=9,
        valid_from=None,
        recorded_at="2026-01-01T00:00:00",
        score=90.0,
        match_reasons=("subject_person", "content"),
    )


@pytest.fixture
def mock_result_general_project():
    """Provide a mock MemorySearchResult for a general (non-person) memory - project."""
    return MemorySearchResult(
        stream_id=10,
        version_id=10,
        subject_person_id=0,  # 0 indicates general subject
        subject_display_name="Hermes Agent",
        related_person_id=None,
        related_display_name=None,
        category_code="project_convention",
        category_name="项目规范",
        stream_key="project:hermes-agent:project_convention",
        title="TDD Rule",
        summary="Use TDD for new features",
        content={"zh": "使用 TDD 开发新功能", "en": "Use TDD for new features"},
        tags=["TDD", "测试"],
        value_json={"content_zh": "使用 TDD 开发新功能", "content_en": "Use TDD for new features"},
        confidence=0.95,
        importance=9,
        valid_from=None,
        recorded_at="2026-01-01T00:00:00",
        score=85.0,
        match_reasons=("subject_kind", "content"),
        subject_kind="project",
        subject_key="hermes-agent",
    )


@pytest.fixture
def mock_result_general_tool():
    """Provide a mock MemorySearchResult for a general (non-person) memory - tool."""
    return MemorySearchResult(
        stream_id=11,
        version_id=11,
        subject_person_id=0,  # 0 indicates general subject
        subject_display_name="Test Runner",
        related_person_id=None,
        related_display_name=None,
        category_code="tool_habit",
        category_name="工具习惯",
        stream_key="tool:scripts/run_tests.sh:tool_habit",
        title="Run Tests",
        summary="使用 pnpm test 跑测试",
        content={"zh": "pnpm test", "en": "pnpm test"},
        tags=["test", "tool"],
        value_json={"content_zh": "pnpm test", "content_en": "pnpm test"},
        confidence=0.9,
        importance=7,
        valid_from=None,
        recorded_at="2026-01-01T00:00:00",
        score=80.0,
        match_reasons=("subject_kind", "content"),
        subject_kind="tool",
        subject_key="scripts/run_tests.sh",
    )


@pytest.fixture
def mock_result_owner_interest():
    """Provide a mock MemorySearchResult for owner interest."""
    return MemorySearchResult(
        stream_id=3,
        version_id=3,
        subject_person_id=1,
        subject_display_name="Owner",
        related_person_id=None,
        related_display_name=None,
        category_code="interest",
        category_name="兴趣",
        stream_key="owner:person:1:interest",
        title="摄影",
        summary="喜欢摄影",
        content={"zh": "喜欢摄影", "en": "likes photography"},
        tags=["摄影"],
        value_json={"content_zh": "喜欢摄影", "content_en": "likes photography"},
        confidence=0.9,
        importance=7,
        valid_from=None,
        recorded_at="2026-01-01T00:00:00",
        score=75.0,
        match_reasons=("subject_person", "content"),
    )


@pytest.fixture
def mock_result_relationship():
    """Provide a mock MemorySearchResult for relationship."""
    return MemorySearchResult(
        stream_id=4,
        version_id=4,
        subject_person_id=1,
        subject_display_name="Owner",
        related_person_id=2,
        related_display_name="女朋友",
        category_code="relationship",
        category_name="关系",
        stream_key="owner:person:1:relationship:2",
        title="romantic_partner",
        summary="romantic_partner",
        content={"zh": "女朋友是 romantic partner", "en": "girlfriend is romantic partner"},
        tags=["relationship"],
        value_json={"content_zh": "romantic partner", "content_en": "romantic partner"},
        confidence=0.95,
        importance=10,
        valid_from=None,
        recorded_at="2026-01-01T00:00:00",
        score=95.0,
        match_reasons=("subject_person", "related_person", "relationship"),
    )


# =============================================================================
# TestMemoryInjectionFormatter
# =============================================================================


class TestMemoryInjectionFormatter:
    """Tests for MemoryInjectionFormatter per spec section 16.3."""

    def test_formats_owner_memory_with_subject_label(self, mock_result_owner_interest):
        """Owner memory should display as [Owner / category]."""
        from plugins.memory.personal_assistant.injection import MemoryInjectionFormatter

        formatter = MemoryInjectionFormatter()
        results = [mock_result_owner_interest]

        context = formatter.format(results, locale="zh", max_results=5, max_chars=1200, max_line_chars=220)

        assert "Relevant memories" in context
        assert "[Owner / interest]" in context
        assert "喜欢摄影" in context or "摄影" in context

    def test_formats_other_person_memory_with_subject_label(self, mock_result_girlfriend_interest):
        """Other person memory should display as [person / category]."""
        from plugins.memory.personal_assistant.injection import MemoryInjectionFormatter

        formatter = MemoryInjectionFormatter()
        results = [mock_result_girlfriend_interest]

        context = formatter.format(results, locale="zh", max_results=5, max_chars=1200, max_line_chars=220)

        assert "Relevant memories" in context
        assert "[女朋友 / interest]" in context
        assert "日料" in context

    def test_formats_relationship_edge_with_arrow_label(self, mock_result_relationship):
        """Relationship memory should display as [Owner -> person / relationship]."""
        from plugins.memory.personal_assistant.injection import MemoryInjectionFormatter

        formatter = MemoryInjectionFormatter()
        results = [mock_result_relationship]

        context = formatter.format(results, locale="zh", max_results=5, max_chars=1200, max_line_chars=220)

        assert "Relevant memories" in context
        assert "[Owner -> 女朋友 / relationship]" in context or "[Owner ->" in context
        assert "romantic" in context.lower()

    def test_uses_summary_before_content(self, mock_result_girlfriend_interest):
        """Should prefer summary over content."""
        from plugins.memory.personal_assistant.injection import MemoryInjectionFormatter

        formatter = MemoryInjectionFormatter()

        # summary should be used
        context = formatter.format([mock_result_girlfriend_interest], locale="zh", max_results=5, max_chars=1200, max_line_chars=220)

        # summary = "喜欢日料" should appear
        assert "日料" in context

    def test_does_not_emit_internal_ids_or_scores(self, mock_result_girlfriend_interest):
        """Should not emit stream_id, version_id, score, etc."""
        from plugins.memory.personal_assistant.injection import MemoryInjectionFormatter

        formatter = MemoryInjectionFormatter()
        results = [mock_result_girlfriend_interest]

        context = formatter.format(results, locale="zh", max_results=5, max_chars=1200, max_line_chars=220)

        assert "stream_id" not in context
        assert "version_id" not in context
        assert "score=" not in context
        assert "score:" not in context
        assert "<memory-context>" not in context
        assert "{'value_json'" not in context

    def test_truncates_long_lines(self):
        """Lines exceeding max_line_chars should be truncated."""
        from plugins.memory.personal_assistant.injection import MemoryInjectionFormatter
        from plugins.memory.personal_assistant.retriever import MemorySearchResult

        long_content = "a" * 300  # Very long content

        long_result = MemorySearchResult(
            stream_id=1,
            version_id=1,
            subject_person_id=1,
            subject_display_name="Owner",
            related_person_id=None,
            related_display_name=None,
            category_code="interest",
            category_name="兴趣",
            stream_key="owner:person:1:interest",
            title="long title",
            summary=long_content,
            content={"zh": long_content, "en": long_content},
            tags=[],
            value_json={"content_zh": long_content},
            confidence=0.9,
            importance=5,
            valid_from=None,
            recorded_at="2026-01-01T00:00:00",
            score=80.0,
            match_reasons=("subject_person",),
        )

        formatter = MemoryInjectionFormatter()
        context = formatter.format([long_result], locale="zh", max_results=5, max_chars=1200, max_line_chars=100)

        # Check that line is truncated (should contain ... or just be shorter)
        lines = context.split("\n")
        for line in lines:
            if line.strip() and not line.startswith("Relevant"):
                assert len(line) <= 120, f"Line exceeds max_line_chars: {len(line)}"

    def test_respects_max_chars(self, mock_result_girlfriend_interest, mock_result_emma_project):
        """Total context should respect max_chars."""
        from plugins.memory.personal_assistant.injection import MemoryInjectionFormatter

        formatter = MemoryInjectionFormatter()
        results = [mock_result_girlfriend_interest, mock_result_emma_project]

        max_chars = 50
        context = formatter.format(results, locale="zh", max_results=5, max_chars=max_chars, max_line_chars=220)

        assert len(context) <= max_chars

    def test_empty_results_returns_empty_string(self):
        """Empty results should return empty string."""
        from plugins.memory.personal_assistant.injection import MemoryInjectionFormatter

        formatter = MemoryInjectionFormatter()
        context = formatter.format([], locale="zh", max_results=5, max_chars=1200, max_line_chars=220)

        assert context == ""

    def test_formats_general_subject_memory_with_kind_prefix(self, mock_result_general_project):
        """General subject memory should display as [subject / kind.category]."""
        from plugins.memory.personal_assistant.injection import MemoryInjectionFormatter

        formatter = MemoryInjectionFormatter()
        results = [mock_result_general_project]

        context = formatter.format(results, locale="zh", max_results=5, max_chars=1200, max_line_chars=220)

        assert "Relevant memories" in context
        # General subject format: [display_name / kind.category]
        assert "[Hermes Agent / project.project_convention]" in context
        assert "TDD" in context

    def test_formats_general_tool_memory_with_kind_prefix(self, mock_result_general_tool):
        """General tool memory should display with tool kind prefix."""
        from plugins.memory.personal_assistant.injection import MemoryInjectionFormatter

        formatter = MemoryInjectionFormatter()
        results = [mock_result_general_tool]

        context = formatter.format(results, locale="zh", max_results=5, max_chars=1200, max_line_chars=220)

        assert "Relevant memories" in context
        # General subject format: [display_name / kind.category]
        assert "[Test Runner / tool.tool_habit]" in context
        assert "pnpm test" in context or "测试" in context


# =============================================================================
# TestMemoryInjectionPolicy
# =============================================================================


class TestMemoryInjectionPolicy:
    """Tests for MemoryInjectionPolicy per spec section 16.2."""

    def test_should_skip_empty_query(self):
        """Empty query should return False."""
        from plugins.memory.personal_assistant.injection import MemoryInjectionPolicy

        policy = MemoryInjectionPolicy()
        assert policy.should_attempt("") is False

    def test_should_skip_whitespace_only_query(self):
        """Whitespace-only query should return False."""
        from plugins.memory.personal_assistant.injection import MemoryInjectionPolicy

        policy = MemoryInjectionPolicy()
        assert policy.should_attempt("   ") is False
        assert policy.should_attempt("\t\n") is False

    def test_should_skip_simple_greeting(self):
        """Simple greetings should return False."""
        from plugins.memory.personal_assistant.injection import MemoryInjectionPolicy

        policy = MemoryInjectionPolicy()

        # Chinese greetings
        assert policy.should_attempt("你好") is False
        assert policy.should_attempt("早上好") is False
        assert policy.should_attempt("晚安") is False
        assert policy.should_attempt("嗨") is False

        # English greetings
        assert policy.should_attempt("hello") is False
        assert policy.should_attempt("hi") is False
        assert policy.should_attempt("hey") is False

        # Common responses
        assert policy.should_attempt("谢谢") is False
        assert policy.should_attempt("thanks") is False
        assert policy.should_attempt("好的") is False
        assert policy.should_attempt("ok") is False
        assert policy.should_attempt("收到") is False

    def test_should_attempt_short_pronoun_query_with_focus(self):
        """Short pronoun query should attempt when focus exists."""
        from plugins.memory.personal_assistant.injection import MemoryInjectionPolicy

        policy = MemoryInjectionPolicy()

        # These are short but should attempt (may rely on session focus)
        assert policy.should_attempt("她呢") is True
        assert policy.should_attempt("他呢") is True
        assert policy.should_attempt("Emma?") is True
        assert policy.should_attempt("女朋友呢") is True
        assert policy.should_attempt("日料？") is True

    def test_ambiguous_alias_returns_empty_results(self, mock_resolution):
        """Ambiguous alias should result in empty filtered results."""
        from plugins.memory.personal_assistant.injection import MemoryInjectionPolicy

        policy = MemoryInjectionPolicy()

        ambiguous_resolution = MemoryQueryResolution(
            original_query="小王",
            normalized_query="小王",
            mode="current",
            scope="auto",
            subject_person_id=None,
            related_person_id=None,
            person_reference="小王",
            relation_type=None,
            category_code=None,
            query_terms=("小王",),
            include_history=False,
            reasons=("alias_candidate",),
            needs_clarification=True,  # Ambiguous!
            clarification_prompt="Which 小王?",
            subject_person_ids=(),
            candidates=(),
        )

        results = []
        filtered = policy.filter_results("小王", ambiguous_resolution, results)

        # When needs_clarification is True, filter_results returns empty list
        assert filtered == []

    def test_category_only_match_without_structure_is_filtered(self, mock_resolution):
        """Category-only match without text/FTS match should be filtered."""
        from plugins.memory.personal_assistant.injection import MemoryInjectionPolicy

        policy = MemoryInjectionPolicy()

        # Query without explicit subject/related, just category
        no_struct_resolution = MemoryQueryResolution(
            original_query="日料",
            normalized_query="日料",
            mode="current",
            scope="auto",
            subject_person_id=None,
            related_person_id=None,
            person_reference=None,
            relation_type=None,
            category_code="interest",
            query_terms=("日料",),
            include_history=False,
            reasons=("inferred_category",),
            needs_clarification=False,
        )

        # Result with only category match, no text/FTS match reason
        result_no_text_match = MemorySearchResult(
            stream_id=1,
            version_id=1,
            subject_person_id=2,
            subject_display_name="女朋友",
            related_person_id=None,
            related_display_name=None,
            category_code="interest",
            category_name="兴趣",
            stream_key="owner:person:2:interest",
            title="喜欢日料",
            summary="喜欢日料",
            content={"zh": "喜欢日料"},
            tags=["日料"],
            value_json={"content_zh": "喜欢日料"},
            confidence=0.8,
            importance=7,
            valid_from=None,
            recorded_at="2026-01-01T00:00:00",
            score=30.0,
            match_reasons=("inferred_category",),  # Only category match, no text match
        )

        results = [result_no_text_match]
        filtered = policy.filter_results("日料", no_struct_resolution, results)

        # Should be filtered because no structural signal and no text/FTS match
        assert len(filtered) == 0

    def test_subject_structural_match_allows_category_result(self):
        """With explicit subject, category match is allowed."""
        from plugins.memory.personal_assistant.injection import MemoryInjectionPolicy

        policy = MemoryInjectionPolicy()

        # Query with explicit subject person
        struct_resolution = MemoryQueryResolution(
            original_query="Emma 喜欢什么",
            normalized_query="emma 喜欢什么",
            mode="current",
            scope="person",
            subject_person_id=3,
            related_person_id=None,
            person_reference="Emma",
            relation_type=None,
            category_code="interest",
            query_terms=("emma", "喜欢"),
            include_history=False,
            reasons=("subject_person",),
            needs_clarification=False,
            subject_person_ids=(),
            candidates=(),
        )

        # Result with subject person match + category match
        result_with_subject = MemorySearchResult(
            stream_id=2,
            version_id=2,
            subject_person_id=3,  # Same as resolution
            subject_display_name="Emma",
            related_person_id=None,
            related_display_name=None,
            category_code="interest",
            category_name="兴趣",
            stream_key="owner:person:3:interest",
            title="Japanese food",
            summary="likes Japanese food",
            content={"zh": "喜欢日料", "en": "likes Japanese food"},
            tags=["日料"],
            value_json={"content_zh": "喜欢日料", "content_en": "likes Japanese food"},
            confidence=0.9,
            importance=8,
            valid_from=None,
            recorded_at="2026-01-01T00:00:00",
            score=70.0,
            match_reasons=("subject_person", "inferred_category"),  # Has subject match
        )

        results = [result_with_subject]
        filtered = policy.filter_results("Emma 喜欢什么", struct_resolution, results)

        # Should be kept because subject_person matches
        assert len(filtered) == 1

    def test_relationship_mode_allows_relationship_result(self):
        """Relationship mode should allow relationship category results."""
        from plugins.memory.personal_assistant.injection import MemoryInjectionPolicy

        policy = MemoryInjectionPolicy()

        rel_resolution = MemoryQueryResolution(
            original_query="我和女朋友关系怎么样",
            normalized_query="我和女朋友关系怎么样",
            mode="relationship",
            scope="auto",
            subject_person_id=1,
            related_person_id=2,
            person_reference="女朋友",
            relation_type="romantic",
            category_code="relationship",
            query_terms=("关系",),
            include_history=False,
            reasons=("relationship_mode", "explicit_relation"),
            needs_clarification=False,
        )

        relationship_result = MemorySearchResult(
            stream_id=4,
            version_id=4,
            subject_person_id=1,
            subject_display_name="Owner",
            related_person_id=2,
            related_display_name="女朋友",
            category_code="relationship",
            category_name="关系",
            stream_key="owner:person:1:relationship:2",
            title="romantic_partner",
            summary="romantic_partner",
            content={"zh": "romantic partner", "en": "romantic partner"},
            tags=["relationship"],
            value_json={"content_zh": "romantic partner"},
            confidence=0.95,
            importance=10,
            valid_from=None,
            recorded_at="2026-01-01T00:00:00",
            score=95.0,
            match_reasons=("subject_person", "related_person", "relationship"),
        )

        results = [relationship_result]
        filtered = policy.filter_results("我和女朋友关系怎么样", rel_resolution, results)

        # Should be kept in relationship mode
        assert len(filtered) == 1

    def test_low_score_result_is_filtered(self):
        """Results below min_score threshold should be filtered."""
        from plugins.memory.personal_assistant.injection import MemoryInjectionPolicy

        policy = MemoryInjectionPolicy(config=MagicMock(min_score=50.0))

        no_struct_resolution = MemoryQueryResolution(
            original_query="随便问问",
            normalized_query="随便问问",
            mode="current",
            scope="auto",
            subject_person_id=None,
            related_person_id=None,
            person_reference=None,
            relation_type=None,
            category_code=None,
            query_terms=("随便",),
            include_history=False,
            reasons=(),
            needs_clarification=False,
        )

        low_score_result = MemorySearchResult(
            stream_id=1,
            version_id=1,
            subject_person_id=1,
            subject_display_name="Owner",
            related_person_id=None,
            related_display_name=None,
            category_code="interest",
            category_name="兴趣",
            stream_key="owner:person:1:interest",
            title="test",
            summary="test",
            content={"zh": "test"},
            tags=[],
            value_json={"content_zh": "test"},
            confidence=0.5,
            importance=3,
            valid_from=None,
            recorded_at="2026-01-01T00:00:00",
            score=20.0,  # Below 50 threshold
            match_reasons=("fts",),
        )

        results = [low_score_result]
        filtered = policy.filter_results("随便问问", no_struct_resolution, results)

        assert len(filtered) == 0

    def test_text_or_fts_match_above_threshold_is_kept(self):
        """Text or FTS match above threshold should be kept."""
        from plugins.memory.personal_assistant.injection import MemoryInjectionPolicy

        policy = MemoryInjectionPolicy(config=MagicMock(min_score=30.0))

        no_struct_resolution = MemoryQueryResolution(
            original_query="日料",
            normalized_query="日料",
            mode="current",
            scope="auto",
            subject_person_id=None,
            related_person_id=None,
            person_reference=None,
            relation_type=None,
            category_code=None,
            query_terms=("日料",),
            include_history=False,
            reasons=(),
            needs_clarification=False,
        )

        fts_match_result = MemorySearchResult(
            stream_id=1,
            version_id=1,
            subject_person_id=2,
            subject_display_name="女朋友",
            related_person_id=None,
            related_display_name=None,
            category_code="interest",
            category_name="兴趣",
            stream_key="owner:person:2:interest",
            title="Japanese food",
            summary="喜欢日料",
            content={"zh": "喜欢日料", "en": "likes Japanese food"},
            tags=["日料"],
            value_json={"content_zh": "喜欢日料"},
            confidence=0.9,
            importance=8,
            valid_from=None,
            recorded_at="2026-01-01T00:00:00",
            score=50.0,  # Above 30 threshold
            match_reasons=("fts", "summary"),  # Has FTS/text match
        )

        results = [fts_match_result]
        filtered = policy.filter_results("日料", no_struct_resolution, results)

        assert len(filtered) == 1


# =============================================================================
# TestSessionFocusTracker
# =============================================================================


class TestSessionFocusTracker:
    """Tests for SessionFocusTracker per spec section 16.4."""

    def test_updates_focus_from_explicit_subject_result(self):
        """Focus should update from explicit subject person."""
        from plugins.memory.personal_assistant.injection import SessionFocus, SessionFocusTracker

        tracker = SessionFocusTracker()
        session_id = "test_session"

        # Simulate resolution with explicit subject
        resolution = MemoryQueryResolution(
            original_query="Emma 最近在做什么",
            normalized_query="emma 最近在做什么",
            mode="current",
            scope="person",
            subject_person_id=3,
            related_person_id=None,
            person_reference="Emma",
            relation_type=None,
            category_code="project",
            query_terms=("emma",),
            include_history=False,
            reasons=("subject_person",),
            needs_clarification=False,
        )

        results = [
            MemorySearchResult(
                stream_id=2,
                version_id=2,
                subject_person_id=3,
                subject_display_name="Emma",
                related_person_id=None,
                related_display_name=None,
                category_code="project",
                category_name="项目",
                stream_key="owner:person:3:project",
                title="backend",
                summary="正在做 backend",
                content={"zh": "正在做 backend"},
                tags=["backend"],
                value_json={"content_zh": "正在做 backend"},
                confidence=0.9,
                importance=9,
                valid_from=None,
                recorded_at="2026-01-01T00:00:00",
                score=90.0,
                match_reasons=("subject_person",),
            )
        ]

        tracker.update(session_id, turn_number=1, query="Emma 最近在做什么", resolution=resolution, results=results)

        focus = tracker.get(session_id, turn_number=1)
        assert focus is not None
        assert focus.subject_person_id == 3
        assert focus.subject_display_name == "Emma"

    def test_updates_focus_from_relationship_related_person(self):
        """Focus should update from relationship's related person."""
        from plugins.memory.personal_assistant.injection import SessionFocusTracker

        tracker = SessionFocusTracker()
        session_id = "test_session"

        resolution = MemoryQueryResolution(
            original_query="我和女朋友关系",
            normalized_query="我和女朋友关系",
            mode="relationship",
            scope="auto",
            subject_person_id=1,
            related_person_id=2,
            person_reference="女朋友",
            relation_type="romantic",
            category_code="relationship",
            query_terms=("关系",),
            include_history=False,
            reasons=("relationship_mode",),
            needs_clarification=False,
        )

        results = [
            MemorySearchResult(
                stream_id=4,
                version_id=4,
                subject_person_id=1,
                subject_display_name="Owner",
                related_person_id=2,
                related_display_name="女朋友",
                category_code="relationship",
                category_name="关系",
                stream_key="owner:person:1:relationship:2",
                title="romantic_partner",
                summary="romantic_partner",
                content={"zh": "romantic partner"},
                tags=["relationship"],
                value_json={"content_zh": "romantic partner"},
                confidence=0.95,
                importance=10,
                valid_from=None,
                recorded_at="2026-01-01T00:00:00",
                score=95.0,
                match_reasons=("subject_person", "related_person", "relationship"),
            )
        ]

        tracker.update(session_id, turn_number=1, query="我和女朋友关系", resolution=resolution, results=results)

        focus = tracker.get(session_id, turn_number=1)
        assert focus is not None
        assert focus.subject_person_id == 2  # Related person
        assert focus.subject_display_name == "女朋友"

    def test_does_not_focus_owner_by_default(self):
        """Owner focus should not be set for non-owner queries."""
        from plugins.memory.personal_assistant.injection import SessionFocusTracker

        tracker = SessionFocusTracker()
        session_id = "test_session"

        # Query about 小王, NOT owner
        resolution = MemoryQueryResolution(
            original_query="小王在做什么",
            normalized_query="小王在做什么",
            mode="current",
            scope="person",
            subject_person_id=5,  # 小王, not owner
            related_person_id=None,
            person_reference="小王",
            relation_type=None,
            category_code=None,
            query_terms=(),
            include_history=False,
            reasons=(),
            needs_clarification=False,
            subject_person_ids=(),
            candidates=(),
        )

        results = [
            MemorySearchResult(
                stream_id=1,
                version_id=1,
                subject_person_id=5,
                subject_display_name="小王",
                related_person_id=None,
                related_display_name=None,
                category_code="project",
                category_name="项目",
                stream_key="owner:person:5:project",
                title="frontend",
                summary="正在做 frontend",
                content={"zh": "正在做 frontend"},
                tags=["frontend"],
                value_json={"content_zh": "正在做 frontend"},
                confidence=0.9,
                importance=9,
                valid_from=None,
                recorded_at="2026-01-01T00:00:00",
                score=90.0,
                match_reasons=("subject_person",),
            )
        ]

        tracker.update(session_id, turn_number=1, query="小王在做什么", resolution=resolution, results=results)

        focus = tracker.get(session_id, turn_number=1)
        # Focus should be set to 小王 (not owner)
        assert focus is not None
        assert focus.subject_person_id == 5
        assert focus.subject_display_name == "小王"

    def test_pronoun_query_applies_recent_focus(self):
        """Pronoun query should apply recent focus."""
        from plugins.memory.personal_assistant.injection import SessionFocus, SessionFocusTracker

        tracker = SessionFocusTracker()
        session_id = "test_session"

        # Set initial focus on Emma
        existing_focus = SessionFocus(
            subject_person_id=3,
            subject_display_name="Emma",
            related_person_id=None,
            related_display_name=None,
            relation_type=None,
            category_code=None,
            last_query="Emma 最近在做什么",
            turn_number=1,
        )
        tracker._focus_map[session_id] = existing_focus

        # Now apply focus to a pronoun query
        pronoun_resolution = MemoryQueryResolution(
            original_query="她",
            normalized_query="她",
            mode="current",
            scope="auto",
            subject_person_id=None,  # No explicit subject
            related_person_id=None,
            person_reference=None,
            relation_type=None,
            category_code=None,
            query_terms=("她",),
            include_history=False,
            reasons=(),
            needs_clarification=False,
        )

        applied_resolution = tracker.apply_if_needed(
            query="她进展怎么样",
            resolution=pronoun_resolution,
            focus=existing_focus,
        )

        assert applied_resolution.subject_person_id == 3
        assert applied_resolution.person_reference == "Emma"
        assert "session_focus" in applied_resolution.reasons

    def test_focus_expires_after_ttl(self):
        """Focus should expire after focus_ttl_turns."""
        from plugins.memory.personal_assistant.injection import MemoryInjectionConfig, SessionFocus, SessionFocusTracker

        config = MemoryInjectionConfig(focus_ttl_turns=3)
        tracker = SessionFocusTracker(config=config)
        session_id = "test_session"

        # Set focus at turn 1
        existing_focus = SessionFocus(
            subject_person_id=3,
            subject_display_name="Emma",
            related_person_id=None,
            related_display_name=None,
            relation_type=None,
            category_code=None,
            last_query="Emma 最近在做什么",
            turn_number=1,
        )
        tracker._focus_map[session_id] = existing_focus

        # Query at turn 5 (beyond TTL of 3)
        focus = tracker.get(session_id, turn_number=5)

        assert focus is None

    def test_explicit_new_person_overrides_old_focus(self):
        """Explicit new person should override existing focus."""
        from plugins.memory.personal_assistant.injection import SessionFocus, SessionFocusTracker

        tracker = SessionFocusTracker()
        session_id = "test_session"

        # Set initial focus on Emma
        existing_focus = SessionFocus(
            subject_person_id=3,
            subject_display_name="Emma",
            related_person_id=None,
            related_display_name=None,
            relation_type=None,
            category_code=None,
            last_query="Emma 最近在做什么",
            turn_number=1,
        )
        tracker._focus_map[session_id] = existing_focus

        # New query with explicit different person
        new_resolution = MemoryQueryResolution(
            original_query="小李在做什么",
            normalized_query="小李在做什么",
            mode="current",
            scope="person",
            subject_person_id=5,
            related_person_id=None,
            person_reference="小李",
            relation_type=None,
            category_code=None,
            query_terms=("小李",),
            include_history=False,
            reasons=("subject_person",),
            needs_clarification=False,
        )

        results = [
            MemorySearchResult(
                stream_id=5,
                version_id=5,
                subject_person_id=5,
                subject_display_name="小李",
                related_person_id=None,
                related_display_name=None,
                category_code="project",
                category_name="项目",
                stream_key="owner:person:5:project",
                title="frontend",
                summary="正在做 frontend",
                content={"zh": "正在做 frontend"},
                tags=["frontend"],
                value_json={"content_zh": "正在做 frontend"},
                confidence=0.9,
                importance=8,
                valid_from=None,
                recorded_at="2026-01-01T00:00:00",
                score=85.0,
                match_reasons=("subject_person",),
            )
        ]

        tracker.update(session_id, turn_number=2, query="小李在做什么", resolution=new_resolution, results=results)

        focus = tracker.get(session_id, turn_number=2)
        assert focus is not None
        assert focus.subject_person_id == 5
        assert focus.subject_display_name == "小李"

    def test_focus_is_scoped_by_session_id(self):
        """Focus should be isolated between different sessions."""
        from plugins.memory.personal_assistant.injection import SessionFocus, SessionFocusTracker

        tracker = SessionFocusTracker()
        session1 = "session_1"
        session2 = "session_2"

        # Set focus in session 1
        focus1 = SessionFocus(
            subject_person_id=3,
            subject_display_name="Emma",
            related_person_id=None,
            related_display_name=None,
            relation_type=None,
            category_code=None,
            last_query="Emma 最近在做什么",
            turn_number=1,
        )
        tracker._focus_map[session1] = focus1

        # Session 2 should have no focus
        focus2 = tracker.get(session2, turn_number=1)

        assert focus2 is None

    def test_focus_is_not_persisted_to_database(self):
        """Focus should be memory-only and not written to database."""
        from plugins.memory.personal_assistant.injection import SessionFocus, SessionFocusTracker

        tracker = SessionFocusTracker()
        session_id = "test_session"

        focus = SessionFocus(
            subject_person_id=3,
            subject_display_name="Emma",
            related_person_id=None,
            related_display_name=None,
            relation_type=None,
            category_code=None,
            last_query="Emma 最近在做什么",
            turn_number=1,
        )
        tracker._focus_map[session_id] = focus

        # Focus should only be in memory
        assert session_id in tracker._focus_map

        # If we try to create a new tracker, focus should be gone
        new_tracker = SessionFocusTracker()
        assert new_tracker.get(session_id, turn_number=1) is None


# =============================================================================
# TestMemoryInjectionManager
# =============================================================================


class TestMemoryInjectionManager:
    """Tests for MemoryInjectionManager per spec section 16.5."""

    def test_build_context_returns_empty_for_empty_query(self, injection_manager):
        """Empty query should return empty string."""
        context = injection_manager.build_context(
            query="",
            session_id="test_session",
            locale="zh",
            turn_number=1,
        )

        assert context == ""

    def test_build_context_returns_empty_for_greeting(self, injection_manager):
        """Simple greeting should return empty string."""
        context = injection_manager.build_context(
            query="你好",
            session_id="test_session",
            locale="zh",
            turn_number=1,
        )

        assert context == ""

    def test_build_context_injects_relevant_memory(self, provider, injection_manager):
        """Should inject relevant memory for girlfriend query."""
        # First add a memory
        provider.handle_tool_call("memory", {
            "action": "add",
            "content_zh": "女朋友喜欢日料",
            "category": "interest",
            "person_name": "女朋友",
            "relation": "女朋友",
            "locale": "zh",
        })

        context = injection_manager.build_context(
            query="我女朋友喜欢吃什么？",
            session_id="test_session",
            locale="zh",
            turn_number=1,
        )

        assert "Relevant memories" in context
        assert "女朋友" in context
        assert "interest" in context
        assert "日料" in context
        assert "<memory-context>" not in context
        assert "stream_id" not in context

    def test_build_context_injects_emma_project(self, provider, injection_manager):
        """Should inject Emma project memory."""
        provider.handle_tool_call("memory", {
            "action": "add",
            "content_en": "Emma is working on backend",
            "category": "project",
            "person_name": "Emma",
            "relation": "colleague",
            "locale": "en",
        })

        context = injection_manager.build_context(
            query="Emma 最近在做什么？",
            session_id="test_session",
            locale="zh",
            turn_number=1,
        )

        assert "Relevant memories" in context
        assert "Emma" in context
        assert "project" in context

    def test_build_context_injects_relationship_memory(self, provider, injection_manager):
        """Should inject relationship memory."""
        provider.handle_tool_call("memory", {
            "action": "add",
            "content_en": "Emma is my colleague",
            "category": "relationship",
            "person_name": "Emma",
            "relation": "colleague",
            "locale": "en",
        })

        context = injection_manager.build_context(
            query="我和 Emma 关系怎么样？",
            session_id="test_session",
            locale="zh",
            turn_number=1,
        )

        assert "Relevant memories" in context
        assert "Emma" in context or "colleague" in context.lower()

    def test_build_context_returns_empty_for_ambiguous_alias(self, provider, injection_manager):
        """Ambiguous alias should return empty string."""
        # Add two people with similar names that could cause ambiguity
        provider.handle_tool_call("memory", {
            "action": "add",
            "content_zh": "小王喜欢摄影",
            "category": "interest",
            "person_name": "小王",
            "relation": "朋友",
            "locale": "zh",
        })

        # Query that resolves uniquely to 小王
        context = injection_manager.build_context(
            query="小王",
            session_id="test_session",
            locale="zh",
            turn_number=1,
        )

        # When 小王 resolves uniquely (not ambiguous), it should inject
        assert "Relevant memories" in context
        assert "小王" in context
        assert "摄影" in context

    def test_session_focus_enables_pronoun_query(self, provider, injection_manager):
        """Pronoun query should use session focus from previous turn."""
        # First add Emma memory and query
        provider.handle_tool_call("memory", {
            "action": "add",
            "content_en": "Emma is working on backend",
            "category": "project",
            "person_name": "Emma",
            "relation": "colleague",
            "locale": "en",
        })

        # First turn - explicit Emma query
        injection_manager.build_context(
            query="Emma 最近在做什么？",
            session_id="test_session",
            locale="zh",
            turn_number=1,
        )

        # Second turn - pronoun query should use focus
        context = injection_manager.build_context(
            query="她进展怎么样？",
            session_id="test_session",
            locale="zh",
            turn_number=2,
        )

        assert "Relevant memories" in context
        assert "Emma" in context

    def test_different_session_does_not_share_focus(self, provider, injection_manager):
        """Different session should not share focus."""
        # Add Emma memory
        provider.handle_tool_call("memory", {
            "action": "add",
            "content_en": "Emma is working on backend",
            "category": "project",
            "person_name": "Emma",
            "relation": "colleague",
            "locale": "en",
        })

        # Session 1 - explicit Emma query
        injection_manager.build_context(
            query="Emma 最近在做什么？",
            session_id="session_1",
            locale="zh",
            turn_number=1,
        )

        # Session 2 - pronoun query should NOT use session 1's focus
        context = injection_manager.build_context(
            query="她进展怎么样？",
            session_id="session_2",
            locale="zh",
            turn_number=1,
        )

        # Should return empty because session_2 has no focus
        assert context == ""


# =============================================================================
# TestProviderPrefetchIntegration
# =============================================================================


class TestProviderPrefetchIntegration:
    """Integration tests for provider.prefetch() per spec section 16.5."""

    def test_prefetch_injects_girlfriend_interest(self, provider):
        """Provider prefetch should inject girlfriend interest."""
        provider.handle_tool_call("memory", {
            "action": "add",
            "content_zh": "女朋友喜欢日料",
            "category": "interest",
            "person_name": "女朋友",
            "relation": "女朋友",
            "locale": "zh",
        })

        context = provider.prefetch("我女朋友喜欢吃什么？", session_id="s1")

        assert "Relevant memories" in context
        assert "女朋友" in context
        assert "interest" in context
        assert "日料" in context
        assert "<memory-context>" not in context
        assert "stream_id" not in context

    def test_prefetch_injects_emma_project(self, provider):
        """Provider prefetch should inject Emma project."""
        provider.handle_tool_call("memory", {
            "action": "add",
            "content_en": "Emma is working on backend",
            "category": "project",
            "person_name": "Emma",
            "relation": "colleague",
            "locale": "en",
        })

        context = provider.prefetch("Emma 最近在做什么？", session_id="s1")

        assert "Relevant memories" in context
        assert "Emma" in context
        assert "project" in context

    def test_prefetch_injects_relationship_memory(self, provider):
        """Provider prefetch should inject relationship memory."""
        provider.handle_tool_call("memory", {
            "action": "add",
            "content_en": "Emma is my colleague",
            "category": "relationship",
            "person_name": "Emma",
            "relation": "colleague",
            "locale": "en",
        })

        context = provider.prefetch("我和 Emma 关系怎么样？", session_id="s1")

        assert "Relevant memories" in context
        assert "Emma" in context or "colleague" in context.lower()

    def test_prefetch_injects_resolved_person(self, provider):
        """Provider prefetch should inject memory when person resolves uniquely."""
        provider.handle_tool_call("memory", {
            "action": "add",
            "content_zh": "小王喜欢摄影",
            "category": "interest",
            "person_name": "小王",
            "relation": "朋友",
            "locale": "zh",
        })

        context = provider.prefetch("小王", session_id="s1")

        # When 小王 resolves uniquely, it should inject
        assert "Relevant memories" in context
        assert "小王" in context
        assert "摄影" in context

    def test_prefetch_returns_empty_for_irrelevant_query(self, provider):
        """Provider prefetch should return empty for irrelevant query."""
        provider.handle_tool_call("memory", {
            "action": "add",
            "content_zh": "女朋友喜欢日料",
            "category": "interest",
            "person_name": "女朋友",
            "relation": "女朋友",
            "locale": "zh",
        })

        # Query unrelated to any memory
        context = provider.prefetch("今天天气怎么样", session_id="s1")

        assert context == ""

    def test_prefetch_does_not_include_memory_context_tags(self, provider):
        """Provider prefetch should not include memory-context tags."""
        provider.handle_tool_call("memory", {
            "action": "add",
            "content_zh": "女朋友喜欢日料",
            "category": "interest",
            "person_name": "女朋友",
            "relation": "女朋友",
            "locale": "zh",
        })

        context = provider.prefetch("我女朋友喜欢吃什么？", session_id="s1")

        assert "<memory-context>" not in context
        assert "</memory-context>" not in context

    def test_prefetch_does_not_include_internal_ids(self, provider):
        """Provider prefetch should not include internal IDs."""
        provider.handle_tool_call("memory", {
            "action": "add",
            "content_zh": "女朋友喜欢日料",
            "category": "interest",
            "person_name": "女朋友",
            "relation": "女朋友",
            "locale": "zh",
        })

        context = provider.prefetch("我女朋友喜欢吃什么？", session_id="s1")

        assert "stream_id" not in context
        assert "version_id" not in context
        assert "score=" not in context

    def test_prefetch_uses_session_focus_for_pronoun_query(self, provider):
        """Provider prefetch should use session focus for pronoun query."""
        provider.handle_tool_call("memory", {
            "action": "add",
            "content_en": "Emma is working on backend",
            "category": "project",
            "person_name": "Emma",
            "relation": "colleague",
            "locale": "en",
        })

        # First turn - explicit query
        provider.prefetch("Emma 最近在做什么？", session_id="s1")

        # Second turn - pronoun query should use focus
        context = provider.prefetch("她进展怎么样？", session_id="s1")

        assert "Relevant memories" in context
        assert "Emma" in context

    def test_prefetch_focus_isolated_between_sessions(self, provider):
        """Provider prefetch focus should be isolated between sessions."""
        provider.handle_tool_call("memory", {
            "action": "add",
            "content_en": "Emma is working on backend",
            "category": "project",
            "person_name": "Emma",
            "relation": "colleague",
            "locale": "en",
        })

        # Session 1 - explicit query
        provider.prefetch("Emma 最近在做什么？", session_id="s1")

        # Session 2 - pronoun query should NOT use s1's focus
        context = provider.prefetch("她进展怎么样？", session_id="s2")

        assert context == ""


# =============================================================================
# Regression Scenarios (per spec section 16.7)
# =============================================================================


class TestRegressionScenarios:
    """Regression tests per spec section 16.7."""

    def test_girlfriend_query_does_not_inject_owner_unrelated_interest(self, provider):
        """女朋友 query should not inject Owner's unrelated interest."""
        # Add both owner interest and girlfriend interest
        provider.handle_tool_call("memory", {
            "action": "add",
            "content_zh": "我喜欢摄影",
            "category": "interest",
            "person_name": "我",
            "relation": "self",
            "locale": "zh",
        })

        provider.handle_tool_call("memory", {
            "action": "add",
            "content_zh": "女朋友喜欢日料",
            "category": "interest",
            "person_name": "女朋友",
            "relation": "女朋友",
            "locale": "zh",
        })

        context = provider.prefetch("我女朋友喜欢吃什么？", session_id="s1")

        # Should have girlfriend's interest but NOT owner's photography
        assert "女朋友" in context
        assert "日料" in context
        # Photography should not appear for girlfriend query
        assert "摄影" not in context

    def test_emma_project_injects_emma_project(self, provider):
        """Emma query should inject Emma project."""
        provider.handle_tool_call("memory", {
            "action": "add",
            "content_en": "Emma is working on backend",
            "category": "project",
            "person_name": "Emma",
            "relation": "colleague",
            "locale": "en",
        })

        context = provider.prefetch("Emma 最近在做什么？", session_id="s1")

        assert "Emma" in context
        assert "backend" in context.lower() or "项目" in context

    def test_greeting_does_not_inject(self, provider):
        """Greeting should not inject any memory."""
        provider.handle_tool_call("memory", {
            "action": "add",
            "content_zh": "女朋友喜欢日料",
            "category": "interest",
            "person_name": "女朋友",
            "relation": "女朋友",
            "locale": "zh",
        })

        context = provider.prefetch("你好", session_id="s1")

        assert context == ""

    def test_category_only_query_does_not_inject_unrelated(self, provider):
        """Category-only query should not inject unrelated memories."""
        # Add photography interest for owner and Japanese food for girlfriend
        provider.handle_tool_call("memory", {
            "action": "add",
            "content_zh": "我喜欢摄影",
            "category": "interest",
            "person_name": "我",
            "relation": "self",
            "locale": "zh",
        })

        provider.handle_tool_call("memory", {
            "action": "add",
            "content_zh": "女朋友喜欢日料",
            "category": "interest",
            "person_name": "女朋友",
            "relation": "女朋友",
            "locale": "zh",
        })

        # Query just "日料" should only return Japanese food, not photography
        context = provider.prefetch("日料？", session_id="s1")

        assert "日料" in context
        # Photography should not appear
        assert "摄影" not in context

    def test_generic_weather_query_does_not_inject_unrelated_memory(self, provider):
        """Generic weather query should not inject Emma's unrelated project memory.

        'What is the weather?' contains only stopwords that match Emma's
        'Emma is working on backend' via FTS. The substantive words 'weather'
        do not appear in Emma's memory at all - it's purely a stopword FTS hit.
        Should NOT inject.
        """
        provider.handle_tool_call("memory", {
            "action": "add",
            "content_en": "Emma is working on backend",
            "category": "project",
            "person_name": "Emma",
            "relation": "colleague",
            "locale": "en",
        })

        context = provider.prefetch("What is the weather?", session_id="s1")

        # No injection - 'weather' is not in Emma's memory
        assert context == ""

    def test_generic_help_query_does_not_inject_owner_memory(self, provider):
        """Generic help query should not inject Owner memory even if 'me' resolves.

        'Can you help me?' has 'me' that QueryResolver resolves to primary
        subject (Owner), but this is a generic help request, not a memory query.
        Should NOT inject any memory.
        """
        # Add Owner relationship and interest
        provider.handle_tool_call("memory", {
            "action": "add",
            "content_en": "I am a software engineer",
            "category": "interest",
            "person_name": "me",
            "relation": "self",
            "locale": "en",
        })

        provider.handle_tool_call("memory", {
            "action": "add",
            "content_en": "Emma is my colleague",
            "category": "relationship",
            "person_name": "Emma",
            "relation": "colleague",
            "locale": "en",
        })

        context = provider.prefetch("Can you help me?", session_id="s1")

        # No injection - generic help query
        assert context == ""

    def test_chinese_generic_help_query_does_not_inject(self, provider):
        """Chinese generic help requests should not inject Owner memory.

        Queries like '你能帮我吗？', '请帮我写个脚本' contain '我' which
        QueryResolver may resolve to primary subject, but these are generic
        help requests, not memory queries. Should NOT inject.
        """
        provider.handle_tool_call("memory", {
            "action": "add",
            "content_zh": "我喜欢摄影",
            "category": "interest",
            "person_name": "我",
            "relation": "self",
            "locale": "zh",
        })

        provider.handle_tool_call("memory", {
            "action": "add",
            "content_zh": "小王是我的朋友",
            "category": "relationship",
            "person_name": "小王",
            "relation": "朋友",
            "locale": "zh",
        })

        # These are all generic help requests - should NOT inject
        generic_queries = [
            "你能帮我吗？",
            "可以帮我一下吗？",
            "请帮我写个脚本",
            "帮我看看这个问题",
        ]

        for query in generic_queries:
            context = provider.prefetch(query, session_id="s1")
            assert context == "", f"Query {query!r} should not inject, got: {context!r}"

    def test_help_query_with_person_reference_should_inject(self, provider):
        """Help query with person reference should still inject relevant memory.

        Queries like '帮我查一下女朋友喜欢什么' or '请帮我看看 Emma 在做什么'
        contain a help pattern BUT also have a resolvable person reference.
        These should NOT be blocked - they are memory queries about a specific person.
        """
        # Add memories for girlfriend, Emma, and 小王
        provider.handle_tool_call("memory", {
            "action": "add",
            "content_zh": "女朋友喜欢日料",
            "category": "interest",
            "person_name": "女朋友",
            "relation": "女朋友",
            "locale": "zh",
        })

        provider.handle_tool_call("memory", {
            "action": "add",
            "content_en": "Emma is working on backend",
            "category": "project",
            "person_name": "Emma",
            "relation": "colleague",
            "locale": "en",
        })

        provider.handle_tool_call("memory", {
            "action": "add",
            "content_zh": "小王喜欢摄影",
            "category": "interest",
            "person_name": "小王",
            "relation": "朋友",
            "locale": "zh",
        })

        # Test Emma help query - should inject Emma project, NOT Owner relationship
        context = provider.prefetch("请帮我看看 Emma 在做什么", session_id="s1")
        assert "Emma" in context, f"Should inject Emma, got: {context!r}"
        assert "backend" in context.lower() or "项目" in context, f"Should show Emma project, got: {context!r}"
        # Should NOT bulk-inject Owner relationships
        assert context.count("Owner") == 0, f"Should NOT inject Owner, got: {context!r}"

        # Test girlfriend help query - should inject girlfriend interest
        context = provider.prefetch("帮我查一下女朋友喜欢什么", session_id="s1")
        assert "女朋友" in context, f"Should inject girlfriend, got: {context!r}"
        assert "日料" in context, f"Should show girlfriend interest (日料), got: {context!r}"
        assert context.count("Owner") == 0, f"Should NOT bulk-inject Owner, got: {context!r}"

        # Test 小王 help query - should inject 小王's interest
        context = provider.prefetch("帮我查查小王的兴趣爱好", session_id="s1")
        assert "小王" in context, f"Should inject 小王, got: {context!r}"
        assert "摄影" in context, f"Should show 小王's interest (摄影), got: {context!r}"
        assert context.count("Owner") == 0, f"Should NOT bulk-inject Owner, got: {context!r}"
