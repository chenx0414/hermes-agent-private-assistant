"""Comprehensive tests for profile.py (Fact, FactType, UserProfile)."""

from __future__ import annotations

import uuid
from datetime import datetime
from unittest.mock import patch

import pytest

from plugins.memory.personal_assistant.profile import Fact, FactType, UserProfile


class TestFactType:
    """Tests for FactType enum."""

    def test_all_types_have_labels(self):
        for ft in FactType:
            assert isinstance(ft.label_en, str)
            assert len(ft.label_en) > 0
            assert isinstance(ft.label_zh, str)
            assert len(ft.label_zh) > 0

    def test_label_method_en(self):
        assert FactType.SKILL.label("en") == "Skill"

    def test_label_method_zh(self):
        assert FactType.SKILL.label("zh") == "技能"

    def test_label_fallback(self):
        assert FactType.GENERAL.label("fr") == "General"

    def test_general_type(self):
        assert FactType.GENERAL.value == "general"

    def test_preference_type(self):
        assert FactType.PREFERENCE.value == "preference"

    def test_relationship_type(self):
        assert FactType.RELATIONSHIP.value == "relationship"

    def test_health_type(self):
        assert FactType.HEALTH.value == "health"

    def test_custom_type(self):
        assert FactType.CUSTOM.value == "custom"


class TestFactBasic:
    """Tests for Fact dataclass basics."""

    def test_create_fact_defaults(self):
        fact = Fact()
        assert isinstance(fact.id, str)
        assert len(fact.id) > 0
        assert fact.category == FactType.GENERAL
        assert fact.content == {}
        assert fact.tags == []
        assert fact.trust_score == 1.0
        assert fact.source_turn == 0
        assert fact.is_active is True

    def test_create_fact_with_content(self):
        fact = Fact(
            content={"en": "User likes Python", "zh": "用户喜欢Python"},
            category=FactType.PREFERENCE,
            tags=["python", "preference"],
        )
        assert fact.content["en"] == "User likes Python"
        assert fact.content["zh"] == "用户喜欢Python"
        assert fact.category == FactType.PREFERENCE
        assert fact.tags == ["python", "preference"]

    def test_unique_ids(self):
        f1 = Fact()
        f2 = Fact()
        assert f1.id != f2.id

    def test_created_at_is_datetime(self):
        fact = Fact()
        assert isinstance(fact.created_at, datetime)

    def test_updated_at_is_datetime(self):
        fact = Fact()
        assert isinstance(fact.updated_at, datetime)

    def test_metadata_defaults_to_empty_dict(self):
        fact = Fact()
        assert fact.metadata == {}


class TestFactGetContent:
    """Tests for Fact.get_content() method."""

    def test_get_en_content(self):
        fact = Fact(content={"en": "Hello", "zh": "你好"})
        assert fact.get_content("en") == "Hello"

    def test_get_zh_content(self):
        fact = Fact(content={"en": "Hello", "zh": "你好"})
        assert fact.get_content("zh") == "你好"

    def test_fallback_to_en_when_zh_missing(self):
        fact = Fact(content={"en": "Hello"})
        assert fact.get_content("zh") == "Hello"

    def test_fallback_to_zh_when_en_missing(self):
        fact = Fact(content={"zh": "你好"})
        assert fact.get_content("en") == "你好"

    def test_fallback_to_first_value_when_both_missing(self):
        fact = Fact(content={"fr": "Bonjour"})
        assert fact.get_content("en") == "Bonjour"

    def test_empty_content_returns_empty_string(self):
        fact = Fact(content={})
        assert fact.get_content("en") == ""

    def test_unknown_locale_gets_fallback(self):
        fact = Fact(content={"en": "Hello"})
        assert fact.get_content("ja") == "Hello"


class TestFactToDict:
    """Tests for Fact.to_dict() and from_dict()."""

    def test_to_dict_basic(self):
        fact = Fact(content={"en": "Hello"})
        d = fact.to_dict()
        assert d["content"] == {"en": "Hello"}
        assert d["category"] == "general"
        assert d["is_active"] is True
        assert "created_at" in d
        assert "updated_at" in d

    def test_to_dict_roundtrip(self):
        fact = Fact(
            content={"en": "User likes Python", "zh": "用户喜欢Python"},
            category=FactType.SKILL,
            tags=["python"],
            trust_score=0.8,
            source_turn=5,
        )
        d = fact.to_dict()
        restored = Fact.from_dict(d)
        assert restored.id == fact.id
        assert restored.content == fact.content
        assert restored.category == fact.category
        assert restored.tags == fact.tags
        assert restored.trust_score == fact.trust_score
        assert restored.source_turn == fact.source_turn

    def test_from_dict_minimal(self):
        d = {
            "content": {"en": "test"},
            "created_at": "2026-05-20T10:00:00",
            "updated_at": "2026-05-20T10:00:00",
        }
        fact = Fact.from_dict(d)
        assert fact.content == {"en": "test"}
        assert fact.category == FactType.GENERAL  # default
        assert isinstance(fact.id, str)

    def test_from_dict_missing_datetimes(self):
        d = {"content": {"en": "test"}}
        fact = Fact.from_dict(d)
        assert isinstance(fact.created_at, datetime)
        assert isinstance(fact.updated_at, datetime)


class TestFactImmutablePattern:
    """Tests for immutable update pattern (with_updates, with_trust_decay, archived)."""

    def test_with_updates_creates_new_instance(self):
        fact = Fact(content={"en": "Hello"})
        updated = fact.with_updates({"content": {"zh": "你好"}})
        assert updated is not fact
        assert fact.content == {"en": "Hello"}  # Original unchanged
        assert updated.content == {"en": "Hello", "zh": "你好"}

    def test_with_updates_changes_category(self):
        fact = Fact(category=FactType.SKILL)
        updated = fact.with_updates({"category": "preference"})
        assert updated.category == FactType.PREFERENCE
        assert fact.category == FactType.SKILL

    def test_with_updates_changes_tags(self):
        fact = Fact(tags=["a"])
        updated = fact.with_updates({"tags": ["b", "c"]})
        assert updated.tags == ["b", "c"]
        assert fact.tags == ["a"]

    def test_with_updates_changes_trust(self):
        fact = Fact(trust_score=1.0)
        updated = fact.with_updates({"trust_score": 0.5})
        assert updated.trust_score == 0.5
        assert fact.trust_score == 1.0

    def test_with_updates_updates_timestamp(self):
        with patch('plugins.memory.personal_assistant.profile.datetime') as mock_dt:
            mock_dt.now.return_value = datetime(2026, 5, 20, 12, 0, 0)
            fact = Fact()
            updated = fact.with_updates({})
            assert updated.updated_at == datetime(2026, 5, 20, 12, 0, 0)

    def test_with_trust_decay(self):
        fact = Fact(trust_score=1.0)
        decayed = fact.with_trust_decay(0.3)
        assert decayed.trust_score == 0.7
        assert fact.trust_score == 1.0  # Original unchanged

    def test_with_trust_decay_minimum(self):
        fact = Fact(trust_score=0.05)
        decayed = fact.with_trust_decay(1.0)
        assert decayed.trust_score == 0.1  # Floor at 0.1

    def test_archived(self):
        fact = Fact(is_active=True)
        archived = fact.archived()
        assert archived.is_active is False
        assert fact.is_active is True  # Original unchanged

    def test_archived_preserves_content(self):
        fact = Fact(content={"en": "data"}, tags=["important"])
        archived = fact.archived()
        assert archived.content == {"en": "data"}
        assert archived.tags == ["important"]

    def test_no_side_effects_on_original(self):
        """Verify none of the 'with_' methods mutate the original Fact."""
        fact = Fact(
            content={"en": "original"},
            tags=["original"],
            trust_score=1.0,
            is_active=True,
            category=FactType.SKILL,
        )

        fact.with_updates({"content": {"zh": "new"}, "category": "preference"})
        fact.with_trust_decay(0.5)
        fact.archived()

        # All original values preserved
        assert fact.content == {"en": "original"}
        assert fact.tags == ["original"]
        assert fact.trust_score == 1.0
        assert fact.is_active is True
        assert fact.category == FactType.SKILL


class TestUserProfile:
    """Tests for UserProfile class."""

    def test_create_profile_defaults(self):
        profile = UserProfile()
        assert isinstance(profile.facts, list)
        assert len(profile.facts) == 0
        assert profile.user_id == "default"
        assert profile.locale_preference == "en"
        assert profile.total_turns == 0

    def test_add_fact_returns_new_profile(self):
        profile = UserProfile()
        new_profile, fact_id = profile.add_fact(
            content={"en": "test"},
            category=FactType.SKILL,
        )
        assert new_profile is not profile
        assert len(profile.facts) == 0  # Original unchanged
        assert len(new_profile.facts) == 1
        assert isinstance(fact_id, str)

    def test_add_fact_with_all_params(self):
        profile = UserProfile()
        new_profile, fact_id = profile.add_fact(
            content={"en": "likes sushi", "zh": "喜欢寿司"},
            category=FactType.PREFERENCE,
            tags=["food", "preference"],
            trust_score=0.9,
            source_turn=3,
        )
        fact = new_profile.facts[0]
        assert fact.content["en"] == "likes sushi"
        assert fact.content["zh"] == "喜欢寿司"
        assert fact.category == FactType.PREFERENCE
        assert fact.tags == ["food", "preference"]
        assert fact.trust_score == 0.9

    def test_add_fact_increments_version(self):
        profile = UserProfile()
        new_profile, _ = profile.add_fact(content={"en": "a"})
        assert new_profile._version == profile._version + 1

    def test_get_facts_by_category(self):
        profile = UserProfile()
        profile, _ = profile.add_fact(content={"en": "likes sushi"}, category=FactType.PREFERENCE)
        profile, _ = profile.add_fact(content={"en": "knows Python"}, category=FactType.SKILL)
        profile, _ = profile.add_fact(content={"en": "likes coffee"}, category=FactType.PREFERENCE)

        prefs = profile.get_facts_by_category(FactType.PREFERENCE)
        assert len(prefs) == 2
        assert all(f.category == FactType.PREFERENCE for f in prefs)

        skills = profile.get_facts_by_category(FactType.SKILL)
        assert len(skills) == 1

    def test_get_facts_by_category_excludes_inactive_by_default(self):
        profile = UserProfile()
        profile, _ = profile.add_fact(content={"en": "active"}, category=FactType.SKILL)
        profile, fid = profile.add_fact(content={"en": "will archive"}, category=FactType.SKILL)
        profile, _ = profile.remove_fact(fid)  # Archives the fact

        active = profile.get_facts_by_category(FactType.SKILL)
        assert len(active) == 1

    def test_get_facts_by_category_include_inactive(self):
        profile = UserProfile()
        profile, _ = profile.add_fact(content={"en": "active"}, category=FactType.SKILL)
        profile, fid = profile.add_fact(content={"en": "will archive"}, category=FactType.SKILL)
        profile, _ = profile.remove_fact(fid)

        all_facts = profile.get_facts_by_category(FactType.SKILL, include_inactive=True)
        assert len(all_facts) == 2

    def test_get_active_count(self):
        profile = UserProfile()
        profile, _ = profile.add_fact(content={"en": "a"})
        profile, _ = profile.add_fact(content={"en": "b"})
        profile, fid = profile.add_fact(content={"en": "c"})
        profile, _ = profile.remove_fact(fid)  # Archives 'c'

        assert profile.get_active_count() == 2

    def test_search_finds_content(self):
        profile = UserProfile()
        profile, _ = profile.add_fact(content={"en": "User likes Python"})
        profile, _ = profile.add_fact(content={"en": "User drinks coffee"})

        results = profile.search("Python")
        assert len(results) == 1
        assert results[0][0].content["en"] == "User likes Python"

    def test_search_case_insensitive(self):
        profile = UserProfile()
        profile, _ = profile.add_fact(content={"en": "User likes Python"})

        results = profile.search("python")
        assert len(results) == 1

    def test_search_no_results(self):
        profile = UserProfile()
        results = profile.search("nonexistent")
        assert len(results) == 0

    def test_search_skips_inactive(self):
        profile = UserProfile()
        profile, _ = profile.add_fact(content={"en": "Match me"})
        profile, fid = profile.add_fact(content={"en": "Also match"})
        profile, _ = profile.remove_fact(fid)

        results = profile.search("match")
        assert len(results) == 1

    def test_remove_fact_archives_instead_of_deleting(self):
        profile = UserProfile()
        profile, _ = profile.add_fact(content={"en": "keep me"})

        new_profile, removed = profile.remove_fact(profile.facts[0].id)
        assert removed is True
        assert len(new_profile.facts) == 1  # Still there
        assert new_profile.facts[0].is_active is False  # But archived
        assert profile.facts[0].is_active is True  # Original unchanged

    def test_remove_fact_not_found(self):
        profile = UserProfile()
        new_profile, removed = profile.remove_fact("nonexistent")
        assert removed is False
        assert new_profile is not profile

    def test_update_fact_returns_new_profile(self):
        profile = UserProfile()
        profile, _ = profile.add_fact(content={"en": "original"}, category=FactType.SKILL)
        fact_id = profile.facts[0].id

        new_profile, updated = profile.update_fact(fact_id, {"content": {"zh": "更新"}})
        assert updated is True
        assert new_profile is not profile
        assert "zh" in new_profile.facts[0].content

    def test_update_fact_not_found(self):
        profile = UserProfile()
        new_profile, updated = profile.update_fact("nonexistent", {"content": {"en": "x"}})
        assert updated is False

    def test_to_dict(self):
        profile = UserProfile()
        profile, _ = profile.add_fact(content={"en": "test"})

        d = profile.to_dict()
        assert "facts" in d
        assert len(d["facts"]) == 1
        assert d["user_id"] == "default"

    def test_from_dict(self):
        d = {
            "user_id": "test-user",
            "facts": [
                {
                    "id": "test-id-1",
                    "content": {"en": "from dict"},
                    "created_at": "2026-05-20T10:00:00",
                    "updated_at": "2026-05-20T10:00:00",
                }
            ],
        }
        profile = UserProfile.from_dict(d)
        assert len(profile.facts) == 1
        assert profile.facts[0].content["en"] == "from dict"
        assert profile.user_id == "test-user"

    def test_chain_multiple_operations(self):
        """Test chaining immutable operations."""
        profile = UserProfile()
        profile, _ = profile.add_fact(content={"en": "a"}, category=FactType.SKILL)
        profile, _ = profile.add_fact(content={"en": "b"}, category=FactType.PREFERENCE)
        profile, _ = profile.add_fact(content={"en": "c"}, category=FactType.SKILL)

        assert profile.get_active_count() == 3
        skills = profile.get_facts_by_category(FactType.SKILL)
        assert len(skills) == 2

        # Archive one
        profile, _ = profile.remove_fact(profile.facts[0].id)
        assert profile.get_active_count() == 2
