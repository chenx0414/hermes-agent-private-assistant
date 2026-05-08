"""Tests for Personal Assistant semantic document building and embedding providers.

Per spec: Section 17 Phase 2 - Embedding Provider Abstraction
"""

import os
import struct
import tempfile
from pathlib import Path
from typing import Any

import pytest


# =============================================================================
# Test: Embedding Providers
# =============================================================================


class TestEmbeddingProviders:
    """Phase 2: Provider abstraction tests per spec Section 17 Phase 2."""

    def test_disabled_provider_is_unavailable(self):
        """Disabled provider returns False from is_available()."""
        from plugins.memory.personal_assistant.embeddings import DisabledEmbeddingProvider

        provider = DisabledEmbeddingProvider()
        assert provider.is_available() is False

    def test_disabled_provider_embed_returns_empty(self):
        """Disabled provider embed_texts returns []."""
        from plugins.memory.personal_assistant.embeddings import DisabledEmbeddingProvider

        provider = DisabledEmbeddingProvider()
        result = provider.embed_texts(["test text"])
        assert result == []

    def test_fake_provider_is_available(self):
        """Fake provider returns True from is_available()."""
        from plugins.memory.personal_assistant.embeddings import FakeEmbeddingProvider

        provider = FakeEmbeddingProvider()
        assert provider.is_available() is True

    def test_fake_provider_is_deterministic(self):
        """Same text returns same vector across calls."""
        from plugins.memory.personal_assistant.embeddings import FakeEmbeddingProvider

        provider = FakeEmbeddingProvider()
        vec1 = provider.embed_texts(["test text"])[0]
        vec2 = provider.embed_texts(["test text"])[0]

        assert vec1.vector == vec2.vector
        assert vec1.provider == vec2.provider
        assert vec1.model == vec2.model

    def test_fake_provider_semantic_keywords(self):
        """日料/sushi/food -> food vector; backend/project -> project vector."""
        from plugins.memory.personal_assistant.embeddings import FakeEmbeddingProvider, cosine_similarity

        provider = FakeEmbeddingProvider()

        # Food-related texts should have similar vectors
        food_texts = ["日料", "sushi", "food", "吃饭"]
        food_vectors = [provider.embed_texts([t])[0].vector for t in food_texts]

        # Check that all food vectors are similar to each other
        for i in range(1, len(food_vectors)):
            sim = cosine_similarity(food_vectors[0], food_vectors[i])
            assert sim > 0.9, f"Food vectors should be similar"

        # Project-related texts should have similar vectors
        project_texts = ["backend", "project", "memory system"]
        project_vectors = [provider.embed_texts([t])[0].vector for t in project_texts]

        for i in range(1, len(project_vectors)):
            sim = cosine_similarity(project_vectors[0], project_vectors[i])
            assert sim > 0.9, f"Project vectors should be similar"

        # Food and project vectors should be dissimilar
        food_vs_project = cosine_similarity(food_vectors[0], project_vectors[0])
        assert food_vs_project < 0.3, "Food and project vectors should be dissimilar"

    def test_fake_provider_returns_correct_dimensions(self):
        """Fake provider returns vectors with expected dimensions."""
        from plugins.memory.personal_assistant.embeddings import FakeEmbeddingProvider

        provider = FakeEmbeddingProvider()
        result = provider.embed_texts(["test"])[0]

        assert len(result.vector) == 8  # Fake provider uses 8-dim vectors
        assert result.dim == 8

    def test_openai_compatible_not_available_without_config(self):
        """OpenAI compatible provider is not available without proper config."""
        from plugins.memory.personal_assistant.embeddings import OpenAICompatibleEmbeddingProvider

        provider = OpenAICompatibleEmbeddingProvider(
            base_url="",
            api_key_env="OPENAI_API_KEY",
            model="text-embedding-3-small",
        )
        assert provider.is_available() is False

    def test_openai_compatible_not_available_without_api_key(self):
        """OpenAI compatible provider is not available without API key env var."""
        from plugins.memory.personal_assistant.embeddings import OpenAICompatibleEmbeddingProvider

        # Make sure the env var doesn't exist
        old_key = os.environ.pop("TEST_OPENAI_API_KEY", None)

        provider = OpenAICompatibleEmbeddingProvider(
            base_url="https://api.openai.com/v1",
            api_key_env="TEST_OPENAI_API_KEY",
            model="text-embedding-3-small",
        )
        assert provider.is_available() is False

        # Restore if it was set
        if old_key is not None:
            os.environ["TEST_OPENAI_API_KEY"] = old_key


class TestProviderFactory:
    """Test the provider factory per spec Section 7.2."""

    def test_factory_builds_disabled_when_disabled(self):
        """enabled=false builds DisabledEmbeddingProvider."""
        from plugins.memory.personal_assistant.embeddings import (
            build_embedding_provider,
            EmbeddingConfig,
            DisabledEmbeddingProvider,
        )

        config = EmbeddingConfig(enabled=False)
        provider = build_embedding_provider(config)

        assert isinstance(provider, DisabledEmbeddingProvider)

    def test_factory_builds_fake(self):
        """provider=fake builds FakeEmbeddingProvider."""
        from plugins.memory.personal_assistant.embeddings import (
            build_embedding_provider,
            EmbeddingConfig,
            FakeEmbeddingProvider,
        )

        config = EmbeddingConfig(enabled=True, provider="fake")
        provider = build_embedding_provider(config)

        assert isinstance(provider, FakeEmbeddingProvider)

    def test_factory_builds_openai_compatible(self):
        """provider=openai_compatible builds OpenAICompatibleEmbeddingProvider."""
        from plugins.memory.personal_assistant.embeddings import (
            build_embedding_provider,
            EmbeddingConfig,
            OpenAICompatibleEmbeddingProvider,
        )

        config = EmbeddingConfig(
            enabled=True,
            provider="openai_compatible",
            base_url="https://api.openai.com/v1",
            api_key_env="TEST_KEY",
            model="text-embedding-3-small",
        )
        provider = build_embedding_provider(config)

        assert isinstance(provider, OpenAICompatibleEmbeddingProvider)

    def test_factory_default_to_disabled(self):
        """Unknown provider defaults to DisabledEmbeddingProvider."""
        from plugins.memory.personal_assistant.embeddings import (
            build_embedding_provider,
            EmbeddingConfig,
            DisabledEmbeddingProvider,
        )

        config = EmbeddingConfig(enabled=True, provider="unknown_provider")
        provider = build_embedding_provider(config)

        assert isinstance(provider, DisabledEmbeddingProvider)


class TestEmbeddingConfig:
    """Test EmbeddingConfig dataclass."""

    def test_default_config_values(self):
        """Default config has sensible defaults per spec Section 7.2."""
        from plugins.memory.personal_assistant.embeddings import EmbeddingConfig

        config = EmbeddingConfig()

        assert config.enabled is False
        assert config.provider == "disabled"
        assert config.model == ""
        assert config.base_url == ""
        assert config.api_key_env == ""
        assert config.dim is None
        assert config.batch_size == 16
        assert config.timeout_seconds == 5.0
        assert config.prefetch_timeout_seconds == 1.5
        assert config.max_scan == 1000
        assert config.min_similarity == 0.35
        assert config.injection_min_similarity == 0.48
        assert config.include_private is False
        assert config.sync_on_write is True
        assert config.rebuild_on_startup is False


class TestEmbeddingResult:
    """Test EmbeddingResult dataclass."""

    def test_embedding_result_is_frozen(self):
        """EmbeddingResult is a frozen dataclass."""
        from plugins.memory.personal_assistant.embeddings import EmbeddingResult

        result = EmbeddingResult(
            vector=(0.1, 0.2, 0.3),
            provider="test",
            model="test-model",
            dim=3,
        )

        assert result.vector == (0.1, 0.2, 0.3)
        assert result.provider == "test"
        assert result.model == "test-model"
        assert result.dim == 3

        # Frozen - should not be able to modify
        with pytest.raises(AttributeError):
            result.vector = (0.4, 0.5, 0.6)


# =============================================================================
# Test: Fake Provider Semantic Keywords
# =============================================================================


class TestFakeProviderSemanticMapping:
    """Test fake provider semantic keyword mappings per spec Section 7.3."""

    def test_career_keywords(self):
        """career/job/职业方向 -> career vector."""
        from plugins.memory.personal_assistant.embeddings import FakeEmbeddingProvider, cosine_similarity

        provider = FakeEmbeddingProvider()
        career_texts = ["career", "job", "职业方向", "工作"]
        career_vectors = [provider.embed_texts([t])[0].vector for t in career_texts]

        # All career vectors should be similar
        for i in range(1, len(career_vectors)):
            sim = cosine_similarity(career_vectors[0], career_vectors[i])
            assert sim > 0.9

    def test_person_keywords(self):
        """emma/bob/colleague -> person vector."""
        from plugins.memory.personal_assistant.embeddings import FakeEmbeddingProvider, cosine_similarity

        provider = FakeEmbeddingProvider()
        person_texts = ["emma", "bob", "colleague", "同事"]
        person_vectors = [provider.embed_texts([t])[0].vector for t in person_texts]

        # All person vectors should be similar
        for i in range(1, len(person_vectors)):
            sim = cosine_similarity(person_vectors[0], person_vectors[i])
            assert sim > 0.9
