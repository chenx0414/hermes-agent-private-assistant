"""Embedding provider abstraction for semantic memory recall.

Per spec: Section 7 - Embedding abstraction
"""

from __future__ import annotations

import hashlib
import json
import math
import struct
from dataclasses import dataclass
from functools import lru_cache
from typing import Callable, Protocol, runtime_checkable


@dataclass(frozen=True)
class EmbeddingConfig:
    """Configuration for embedding provider.

    Per spec Section 7.2
    """

    enabled: bool = False
    provider: str = "disabled"
    model: str = ""
    base_url: str = ""
    api_key_env: str = ""
    dim: int | None = None
    batch_size: int = 16
    timeout_seconds: float = 5.0
    prefetch_timeout_seconds: float = 1.5
    max_scan: int = 1000
    min_similarity: float = 0.35
    injection_min_similarity: float = 0.48
    include_private: bool = False
    sync_on_write: bool = True
    rebuild_on_startup: bool = False


@dataclass(frozen=True)
class EmbeddingResult:
    """Result from embedding provider.

    Per spec Section 7.2
    """

    vector: tuple[float, ...]
    provider: str
    model: str
    dim: int


@runtime_checkable
class EmbeddingProvider(Protocol):
    """Protocol for embedding providers.

    Per spec Section 7.1
    """

    @property
    def name(self) -> str:
        """Provider name identifier."""
        ...

    @property
    def model(self) -> str:
        """Embedding model name."""
        ...

    def is_available(self) -> bool:
        """Check if provider is available for embedding requests."""
        ...

    def embed_texts(
        self, texts: list[str], *, timeout_seconds: float | None = None
    ) -> list[EmbeddingResult]:
        """Embed a batch of texts into vectors.

        Args:
            texts: List of text strings to embed
            timeout_seconds: Optional timeout for the request

        Returns:
            List of EmbeddingResult, one per input text
        """
        ...


# =============================================================================
# Vector Serialization (Per spec Section 7.5 - float32_l2 format)
# =============================================================================


def serialize_float32_l2(vector: list[float] | tuple[float, ...]) -> bytes:
    """Serialize a vector to little-endian float32 BLOB.

    Per spec Section 7.5: L2 normalize then pack as struct.pack("<{dim}f", *vector)

    Args:
        vector: List or tuple of floats

    Returns:
        Bytes in little-endian float32 format
    """
    normalized = l2_normalize(vector)
    dim = len(normalized)
    return struct.pack(f"<{dim}f", *normalized)


def deserialize_float32_l2(data: bytes) -> tuple[float, ...]:
    """Deserialize little-endian float32 BLOB to vector tuple.

    Args:
        data: Bytes in little-endian float32 format

    Returns:
        Tuple of floats
    """
    dim = len(data) // 4
    return struct.unpack(f"<{dim}f", data)


def l2_normalize(vector: list[float] | tuple[float, ...]) -> tuple[float, ...]:
    """L2 normalize a vector.

    Per spec Section 7.5: cosine similarity = dot product for L2-normalized vectors

    Args:
        vector: List or tuple of floats

    Returns:
        L2-normalized tuple
    """
    values = [float(value) for value in vector]
    norm = math.sqrt(sum(value * value for value in values))
    if norm < 1e-10:
        # Avoid division by zero - return zero vector
        return tuple(0.0 for _ in values)
    return tuple(value / norm for value in values)


def cosine_similarity(vec1: tuple[float, ...], vec2: tuple[float, ...]) -> float:
    """Compute cosine similarity between two L2-normalized vectors.

    Per spec Section 7.5: for L2-normalized vectors, cosine similarity = dot product

    Args:
        vec1: First normalized vector
        vec2: Second normalized vector

    Returns:
        Cosine similarity (between -1 and 1, should be ~1 for similar vectors)
    """
    if len(vec1) != len(vec2):
        raise ValueError(f"Vector dimensions must match: {len(vec1)} vs {len(vec2)}")
    # Dot product of L2-normalized vectors = cosine similarity
    return sum(a * b for a, b in zip(vec1, vec2))


def compute_document_hash(
    text: str,
    provider: str,
    model: str,
    dim: int | None = None,
) -> str:
    """Compute deterministic hash for embedding document.

    Per spec Section 8.3: hash includes text, provider, model, dim

    Args:
        text: The embedding document text
        provider: Provider name
        model: Model name
        dim: Optional dimension

    Returns:
        SHA256 hex digest
    """
    data = {
        "text": text,
        "provider": provider,
        "model": model,
        "dim": dim,
    }
    return hashlib.sha256(
        json.dumps(data, ensure_ascii=False, sort_keys=True).encode("utf-8")
    ).hexdigest()


# =============================================================================
# Disabled Provider (Per spec Section 7.3)
# =============================================================================


class DisabledEmbeddingProvider:
    """Disabled embedding provider - returns no embeddings.

    Per spec Section 7.3: Used when semantic is disabled or config incomplete.

    Behavior:
        - is_available() -> False
        - embed_texts() -> []
    """

    name: str = "disabled"
    model: str = ""

    def is_available(self) -> bool:
        return False

    def embed_texts(
        self, texts: list[str], *, timeout_seconds: float | None = None
    ) -> list[EmbeddingResult]:
        return []


# =============================================================================
# Fake Provider (Per spec Section 7.3)
# =============================================================================


class FakeEmbeddingProvider:
    """Fake embedding provider for deterministic testing.

    Per spec Section 7.3: Only for testing use.

    Requirements:
        1. Deterministic
        2. No network access
        3. Text keyword mapping to fixed vectors
    """

    name: str = "fake"
    model: str = "fake-model"

    # Semantic keyword mappings for testing
    # Maps keywords to a common vector representation
    _KEYWORD_VECTORS: dict[str, list[float]] = {}

    def __init__(self) -> None:
        self._vectors: dict[str, tuple[float, ...]] = {}
        self._build_keyword_vectors()

    def _build_keyword_vectors(self) -> None:
        """Build fixed vectors for semantic keywords."""
        # Create orthogonal base vectors for different semantic concepts
        self._base_food = self._make_vector([1.0, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0])
        self._base_project = self._make_vector([0.0, 1.0, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0])
        self._base_career = self._make_vector([0.0, 0.0, 1.0, 0.0, 0.0, 0.0, 0.0, 0.0])
        self._base_person = self._make_vector([0.0, 0.0, 0.0, 1.0, 0.0, 0.0, 0.0, 0.0])
        self._base_default = self._make_vector([0.0, 0.0, 0.0, 0.0, 1.0, 0.0, 0.0, 0.0])

        # Map keywords to base vectors
        self._KEYWORD_VECTORS = {
            # Food related
            "日料": self._base_food,
            "sushi": self._base_food,
            "food": self._base_food,
            "吃饭": self._base_food,
            "eat": self._base_food,
            "meal": self._base_food,
            "火锅": self._base_food,
            "hotpot": self._base_food,
            "coffee": self._base_food,
            # Project related
            "backend": self._base_project,
            "project": self._base_project,
            "working": self._base_project,
            "memory": self._base_project,
            "system": self._base_project,
            # Career related
            "career": self._base_career,
            "job": self._base_career,
            "职业方向": self._base_career,
            "工作": self._base_career,
            # Person related
            "emma": self._base_person,
            "bob": self._base_person,
            "colleague": self._base_person,
            "同事": self._base_person,
        }

    def _make_vector(self, components: list[float]) -> list[float]:
        """Make an L2-normalized vector."""
        norm = math.sqrt(sum(value * value for value in components))
        if norm < 1e-10:
            return components
        return [value / norm for value in components]

    def _get_vector_for_text(self, text: str) -> tuple[float, ...]:
        """Get deterministic vector for text based on keyword matching."""
        text_lower = text.lower()

        # Check for keyword matches
        for keyword, base_vec in self._KEYWORD_VECTORS.items():
            if keyword.lower() in text_lower:
                return tuple(base_vec)

        # Default vector with small random-like component based on text hash
        base = self._base_default
        text_hash = hashlib.md5(text.encode()).digest()
        # Add small variation based on text hash
        variation = [
            (b - 128) / 128 * 0.1 for b in text_hash[:8]
        ]
        combined = [base[i] + variation[i] for i in range(len(base))]
        # Renormalize
        norm = math.sqrt(sum(value * value for value in combined))
        if norm < 1e-10:
            return tuple(base)
        return tuple(value / norm for value in combined)

    def is_available(self) -> bool:
        return True

    def embed_texts(
        self, texts: list[str], *, timeout_seconds: float | None = None
    ) -> list[EmbeddingResult]:
        """Embed texts using keyword-based fake vectors."""
        results = []
        for text in texts:
            vector = self._get_vector_for_text(text)
            results.append(
                EmbeddingResult(
                    vector=vector,
                    provider=self.name,
                    model=self.model,
                    dim=len(vector),
                )
            )
        return results


# =============================================================================
# OpenAI Compatible Provider (Per spec Section 7.3)
# =============================================================================


class OpenAICompatibleEmbeddingProvider:
    """OpenAI-compatible embedding provider.

    Per spec Section 7.3: Minimal implementation for MVP.

    Requirements:
        1. Don't hardcode API key
        2. Read from env var
        3. Graceful degradation when unavailable
        4. Request failure doesn't affect memory writes
        5. Don't log full embedding input or API key
    """

    name: str = "openai_compatible"
    model: str = ""

    def __init__(
        self,
        base_url: str,
        api_key_env: str,
        model: str,
        dim: int | None = None,
        timeout_seconds: float = 5.0,
    ) -> None:
        self.base_url = base_url.rstrip("/")
        self.api_key_env = api_key_env
        self.model = model
        self.dim = dim
        self.timeout_seconds = timeout_seconds
        self._client: object | None = None

    def is_available(self) -> bool:
        """Check if provider is available.

        Checks:
        1. base_url is configured
        2. API key env var exists
        3. Can make a connection (lazy)
        """
        if not self.base_url:
            return False
        if not self.api_key_env:
            return False
        import os
        api_key = os.environ.get(self.api_key_env)
        if not api_key:
            return False
        return True

    def embed_texts(
        self, texts: list[str], *, timeout_seconds: float | None = None
    ) -> list[EmbeddingResult]:
        """Embed texts via OpenAI-compatible API.

        Per spec Section 7.3: POST {base_url}/embeddings
        """
        import os
        import urllib.request
        import urllib.error
        import json

        api_key = os.environ.get(self.api_key_env)
        if not api_key:
            return []

        timeout = timeout_seconds or self.timeout_seconds
        url = f"{self.base_url}/embeddings"

        payload = {
            "model": self.model,
            "input": texts,
        }

        headers = {
            "Authorization": f"Bearer {api_key}",
            "Content-Type": "application/json",
        }

        try:
            req = urllib.request.Request(
                url,
                data=json.dumps(payload).encode("utf-8"),
                headers=headers,
                method="POST",
            )
            with urllib.request.urlopen(req, timeout=timeout) as response:
                result_data = json.loads(response.read().decode("utf-8"))

            results = []
            for item in result_data.get("data", []):
                embedding = item.get("embedding", [])
                if embedding:
                    # L2 normalize
                    normalized = l2_normalize(embedding)
                    results.append(
                        EmbeddingResult(
                            vector=normalized,
                            provider=self.name,
                            model=self.model,
                            dim=len(normalized),
                        )
                    )
                else:
                    results.append(
                        EmbeddingResult(
                            vector=(),
                            provider=self.name,
                            model=self.model,
                            dim=0,
                        )
                    )
            return results

        except (
            urllib.error.URLError,
            urllib.error.HTTPError,
            TimeoutError,
            json.JSONDecodeError,
        ):
            return []


# =============================================================================
# Minimax Embedding Provider (NEW — Phase 2)
# =============================================================================


class MinimaxEmbeddingProvider:
    """Minimax embedding provider using the /embeddings endpoint.

    Reuses the same API key and base URL as the LLM client.
    Endpoint: {base_url}/embeddings
    Auth: Bearer token from MINIMAX_API_KEY
    Model: MiniMax-M2.7-highspeed
    """

    name: str = "minimax"
    model: str = "MiniMax-M2.7-highspeed"

    def __init__(
        self,
        api_key: str,
        base_url: str = "https://api.minimaxi.com/anthropic",
        timeout_seconds: float = 5.0,
    ) -> None:
        self._api_key = api_key
        self._base_url = base_url.rstrip("/")
        self.timeout_seconds = timeout_seconds

    def is_available(self) -> bool:
        return bool(self._api_key and self._base_url)

    def embed_texts(
        self, texts: list[str], *, timeout_seconds: float | None = None
    ) -> list[EmbeddingResult]:
        if not self.is_available():
            return []

        timeout = timeout_seconds or self.timeout_seconds
        url = f"{self._base_url}/embeddings"

        payload = {
            "model": self.model,
            "input": texts,
        }

        return self._make_request(url, payload, timeout)

    def _make_request(
        self, url: str, payload: dict, timeout: float
    ) -> list[EmbeddingResult]:
        import urllib.request
        import urllib.error
        import json as json_module

        headers = {
            "Authorization": f"Bearer {self._api_key}",
            "Content-Type": "application/json",
        }

        try:
            req = urllib.request.Request(
                url,
                data=json_module.dumps(payload).encode("utf-8"),
                headers=headers,
                method="POST",
            )
            with urllib.request.urlopen(req, timeout=timeout) as response:
                result_data = json_module.loads(response.read().decode("utf-8"))

            results = []
            for item in result_data.get("data", []):
                embedding = item.get("embedding", [])
                if embedding:
                    normalized = l2_normalize(embedding)
                    results.append(
                        EmbeddingResult(
                            vector=normalized,
                            provider=self.name,
                            model=self.model,
                            dim=len(normalized),
                        )
                    )
                else:
                    results.append(
                        EmbeddingResult(
                            vector=(),
                            provider=self.name,
                            model=self.model,
                            dim=0,
                        )
                    )
            return results

        except (
            urllib.error.URLError,
            urllib.error.HTTPError,
            TimeoutError,
            json_module.JSONDecodeError,
            Exception,
        ):
            return []


# =============================================================================
# DeepSeek Embedding Provider (NEW — Phase 2)
# =============================================================================


class DeepSeekEmbeddingProvider:
    """DeepSeek embedding provider using the /embeddings endpoint.

    Reuses the same API key and base URL as the LLM client.
    Endpoint: {base_url}/embeddings
    Auth: Bearer token from DEEPSEEK_API_KEY
    Model: deepseek-v4-flash
    """

    name: str = "deepseek"
    model: str = "deepseek-v4-flash"

    def __init__(
        self,
        api_key: str,
        base_url: str = "https://api.deepseek.com/anthropic",
        timeout_seconds: float = 5.0,
    ) -> None:
        self._api_key = api_key
        self._base_url = base_url.rstrip("/")
        self.timeout_seconds = timeout_seconds

    def is_available(self) -> bool:
        return bool(self._api_key and self._base_url)

    def embed_texts(
        self, texts: list[str], *, timeout_seconds: float | None = None
    ) -> list[EmbeddingResult]:
        if not self.is_available():
            return []

        timeout = timeout_seconds or self.timeout_seconds
        url = f"{self._base_url}/embeddings"

        payload = {
            "model": self.model,
            "input": texts,
        }

        return self._make_request(url, payload, timeout)

    def _make_request(
        self, url: str, payload: dict, timeout: float
    ) -> list[EmbeddingResult]:
        import urllib.request
        import urllib.error
        import json as json_module

        headers = {
            "Authorization": f"Bearer {self._api_key}",
            "Content-Type": "application/json",
        }

        try:
            req = urllib.request.Request(
                url,
                data=json_module.dumps(payload).encode("utf-8"),
                headers=headers,
                method="POST",
            )
            with urllib.request.urlopen(req, timeout=timeout) as response:
                result_data = json_module.loads(response.read().decode("utf-8"))

            results = []
            for item in result_data.get("data", []):
                embedding = item.get("embedding", [])
                if embedding:
                    normalized = l2_normalize(embedding)
                    results.append(
                        EmbeddingResult(
                            vector=normalized,
                            provider=self.name,
                            model=self.model,
                            dim=len(normalized),
                        )
                    )
                else:
                    results.append(
                        EmbeddingResult(
                            vector=(),
                            provider=self.name,
                            model=self.model,
                            dim=0,
                        )
                    )
            return results

        except (
            urllib.error.URLError,
            urllib.error.HTTPError,
            TimeoutError,
            json_module.JSONDecodeError,
            Exception,
        ):
            return []


# =============================================================================
# Provider Factory (Updated with auto-detection — Phase 2)
# =============================================================================


def build_embedding_provider(config: EmbeddingConfig) -> EmbeddingProvider:
    """Build an embedding provider based on config.

    Supports auto-detection: when provider="auto", tries providers in order:
    minimax → deepseek → fake → disabled

    Args:
        config: EmbeddingConfig instance

    Returns:
        EmbeddingProvider implementation
    """
    import os

    if not config.enabled:
        return DisabledEmbeddingProvider()

    provider_name = config.provider.lower() if config.provider else "auto"

    # --- Explicit providers ---
    if provider_name == "disabled":
        return DisabledEmbeddingProvider()

    if provider_name == "fake":
        return FakeEmbeddingProvider()

    if provider_name == "minimax":
        api_key = os.environ.get(config.api_key_env or "MINIMAX_API_KEY", "")
        return MinimaxEmbeddingProvider(
            api_key=api_key,
            base_url=config.base_url or "https://api.minimaxi.com/anthropic",
            timeout_seconds=config.timeout_seconds,
        )

    if provider_name == "deepseek":
        api_key = os.environ.get(config.api_key_env or "DEEPSEEK_API_KEY", "")
        return DeepSeekEmbeddingProvider(
            api_key=api_key,
            base_url=config.base_url or "https://api.deepseek.com/anthropic",
            timeout_seconds=config.timeout_seconds,
        )

    if provider_name == "openai_compatible":
        return OpenAICompatibleEmbeddingProvider(
            base_url=config.base_url,
            api_key_env=config.api_key_env,
            model=config.model,
            dim=config.dim,
            timeout_seconds=config.timeout_seconds,
        )

    # --- Auto-detection (provider_name == "auto") ---
    if provider_name == "auto":
        # Try Minimax first
        minimax_key = os.environ.get("MINIMAX_API_KEY", "")
        if minimax_key:
            return MinimaxEmbeddingProvider(
                api_key=minimax_key,
                base_url=config.base_url or "https://api.minimaxi.com/anthropic",
                timeout_seconds=config.timeout_seconds,
            )

        # Try DeepSeek second
        deepseek_key = os.environ.get("DEEPSEEK_API_KEY", "")
        if deepseek_key:
            return DeepSeekEmbeddingProvider(
                api_key=deepseek_key,
                base_url=config.base_url or "https://api.deepseek.com/anthropic",
                timeout_seconds=config.timeout_seconds,
            )

        # Fallback to fake (always available for testing)
        return FakeEmbeddingProvider()

    # Unknown explicit provider — default to disabled
    return DisabledEmbeddingProvider()


# =============================================================================
# Query Embedding Cache (Per spec Section 7.4)
# =============================================================================


@lru_cache(maxsize=256)
def cached_query_embedding(
    func: Callable[[str], EmbeddingResult],
    query: str,
) -> EmbeddingResult:
    """Cache query embeddings to avoid repeated API calls.

    Per spec Section 7.4: LRU cache for query embeddings.
    """
    return func(query)
