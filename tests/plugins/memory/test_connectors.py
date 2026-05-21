"""Tests for Phase 6.2-6.3 connectors and MCP ecosystem."""

import pytest


class TestConnectors:
    def test_github_connector_not_configured_without_env(self):
        from plugins.memory.personal_assistant.services.connectors import GitHubConnector
        gc = GitHubConnector(token="", username="")
        assert gc.is_configured() is False
        assert gc.fetch() == []

    def test_github_connector_configured_with_params(self):
        from plugins.memory.personal_assistant.services.connectors import GitHubConnector
        gc = GitHubConnector(token="fake_token", username="fake_user")
        assert gc.is_configured() is True

    def test_calendar_connector_always_configured(self):
        from plugins.memory.personal_assistant.services.connectors import CalendarConnector
        cc = CalendarConnector()
        assert cc.is_configured() is True

    def test_notion_connector_not_configured_without_env(self):
        from plugins.memory.personal_assistant.services.connectors import NotionConnector
        nc = NotionConnector(api_key="", database_id="")
        assert nc.is_configured() is False
        assert nc.fetch() == []

    def test_notion_connector_configured_with_key(self):
        from plugins.memory.personal_assistant.services.connectors import NotionConnector
        nc = NotionConnector(api_key="secret_123", database_id="db_456")
        assert nc.is_configured() is True


class TestConnectorRegistry:
    def test_create_default_registry(self):
        from plugins.memory.personal_assistant.services.connectors import ConnectorRegistry
        registry = ConnectorRegistry.create_default()
        all_connectors = registry.list_all()
        assert len(all_connectors) == 3
        names = [c["name"] for c in all_connectors]
        assert "github" in names
        assert "calendar" in names
        assert "notion" in names

    def test_list_configured(self):
        from plugins.memory.personal_assistant.services.connectors import (
            ConnectorRegistry, GitHubConnector, CalendarConnector
        )
        registry = ConnectorRegistry()
        registry.register(GitHubConnector(token="", username=""))
        registry.register(CalendarConnector())
        configured = registry.list_configured()
        assert "github" not in configured
        assert "calendar" in configured

    def test_fetch_all_skips_unconfigured(self):
        from plugins.memory.personal_assistant.services.connectors import (
            ConnectorRegistry, GitHubConnector, CalendarConnector
        )
        registry = ConnectorRegistry()
        registry.register(GitHubConnector(token="", username=""))
        registry.register(CalendarConnector())
        results = registry.fetch_all()
        assert "github" not in results
        # calendar may return empty but should be called


class TestMCPEcosystem:
    def test_migration_guide(self):
        from plugins.memory.personal_assistant.services.connectors import create_mcp_sdk_migration_guide
        guide = create_mcp_sdk_migration_guide()
        assert "MCP SDK" in guide
        assert "migration" in guide.lower()

    def test_mcp_resources(self):
        from plugins.memory.personal_assistant.services.connectors import create_mcp_resources
        resources = create_mcp_resources()
        assert len(resources) >= 4
        # Check that URIs follow the expected pattern
        uris = [r["uri"] for r in resources]
        assert any("hermes://" in uri for uri in uris)
        assert any("dream" in uri for uri in uris)
        assert any("health" in uri for uri in uris)

    def test_mcp_prompts(self):
        from plugins.memory.personal_assistant.services.connectors import create_mcp_prompts
        prompts = create_mcp_prompts()
        assert len(prompts) >= 3
        assert any("person" in p["name"] for p in prompts)
        assert any("contradiction" in p["name"] for p in prompts)


class TestDataSourceConnectorConvert:
    def test_convert_to_memories(self):
        from plugins.memory.personal_assistant.services.connectors import DataSourceConnector

        class TestConnector(DataSourceConnector):
            name = "test"
            def is_configured(self):
                return True
            def fetch(self, **kwargs):
                return []

        tc = TestConnector()
        items = [
            {"title": "Test item", "summary": "Test summary", "category": "project",
             "recorded_at": "2026-01-01", "url": "https://example.com"},
        ]
        memories = tc.convert_to_memories(items)
        assert len(memories) == 1
        assert memories[0]["source"] == "test"
        assert memories[0]["source_url"] == "https://example.com"
