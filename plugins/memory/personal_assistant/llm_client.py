"""LLM client abstraction for semantic memory extraction.

Supports:
- Anthropic-compatible APIs (Minimax, DeepSeek) via the anthropic SDK
- Ollama local models via HTTP chat API
"""

from __future__ import annotations

import json
import logging
import os
from abc import ABC, abstractmethod
from typing import Any

logger = logging.getLogger(__name__)

# Default provider configuration
DEFAULT_PROVIDERS: dict[str, dict[str, str]] = {
    "minimax": {
        "base_url": "https://api.minimaxi.com/anthropic",
        "model": "MiniMax-M2.7-highspeed",
        "api_key_env": "MINIMAX_API_KEY",
    },
    "deepseek": {
        "base_url": "https://api.deepseek.com/anthropic",
        "model": "deepseek-v4-flash",
        "api_key_env": "DEEPSEEK_API_KEY",
    },
    "ollama": {
        "base_url": "http://localhost:11434",
        "model": "qwen2.5:7b",
        "api_key_env": "",
    },
}


class LLMClient(ABC):
    """Abstract base for LLM clients."""

    @abstractmethod
    def chat(
        self,
        system_prompt: str,
        user_message: str,
        *,
        temperature: float = 0.3,
        max_tokens: int = 1024,
    ) -> str:
        """Send a chat request and return the response text."""

    @abstractmethod
    def is_available(self) -> bool:
        """Check if the client can make requests."""


class AnthropicCompatibleClient(LLMClient):
    """Client for Anthropic-compatible APIs (Minimax, DeepSeek)."""

    def __init__(
        self,
        base_url: str,
        model: str,
        api_key: str,
    ) -> None:
        self._base_url = base_url
        self._model = model
        self._api_key = api_key

    def is_available(self) -> bool:
        return bool(self._api_key and self._base_url)

    def chat(
        self,
        system_prompt: str,
        user_message: str,
        *,
        temperature: float = 0.3,
        max_tokens: int = 1024,
    ) -> str:
        if not self.is_available():
            raise RuntimeError("LLM client not configured (missing API key or base URL)")

        try:
            import anthropic
        except ImportError:
            raise RuntimeError(
                "anthropic SDK not installed. Run: pip install anthropic"
            )

        client = anthropic.Anthropic(
            base_url=self._base_url,
            api_key=self._api_key,
        )

        response = client.messages.create(
            model=self._model,
            max_tokens=max_tokens,
            temperature=temperature,
            system=system_prompt,
            messages=[{"role": "user", "content": user_message}],
        )

        content = response.content
        if isinstance(content, list):
            return "".join(
                block.text for block in content
                if hasattr(block, "text") and block.type == "text"
            )
        return str(content)


class OllamaClient(LLMClient):
    """Client for local Ollama models via HTTP chat API."""

    def __init__(self, base_url: str, model: str) -> None:
        self._base_url = base_url.rstrip("/")
        self._model = model

    def is_available(self) -> bool:
        try:
            import urllib.request
            req = urllib.request.Request(f"{self._base_url}/api/tags")
            with urllib.request.urlopen(req, timeout=2):
                return True
        except Exception as e:
            logger.debug("Ollama availability check failed: %s", e)
            return False

    def chat(
        self,
        system_prompt: str,
        user_message: str,
        *,
        temperature: float = 0.3,
        max_tokens: int = 1024,
    ) -> str:
        import urllib.request

        payload = json.dumps({
            "model": self._model,
            "messages": [
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": user_message},
            ],
            "stream": False,
            "options": {
                "temperature": temperature,
                "num_predict": max_tokens,
            },
        }).encode("utf-8")

        req = urllib.request.Request(
            f"{self._base_url}/api/chat",
            data=payload,
            headers={"Content-Type": "application/json"},
        )

        try:
            with urllib.request.urlopen(req, timeout=60) as resp:
                data = json.loads(resp.read().decode("utf-8"))
            return data.get("message", {}).get("content", "")
        except Exception as e:
            raise RuntimeError(f"Ollama request failed: {e}")


def create_llm_client(
    provider: str | None = None,
    *,
    api_key: str | None = None,
    base_url: str | None = None,
    model: str | None = None,
) -> LLMClient | None:
    """Create an LLM client from environment or explicit configuration.

    Provider resolution order:
    1. Explicit `provider` argument
    2. `LLM_PROVIDER` environment variable
    3. Returns None (no LLM configured)
    """
    provider = provider or os.environ.get("LLM_PROVIDER", "").strip().lower()
    if not provider or provider == "none":
        # Auto-detect: check for known API keys
        for candidate in ["minimax", "deepseek"]:
            cfg = DEFAULT_PROVIDERS.get(candidate, {})
            api_key_env = cfg.get("api_key_env", "")
            if api_key_env and os.environ.get(api_key_env):
                logger.info(
                    "Auto-detected LLM provider '%s' from %s environment variable",
                    candidate, api_key_env,
                )
                provider = candidate
                break

    if not provider or provider == "none":
        # Allow direct config without named provider
        if base_url and model and api_key:
            return AnthropicCompatibleClient(
                base_url=base_url, model=model, api_key=api_key,
            )
        return None

    if provider == "ollama":
        cfg = DEFAULT_PROVIDERS["ollama"]
        return OllamaClient(
            base_url=base_url or os.environ.get("LLM_BASE_URL", cfg["base_url"]),
            model=model or os.environ.get("LLM_MODEL", cfg["model"]),
        )

    if provider in DEFAULT_PROVIDERS:
        cfg = DEFAULT_PROVIDERS[provider]
        key = api_key or os.environ.get(cfg["api_key_env"], "")
        if not key:
            logger.warning(
                "LLM provider '%s' configured but no API key found in %s",
                provider, cfg["api_key_env"],
            )
            return None
        return AnthropicCompatibleClient(
            base_url=base_url or os.environ.get("LLM_BASE_URL", cfg["base_url"]),
            model=model or os.environ.get("LLM_MODEL", cfg["model"]),
            api_key=key,
        )

    # Custom provider: require explicit base_url and model
    if base_url and model:
        key = api_key or os.environ.get("LLM_API_KEY", "")
        return AnthropicCompatibleClient(
            base_url=base_url,
            model=model,
            api_key=key,
        )

    logger.warning("Unknown LLM provider '%s'", provider)
    return None
