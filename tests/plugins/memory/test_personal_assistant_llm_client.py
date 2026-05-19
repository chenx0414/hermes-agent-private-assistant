"""TDD Tests for LLM client abstraction."""

from __future__ import annotations

import json
import os
from unittest.mock import MagicMock, patch

import pytest


class TestCreateLLMClient:
    """Tests for create_llm_client factory function."""

    def test_returns_none_when_no_provider_configured(self):
        from plugins.memory.personal_assistant.llm_client import create_llm_client
        with patch.dict(os.environ, {}, clear=True):
            client = create_llm_client()
            assert client is None

    def test_returns_none_when_provider_is_none(self):
        from plugins.memory.personal_assistant.llm_client import create_llm_client
        with patch.dict(os.environ, {"LLM_PROVIDER": "none"}, clear=True):
            client = create_llm_client()
            assert client is None

    def test_returns_ollama_client(self):
        from plugins.memory.personal_assistant.llm_client import (
            OllamaClient,
            create_llm_client,
        )
        with patch.dict(os.environ, {"LLM_PROVIDER": "ollama"}, clear=True):
            client = create_llm_client()
            assert isinstance(client, OllamaClient)

    def test_returns_none_when_anthropic_provider_no_key(self):
        from plugins.memory.personal_assistant.llm_client import create_llm_client
        with patch.dict(os.environ, {"LLM_PROVIDER": "minimax"}, clear=True):
            client = create_llm_client()
            assert client is None

    def test_returns_anthropic_client_when_key_set(self):
        from plugins.memory.personal_assistant.llm_client import (
            AnthropicCompatibleClient,
            create_llm_client,
        )
        with patch.dict(os.environ, {
            "LLM_PROVIDER": "minimax",
            "MINIMAX_API_KEY": "test-key",
        }, clear=True):
            client = create_llm_client()
            assert isinstance(client, AnthropicCompatibleClient)

    def test_custom_provider_requires_base_url_and_model(self):
        from plugins.memory.personal_assistant.llm_client import (
            AnthropicCompatibleClient,
            create_llm_client,
        )
        client = create_llm_client(
            base_url="https://custom.api/v1",
            model="custom-model",
            api_key="test-key",
        )
        assert isinstance(client, AnthropicCompatibleClient)
        assert client._base_url == "https://custom.api/v1"
        assert client._model == "custom-model"

    def test_explicit_provider_overrides_env(self):
        from plugins.memory.personal_assistant.llm_client import (
            AnthropicCompatibleClient,
            create_llm_client,
        )
        with patch.dict(os.environ, {"LLM_PROVIDER": "ollama"}, clear=True):
            client = create_llm_client(
                provider="deepseek",
                api_key="test-key",
            )
            assert isinstance(client, AnthropicCompatibleClient)


class TestAnthropicCompatibleClient:
    """Tests for AnthropicCompatibleClient."""

    def test_is_available_true_with_key(self):
        from plugins.memory.personal_assistant.llm_client import AnthropicCompatibleClient
        client = AnthropicCompatibleClient(
            base_url="https://test.api/v1",
            model="test-model",
            api_key="test-key",
        )
        assert client.is_available() is True

    def test_is_available_false_without_key(self):
        from plugins.memory.personal_assistant.llm_client import AnthropicCompatibleClient
        client = AnthropicCompatibleClient(
            base_url="https://test.api/v1",
            model="test-model",
            api_key="",
        )
        assert client.is_available() is False

    def test_chat_calls_anthropic_sdk(self):
        from plugins.memory.personal_assistant.llm_client import AnthropicCompatibleClient

        mock_response = MagicMock()
        mock_response.content = [MagicMock(type="text", text="test response")]
        mock_client = MagicMock()
        mock_client.messages.create.return_value = mock_response

        with patch("anthropic.Anthropic", return_value=mock_client):
            client = AnthropicCompatibleClient(
                base_url="https://test.api/v1",
                model="test-model",
                api_key="test-key",
            )
            result = client.chat("system", "user message")

        assert result == "test response"
        mock_client.messages.create.assert_called_once()
        call_kwargs = mock_client.messages.create.call_args.kwargs
        assert call_kwargs["model"] == "test-model"
        assert call_kwargs["system"] == "system"
        assert call_kwargs["messages"] == [{"role": "user", "content": "user message"}]

    def test_chat_raises_when_not_available(self):
        from plugins.memory.personal_assistant.llm_client import AnthropicCompatibleClient
        client = AnthropicCompatibleClient(
            base_url="https://test.api/v1",
            model="test-model",
            api_key="",
        )
        with pytest.raises(RuntimeError, match="not configured"):
            client.chat("system", "user")


class TestOllamaClient:
    """Tests for OllamaClient."""

    def test_is_available_true_when_ollama_running(self):
        from plugins.memory.personal_assistant.llm_client import OllamaClient
        client = OllamaClient("http://localhost:11434", "test-model")

        mock_response = MagicMock()
        mock_response.read.return_value = b'{"models": []}'
        mock_response.__enter__ = MagicMock(return_value=mock_response)
        mock_response.__exit__ = MagicMock(return_value=False)

        import urllib.request
        with patch.object(urllib.request, "urlopen", return_value=mock_response):
            assert client.is_available() is True

    def test_is_available_false_when_ollama_down(self):
        from plugins.memory.personal_assistant.llm_client import OllamaClient
        client = OllamaClient("http://localhost:11434", "test-model")

        import urllib.request
        with patch.object(urllib.request, "urlopen", side_effect=OSError):
            assert client.is_available() is False

    def test_chat_parses_ollama_response(self):
        from plugins.memory.personal_assistant.llm_client import OllamaClient
        client = OllamaClient("http://localhost:11434", "test-model")

        mock_response = MagicMock()
        mock_response.read.return_value = json.dumps({
            "message": {"content": "ollama response"}
        }).encode()
        mock_response.__enter__ = MagicMock(return_value=mock_response)
        mock_response.__exit__ = MagicMock(return_value=False)

        import urllib.request
        with patch.object(urllib.request, "urlopen", return_value=mock_response):
            result = client.chat("system", "user")
            assert result == "ollama response"
