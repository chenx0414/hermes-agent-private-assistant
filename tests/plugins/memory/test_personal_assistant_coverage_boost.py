"""Additional tests to boost coverage for core modules."""

from __future__ import annotations

import json
from unittest.mock import MagicMock, patch

import pytest


class TestLLMClientCoverage:
    """Additional coverage for llm_client module."""

    def test_create_client_with_direct_params(self):
        from plugins.memory.personal_assistant.llm_client import (
            AnthropicCompatibleClient,
            create_llm_client,
        )
        import os
        with patch.dict(os.environ, {}, clear=True):
            client = create_llm_client(
                base_url="https://custom.api/v1",
                model="test-model",
                api_key="test-key",
            )
            assert isinstance(client, AnthropicCompatibleClient)

    def test_anthropic_client_content_list_handling(self):
        from plugins.memory.personal_assistant.llm_client import AnthropicCompatibleClient

        mock_response = MagicMock()
        mock_response.content = "plain string"
        mock_client = MagicMock()
        mock_client.messages.create.return_value = mock_response

        with patch("anthropic.Anthropic", return_value=mock_client):
            client = AnthropicCompatibleClient("https://test", "model", "key")
            result = client.chat("sys", "msg")
            assert result == "plain string"

    def test_anthropic_client_non_text_blocks(self):
        from plugins.memory.personal_assistant.llm_client import AnthropicCompatibleClient

        mock_block = MagicMock()
        mock_block.type = "tool_use"
        mock_block.text = "should not appear"
        mock_response = MagicMock()
        mock_response.content = [mock_block]
        mock_client = MagicMock()
        mock_client.messages.create.return_value = mock_response

        with patch("anthropic.Anthropic", return_value=mock_client):
            client = AnthropicCompatibleClient("https://test", "model", "key")
            result = client.chat("sys", "msg")
            assert result == ""

    def test_create_client_unknown_provider(self):
        from plugins.memory.personal_assistant.llm_client import create_llm_client
        import os
        with patch.dict(os.environ, {"LLM_PROVIDER": "unknown_provider"}, clear=True):
            client = create_llm_client()
            assert client is None

    def test_create_client_with_explicit_provider(self):
        from plugins.memory.personal_assistant.llm_client import (
            AnthropicCompatibleClient,
            create_llm_client,
        )
        import os
        with patch.dict(os.environ, {}, clear=True):
            client = create_llm_client(
                provider="deepseek",
                api_key="test-key",
            )
            assert isinstance(client, AnthropicCompatibleClient)
            assert "deepseek" in client._base_url

    def test_ollama_chat_error_handling(self):
        from plugins.memory.personal_assistant.llm_client import OllamaClient
        import urllib.request

        client = OllamaClient("http://localhost:11434", "test-model")
        with patch.object(urllib.request, "urlopen", side_effect=OSError("connection refused")):
            with pytest.raises(RuntimeError, match="Ollama request failed"):
                client.chat("sys", "msg")


class TestLLMExtractorCoverage:
    """Additional coverage for llm_extractor module."""

    def test_summarize_handles_client_error(self):
        from plugins.memory.personal_assistant.llm_extractor import LLMExtractor
        client = MagicMock()
        client.is_available.return_value = True
        client.chat.side_effect = RuntimeError("API error")

        extractor = LLMExtractor(client)
        result = extractor.summarize_memories([
            {"id": 1, "content_zh": "a", "content_en": "a"},
            {"id": 2, "content_zh": "b", "content_en": "b"},
        ])
        assert result is None

    def test_extract_facts_handles_empty_list_response(self):
        from plugins.memory.personal_assistant.llm_extractor import LLMExtractor
        client = MagicMock()
        client.is_available.return_value = True
        client.chat.return_value = "[]"

        extractor = LLMExtractor(client)
        facts = extractor.extract_facts("test")
        assert facts == []

    def test_extract_facts_handles_object_response(self):
        from plugins.memory.personal_assistant.llm_extractor import LLMExtractor
        client = MagicMock()
        client.is_available.return_value = True
        client.chat.return_value = '{"key": "value"}'

        extractor = LLMExtractor(client)
        facts = extractor.extract_facts("test")
        assert facts == []

    def test_normalize_handles_missing_fields(self):
        from plugins.memory.personal_assistant.llm_extractor import _normalize_fact
        fact = _normalize_fact({
            "content_zh": "test",
        })
        assert fact is not None
        assert fact["content_zh"] == "test"
        assert fact["category_code"] == "personal_basic"
        assert fact["confidence"] == 0.5

    def test_normalize_handles_invalid_confidence(self):
        from plugins.memory.personal_assistant.llm_extractor import _normalize_fact
        fact = _normalize_fact({
            "content_zh": "test",
            "confidence": "not_a_number",
        })
        assert fact["confidence"] == 0.5

    def test_normalize_handles_unknown_subject_kind(self):
        from plugins.memory.personal_assistant.llm_extractor import _normalize_fact
        fact = _normalize_fact({
            "content_en": "test",
            "subject_kind": "organization",
        })
        assert fact["subject_kind"] == "general"

    def test_parse_json_handles_no_match(self):
        from plugins.memory.personal_assistant.llm_extractor import _parse_json_response
        assert _parse_json_response("Just some text without any JSON") is None

    def test_parse_json_handles_malformed_near_json(self):
        from plugins.memory.personal_assistant.llm_extractor import _parse_json_response
        result = _parse_json_response('[{"content_zh": "test"')
        assert result is None


class TestHybridRetrieverCoverage:
    """Additional coverage for hybrid_retriever module."""

    def test_search_handles_no_results_from_any_path(self, temp_provider_no_data):
        from plugins.memory.personal_assistant.hybrid_retriever import HybridRetriever
        hr = HybridRetriever(temp_provider_no_data)
        results = hr.search("nonexistent_query_xyz", locale="zh")
        assert results == []

    def test_rrf_with_different_id_keys(self):
        from plugins.memory.personal_assistant.hybrid_retriever import reciprocal_rank_fusion

        set1 = [{"id": "a", "val": 1}]
        set2 = [{"other_id": "b", "val": 2}]

        fused = reciprocal_rank_fusion([set1, set2], id_key="id")
        assert len(fused) == 1

    def test_fts_search_error_handling(self, temp_provider_no_data):
        from plugins.memory.personal_assistant.hybrid_retriever import HybridRetriever
        hr = HybridRetriever(temp_provider_no_data)
        results = hr._search_fts("test")
        assert results == []

    def test_semantic_search_unavailable(self, temp_provider_no_data):
        from plugins.memory.personal_assistant.hybrid_retriever import HybridRetriever
        hr = HybridRetriever(temp_provider_no_data)
        results = hr._search_semantic("test")
        assert results == []


@pytest.fixture
def temp_provider_no_data():
    import tempfile
    from pathlib import Path
    tmpdir = tempfile.mkdtemp()
    hermes_home = Path(tmpdir)
    storage_path = str(hermes_home / "plugins" / "personal_assistant" / "profile.db")

    from plugins.memory.personal_assistant.provider import PersonalAssistantProvider
    prov = PersonalAssistantProvider(storage_path=storage_path)
    prov.initialize(session_id="test-coverage", hermes_home=str(hermes_home), locale="zh")
    yield prov
    try:
        prov._conn.close()
    except Exception:
        pass
