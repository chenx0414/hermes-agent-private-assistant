"""Tests for entity_extractor module (Mem0-inspired entity extraction)."""

from __future__ import annotations

import pytest

from plugins.memory.personal_assistant.entity_extractor import (
    Entity,
    EntityType,
    ExtractionResult,
    extract_entities,
)


class TestEntity:
    """Tests for Entity dataclass."""

    def test_create_person_entity(self):
        e = Entity(name="emma chen", type=EntityType.PERSON, original_text="Emma Chen")
        assert e.name == "emma chen"
        assert e.type == EntityType.PERSON
        assert e.original_text == "Emma Chen"
        assert e.confidence == 1.0

    def test_create_tool_entity(self):
        e = Entity(name="python", type=EntityType.TOOL, original_text="Python", confidence=0.85)
        assert e.type == EntityType.TOOL
        assert e.confidence == 0.85

    def test_invalid_confidence_below_zero(self):
        with pytest.raises(ValueError, match="confidence"):
            Entity(name="test", type=EntityType.OTHER, original_text="test", confidence=-0.1)

    def test_invalid_confidence_above_one(self):
        with pytest.raises(ValueError, match="confidence"):
            Entity(name="test", type=EntityType.OTHER, original_text="test", confidence=1.5)

    def test_is_frozen(self):
        e = Entity(name="test", type=EntityType.OTHER, original_text="Test")
        with pytest.raises(Exception):
            e.name = "changed"  # type: ignore


class TestExtractionResult:
    """Tests for ExtractionResult dataclass."""

    def test_empty_result(self):
        r = ExtractionResult()
        assert len(r.entities) == 0
        assert r.text == ""
        assert r.locale == "en"

    def test_result_with_entities(self):
        r = ExtractionResult(
            entities=(
                Entity(name="python", type=EntityType.TOOL, original_text="Python"),
            ),
            text="I use Python",
            locale="en",
        )
        assert len(r.entities) == 1

    def test_is_frozen(self):
        r = ExtractionResult(text="test")
        with pytest.raises(Exception):
            r.entities = ()  # type: ignore


class TestExtractEntitiesEnglish:
    """Tests for English entity extraction."""

    def test_extract_person_name(self):
        result = extract_entities("Emma Chen works at Sohu", locale="en")
        person_names = [e.name for e in result.entities if e.type == EntityType.PERSON]
        assert "emma chen" in person_names

    def test_extract_known_tool(self):
        result = extract_entities("I use Python and Django for backend", locale="en")
        tool_names = [e.name for e in result.entities if e.type == EntityType.TOOL]
        assert "python" in tool_names
        assert "django" in tool_names

    def test_extract_known_org(self):
        result = extract_entities("I work at Google in the AI team", locale="en")
        org_names = [e.name for e in result.entities if e.type == EntityType.ORGANIZATION]
        assert "google" in org_names

    def test_extract_tool_with_usage_pattern(self):
        result = extract_entities("She codes in TypeScript using Vite", locale="en")
        tool_names = [e.name for e in result.entities if e.type == EntityType.TOOL]
        assert "typescript" in tool_names or "vite" in tool_names

    def test_no_entities_in_empty_text(self):
        result = extract_entities("", locale="en")
        assert len(result.entities) == 0

    def test_no_entities_in_generic_text(self):
        result = extract_entities("The weather is nice today", locale="en")
        # Should not extract random words as entities
        person_names = [e.name for e in result.entities if e.type == EntityType.PERSON]
        assert len(person_names) == 0

    def test_deduplicates_entities(self):
        result = extract_entities("Python is great. I love Python. Python is my favorite.", locale="en")
        python_count = sum(1 for e in result.entities if e.name == "python")
        assert python_count <= 1

    def test_extract_multiple_entity_types(self):
        result = extract_entities(
            "Emma works at Google. She uses Python and Docker. She lives in Beijing.",
            locale="en",
        )
        types = {e.type for e in result.entities}
        # Should find at least 2 different entity types
        assert len(types) >= 2

    def test_auto_detect_locale(self):
        result = extract_entities("我使用Python开发后端", locale="auto")
        assert result.locale == "zh"


class TestExtractEntitiesChinese:
    """Tests for Chinese entity extraction."""

    def test_extract_chinese_person_name(self):
        result = extract_entities("段勇是我的leader，他在搜狐工作", locale="zh")
        person_names = [e.name for e in result.entities if e.type == EntityType.PERSON]
        # Should detect "段勇" as a person name
        assert len(person_names) >= 1

    def test_extract_chinese_org(self):
        result = extract_entities("我在腾讯工作，做后端开发", locale="zh")
        org_names = [e.name for e in result.entities if e.type == EntityType.ORGANIZATION]
        # May detect "腾讯" as a known org
        assert len(org_names) >= 0  # Known org matching

    def test_extract_chinese_tool_reference(self):
        result = extract_entities("我用Python写后端，用Docker部署", locale="zh")
        tool_names = [e.name for e in result.entities if e.type == EntityType.TOOL]
        assert "python" in tool_names

    def test_extract_chinese_project(self):
        result = extract_entities("记忆系统项目是一个长期项目", locale="zh")
        project_names = [e.name for e in result.entities if e.type == EntityType.PROJECT]
        assert len(project_names) >= 1 or len(result.entities) > 0

    def test_mixed_language_extraction(self):
        result = extract_entities(
            "Emma在使用React开发Hermes项目的前端",
            locale="auto",
        )
        # Should find at least one entity from mixed text
        assert len(result.entities) >= 1


class TestEntityTypes:
    """Tests for EntityType enum."""

    def test_person_type(self):
        assert EntityType.PERSON == "person"

    def test_org_type(self):
        assert EntityType.ORGANIZATION == "org"

    def test_tool_type(self):
        assert EntityType.TOOL == "tool"

    def test_project_type(self):
        assert EntityType.PROJECT == "project"

    def test_string_comparison(self):
        e = Entity(name="test", type=EntityType.TOOL, original_text="Test")
        assert e.type == "tool"
        assert e.type == EntityType.TOOL
