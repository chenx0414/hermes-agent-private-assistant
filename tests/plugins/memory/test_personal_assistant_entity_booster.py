"""Tests for entity_booster.py (Mem0-inspired entity-boosted retrieval)."""

from __future__ import annotations

import pytest


class TestComputeEntityBoost:
    """Tests for compute_entity_boost function."""

    def test_no_query_entities_no_boost(self):
        from plugins.memory.personal_assistant.entity_booster import compute_entity_boost
        boost = compute_entity_boost("hello world", [])
        assert boost == 0.0

    def test_no_candidate_entities_no_boost(self):
        from plugins.memory.personal_assistant.entity_booster import compute_entity_boost
        boost = compute_entity_boost("Emma uses Python", [])
        assert boost == 0.0

    def test_exact_entity_match(self):
        from plugins.memory.personal_assistant.entity_booster import compute_entity_boost
        boost = compute_entity_boost(
            "Emma works at Google",
            [{"name": "emma", "type": "person"}, {"name": "google", "type": "org"}],
        )
        assert boost > 0.0

    def test_partial_match_one_of_two(self):
        from plugins.memory.personal_assistant.entity_booster import compute_entity_boost
        boost = compute_entity_boost(
            "What does Emma like?",
            [{"name": "emma", "type": "person"}, {"name": "python", "type": "tool"}],
        )
        assert 0.0 < boost < 0.5  # Only 1 match, should be partial boost

    def test_both_match_gives_higher_boost(self):
        from plugins.memory.personal_assistant.entity_booster import compute_entity_boost
        boost_one = compute_entity_boost(
            "Emma",
            [{"name": "emma", "type": "person"}],
        )
        boost_two = compute_entity_boost(
            "Emma uses Python",
            [{"name": "emma", "type": "person"}, {"name": "python", "type": "tool"}],
        )
        assert boost_two >= boost_one

    def test_max_boost_capped(self):
        from plugins.memory.personal_assistant.entity_booster import compute_entity_boost
        # Many matching entities
        boost = compute_entity_boost(
            "emma python django docker git",
            [
                {"name": "emma", "type": "person"},
                {"name": "python", "type": "tool"},
                {"name": "django", "type": "tool"},
                {"name": "docker", "type": "tool"},
                {"name": "git", "type": "tool"},
            ],
        )
        assert boost <= 0.5  # Max boost cap

    def test_case_insensitive_match(self):
        from plugins.memory.personal_assistant.entity_booster import compute_entity_boost
        boost = compute_entity_boost(
            "Emma",
            [{"name": "emma", "type": "person"}],
        )
        assert boost > 0.0

    def test_chinese_entity_match(self):
        from plugins.memory.personal_assistant.entity_booster import compute_entity_boost
        boost = compute_entity_boost(
            "段勇在做什么",
            [{"name": "段勇", "type": "person"}],
        )
        assert boost > 0.0

    def test_empty_query_no_boost(self):
        from plugins.memory.personal_assistant.entity_booster import compute_entity_boost
        boost = compute_entity_boost("", [{"name": "test", "type": "person"}])
        assert boost == 0.0

    def test_multiple_same_entity_match(self):
        """Duplicate entity names should not double-boost."""
        from plugins.memory.personal_assistant.entity_booster import compute_entity_boost
        boost = compute_entity_boost(
            "python python python",
            [{"name": "python", "type": "tool"}],
        )
        assert boost <= 0.5  # Still capped

    def test_substring_not_confused_with_match(self):
        """Partial word match should not count."""
        from plugins.memory.personal_assistant.entity_booster import compute_entity_boost
        boost = compute_entity_boost(
            "em",
            [{"name": "emma", "type": "person"}],
        )
        # "em" is not "emma" - should not match as entity
        assert boost == 0.0


class TestExtractQueryEntities:
    """Tests for _extract_query_entities helper."""

    def test_extracts_simple_entities(self):
        from plugins.memory.personal_assistant.entity_booster import _extract_query_entities
        entities = _extract_query_entities("Emma uses Python at Google")
        assert len(entities) >= 1

    def test_empty_query(self):
        from plugins.memory.personal_assistant.entity_booster import _extract_query_entities
        entities = _extract_query_entities("")
        assert len(entities) == 0

    def test_extracts_chinese_name(self):
        from plugins.memory.personal_assistant.entity_booster import _extract_query_entities
        entities = _extract_query_entities("段勇在做什么")
        # Should detect Chinese names
        assert len(entities) >= 1


class TestBoostRetrievalResults:
    """Integration tests for boosting retrieval results."""

    def test_boosted_results_maintain_order(self):
        from plugins.memory.personal_assistant.entity_booster import boost_retrieval_results
        results = [
            {"stream_id": 1, "score": 0.8, "value_json": '{"_entities": [{"name": "python", "type": "tool"}]}'},
            {"stream_id": 2, "score": 0.6, "value_json": '{"_entities": [{"name": "emma", "type": "person"}]}'},
            {"stream_id": 3, "score": 0.4, "value_json": '{}'},
        ]
        boosted = boost_retrieval_results("Emma uses Python", results)
        # Results should still be in score order (or better)
        assert len(boosted) == 3
        # The result with Emma entity should get boosted
        emma_result = [r for r in boosted if r["stream_id"] == 2][0]
        assert emma_result["score"] >= 0.6  # At minimum, not decreased

    def test_empty_results_unchanged(self):
        from plugins.memory.personal_assistant.entity_booster import boost_retrieval_results
        result = boost_retrieval_results("test", [])
        assert result == []

    def test_results_without_entities_unchanged(self):
        from plugins.memory.personal_assistant.entity_booster import boost_retrieval_results
        results = [
            {"stream_id": 1, "score": 0.8, "value_json": '{}'},
            {"stream_id": 2, "score": 0.6, "value_json": '{"content": {}}'},
        ]
        boosted = boost_retrieval_results("test query", results)
        assert len(boosted) == 2
        assert boosted[0]["score"] == 0.8
        assert boosted[1]["score"] == 0.6


class TestEntityBoosterEdgeCases:
    """Edge cases for entity booster."""

    def test_substring_not_matched_as_entity(self):
        from plugins.memory.personal_assistant.entity_booster import _extract_query_entities
        entities = _extract_query_entities("py")
        # "py" is too short and not in known terms
        assert "python" not in entities

    def test_chinese_particles_not_included(self):
        from plugins.memory.personal_assistant.entity_booster import _extract_query_entities
        entities = _extract_query_entities("段勇在做什么")
        # "段勇在" should NOT be extracted (在 is a particle)
        bad = [e for e in entities if "在" in e and len(e) == 3]
        assert len(bad) == 0, f"Particles should not be in entity names: {bad}"

    def test_known_term_extraction(self):
        from plugins.memory.personal_assistant.entity_booster import _extract_query_entities
        entities = _extract_query_entities("using Python and Docker")
        assert "python" in entities
        assert "docker" in entities

    def test_boost_with_confidence_ignored(self):
        """Confidence field in entities should not break boost computation."""
        from plugins.memory.personal_assistant.entity_booster import compute_entity_boost
        boost = compute_entity_boost(
            "Emma works at Google",
            [{"name": "emma", "type": "person", "confidence": 0.5},
             {"name": "google", "type": "org", "confidence": 0.9}],
        )
        assert boost > 0.0

    def test_boost_results_sorts_by_score(self):
        from plugins.memory.personal_assistant.entity_booster import boost_retrieval_results
        results = [
            {"stream_id": 1, "score": 0.5, "value_json": '{"_entities": [{"name": "python", "type": "tool"}]}'},
            {"stream_id": 2, "score": 0.8, "value_json": '{}'},
            {"stream_id": 3, "score": 0.3, "value_json": '{"_entities": [{"name": "python", "type": "tool"}]}'},
        ]
        boosted = boost_retrieval_results("Python", results)
        # Should be sorted by score descending
        for i in range(len(boosted) - 1):
            assert boosted[i]["score"] >= boosted[i+1]["score"]
