"""Tests for system_diagnostics module.

Covers: SystemHealthReport, CheckResult, run_health_check,
generate_env_template, generate_usage_guide.
"""

from __future__ import annotations

import json
import os
import sqlite3
import tempfile
from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest


class TestCheckResult:
    """Tests for CheckResult dataclass."""

    def test_ok_status(self):
        from plugins.memory.personal_assistant.system_diagnostics import CheckResult
        result = CheckResult(status="ok", details={"msg": "all good"})
        assert result.status == "ok"
        assert result.details == {"msg": "all good"}

    def test_warning_status(self):
        from plugins.memory.personal_assistant.system_diagnostics import CheckResult
        result = CheckResult(status="warning", details={"reason": "slow"})
        assert result.status == "warning"

    def test_error_status(self):
        from plugins.memory.personal_assistant.system_diagnostics import CheckResult
        result = CheckResult(status="error", details={"error": "timeout"})
        assert result.status == "error"

    def test_disabled_status(self):
        from plugins.memory.personal_assistant.system_diagnostics import CheckResult
        result = CheckResult(status="disabled", details={})
        assert result.status == "disabled"


class TestSystemHealthReport:
    """Tests for SystemHealthReport dataclass."""

    def test_healthy_status(self):
        from plugins.memory.personal_assistant.system_diagnostics import (
            SystemHealthReport,
            CheckResult,
        )
        report = SystemHealthReport(
            status="healthy",
            checks={
                "database": CheckResult(status="ok", details={}),
                "fts": CheckResult(status="ok", details={}),
            },
            recommendations=[],
        )
        assert report.status == "healthy"
        assert len(report.checks) == 2

    def test_degraded_status(self):
        from plugins.memory.personal_assistant.system_diagnostics import (
            SystemHealthReport,
            CheckResult,
        )
        report = SystemHealthReport(
            status="degraded",
            checks={
                "database": CheckResult(status="ok", details={}),
                "embeddings": CheckResult(status="error", details={"msg": "API key missing"}),
            },
            recommendations=["Set MINIMAX_API_KEY to enable semantic search"],
        )
        assert report.status == "degraded"
        assert len(report.recommendations) == 1

    def test_critical_status(self):
        from plugins.memory.personal_assistant.system_diagnostics import (
            SystemHealthReport,
            CheckResult,
        )
        report = SystemHealthReport(
            status="critical",
            checks={
                "database": CheckResult(status="error", details={"msg": "disk full"}),
            },
            recommendations=["Check disk space"],
        )
        assert report.status == "critical"

    def test_to_dict(self):
        from plugins.memory.personal_assistant.system_diagnostics import (
            SystemHealthReport,
            CheckResult,
        )
        report = SystemHealthReport(
            status="healthy",
            checks={
                "db": CheckResult(status="ok", details={"size": "1MB"}),
            },
            recommendations=[],
        )
        d = report.to_dict()
        assert d["status"] == "healthy"
        assert d["checks"]["db"]["status"] == "ok"
        assert d["checks"]["db"]["details"] == {"size": "1MB"}


class TestRunHealthCheck:
    """Tests for run_health_check function."""

    def _make_mock_provider(self, **kwargs):
        """Create a mock provider with specified attributes."""
        provider = MagicMock()
        provider.name = "personal_assistant"

        # Default to healthy state
        provider._conn = kwargs.get("_conn", MagicMock())
        provider._storage_path = kwargs.get("_storage_path", "/tmp/test.db")
        provider._search_index_available = kwargs.get("_search_index_available", True)
        provider._semantic_index_available = kwargs.get("_semantic_index_available", False)

        # Embedding config
        embedding_config = kwargs.get("_embedding_config")
        if embedding_config:
            provider._embedding_config = embedding_config
        else:
            provider._embedding_config = MagicMock()
            provider._embedding_config.enabled = kwargs.get("embedding_enabled", False)
            provider._embedding_config.provider = kwargs.get("embedding_provider", "fake")

        # Embedding provider
        embedding_provider = kwargs.get("_embedding_provider")
        if embedding_provider:
            provider._embedding_provider = embedding_provider
        elif "embedding_provider_name" in kwargs:
            ep = MagicMock()
            ep.name = kwargs["embedding_provider_name"]
            ep.model = kwargs.get("embedding_model", "")
            ep.is_available.return_value = kwargs.get("embedding_available", False)
            provider._embedding_provider = ep

        # LLM client
        llm_client = kwargs.get("_llm_client")
        if llm_client:
            provider._llm_client = llm_client
        elif "llm_provider_name" in kwargs:
            lc = MagicMock()
            lc.is_available.return_value = kwargs.get("llm_available", False)
            if hasattr(lc, "_model"):
                lc._model = kwargs.get("llm_model", "")
            provider._llm_client = lc

        # Persona
        provider._active_persona_key = kwargs.get("_active_persona_key")
        provider._persona_repo = kwargs.get("_persona_repo")

        # Locale
        provider.locale = kwargs.get("locale", "zh")

        # Status methods (delegated to actual provider methods if available)
        provider.get_embedding_status = kwargs.get(
            "get_embedding_status",
            lambda: {"success": True, "enabled": False, "provider_name": "disabled"},
        )
        provider.get_llm_status = kwargs.get(
            "get_llm_status",
            lambda: {"success": True, "enabled": False, "provider": "none"},
        )
        provider.get_fts_status = kwargs.get(
            "get_fts_status",
            lambda: {"success": True, "fts5_available": True, "document_count": 0},
        )

        return provider

    def test_healthy_system(self):
        from plugins.memory.personal_assistant.system_diagnostics import run_health_check
        provider = self._make_mock_provider(
            _conn=MagicMock(),
            _search_index_available=True,
        )
        report = run_health_check(provider)
        assert report.status in ("healthy", "degraded")

    def test_database_check_ok(self):
        from plugins.memory.personal_assistant.system_diagnostics import run_health_check
        provider = self._make_mock_provider(_conn=MagicMock())
        report = run_health_check(provider)
        assert "database" in report.checks
        assert report.checks["database"].status == "ok"

    def test_database_check_no_connection(self):
        from plugins.memory.personal_assistant.system_diagnostics import run_health_check
        provider = self._make_mock_provider(_conn=None)
        report = run_health_check(provider)
        assert report.checks["database"].status == "error"

    def test_fts_check_ok(self):
        from plugins.memory.personal_assistant.system_diagnostics import run_health_check
        provider = self._make_mock_provider(_search_index_available=True)
        report = run_health_check(provider)
        assert report.checks["fts_index"].status == "ok"

    def test_fts_check_unavailable(self):
        from plugins.memory.personal_assistant.system_diagnostics import run_health_check
        provider = self._make_mock_provider(_search_index_available=False)
        report = run_health_check(provider)
        assert report.checks["fts_index"].status == "error"

    def test_embeddings_check_disabled(self):
        from plugins.memory.personal_assistant.system_diagnostics import run_health_check
        provider = self._make_mock_provider(embedding_enabled=False)
        report = run_health_check(provider)
        assert report.checks["embeddings"].status == "disabled"

    def test_embeddings_check_ok(self):
        from plugins.memory.personal_assistant.system_diagnostics import run_health_check
        provider = self._make_mock_provider(
            embedding_enabled=True,
            embedding_provider_name="minimax",
            embedding_available=True,
            get_embedding_status=lambda: {
                "success": True, "enabled": True,
                "provider_name": "minimax", "provider_available": True,
                "model": "MiniMax-M2.7", "semantic_index_count": 42,
            },
        )
        report = run_health_check(provider)
        assert report.checks["embeddings"].status == "ok"

    def test_embeddings_check_unavailable(self):
        from plugins.memory.personal_assistant.system_diagnostics import run_health_check
        provider = self._make_mock_provider(
            embedding_enabled=True,
            embedding_provider_name="minimax",
            embedding_available=False,
            get_embedding_status=lambda: {
                "success": True, "enabled": True,
                "provider_name": "minimax", "provider_available": False,
                "model": "MiniMax-M2.7",
                "how_to_enable": "Check API key and network",
            },
        )
        report = run_health_check(provider)
        assert report.checks["embeddings"].status == "warning"

    def test_llm_check_disabled(self):
        from plugins.memory.personal_assistant.system_diagnostics import run_health_check
        provider = self._make_mock_provider()
        provider.get_llm_status = lambda: {"success": True, "enabled": False, "provider": "none"}
        report = run_health_check(provider)
        assert report.checks["llm"].status == "disabled"

    def test_llm_check_ok(self):
        from plugins.memory.personal_assistant.system_diagnostics import run_health_check
        provider = self._make_mock_provider()
        provider.get_llm_status = lambda: {
            "success": True, "enabled": True, "provider": "minimax",
            "client_available": True, "model": "MiniMax-M2.7",
        }
        report = run_health_check(provider)
        assert report.checks["llm"].status == "ok"

    def test_persona_check_no_persona(self):
        from plugins.memory.personal_assistant.system_diagnostics import run_health_check
        provider = self._make_mock_provider(_active_persona_key=None)
        report = run_health_check(provider)
        assert report.checks["persona"].status == "disabled"

    def test_persona_check_active(self):
        from plugins.memory.personal_assistant.system_diagnostics import run_health_check
        provider = self._make_mock_provider(_active_persona_key="ai_companion")
        report = run_health_check(provider)
        assert report.checks["persona"].status == "ok"

    def test_overall_status_healthy_when_all_ok(self):
        from plugins.memory.personal_assistant.system_diagnostics import run_health_check
        provider = self._make_mock_provider(
            _conn=MagicMock(),
            _search_index_available=True,
            embedding_enabled=True,
            embedding_provider_name="minimax",
            embedding_available=True,
            _active_persona_key="intern",
            get_embedding_status=lambda: {
                "success": True, "enabled": True, "provider_name": "minimax",
                "provider_available": True, "model": "MiniMax-M2.7",
                "semantic_index_count": 10,
            },
        )
        provider.get_llm_status = lambda: {
            "success": True, "enabled": True, "provider": "minimax",
            "client_available": True, "model": "MiniMax-M2.7",
        }
        report = run_health_check(provider)
        assert report.status == "healthy"

    def test_overall_status_critical_when_db_down(self):
        from plugins.memory.personal_assistant.system_diagnostics import run_health_check
        provider = self._make_mock_provider(_conn=None)
        report = run_health_check(provider)
        assert report.status == "critical"

    def test_overall_status_degraded_when_llm_unavailable(self):
        from plugins.memory.personal_assistant.system_diagnostics import run_health_check
        provider = self._make_mock_provider(
            _conn=MagicMock(),
            _search_index_available=True,
        )
        provider.get_llm_status = lambda: {
            "success": True, "enabled": True, "provider": "minimax",
            "client_available": False, "model": "MiniMax-M2.7",
        }
        report = run_health_check(provider)
        assert report.status == "degraded"

    def test_recommendations_when_embeddings_disabled(self):
        from plugins.memory.personal_assistant.system_diagnostics import run_health_check
        provider = self._make_mock_provider(
            _conn=MagicMock(),
            _search_index_available=True,
            embedding_enabled=False,
            _active_persona_key=None,
        )
        provider.get_llm_status = lambda: {"success": True, "enabled": False, "provider": "none"}
        report = run_health_check(provider)
        assert len(report.recommendations) > 0
        # Should recommend enabling LLM or embeddings
        rec_texts = " ".join(report.recommendations).lower()
        has_recommendation = "llm" in rec_texts or "embed" in rec_texts or "persona" in rec_texts
        assert has_recommendation


class TestGenerateEnvTemplate:
    """Tests for generate_env_template function."""

    def test_generates_for_minimax(self):
        from plugins.memory.personal_assistant.system_diagnostics import generate_env_template
        template = generate_env_template("minimax")
        assert "MINIMAX_API_KEY" in template
        assert "LLM_PROVIDER=minimax" in template
        assert "export" in template

    def test_generates_for_deepseek(self):
        from plugins.memory.personal_assistant.system_diagnostics import generate_env_template
        template = generate_env_template("deepseek")
        assert "DEEPSEEK_API_KEY" in template
        assert "LLM_PROVIDER=deepseek" in template

    def test_generates_for_all_when_none_specified(self):
        from plugins.memory.personal_assistant.system_diagnostics import generate_env_template
        template = generate_env_template(None)
        assert "MINIMAX_API_KEY" in template
        assert "DEEPSEEK_API_KEY" in template

    def test_includes_embedding_config(self):
        from plugins.memory.personal_assistant.system_diagnostics import generate_env_template
        template = generate_env_template("minimax")
        assert "HERMES_EMBEDDING" in template

    def test_no_api_keys_leaked(self):
        from plugins.memory.personal_assistant.system_diagnostics import generate_env_template
        template = generate_env_template("minimax")
        assert "sk-cp-jvKC" not in template  # Hardcoded key from env should not appear


class TestGenerateUsageGuide:
    """Tests for generate_usage_guide function."""

    def _config(self, **overrides):
        defaults = {
            "llm_enabled": False,
            "llm_provider": "none",
            "embeddings_enabled": False,
            "embeddings_provider": "disabled",
            "persona_active": False,
            "persona_key": None,
            "fts_available": True,
            "total_memories": 0,
        }
        defaults.update(overrides)
        return defaults

    def test_quickstart_guide(self):
        from plugins.memory.personal_assistant.system_diagnostics import generate_usage_guide
        guide = generate_usage_guide("quickstart", self._config())
        assert len(guide) > 0
        assert "记忆" in guide or "memory" in guide.lower()

    def test_personas_guide(self):
        from plugins.memory.personal_assistant.system_diagnostics import generate_usage_guide
        guide = generate_usage_guide("personas", self._config())
        assert len(guide) > 0
        assert "人设" in guide or "persona" in guide.lower()

    def test_search_guide(self):
        from plugins.memory.personal_assistant.system_diagnostics import generate_usage_guide
        guide = generate_usage_guide("search", self._config(persona_active=True, persona_key="ai_companion"))
        assert len(guide) > 0

    def test_training_guide(self):
        from plugins.memory.personal_assistant.system_diagnostics import generate_usage_guide
        guide = generate_usage_guide("training", self._config())
        assert len(guide) > 0

    def test_all_guide(self):
        from plugins.memory.personal_assistant.system_diagnostics import generate_usage_guide
        guide = generate_usage_guide("all", self._config(embeddings_enabled=True, embeddings_provider="minimax"))
        assert len(guide) > 0
        assert "快速开始" in guide or "Quick" in guide

    def test_guide_includes_setup_tips_when_not_configured(self):
        from plugins.memory.personal_assistant.system_diagnostics import generate_usage_guide
        guide = generate_usage_guide("quickstart", self._config())
        # Should mention that LLM/embeddings are not configured
        assert "配置" in guide or "setup" in guide.lower() or "LLM" in guide

    def test_all_topics_have_content(self):
        from plugins.memory.personal_assistant.system_diagnostics import generate_usage_guide
        for topic in ("quickstart", "personas", "training", "search", "all"):
            guide = generate_usage_guide(topic, self._config())
            assert len(guide) > 20, f"Guide for '{topic}' is too short"


class TestFormatHealthReport:
    """Tests for formatting functions."""

    def _make_healthy_report(self):
        from plugins.memory.personal_assistant.system_diagnostics import (
            SystemHealthReport,
            CheckResult,
        )
        return SystemHealthReport(
            status="healthy",
            checks={
                "database": CheckResult(status="ok", details={"path": "/tmp/test.db", "size": "2.3MB"}),
                "fts_index": CheckResult(status="ok", details={"documents": 100}),
                "embeddings": CheckResult(status="ok", details={"provider": "minimax", "model": "M2.7"}),
                "llm": CheckResult(status="ok", details={"provider": "minimax", "model": "M2.7"}),
                "persona": CheckResult(status="ok", details={"active": "ai_companion"}),
            },
            recommendations=[],
        )

    def _make_degraded_report(self):
        from plugins.memory.personal_assistant.system_diagnostics import (
            SystemHealthReport,
            CheckResult,
        )
        return SystemHealthReport(
            status="degraded",
            checks={
                "database": CheckResult(status="ok", details={}),
                "fts_index": CheckResult(status="ok", details={}),
                "embeddings": CheckResult(status="disabled", details={}),
                "llm": CheckResult(status="disabled", details={}),
                "persona": CheckResult(status="disabled", details={}),
            },
            recommendations=[
                "Set LLM_PROVIDER=minimax and MINIMAX_API_KEY to enable smart memory extraction",
                "Use /persona set intern to enable persona-based memory focus",
            ],
        )

    def test_format_text_healthy(self):
        from plugins.memory.personal_assistant.system_diagnostics import format_health_report_text
        report = self._make_healthy_report()
        text = format_health_report_text(report)
        assert "HEALTHY" in text
        assert "database" in text.lower()
        assert "minimax" in text

    def test_format_text_degraded(self):
        from plugins.memory.personal_assistant.system_diagnostics import format_health_report_text
        report = self._make_degraded_report()
        text = format_health_report_text(report)
        assert "DEGRADED" in text
        assert "Recommendations" in text or "建议" in text

    def test_format_json(self):
        from plugins.memory.personal_assistant.system_diagnostics import format_health_report_json
        report = self._make_healthy_report()
        json_str = format_health_report_json(report)
        data = json.loads(json_str)
        assert data["status"] == "healthy"
        assert "checks" in data

    def test_format_markdown(self):
        from plugins.memory.personal_assistant.system_diagnostics import format_health_report_markdown
        report = self._make_degraded_report()
        md = format_health_report_markdown(report)
        assert "## " in md or "# " in md
        assert "DEGRADED" in md or "Degraded" in md
        assert "|" in md  # Should contain a table


class TestMaskApiKey:
    """Tests for API key masking utility."""

    def test_masks_full_key(self):
        from plugins.memory.personal_assistant.system_diagnostics import mask_api_key
        result = mask_api_key("sk-cp-jvKCeyzVQXK07RxGbhXGQYvG")
        # First 6 chars: "sk-cp-" + "..." + last 3 chars
        assert result.startswith("sk-cp-")
        assert result.endswith("YvG")
        assert "..." in result
        assert len(result) == 12  # "sk-cp-...YvG" = 6 + 3 + 3 = 12

    def test_short_key_unchanged(self):
        from plugins.memory.personal_assistant.system_diagnostics import mask_api_key
        result = mask_api_key("short")
        assert result == "short"

    def test_empty_key(self):
        from plugins.memory.personal_assistant.system_diagnostics import mask_api_key
        result = mask_api_key("")
        assert result == ""

    def test_none_key(self):
        from plugins.memory.personal_assistant.system_diagnostics import mask_api_key
        result = mask_api_key(None)
        assert result == ""

    def test_key_exactly_10_chars(self):
        from plugins.memory.personal_assistant.system_diagnostics import mask_api_key
        result = mask_api_key("1234567890")
        # 10 chars: first 6 = "123456", last 3 = "890" → "123456...890"
        assert result == "123456...890"


class TestIntegrationWithProvider:
    """Integration-style tests using a real in-memory SQLite database."""

    def test_health_check_with_real_db(self):
        """Test health check recognizes a healthy real database."""
        from plugins.memory.personal_assistant.system_diagnostics import run_health_check

        provider = MagicMock()
        provider.name = "personal_assistant"

        # Create real in-memory SQLite connection
        conn = sqlite3.connect(":memory:")
        conn.execute("CREATE TABLE IF NOT EXISTS test (id INTEGER)")
        provider._conn = conn
        provider._storage_path = ":memory:"
        provider._search_index_available = True
        provider._semantic_index_available = False
        provider._embedding_config = None
        provider._embedding_provider = None
        provider._llm_client = None
        provider._active_persona_key = None
        provider.locale = "zh"
        provider.get_embedding_status = lambda: {"success": True, "enabled": False, "provider_name": "disabled"}
        provider.get_llm_status = lambda: {"success": True, "enabled": False, "provider": "none"}
        provider.get_fts_status = lambda: {"success": True, "fts5_available": True, "document_count": 0}

        report = run_health_check(provider)
        assert report.checks["database"].status == "ok"
        assert "in-memory" in str(report.checks["database"].details).lower() or ":memory:" in str(report.checks["database"].details)

        conn.close()

    def test_health_check_embeddings_with_config(self):
        """Test health check uses embedding config when available."""
        from plugins.memory.personal_assistant.system_diagnostics import run_health_check
        from plugins.memory.personal_assistant.embeddings import EmbeddingConfig
        from unittest.mock import MagicMock

        provider = MagicMock()
        provider.name = "personal_assistant"
        provider._conn = MagicMock()
        provider._storage_path = "/tmp/test.db"
        provider._search_index_available = True
        provider._semantic_index_available = True
        provider._active_persona_key = "life_manager"
        provider.locale = "zh"

        config = EmbeddingConfig(
            enabled=True,
            provider="minimax",
            model="MiniMax-M2.7-highspeed",
        )
        provider._embedding_config = config

        ep = MagicMock()
        ep.name = "minimax"
        ep.model = "MiniMax-M2.7-highspeed"
        ep.is_available.return_value = True
        provider._embedding_provider = ep

        provider._llm_client = None
        provider.get_embedding_status = lambda: {
            "success": True, "enabled": True, "provider_name": "minimax",
            "provider_available": True, "model": "MiniMax-M2.7-highspeed",
            "semantic_index_count": 42,
        }
        provider.get_llm_status = lambda: {"success": True, "enabled": False, "provider": "none"}
        provider.get_fts_status = lambda: {"success": True, "fts5_available": True, "document_count": 100}

        report = run_health_check(provider)
        assert report.checks["embeddings"].status == "ok"
        assert "minimax" in str(report.checks["embeddings"].details).lower()


class TestBuildSystemConfig:
    """Tests for build_system_config function."""

    def test_builds_config_with_llm(self):
        from plugins.memory.personal_assistant.system_diagnostics import build_system_config
        from unittest.mock import MagicMock
        prov = MagicMock()
        prov.get_llm_status.return_value = {"enabled": True, "provider": "minimax"}
        prov.get_embedding_status.return_value = {"enabled": False, "provider_name": "disabled"}
        prov._active_persona_key = "intern"
        prov._search_index_available = True
        prov.handle_tool_call.return_value = '{"total_facts": 5}'

        config = build_system_config(prov)
        assert config["llm_enabled"] is True
        assert config["llm_provider"] == "minimax"
        assert config["persona_active"] is True
        assert config["persona_key"] == "intern"
        assert config["fts_available"] is True

    def test_builds_config_all_disabled(self):
        from plugins.memory.personal_assistant.system_diagnostics import build_system_config
        from unittest.mock import MagicMock
        prov = MagicMock()
        prov.get_llm_status.return_value = {"enabled": False, "provider": "none"}
        prov.get_embedding_status.return_value = {"enabled": False, "provider_name": "disabled"}
        prov._active_persona_key = None
        prov._search_index_available = False
        prov.handle_tool_call.side_effect = Exception("stats unavailable")

        config = build_system_config(prov)
        assert config["llm_enabled"] is False
        assert config["embeddings_enabled"] is False
        assert config["persona_active"] is False
        assert config["fts_available"] is False
        assert config["total_memories"] == 0  # Error fallback

    def test_builds_config_handles_llm_error(self):
        from plugins.memory.personal_assistant.system_diagnostics import build_system_config
        from unittest.mock import MagicMock
        prov = MagicMock()
        prov.get_llm_status.side_effect = Exception("LLM error")
        prov.get_embedding_status.return_value = {"enabled": False, "provider_name": "disabled"}
        prov._active_persona_key = None
        prov._search_index_available = True
        prov.handle_tool_call.return_value = '{"total_facts": 0}'

        config = build_system_config(prov)
        assert config["llm_enabled"] is False  # Fallback on error


class TestFormatHealthReportEdgeCases:
    """Edge cases for health report formatting."""

    def _make_report(self, status, checks_dict):
        from plugins.memory.personal_assistant.system_diagnostics import SystemHealthReport, CheckResult
        checks = {name: CheckResult(status=s, details=d) for name, (s, d) in checks_dict.items()}
        return SystemHealthReport(status=status, checks=checks, recommendations=[])

    def test_format_text_all_statuses(self):
        from plugins.memory.personal_assistant.system_diagnostics import format_health_report_text
        report = self._make_report("degraded", {
            "database": ("ok", {"path": "/tmp/db"}),
            "fts_index": ("warning", {"msg": "slow"}),
            "embeddings": ("error", {"msg": "failed"}),
            "llm": ("disabled", {}),
        })
        text = format_health_report_text(report)
        assert "[OK]" in text
        assert "[WARN]" in text
        assert "[ERR]" in text
        assert "[OFF]" in text

    def test_format_markdown_with_recommendations(self):
        from plugins.memory.personal_assistant.system_diagnostics import (
            format_health_report_markdown, SystemHealthReport, CheckResult,
        )
        report = SystemHealthReport(
            status="degraded",
            checks={"db": CheckResult(status="ok", details={})},
            recommendations=["Fix this", "Check that"],
        )
        md = format_health_report_markdown(report)
        assert "Fix this" in md
        assert "Check that" in md

    def test_format_json_roundtrip(self):
        from plugins.memory.personal_assistant.system_diagnostics import (
            format_health_report_json, SystemHealthReport, CheckResult,
        )
        report = SystemHealthReport(
            status="critical",
            checks={"db": CheckResult(status="error", details={"msg": "disk full"})},
            recommendations=["Free up disk space"],
        )
        json_str = format_health_report_json(report)
        import json
        data = json.loads(json_str)
        assert data["status"] == "critical"
        assert len(data["recommendations"]) == 1


class TestRunHealthCheckDeep:
    """Deeper health check scenarios."""

    def _make_mock_provider(self, **kwargs):
        from unittest.mock import MagicMock
        prov = MagicMock()
        prov.name = "personal_assistant"
        prov._conn = kwargs.get("_conn", MagicMock())
        prov._storage_path = kwargs.get("_storage_path", "/tmp/test.db")
        prov._search_index_available = kwargs.get("_search_index_available", True)
        prov._semantic_index_available = kwargs.get("_semantic_index_available", False)
        prov._active_persona_key = kwargs.get("_active_persona_key")
        prov.locale = kwargs.get("locale", "zh")

        # Mock embedding config
        ec = MagicMock()
        ec.enabled = kwargs.get("embedding_enabled", False)
        ec.provider = kwargs.get("embedding_provider", "fake")
        prov._embedding_config = ec

        # Mock embedding provider
        ep = MagicMock()
        ep.name = kwargs.get("ep_name", "fake")
        ep.model = kwargs.get("ep_model", "")
        ep.is_available.return_value = kwargs.get("ep_available", False)
        prov._embedding_provider = ep

        # Mock LLM
        prov._llm_client = kwargs.get("_llm_client")
        prov.get_embedding_status = kwargs.get("get_embedding_status",
            lambda: {"success": True, "enabled": kwargs.get("embedding_enabled", False),
                     "provider_name": kwargs.get("ep_name", "fake"),
                     "provider_available": kwargs.get("ep_available", False),
                     "semantic_index_count": 0})
        prov.get_llm_status = kwargs.get("get_llm_status",
            lambda: {"success": True, "enabled": kwargs.get("llm_enabled", False),
                     "provider": kwargs.get("llm_provider", "none"),
                     "client_available": kwargs.get("llm_available", False)})
        prov.get_fts_status = kwargs.get("get_fts_status",
            lambda: {"success": True, "fts5_available": True, "document_count": 0})
        return prov

    def test_embeddings_warning_when_configured_but_unavailable(self):
        from plugins.memory.personal_assistant.system_diagnostics import run_health_check
        prov = self._make_mock_provider(
            embedding_enabled=True, ep_name="minimax", ep_available=False,
            _conn=MagicMock(),
        )
        report = run_health_check(prov)
        assert report.checks["embeddings"].status == "warning"

    def test_llm_warning_when_configured_but_unavailable(self):
        from plugins.memory.personal_assistant.system_diagnostics import run_health_check
        prov = self._make_mock_provider(
            llm_enabled=True, llm_provider="minimax", llm_available=False,
            _conn=MagicMock(),
        )
        report = run_health_check(prov)
        assert report.checks["llm"].status == "warning"

    def test_fts_error_when_unavailable(self):
        from plugins.memory.personal_assistant.system_diagnostics import run_health_check
        prov = self._make_mock_provider(
            _search_index_available=False, _conn=MagicMock(),
        )
        report = run_health_check(prov)
        assert report.checks["fts_index"].status == "error"

    def test_recommendations_for_embeddings_disabled(self):
        from plugins.memory.personal_assistant.system_diagnostics import run_health_check
        prov = self._make_mock_provider(
            embedding_enabled=False, _conn=MagicMock(),
        )
        report = run_health_check(prov)
        # Should have at least one recommendation
        recs_lower = " ".join(report.recommendations).lower()
        assert "embed" in recs_lower or "语义" in " ".join(report.recommendations)

    def test_recommendations_for_llm_disabled(self):
        from plugins.memory.personal_assistant.system_diagnostics import run_health_check
        prov = self._make_mock_provider(
            llm_enabled=False, _conn=MagicMock(),
        )
        report = run_health_check(prov)
        recs_lower = " ".join(report.recommendations).lower()
        assert "llm" in recs_lower or "minimax" in recs_lower or "智能" in " ".join(report.recommendations)

    def test_recommendations_for_no_persona(self):
        from plugins.memory.personal_assistant.system_diagnostics import run_health_check
        prov = self._make_mock_provider(
            _active_persona_key=None, _conn=MagicMock(),
        )
        report = run_health_check(prov)
        recs = " ".join(report.recommendations)
        assert "persona" in recs.lower() or "人设" in recs
