"""Unit tests for high-value diary pattern extraction."""

from __future__ import annotations

from plugins.memory.personal_assistant.train_diary_extractors import DiaryHighValueExtractor
from plugins.memory.personal_assistant.train_models import EvidenceSpan


def _evidence(text: str) -> EvidenceSpan:
    return EvidenceSpan(evidence_text=text, source_uri="/tmp/2026-05-01.md", occurred_at="2026-05-01")


def test_extract_recent_game_activity():
    extractor = DiaryHighValueExtractor()

    candidates = extractor.extract(_evidence("我最近在玩瓦和 lol，感觉瓦更放松。"))

    assert any(c.category_code == "interest" and "game" in c.tags_json for c in candidates)


def test_extract_social_activity_with_named_person():
    extractor = DiaryHighValueExtractor()

    candidates = extractor.extract(_evidence("晚上和 asai 一起玩瓦。"))

    assert any("asai" in c.content_json.get("zh", "") and c.write_action == "needs_review" for c in candidates)


def test_extract_tool_model_preference():
    extractor = DiaryHighValueExtractor()

    candidates = extractor.extract(_evidence("deepseek 写代码很快，minimax 聊天更自然。"))

    assert any(c.category_code == "tool_habit" for c in candidates)


def test_extract_recent_emotion_state():
    extractor = DiaryHighValueExtractor()

    candidates = extractor.extract(_evidence("我今天有点焦虑，也有点疲惫。"))

    assert any(c.category_code == "emotion" for c in candidates)


def test_extract_recent_project_work():
    extractor = DiaryHighValueExtractor()

    candidates = extractor.extract(_evidence("今天继续推进 Hermes 的 Train 功能。"))

    assert any(c.category_code == "project" for c in candidates)
