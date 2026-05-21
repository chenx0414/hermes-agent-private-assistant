"""Unified configuration system for Hermes Personal Assistant Memory.

Provides HermesConfig, a single dataclass for all configuration, loaded from
environment variables, initialization kwargs, and database state.

This replaces scattered os.environ reads and hardcoded defaults across the codebase.
"""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path


@dataclass
class HermesConfig:
    """Unified configuration for the personal assistant memory system.

    All configuration lives here. Modules should accept a HermesConfig instance
    rather than reading environment variables directly.
    """

    # Paths
    hermes_home: Path = field(default_factory=lambda: Path.home() / ".hermes")
    session_id: str = ""
    locale: str = "zh"

    # LLM
    llm_provider: str = "none"
    llm_api_key: str | None = None
    llm_base_url: str | None = None
    llm_model: str | None = None

    # Embedding
    embedding_enabled: bool = True
    embedding_provider: str = "fake"
    embedding_model: str = ""
    embedding_base_url: str = ""
    embedding_api_key_env: str = ""
    embedding_min_similarity: float = 0.35
    embedding_sync_on_write: bool = False

    # Injection budget
    max_injection_chars: int = 8000
    max_baseline_memories: int = 20

    # Consolidation
    consolidation_interval_turns: int = 50
    dream_cycle_hour: int = 3

    # Search
    search_default_limit: int = 20
    hybrid_rrf_k: int = 60
    fts_fallback_enabled: bool = True
    semantic_search_enabled: bool = True

    # Dedup
    dedup_jaccard_threshold: float = 0.7
    dedup_content_hash_enabled: bool = True

    # Opportunity
    opportunity_scan_on_write: bool = True
    opportunity_explicit_threshold: float = 0.45
    opportunity_prefetch_threshold: float = 0.70
    opportunity_turn_start_threshold: float = 0.80
    opportunity_shown_cooldown_hours: int = 24

    # Persona
    persona_default: str = "life_manager"
    persona_enabled: bool = True

    # Database
    db_wal_mode: bool = True

    @classmethod
    def from_env_and_kwargs(cls, **kwargs: object) -> HermesConfig:
        """Build config from environment variables, overridden by explicit kwargs.

        Priority: kwargs > environment variables > defaults.
        """
        hermes_home = Path(
            kwargs.get("hermes_home", os.environ.get("HERMES_HOME", Path.home() / ".hermes"))
        )
        return cls(
            hermes_home=hermes_home,
            session_id=str(kwargs.get("session_id", "")),
            locale=str(kwargs.get("locale", "") or cls._detect_locale()),
            # LLM
            llm_provider=str(kwargs.get("llm_provider", os.environ.get("LLM_PROVIDER", "none"))),
            llm_api_key=None,  # Never store API keys in config
            llm_base_url=os.environ.get("LLM_BASE_URL"),
            llm_model=os.environ.get("LLM_MODEL"),
            # Embedding
            embedding_enabled=os.environ.get("HERMES_EMBEDDING_ENABLED", "true").lower() == "true",
            embedding_provider=os.environ.get("HERMES_EMBEDDING_PROVIDER", "fake"),
            embedding_model=os.environ.get("HERMES_EMBEDDING_MODEL", ""),
            embedding_base_url=os.environ.get("HERMES_EMBEDDING_BASE_URL", ""),
            embedding_api_key_env=os.environ.get("HERMES_EMBEDDING_API_KEY_ENV", ""),
        )

    @staticmethod
    def _detect_locale() -> str:
        """Auto-detect locale from environment."""
        lang = os.environ.get("LANG", "")
        if lang.lower().startswith("zh"):
            return "zh"
        return "en"

    @property
    def storage_path(self) -> Path:
        """Path to the SQLite database file."""
        return self.hermes_home / "plugins" / "personal_assistant" / "profile.db"
