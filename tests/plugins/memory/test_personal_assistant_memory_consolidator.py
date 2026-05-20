"""Tests for memory_consolidator.py (Hindsight-inspired observation consolidation)."""

from __future__ import annotations

import json
import tempfile
from pathlib import Path

import pytest


class TestMemoryConsolidator:
    """Tests for MemoryConsolidator class."""

    def _make_provider_with_facts(self, facts: list[dict]):
        """Create provider with pre-seeded facts. Each fact uses unique category suffix to avoid stream conflicts."""
        from plugins.memory.personal_assistant.provider import PersonalAssistantProvider
        tmpdir = tempfile.mkdtemp()
        hp = Path(tmpdir)
        sp = str(hp / "profile.db")
        prov = PersonalAssistantProvider(storage_path=sp)
        prov.initialize(session_id="consolidate-test", hermes_home=str(hp), locale="zh")

        for i, f in enumerate(facts):
            category = f.get("category", "personal_basic")
            # Use unique content to ensure distinct streams
            prov.handle_tool_call("memory", {
                "action": "add",
                "content_en": f.get("en", f"fact {i}"),
                "content_zh": f.get("zh", ""),
                "category_code": category,
            })
        return prov

    def test_consolidate_empty_provider(self):
        from plugins.memory.personal_assistant.memory_consolidator import MemoryConsolidator
        prov = self._make_provider_with_facts([])
        c = MemoryConsolidator(prov)
        observations = c.consolidate_all()
        assert len(observations) == 0
        prov._conn.close()


class TestObservation:
    """Tests for Observation dataclass."""

    def test_create_observation(self):
        from plugins.memory.personal_assistant.memory_consolidator import Observation, ObservationType
        obs = Observation(
            type=ObservationType.HABIT_PATTERN,
            summary_en="User has a morning routine",
            summary_zh="用户有早晨习惯",
            source_stream_ids=[1, 2, 3],
            evidence_count=3,
            confidence=0.8,
        )
        assert obs.type == ObservationType.HABIT_PATTERN
        assert obs.evidence_count == 3
        assert obs.confidence == 0.8

    def test_observation_types(self):
        from plugins.memory.personal_assistant.memory_consolidator import ObservationType
        types = list(ObservationType)
        assert len(types) >= 4  # habit_pattern, preference_summary, knowledge_synthesis, change_detection


class TestDetectPatterns:
    """Tests for pattern detection functions."""

    def test_keyword_overlap_detection(self):
        from plugins.memory.personal_assistant.memory_consolidator import _keyword_overlap_score
        score = _keyword_overlap_score(
            ["coffee", "morning", "drink"],
            ["coffee", "morning", "routine"],
        )
        assert score > 0.3  # "coffee" and "morning" overlap

    def test_no_keyword_overlap(self):
        from plugins.memory.personal_assistant.memory_consolidator import _keyword_overlap_score
        score = _keyword_overlap_score(
            ["coffee", "morning"],
            ["python", "coding"],
        )
        assert score == 0.0

    def test_empty_sets(self):
        from plugins.memory.personal_assistant.memory_consolidator import _keyword_overlap_score
        assert _keyword_overlap_score([], []) == 0.0
        assert _keyword_overlap_score(["a"], []) == 0.0


class TestConsolidationCLI:
    """Tests for the consolidate CLI command integration."""

    def test_consolidate_action_handled(self):
        """Provider should handle consolidate action gracefully."""
        from plugins.memory.personal_assistant.provider import PersonalAssistantProvider
        tmpdir = tempfile.mkdtemp()
        hp = Path(tmpdir)
        sp = str(hp / "profile.db")
        prov = PersonalAssistantProvider(storage_path=sp)
        prov.initialize(session_id="consolidate-cli", hermes_home=str(hp), locale="zh")

        # Add facts with distinct categories
        for cat in ["habit", "skill", "preference", "personal_basic"]:
            prov.handle_tool_call("memory", {"action": "add", "content_en": f"test {cat}", "category_code": cat})

        r = json.loads(prov.handle_tool_call("memory", {"action": "consolidate", "locale": "zh"}))
        assert isinstance(r, dict)
        prov._conn.close()


class TestMemoryConsolidatorDeep:
    """Deeper coverage for consolidator paths."""

    def _make_provider(self):
        from plugins.memory.personal_assistant.provider import PersonalAssistantProvider
        import tempfile
        tmpdir = tempfile.mkdtemp()
        hp = Path(tmpdir)
        sp = str(hp / "profile.db")
        prov = PersonalAssistantProvider(storage_path=sp)
        prov.initialize(session_id="cons-deep", hermes_home=str(hp), locale="zh")
        return prov

    def test_consolidate_all_empty_db(self):
        from plugins.memory.personal_assistant.memory_consolidator import MemoryConsolidator
        p = self._make_provider()
        c = MemoryConsolidator(p)
        obs = c.consolidate_all()
        assert obs == []
        p._conn.close()

    def test_consolidate_stream_nonexistent(self):
        from plugins.memory.personal_assistant.memory_consolidator import MemoryConsolidator
        p = self._make_provider()
        c = MemoryConsolidator(p)
        result = c.consolidate_stream(99999)
        assert result is None
        p._conn.close()

    def test_keyword_overlap_empty(self):
        from plugins.memory.personal_assistant.memory_consolidator import _keyword_overlap_score
        assert _keyword_overlap_score([], []) == 0.0

    def test_keyword_overlap_full_match(self):
        from plugins.memory.personal_assistant.memory_consolidator import _keyword_overlap_score
        s = _keyword_overlap_score(["coffee", "morning", "drink"], ["coffee", "morning", "drink"])
        assert s == 1.0

    def test_keyword_overlap_partial(self):
        from plugins.memory.personal_assistant.memory_consolidator import _keyword_overlap_score
        s = _keyword_overlap_score(["coffee", "morning", "drink"], ["coffee", "morning", "routine"])
        assert 0.0 < s < 1.0

    def test_keyword_overlap_short_words_filtered(self):
        from plugins.memory.personal_assistant.memory_consolidator import _keyword_overlap_score
        # Words <= 2 chars are filtered
        s = _keyword_overlap_score(["a", "ab", "is"], ["a", "ab", "at"])
        assert s == 0.0  # All filtered as too short

    def test_extract_keywords_basic(self):
        from plugins.memory.personal_assistant.memory_consolidator import _extract_keywords
        words = _extract_keywords("I drink coffee every morning")
        assert "coffee" in words
        assert "morning" in words
        assert "drink" in words

    def test_extract_keywords_filters_stop_words(self):
        from plugins.memory.personal_assistant.memory_consolidator import _extract_keywords
        words = _extract_keywords("the and for with this")
        assert len(words) == 0  # All stop words

    def test_extract_keywords_chinese(self):
        from plugins.memory.personal_assistant.memory_consolidator import _extract_keywords
        words = _extract_keywords("我喜欢喝咖啡和吃日料")
        assert "咖啡" in words or "日料" in words or len(words) >= 1

    def test_infer_observation_type(self):
        from plugins.memory.personal_assistant.memory_consolidator import _infer_observation_type, ObservationType
        assert _infer_observation_type("habit") == ObservationType.HABIT_PATTERN
        assert _infer_observation_type("preference") == ObservationType.PREFERENCE_SUMMARY
        assert _infer_observation_type("skill") == ObservationType.KNOWLEDGE_SYNTHESIS
        assert _infer_observation_type("unknown_type") == ObservationType.KNOWLEDGE_SYNTHESIS

    def test_observation_to_dict(self):
        from plugins.memory.personal_assistant.memory_consolidator import Observation, ObservationType
        obs = Observation(
            type=ObservationType.HABIT_PATTERN,
            summary_en="User has morning routine",
            summary_zh="用户有早晨习惯",
            source_stream_ids=[1, 2],
            evidence_count=2,
            confidence=0.7,
            keyword_overlap=0.5,
        )
        d = obs.to_dict()
        assert d["type"] == "habit_pattern"
        assert d["evidence_count"] == 2
        assert "source_stream_ids" in d

    def test_generate_observation_summary_habit(self):
        from plugins.memory.personal_assistant.memory_consolidator import (
            _generate_observation_summary, ObservationType,
        )
        facts = [
            {"title": "morning coffee", "content_en": "drinks coffee every morning", "content_zh": ""},
            {"title": "morning jog", "content_en": "goes jogging every morning", "content_zh": ""},
        ]
        en, zh = _generate_observation_summary(facts, "habit", ObservationType.HABIT_PATTERN)
        assert "coffee" in en.lower() or "morning" in en.lower()
        assert len(zh) > 0

    def test_generate_observation_summary_preference(self):
        from plugins.memory.personal_assistant.memory_consolidator import (
            _generate_observation_summary, ObservationType,
        )
        facts = [
            {"title": "", "content_en": "likes dark mode", "content_zh": "喜欢深色模式"},
            {"title": "", "content_en": "prefers minimal UI", "content_zh": "偏好极简UI"},
        ]
        en, zh = _generate_observation_summary(facts, "preference", ObservationType.PREFERENCE_SUMMARY)
        assert "dark mode" in en.lower() or "minimal" in en.lower()
        assert len(zh) > 0

    def test_generate_observation_summary_knowledge(self):
        from plugins.memory.personal_assistant.memory_consolidator import (
            _generate_observation_summary, ObservationType,
        )
        facts = [
            {"title": "Python skill", "content_en": "uses Python", "content_zh": ""},
            {"title": "Django skill", "content_en": "uses Django", "content_zh": ""},
        ]
        en, zh = _generate_observation_summary(facts, "skill", ObservationType.KNOWLEDGE_SYNTHESIS)
        assert len(en) > 0
        assert len(zh) > 0

    def test_consolidator_handles_db_error(self):
        from plugins.memory.personal_assistant.memory_consolidator import MemoryConsolidator
        p = self._make_provider()
        p._conn.close()  # Close connection to trigger error
        c = MemoryConsolidator(p)
        obs = c.consolidate_all()
        assert obs == []  # Should handle error gracefully


class TestConsolidateStreamTargeted:
    """Tests for the targeted consolidate_stream method."""

    def _make_provider(self):
        from plugins.memory.personal_assistant.provider import PersonalAssistantProvider
        import tempfile
        tmpdir = tempfile.mkdtemp()
        hp = Path(tmpdir)
        sp = str(hp / "profile.db")
        prov = PersonalAssistantProvider(storage_path=sp)
        prov.initialize(session_id="stream-target", hermes_home=str(hp), locale="zh")
        return prov

    def test_consolidate_stream_nonexistent_category(self):
        from plugins.memory.personal_assistant.memory_consolidator import MemoryConsolidator
        p = self._make_provider()
        c = MemoryConsolidator(p)
        result = c.consolidate_stream(99999)
        assert result is None
        p._conn.close()

    def test_consolidate_stream_db_error(self):
        from plugins.memory.personal_assistant.memory_consolidator import MemoryConsolidator
        p = self._make_provider()
        p._conn.close()  # Break connection
        c = MemoryConsolidator(p)
        result = c.consolidate_stream(1)
        assert result is None


class TestObservationFrozen:
    """Verify Observation is frozen."""

    def test_observation_is_frozen(self):
        from plugins.memory.personal_assistant.memory_consolidator import Observation, ObservationType
        obs = Observation(
            type=ObservationType.HABIT_PATTERN,
            summary_en="test",
        )
        with __import__("pytest").raises(Exception):
            obs.summary_en = "modified"  # type: ignore
