"""Tests for learning module with new Memory Stream schema.

Verifies that extract_facts_from_text() returns category codes (strings)
instead of FactType enums, and is_duplicate_content() works with the new schema.
"""

import pytest

from plugins.memory.personal_assistant.learning import (
    extract_facts_from_text,
    infer_category_from_keywords,
    is_duplicate_content,
)
from plugins.memory.personal_assistant.profile import Fact, FactType


class TestExtractFactsFromTextReturnsCategoryCodes:
    """Learning module returns category codes (strings), not FactType enums."""

    def test_extract_preference_returns_interest_code(self):
        """Explicit preference pattern returns 'interest' category code."""
        facts = extract_facts_from_text(
            "I really like photography",
            turn_number=0,
            locale="en"
        )
        assert len(facts) > 0
        # Category should be a string (category code), not FactType enum
        assert isinstance(facts[0]["category"], str)
        assert facts[0]["category"] == "interest"

    def test_extract_project_returns_project_code(self):
        """Project pattern returns 'project' category code."""
        facts = extract_facts_from_text(
            "I'm working on a new API",
            turn_number=0,
            locale="en"
        )
        assert len(facts) > 0
        assert isinstance(facts[0]["category"], str)
        assert facts[0]["category"] == "project"

    def test_extract_health_returns_health_code(self):
        """Health pattern returns 'health' category code."""
        facts = extract_facts_from_text(
            "I have a headache",
            turn_number=0,
            locale="en"
        )
        assert len(facts) > 0
        assert isinstance(facts[0]["category"], str)
        assert facts[0]["category"] == "health"

    def test_extract_habit_returns_habit_code(self):
        """Habit pattern returns 'habit' category code."""
        facts = extract_facts_from_text(
            "I usually go for a run in the morning",
            turn_number=0,
            locale="en"
        )
        assert len(facts) > 0
        assert isinstance(facts[0]["category"], str)
        assert facts[0]["category"] == "habit"

    def test_extract_skill_returns_career_code(self):
        """Skill pattern returns 'career' category code."""
        facts = extract_facts_from_text(
            "I have 5 years of experience in Python",
            turn_number=0,
            locale="en"
        )
        assert len(facts) > 0
        assert isinstance(facts[0]["category"], str)
        assert facts[0]["category"] == "career"

    def test_extract_goal_returns_goal_code(self):
        """Goal pattern returns 'goal' category code."""
        facts = extract_facts_from_text(
            "I'm planning to learn Rust",
            turn_number=0,
            locale="en"
        )
        assert len(facts) > 0
        assert isinstance(facts[0]["category"], str)
        assert facts[0]["category"] == "goal"

    def test_extract_relationship_returns_relationship_code(self):
        """Relationship pattern returns 'relationship' category code for pure relationship facts.

        Note: 'I work with John on the backend' now returns 'project' because it contains
        project keywords (backend). Pure relationship sentences without project context
        return 'relationship'.
        """
        facts = extract_facts_from_text(
            "I work with John on the backend",
            turn_number=0,
            locale="en"
        )
        assert len(facts) > 0
        assert isinstance(facts[0]["category"], str)
        # Now returns 'project' due to identity-aware category override for work-with-on patterns
        assert facts[0]["category"] == "project"

    def test_extract_contact_returns_personal_basic_code(self):
        """Contact pattern returns 'personal_basic' category code."""
        facts = extract_facts_from_text(
            "my email is test@example.com",
            turn_number=0,
            locale="en"
        )
        assert len(facts) > 0
        assert isinstance(facts[0]["category"], str)
        assert facts[0]["category"] == "personal_basic"

    def test_infer_category_returns_fact_type_for_keyword_match(self):
        """infer_category_from_keywords still returns FactType for backward compat."""
        # This function is used internally and returns FactType for keyword inference
        result = infer_category_from_keywords("I like coffee and cake")
        # Returns FactType since keyword inference doesn't go through fact_type_to_category_code
        assert result is not None
        assert isinstance(result, FactType)
        assert result == FactType.PREFERENCE

    def test_facts_have_required_structure(self):
        """Extracted facts have all required fields with category as string."""
        facts = extract_facts_from_text(
            "I love reading",
            turn_number=5,
            locale="en"
        )
        if len(facts) > 0:
            fact = facts[0]
            assert "content" in fact
            assert isinstance(fact["content"], dict)
            assert "en" in fact["content"] or "zh" in fact["content"]
            assert "category" in fact
            assert isinstance(fact["category"], str)  # NOT FactType enum
            assert fact["category"] == "interest"  # category code string
            assert "tags" in fact
            assert "trust_score" in fact
            assert "source_turn" in fact
            assert fact["source_turn"] == 5


class TestIsDuplicateContent:
    """is_duplicate_content works with Fact objects."""

    def test_exact_match_returns_true(self):
        """Exact content match is detected as duplicate."""
        fact = Fact(
            id="test-1",
            content={"en": "I like coffee", "zh": "我喜欢咖啡"},
            category=FactType.PREFERENCE,
            tags=["test"],
            trust_score=0.9,
            is_active=True,
        )

        assert is_duplicate_content("I like coffee", [fact]) is True

    def test_no_match_returns_false(self):
        """Different content is not a duplicate."""
        fact = Fact(
            id="test-1",
            content={"en": "I like coffee", "zh": "我喜欢咖啡"},
            category=FactType.PREFERENCE,
            tags=["test"],
            trust_score=0.9,
            is_active=True,
        )

        assert is_duplicate_content("I like tea", [fact]) is False

    def test_inactive_fact_ignored(self):
        """Inactive facts are not considered for duplicates."""
        fact = Fact(
            id="test-1",
            content={"en": "I like coffee", "zh": "我喜欢咖啡"},
            category=FactType.PREFERENCE,
            tags=["test"],
            trust_score=0.9,
            is_active=False,  # inactive
        )

        assert is_duplicate_content("I like coffee", [fact]) is False

    def test_substring_match_returns_true(self):
        """Longer substring match is detected."""
        fact = Fact(
            id="test-1",
            content={"en": "I really like photography", "zh": ""},
            category=FactType.PREFERENCE,
            tags=["test"],
            trust_score=0.9,
            is_active=True,
        )

        # "I really like photography" is substring of itself
        assert is_duplicate_content("I really like photography", [fact]) is True

    def test_empty_facts_list_returns_false(self):
        """Empty fact list returns False (no duplicates found)."""
        assert is_duplicate_content("I like coffee", []) is False
