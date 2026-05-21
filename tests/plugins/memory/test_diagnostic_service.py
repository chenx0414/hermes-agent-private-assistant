"""Tests for DiagnosticService — extracted from provider.py."""

import os
import pytest
from pathlib import Path

from plugins.memory.personal_assistant.services.diagnostic_service import DiagnosticService


class TestDiagnosticServiceInit:
    """Test DiagnosticService initialization."""

    def test_create_with_minimal_deps(self, tmp_path):
        """DiagnosticService can be created with just a connection."""
        import sqlite3
        conn = sqlite3.connect(str(tmp_path / "test.db"))
        svc = DiagnosticService(conn=conn)
        assert svc._conn is conn
        conn.close()

    def test_create_with_all_deps(self, tmp_path):
        """DiagnosticService accepts all optional dependencies."""
        import sqlite3
        conn = sqlite3.connect(str(tmp_path / "test.db"))
        svc = DiagnosticService(
            conn=conn,
            embedding_config=None,
            embedding_provider=None,
            semantic_index=None,
            llm_client=None,
            opportunity_engine=None,
            search_index=None,
            injection_manager=None,
            get_default_user_id=lambda: 1,
            session_id="test_session",
            turn_count=5,
        )
        assert svc._session_id == "test_session"
        assert svc._turn_count == 5
        assert svc._get_default_user_id() == 1
        conn.close()


class TestGetEmbeddingStatus:
    """Test get_embedding_status method."""

    def test_returns_disabled_when_no_config(self, tmp_path):
        """Returns disabled status when no embedding config is set."""
        import sqlite3
        conn = sqlite3.connect(str(tmp_path / "test.db"))
        svc = DiagnosticService(conn=conn)
        result = svc.get_embedding_status()
        assert result["success"] is True
        assert result["enabled"] is False
        assert "summary" in result
        assert "how_to_enable" in result
        conn.close()

    def test_includes_environment_info(self, tmp_path):
        """Status includes environment variable information."""
        import sqlite3
        conn = sqlite3.connect(str(tmp_path / "test.db"))
        svc = DiagnosticService(conn=conn)
        result = svc.get_embedding_status()
        assert "environment" in result
        env = result["environment"]
        assert "HERMES_EMBEDDING_ENABLED" in env
        assert "HERMES_EMBEDDING_PROVIDER" in env
        conn.close()

    def test_reflects_embedding_config(self, tmp_path):
        """Status reflects the embedding config when provided."""
        import sqlite3
        from dataclasses import dataclass

        @dataclass
        class FakeEmbeddingConfig:
            enabled: bool = True
            provider: str = "fake"
            model: str = "test-model"
            dim: int = 384
            min_similarity: float = 0.35
            sync_on_write: bool = False

        conn = sqlite3.connect(str(tmp_path / "test.db"))
        config = FakeEmbeddingConfig()
        svc = DiagnosticService(conn=conn, embedding_config=config)
        result = svc.get_embedding_status()
        assert result["enabled"] is True
        assert result["provider_name"] == "fake"
        assert result["model"] == "test-model"
        assert result["dimension"] == 384
        conn.close()

    def test_reflects_embedding_provider(self, tmp_path):
        """Status reflects the active embedding provider when set."""
        import sqlite3

        class FakeProvider:
            name = "test_provider"
            model = "test-embed-v1"

            def is_available(self):
                return True

        conn = sqlite3.connect(str(tmp_path / "test.db"))
        svc = DiagnosticService(conn=conn, embedding_provider=FakeProvider())
        result = svc.get_embedding_status()
        assert result["provider_available"] is True
        assert result["provider_name"] == "test_provider"
        conn.close()

    def test_reflects_semantic_index(self, tmp_path):
        """Status includes semantic index stats when available."""
        import sqlite3

        class FakeSemanticIndex:
            def get_stats(self):
                return {"embedding_count": 42}

        conn = sqlite3.connect(str(tmp_path / "test.db"))
        svc = DiagnosticService(conn=conn, semantic_index=FakeSemanticIndex())
        result = svc.get_embedding_status()
        assert result["semantic_index_exists"] is True
        assert result["semantic_index_count"] == 42
        conn.close()

    def test_enabled_but_provider_unavailable(self, tmp_path):
        """Shows warning when embedding is enabled but provider is unavailable."""
        import sqlite3
        from dataclasses import dataclass

        @dataclass
        class FakeEmbeddingConfig:
            enabled: bool = True
            provider: str = "openai_compatible"
            model: str = "text-embedding-3-small"
            dim: int = 1536
            min_similarity: float = 0.35
            sync_on_write: bool = False

        class FakeProvider:
            name = "openai_compatible"
            model = "text-embedding-3-small"

            def is_available(self):
                return False

        conn = sqlite3.connect(str(tmp_path / "test.db"))
        svc = DiagnosticService(
            conn=conn,
            embedding_config=FakeEmbeddingConfig(),
            embedding_provider=FakeProvider(),
        )
        result = svc.get_embedding_status()
        assert result["enabled"] is True
        assert result["provider_available"] is False
        conn.close()


class TestGetLLMStatus:
    """Test get_llm_status method."""

    def test_returns_disabled_when_no_client(self, tmp_path):
        """Returns disabled status when no LLM client is set."""
        import sqlite3
        conn = sqlite3.connect(str(tmp_path / "test.db"))
        svc = DiagnosticService(conn=conn)
        result = svc.get_llm_status()
        assert result["success"] is True
        assert result["enabled"] is False
        assert result["provider"] == "none"
        assert "summary" in result
        assert "how_to_enable" in result
        conn.close()

    def test_reflects_llm_client(self, tmp_path):
        """Status reflects the LLM client when available."""
        import sqlite3

        class FakeLLMClient:
            _model = "test-model-v2"

            def is_available(self):
                return True

        conn = sqlite3.connect(str(tmp_path / "test.db"))
        svc = DiagnosticService(conn=conn, llm_client=FakeLLMClient())
        result = svc.get_llm_status()
        assert result["enabled"] is True
        assert result["client_available"] is True
        assert result["model"] == "test-model-v2"
        conn.close()

    def test_includes_environment_info(self, tmp_path):
        """Status includes environment variable information."""
        import sqlite3
        conn = sqlite3.connect(str(tmp_path / "test.db"))
        svc = DiagnosticService(conn=conn)
        result = svc.get_llm_status()
        assert "environment" in result
        env = result["environment"]
        assert "LLM_PROVIDER" in env
        assert "MINIMAX_API_KEY" in env
        assert "DEEPSEEK_API_KEY" in env
        conn.close()

    def test_llm_client_with_model_property(self, tmp_path):
        """Handles LLM clients that expose model as a property instead of _model."""
        import sqlite3

        class FakeLLMClient:
            model = "property-model"

            def is_available(self):
                return True

        conn = sqlite3.connect(str(tmp_path / "test.db"))
        svc = DiagnosticService(conn=conn, llm_client=FakeLLMClient())
        result = svc.get_llm_status()
        assert result["model"] == "property-model"
        conn.close()


class TestGetFTSStatus:
    """Test get_fts_status method."""

    def test_returns_status_when_no_search_index(self, tmp_path):
        """Returns basic status even when no search index is set."""
        import sqlite3
        conn = sqlite3.connect(str(tmp_path / "test.db"))
        svc = DiagnosticService(conn=conn)
        result = svc.get_fts_status()
        assert result["success"] is True
        assert "fts5_available" in result
        assert "test_query" in result
        assert "how_to_improve" in result
        conn.close()

    def test_reflects_search_index_availability(self, tmp_path):
        """Status reflects search index availability."""
        import sqlite3

        class FakeSearchIndex:
            def is_available(self):
                return True

        conn = sqlite3.connect(str(tmp_path / "test.db"))
        svc = DiagnosticService(conn=conn, search_index=FakeSearchIndex())
        result = svc.get_fts_status()
        assert result["fts5_available"] is True
        conn.close()

    def test_includes_document_count(self, tmp_path):
        """Status includes indexed document count from FTS table."""
        import sqlite3
        conn = sqlite3.connect(str(tmp_path / "test.db"))
        conn.execute("CREATE VIRTUAL TABLE IF NOT EXISTS memory_search_fts USING fts5(content)")
        conn.execute("INSERT INTO memory_search_fts(content) VALUES ('test doc 1')")
        conn.execute("INSERT INTO memory_search_fts(content) VALUES ('test doc 2')")
        conn.commit()

        class FakeSearchIndex:
            def is_available(self):
                return True

        svc = DiagnosticService(conn=conn, search_index=FakeSearchIndex())
        result = svc.get_fts_status()
        assert result["indexed_documents"] == 2
        conn.close()


class TestGetOpportunityStatus:
    """Test get_opportunity_status method."""

    def test_returns_disabled_when_no_engine(self, tmp_path):
        """Returns disabled status when opportunity engine is None."""
        import sqlite3
        conn = sqlite3.connect(str(tmp_path / "test.db"))
        svc = DiagnosticService(conn=conn, opportunity_engine=None)
        result = svc.get_opportunity_status()
        assert result["system_enabled"] is False
        assert "summary" in result
        conn.close()

    def test_returns_enabled_when_engine_present(self, tmp_path):
        """Returns enabled status when opportunity engine is set."""
        import sqlite3
        conn = sqlite3.connect(str(tmp_path / "test.db"))
        conn.execute("""
            CREATE TABLE IF NOT EXISTS opportunities (
                id INTEGER PRIMARY KEY,
                opportunity_type TEXT,
                title TEXT,
                score REAL,
                status TEXT,
                created_at TEXT,
                owner_user_id INTEGER
            )
        """)
        conn.commit()

        svc = DiagnosticService(
            conn=conn,
            opportunity_engine=True,  # truthy value
            get_default_user_id=lambda: 1,
        )
        result = svc.get_opportunity_status()
        assert result["system_enabled"] is True
        assert "trigger_conditions" in result
        conn.close()


class TestDiagnoseQuery:
    """Test _diagnose_query / diagnose_query method."""

    def test_returns_error_when_not_initialized(self, tmp_path):
        """Returns error when called without initialization context."""
        import sqlite3
        conn = sqlite3.connect(str(tmp_path / "test.db"))
        svc = DiagnosticService(conn=conn, injection_manager=None)
        result = svc.diagnose_query("test query")
        assert result["success"] is False
        assert "error" in result
        conn.close()

    def test_returns_error_for_empty_query(self, tmp_path):
        """Returns error when query is empty."""
        import sqlite3
        conn = sqlite3.connect(str(tmp_path / "test.db"))
        svc = DiagnosticService(conn=conn, injection_manager=True)  # truthy
        result = svc.diagnose_query("")
        assert result["success"] is False
        conn.close()


class TestSearchLikeFallback:
    """Test _search_like_fallback method."""

    def test_returns_empty_list_for_no_match(self, tmp_path):
        """Returns empty list when no records match."""
        import sqlite3
        conn = sqlite3.connect(str(tmp_path / "test.db"))
        conn.execute("""
            CREATE TABLE memory_categories (
                id INTEGER PRIMARY KEY,
                code TEXT,
                name TEXT
            )
        """)
        conn.execute("""
            CREATE TABLE persons (
                id INTEGER PRIMARY KEY,
                display_name TEXT
            )
        """)
        conn.execute("""
            CREATE TABLE current_memory_versions (
                stream_id INTEGER,
                version_id INTEGER,
                owner_user_id INTEGER,
                title TEXT,
                summary TEXT,
                value_json TEXT,
                recorded_at TEXT,
                valid_from TEXT,
                subject_person_id INTEGER,
                related_person_id INTEGER,
                category_id INTEGER
            )
        """)
        conn.commit()

        svc = DiagnosticService(conn=conn)
        results = svc.search_like_fallback(owner_user_id=1, query="nonexistent", locale="zh")
        assert results == []
        conn.close()

    def test_finds_matching_records(self, tmp_path):
        """Finds records with matching summary text."""
        import sqlite3
        conn = sqlite3.connect(str(tmp_path / "test.db"))
        conn.execute("""
            CREATE TABLE memory_categories (
                id INTEGER PRIMARY KEY,
                code TEXT,
                name TEXT
            )
        """)
        conn.execute("""
            CREATE TABLE persons (
                id INTEGER PRIMARY KEY,
                display_name TEXT
            )
        """)
        conn.execute("""
            CREATE TABLE current_memory_versions (
                stream_id INTEGER,
                version_id INTEGER,
                owner_user_id INTEGER,
                title TEXT,
                summary TEXT,
                value_json TEXT,
                recorded_at TEXT,
                valid_from TEXT,
                subject_person_id INTEGER,
                related_person_id INTEGER,
                category_id INTEGER
            )
        """)
        conn.execute("INSERT INTO memory_categories (id, code, name) VALUES (1, 'skill', '技能')")
        conn.execute("INSERT INTO persons (id, display_name) VALUES (1, '用户')")
        conn.execute("""
            INSERT INTO current_memory_versions (stream_id, version_id, owner_user_id, title, summary, value_json,
                recorded_at, valid_from, subject_person_id, related_person_id, category_id)
            VALUES (1, 1, 1, 'Python技能', '用户喜欢用Python编程', '{}',
                '2026-01-01', '2026-01-01', 1, NULL, 1)
        """)
        conn.commit()

        svc = DiagnosticService(conn=conn)
        results = svc.search_like_fallback(owner_user_id=1, query="Python", locale="zh")
        assert len(results) > 0
        conn.close()
