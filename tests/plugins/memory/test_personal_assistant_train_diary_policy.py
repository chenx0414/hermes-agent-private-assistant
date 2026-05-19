"""Unit tests for diary Train memory candidate policy."""

from __future__ import annotations

from plugins.memory.personal_assistant.train_diary_policy import DiaryMemoryCandidatePolicy
from plugins.memory.personal_assistant.train_models import MemoryCandidate


def _candidate(category: str, text: str, *, confidence: float = 0.7, tags: list[str] | None = None) -> MemoryCandidate:
    return MemoryCandidate(
        category_code=category,
        content_json={"zh": text},
        write_action="create_stream",
        evidence_text=text,
        source_uri="/tmp/diary.md",
        confidence=confidence,
        tags_json=tags or [],
    )


def test_emotion_defaults_to_needs_review():
    policy = DiaryMemoryCandidatePolicy()

    result = policy.classify(_candidate("emotion", "今天有点焦虑"))

    assert result.write_action == "needs_review"


def test_health_defaults_to_needs_review():
    policy = DiaryMemoryCandidatePolicy()

    result = policy.classify(_candidate("health", "最近睡眠不好"))

    assert result.write_action == "needs_review"


def test_unresolved_relationship_defaults_to_needs_review():
    policy = DiaryMemoryCandidatePolicy()

    result = policy.classify(_candidate("relationship", "晚上和 asai 一起打瓦"))

    assert result.write_action == "needs_review"


def test_explicit_named_relationship_can_be_safe():
    policy = DiaryMemoryCandidatePolicy()

    result = policy.classify(_candidate("relationship", "段勇是我的 leader，工作在搜狐"))

    assert result.write_action == "create_stream"


def test_low_confidence_personal_basic_is_not_safe():
    policy = DiaryMemoryCandidatePolicy()

    result = policy.classify(_candidate("personal_basic", "我今天随便记录一下", confidence=0.5))

    assert result.write_action != "create_stream"


def test_repeated_activity_can_be_safe_by_threshold():
    policy = DiaryMemoryCandidatePolicy()

    result = policy.classify(_candidate("interest", "我最近在玩瓦和 lol", confidence=0.82))

    assert result.write_action == "create_stream"


def test_sensitive_diary_event_needs_review():
    policy = DiaryMemoryCandidatePolicy()

    result = policy.classify(_candidate("personal_basic", "我今天很焦虑，压力很大"))

    assert result.write_action == "needs_review"
