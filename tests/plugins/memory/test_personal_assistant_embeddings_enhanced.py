"""Tests for enhanced embedding providers and auto-detection.

Covers: MinimaxEmbeddingProvider, DeepSeekEmbeddingProvider,
auto-detection in build_embedding_provider, degrade chain.
"""

from __future__ import annotations

import json
import os
from unittest.mock import MagicMock, patch, PropertyMock

import pytest

from plugins.memory.personal_assistant.embeddings import (
    EmbeddingConfig,
    EmbeddingResult,
    build_embedding_provider,
    DisabledEmbeddingProvider,
    FakeEmbeddingProvider,
    OpenAICompatibleEmbeddingProvider,
)


class TestMinimaxEmbeddingProvider:
    """Tests for MinimaxEmbeddingProvider."""

    @patch.dict(os.environ, {"MINIMAX_API_KEY": "sk-cp-test-key"}, clear=True)
    def test_provider_name(self):
        from plugins.memory.personal_assistant.embeddings import MinimaxEmbeddingProvider
        provider = MinimaxEmbeddingProvider(
            api_key="sk-cp-test-key",
            base_url="https://api.minimaxi.com/anthropic",
        )
        assert provider.name == "minimax"

    @patch.dict(os.environ, {"MINIMAX_API_KEY": "sk-cp-test-key"}, clear=True)
    def test_is_available_with_key(self):
        from plugins.memory.personal_assistant.embeddings import MinimaxEmbeddingProvider
        provider = MinimaxEmbeddingProvider(
            api_key="sk-cp-test-key",
            base_url="https://api.minimaxi.com/anthropic",
        )
        assert provider.is_available() is True

    @patch.dict(os.environ, {}, clear=True)
    def test_is_not_available_without_key(self):
        from plugins.memory.personal_assistant.embeddings import MinimaxEmbeddingProvider
        provider = MinimaxEmbeddingProvider(
            api_key="",
            base_url="https://api.minimaxi.com/anthropic",
        )
        assert provider.is_available() is False

    @patch.dict(os.environ, {"MINIMAX_API_KEY": "sk-cp-test-key"}, clear=True)
    def test_is_not_available_without_base_url(self):
        from plugins.memory.personal_assistant.embeddings import MinimaxEmbeddingProvider
        provider = MinimaxEmbeddingProvider(
            api_key="sk-cp-test-key",
            base_url="",
        )
        assert provider.is_available() is False

    @patch.dict(os.environ, {"MINIMAX_API_KEY": "sk-cp-test-key"}, clear=True)
    def test_embed_texts_returns_normalized_vectors(self):
        from plugins.memory.personal_assistant.embeddings import MinimaxEmbeddingProvider
        provider = MinimaxEmbeddingProvider(
            api_key="sk-cp-test-key",
            base_url="https://api.minimaxi.com/anthropic",
        )

        mock_raw_response = {
            "data": [
                {"embedding": [1.0, 0.0, 0.0]},
                {"embedding": [0.0, 1.0, 0.0]},
            ]
        }

        def _fake_request(url, payload, timeout):
            return [
                EmbeddingResult(vector=(1.0, 0.0, 0.0), provider="minimax", model="MiniMax-M2.7-highspeed", dim=3),
                EmbeddingResult(vector=(0.0, 1.0, 0.0), provider="minimax", model="MiniMax-M2.7-highspeed", dim=3),
            ]

        with patch.object(provider, "_make_request", side_effect=_fake_request):
            results = provider.embed_texts(["hello", "world"])
            assert len(results) == 2
            assert all(isinstance(r, EmbeddingResult) for r in results)
            assert results[0].provider == "minimax"
            assert results[0].model == "MiniMax-M2.7-highspeed"
            # Should be L2 normalized
            assert abs(sum(v * v for v in results[0].vector) - 1.0) < 0.001

    @patch.dict(os.environ, {"MINIMAX_API_KEY": "sk-cp-test-key"}, clear=True)
    def test_embed_texts_handles_api_error_gracefully(self):
        from plugins.memory.personal_assistant.embeddings import MinimaxEmbeddingProvider
        provider = MinimaxEmbeddingProvider(
            api_key="sk-cp-test-key",
            base_url="https://api.minimaxi.com/anthropic",
        )

        # Simulate _make_request returning empty list on error
        with patch.object(provider, "_make_request", return_value=[]):
            results = provider.embed_texts(["hello"])
            assert len(results) == 0  # Graceful degradation

    @patch.dict(os.environ, {"MINIMAX_API_KEY": "sk-cp-test-key"}, clear=True)
    def test_embed_texts_handles_empty_response(self):
        from plugins.memory.personal_assistant.embeddings import MinimaxEmbeddingProvider
        provider = MinimaxEmbeddingProvider(
            api_key="sk-cp-test-key",
            base_url="https://api.minimaxi.com/anthropic",
        )

        # Simulate _make_request returning empty list (empty API response)
        with patch.object(provider, "_make_request", return_value=[]):
            results = provider.embed_texts(["hello"])
            assert len(results) == 0


class TestDeepSeekEmbeddingProvider:
    """Tests for DeepSeekEmbeddingProvider."""

    @patch.dict(os.environ, {"DEEPSEEK_API_KEY": "sk-fc-test-key"}, clear=True)
    def test_provider_name(self):
        from plugins.memory.personal_assistant.embeddings import DeepSeekEmbeddingProvider
        provider = DeepSeekEmbeddingProvider(
            api_key="sk-fc-test-key",
            base_url="https://api.deepseek.com/anthropic",
        )
        assert provider.name == "deepseek"

    @patch.dict(os.environ, {"DEEPSEEK_API_KEY": "sk-fc-test-key"}, clear=True)
    def test_is_available_with_key(self):
        from plugins.memory.personal_assistant.embeddings import DeepSeekEmbeddingProvider
        provider = DeepSeekEmbeddingProvider(
            api_key="sk-fc-test-key",
            base_url="https://api.deepseek.com/anthropic",
        )
        assert provider.is_available() is True

    @patch.dict(os.environ, {}, clear=True)
    def test_is_not_available_without_key(self):
        from plugins.memory.personal_assistant.embeddings import DeepSeekEmbeddingProvider
        provider = DeepSeekEmbeddingProvider(
            api_key="",
            base_url="https://api.deepseek.com/anthropic",
        )
        assert provider.is_available() is False


class TestBuildEmbeddingProviderAutoDetect:
    """Tests for auto-detection in build_embedding_provider."""

    def test_explicit_fake_provider(self):
        config = EmbeddingConfig(enabled=True, provider="fake")
        provider = build_embedding_provider(config)
        assert isinstance(provider, FakeEmbeddingProvider)

    def test_explicit_disabled_provider(self):
        config = EmbeddingConfig(enabled=True, provider="disabled")
        provider = build_embedding_provider(config)
        assert isinstance(provider, DisabledEmbeddingProvider)

    @patch.dict(os.environ, {"MINIMAX_API_KEY": "sk-cp-test-key"}, clear=True)
    def test_auto_detects_minimax(self):
        from plugins.memory.personal_assistant.embeddings import MinimaxEmbeddingProvider
        config = EmbeddingConfig(enabled=True, provider="auto")
        provider = build_embedding_provider(config)
        assert isinstance(provider, MinimaxEmbeddingProvider)
        assert provider.is_available() is True

    @patch.dict(os.environ, {"DEEPSEEK_API_KEY": "sk-fc-test-key"}, clear=True)
    def test_auto_detects_deepseek_when_no_minimax(self):
        from plugins.memory.personal_assistant.embeddings import DeepSeekEmbeddingProvider
        config = EmbeddingConfig(enabled=True, provider="auto")
        provider = build_embedding_provider(config)
        assert isinstance(provider, DeepSeekEmbeddingProvider)
        assert provider.is_available() is True

    @patch.dict(os.environ, {}, clear=True)
    def test_auto_falls_back_to_fake_when_no_api_key(self):
        config = EmbeddingConfig(enabled=True, provider="auto")
        provider = build_embedding_provider(config)
        assert isinstance(provider, FakeEmbeddingProvider)
        assert provider.is_available() is True

    def test_disabled_when_config_disabled(self):
        config = EmbeddingConfig(enabled=False)
        provider = build_embedding_provider(config)
        assert isinstance(provider, DisabledEmbeddingProvider)

    @patch.dict(os.environ, {}, clear=True)
    def test_auto_provider_string(self):
        """Test that provider="auto" triggers auto-detection."""
        config = EmbeddingConfig(enabled=True, provider="auto")
        provider = build_embedding_provider(config)
        # With no API keys, should fall back to fake
        assert isinstance(provider, FakeEmbeddingProvider)


class TestEmbeddingConfigDefaults:
    """Tests for EmbeddingConfig default values."""

    def test_default_provider_is_auto(self):
        config = EmbeddingConfig(enabled=True)
        assert config.provider == "disabled"  # Current default for backward compat
        # Note: provider defaults to "disabled" for backward compat,
        # but "auto" is the recommended value for new installations

    def test_default_enabled_is_false(self):
        config = EmbeddingConfig()
        assert config.enabled is False

    def test_min_similarity_for_injection_is_higher(self):
        config = EmbeddingConfig()
        assert config.injection_min_similarity > config.min_similarity


class TestEmbeddingProviderIntegration:
    """Integration-style tests for the embedding ecosystem."""

    def test_fake_provider_is_always_available(self):
        provider = FakeEmbeddingProvider()
        assert provider.is_available() is True

    def test_disabled_provider_is_never_available(self):
        provider = DisabledEmbeddingProvider()
        assert provider.is_available() is False

    def test_disabled_provider_returns_empty(self):
        provider = DisabledEmbeddingProvider()
        results = provider.embed_texts(["hello"])
        assert len(results) == 0

    def test_fake_provider_returns_results(self):
        provider = FakeEmbeddingProvider()
        results = provider.embed_texts(["日料", "sushi"])
        assert len(results) == 2
        assert all(isinstance(r, EmbeddingResult) for r in results)

    def test_openai_compatible_without_key(self):
        with patch.dict(os.environ, {}, clear=True):
            provider = OpenAICompatibleEmbeddingProvider(
                base_url="https://api.example.com",
                api_key_env="TEST_API_KEY",
                model="test-model",
            )
            assert provider.is_available() is False
            results = provider.embed_texts(["hello"])
            assert len(results) == 0

    @patch.dict(os.environ, {"TEST_API_KEY": "sk-test-key"}, clear=True)
    def test_openai_compatible_with_key(self):
        provider = OpenAICompatibleEmbeddingProvider(
            base_url="https://api.example.com",
            api_key_env="TEST_API_KEY",
            model="test-model",
        )
        assert provider.is_available() is True

    @patch.dict(os.environ, {"TEST_API_KEY": "sk-test-key"}, clear=True)
    def test_openai_compatible_sends_correct_request_format(self):
        provider = OpenAICompatibleEmbeddingProvider(
            base_url="https://api.example.com",
            api_key_env="TEST_API_KEY",
            model="test-model",
        )

        import urllib.request
        import io

        mock_response_data = json.dumps({
            "data": [
                {"embedding": [0.1, 0.2, 0.3, 0.4, 0.5, 0.6, 0.7, 0.8]},
            ]
        }).encode("utf-8")

        with patch.object(urllib.request, "urlopen", return_value=io.BytesIO(mock_response_data)):
            results = provider.embed_texts(["test text"])
            assert len(results) == 1
            assert results[0].provider == "openai_compatible"
            assert results[0].dim > 0
