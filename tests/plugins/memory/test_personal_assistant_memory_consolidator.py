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
