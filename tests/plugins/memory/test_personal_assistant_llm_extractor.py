"""TDD Tests for LLM extractor."""

from __future__ import annotations

import json
from unittest.mock import MagicMock

import pytest


class MockLLMClient:
    """Mock LLM client for testing extractor."""

    def __init__(self, response: str = "", available: bool = True):
        self._response = response
        self._available = available
        self.last_system_prompt = ""
        self.last_user_message = ""

    def is_available(self) -> bool:
        return self._available

    def chat(self, system_prompt, user_message, **kwargs):
        self.last_system_prompt = system_prompt
        self.last_user_message = user_message
        return self._response


class TestLLMExtractor:
    """Tests for LLMExtractor."""

    def test_is_available_delegates_to_client(self):
        from plugins.memory.personal_assistant.llm_extractor import LLMExtractor
        client = MockLLMClient(available=True)
        extractor = LLMExtractor(client)
        assert extractor.is_available() is True

        client2 = MockLLMClient(available=False)
        extractor2 = LLMExtractor(client2)
        assert extractor2.is_available() is False

    def test_extract_facts_returns_empty_when_not_available(self):
        from plugins.memory.personal_assistant.llm_extractor import LLMExtractor
        client = MockLLMClient(available=False)
        extractor = LLMExtractor(client)
        facts = extractor.extract_facts("some conversation text")
        assert facts == []

    def test_extract_facts_parses_valid_response(self):
        from plugins.memory.personal_assistant.llm_extractor import LLMExtractor
        response = json.dumps([
            {
                "content_zh": "用户喜欢喝咖啡",
                "content_en": "User likes coffee",
                "category_code": "preference",
                "confidence": 0.9,
                "subject_kind": "general",
                "evidence_text": "I really like coffee",
            },
            {
                "content_zh": "用户正在开发 Hermes 项目",
                "content_en": "User is working on Hermes project",
                "category_code": "project",
                "confidence": 0.85,
                "subject_kind": "general",
                "evidence_text": "working on the Hermes agent",
            },
        ])
        client = MockLLMClient(response=response)
        extractor = LLMExtractor(client)

        facts = extractor.extract_facts("I really like coffee and working on Hermes agent")
        assert len(facts) == 2
        assert facts[0]["content_zh"] == "用户喜欢喝咖啡"
        assert facts[0]["category_code"] == "preference"
        assert facts[0]["confidence"] == 0.9
        assert facts[1]["category_code"] == "project"

    def test_extract_facts_handles_markdown_code_block(self):
        from plugins.memory.personal_assistant.llm_extractor import LLMExtractor
        response = '```json\n[{"content_zh": "测试", "category_code": "preference", "confidence": 0.8, "subject_kind": "general"}]\n```'
        client = MockLLMClient(response=response)
        extractor = LLMExtractor(client)

        facts = extractor.extract_facts("test")
        assert len(facts) == 1
        assert facts[0]["content_zh"] == "测试"

    def test_extract_facts_handles_malformed_response(self):
        from plugins.memory.personal_assistant.llm_extractor import LLMExtractor
        client = MockLLMClient(response="not json at all")
        extractor = LLMExtractor(client)

        facts = extractor.extract_facts("test")
        assert facts == []

    def test_extract_facts_handles_empty_response(self):
        from plugins.memory.personal_assistant.llm_extractor import LLMExtractor
        client = MockLLMClient(response="")
        extractor = LLMExtractor(client)

        facts = extractor.extract_facts("test")
        assert facts == []

    def test_extract_facts_handles_client_error(self):
        from plugins.memory.personal_assistant.llm_extractor import LLMExtractor
        client = MagicMock()
        client.is_available.return_value = True
        client.chat.side_effect = RuntimeError("API error")

        extractor = LLMExtractor(client)
        facts = extractor.extract_facts("test")
        assert facts == []

    def test_extract_facts_normalizes_confidence(self):
        from plugins.memory.personal_assistant.llm_extractor import LLMExtractor
        response = json.dumps([
            {"content_zh": "test", "category_code": "preference", "confidence": 1.5, "subject_kind": "general"},
            {"content_zh": "test2", "category_code": "preference", "confidence": -0.5, "subject_kind": "general"},
        ])
        client = MockLLMClient(response=response)
        extractor = LLMExtractor(client)

        facts = extractor.extract_facts("test")
        assert len(facts) == 2
        assert facts[0]["confidence"] == 1.0  # clamped to 1.0
        assert facts[1]["confidence"] == 0.0  # clamped to 0.0

    def test_extract_facts_validates_category(self):
        from plugins.memory.personal_assistant.llm_extractor import LLMExtractor
        response = json.dumps([
            {"content_zh": "test", "category_code": "invalid_category", "confidence": 0.8, "subject_kind": "general"},
        ])
        client = MockLLMClient(response=response)
        extractor = LLMExtractor(client)

        facts = extractor.extract_facts("test")
        assert len(facts) == 1
        assert facts[0]["category_code"] == "personal_basic"  # fallback

    def test_extract_facts_skips_empty_content(self):
        from plugins.memory.personal_assistant.llm_extractor import LLMExtractor
        response = json.dumps([
            {"content_zh": "", "content_en": "", "category_code": "preference", "confidence": 0.8, "subject_kind": "general"},
            {"content_zh": "valid", "category_code": "preference", "confidence": 0.8, "subject_kind": "general"},
        ])
        client = MockLLMClient(response=response)
        extractor = LLMExtractor(client)

        facts = extractor.extract_facts("test")
        assert len(facts) == 1

    def test_extract_facts_truncates_long_conversation(self):
        from plugins.memory.personal_assistant.llm_extractor import LLMExtractor
        client = MockLLMClient(response="[]")
        extractor = LLMExtractor(client)

        long_text = "hello world. " * 1000
        extractor.extract_facts(long_text)

        assert len(client.last_user_message) < 9000  # truncated

    def test_summarize_memories_returns_none_when_not_available(self):
        from plugins.memory.personal_assistant.llm_extractor import LLMExtractor
        client = MockLLMClient(available=False)
        extractor = LLMExtractor(client)

        result = extractor.summarize_memories([
            {"id": 1, "content_zh": "a", "content_en": "a"},
        ])
        assert result is None

    def test_summarize_memories_returns_none_for_single_memory(self):
        from plugins.memory.personal_assistant.llm_extractor import LLMExtractor
        client = MockLLMClient(available=True)
        extractor = LLMExtractor(client)

        result = extractor.summarize_memories([
            {"id": 1, "content_zh": "a", "content_en": "a"},
        ])
        assert result is None

    def test_summarize_memories_parses_valid_response(self):
        from plugins.memory.personal_assistant.llm_extractor import LLMExtractor
        response = json.dumps({
            "merged_content_zh": "用户喜欢咖啡和茶",
            "merged_content_en": "User likes coffee and tea",
            "original_ids": ["1", "2"],
            "is_duplicate": True,
            "confidence": 0.9,
        })
        client = MockLLMClient(response=response)
        extractor = LLMExtractor(client)

        result = extractor.summarize_memories([
            {"id": 1, "content_zh": "喜欢咖啡", "content_en": "likes coffee"},
            {"id": 2, "content_zh": "喜欢茶", "content_en": "likes tea"},
        ])
        assert result is not None
        assert result["merged_content_zh"] == "用户喜欢咖啡和茶"
        assert result["is_duplicate"] is True


class TestParseJSONResponse:
    """Tests for _parse_json_response helper."""

    def test_parses_plain_json_array(self):
        from plugins.memory.personal_assistant.llm_extractor import _parse_json_response
        result = _parse_json_response('[{"a": 1}]')
        assert result == [{"a": 1}]

    def test_parses_plain_json_object(self):
        from plugins.memory.personal_assistant.llm_extractor import _parse_json_response
        result = _parse_json_response('{"key": "value"}')
        assert result == {"key": "value"}

    def test_parses_markdown_json_block(self):
        from plugins.memory.personal_assistant.llm_extractor import _parse_json_response
        result = _parse_json_response('```json\n{"key": "value"}\n```')
        assert result == {"key": "value"}

    def test_parses_markdown_code_block(self):
        from plugins.memory.personal_assistant.llm_extractor import _parse_json_response
        result = _parse_json_response('```\n{"key": "value"}\n```')
        assert result == {"key": "value"}

    def test_extracts_json_from_mixed_text(self):
        from plugins.memory.personal_assistant.llm_extractor import _parse_json_response
        result = _parse_json_response(
            'Here is your output:\n\n{"key": "value"}\n\nHope this helps!'
        )
        assert result == {"key": "value"}

    def test_returns_none_for_empty_text(self):
        from plugins.memory.personal_assistant.llm_extractor import _parse_json_response
        assert _parse_json_response("") is None
        assert _parse_json_response(None) is None

    def test_returns_none_for_unparseable_text(self):
        from plugins.memory.personal_assistant.llm_extractor import _parse_json_response
        assert _parse_json_response("not json") is None


class TestExtractFactsWithLLM:
    """Tests for extract_facts_with_llm integration function."""

    def test_llm_success_produces_facts(self):
        from plugins.memory.personal_assistant.learning import extract_facts_with_llm

        response = json.dumps([
            {"content_zh": "用户喜欢咖啡", "category_code": "preference",
             "confidence": 0.9, "subject_kind": "general"},
        ])
        client = MockLLMClient(response=response)
        from plugins.memory.personal_assistant.llm_extractor import LLMExtractor
        extractor = LLMExtractor(client)

        facts = extract_facts_with_llm(
            "I like coffee", turn_number=1, locale="zh", llm_extractor=extractor,
        )

        assert len(facts) >= 1
        fact = facts[0]
        assert fact["tags"] == ["extracted", "llm"]
        assert fact["category"] == "preference"
        assert "咖啡" in fact["content"]["zh"]

    def test_falls_back_to_regex_when_llm_none(self):
        from plugins.memory.personal_assistant.learning import extract_facts_with_llm

        facts = extract_facts_with_llm(
            "I really like coffee", turn_number=1, llm_extractor=None,
        )

        # Should use regex extractor (which may or may not find facts)
        assert isinstance(facts, list)

    def test_falls_back_to_regex_when_llm_not_available(self):
        from plugins.memory.personal_assistant.learning import extract_facts_with_llm

        client = MockLLMClient(available=False)
        from plugins.memory.personal_assistant.llm_extractor import LLMExtractor
        extractor = LLMExtractor(client)

        facts = extract_facts_with_llm(
            "I really like coffee", turn_number=1, llm_extractor=extractor,
        )

        assert isinstance(facts, list)

    def test_falls_back_to_regex_when_llm_returns_empty(self):
        from plugins.memory.personal_assistant.learning import extract_facts_with_llm

        client = MockLLMClient(response="[]", available=True)
        from plugins.memory.personal_assistant.llm_extractor import LLMExtractor
        extractor = LLMExtractor(client)

        facts = extract_facts_with_llm(
            "I really like coffee", turn_number=1, llm_extractor=extractor,
        )

        assert isinstance(facts, list)

    def test_falls_back_to_regex_when_llm_raises(self):
        from plugins.memory.personal_assistant.learning import extract_facts_with_llm

        client = MagicMock()
        client.is_available.return_value = True
        client.chat.side_effect = RuntimeError("API error")
        from plugins.memory.personal_assistant.llm_extractor import LLMExtractor
        extractor = LLMExtractor(client)

        facts = extract_facts_with_llm(
            "I really like coffee", turn_number=1, llm_extractor=extractor,
        )

        assert isinstance(facts, list)
