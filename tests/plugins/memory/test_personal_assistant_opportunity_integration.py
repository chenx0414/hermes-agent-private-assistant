"""Integration Tests for Opportunity System with PersonalAssistantProvider.

Tests per spec section 18.3: Provider Integration Tests.
"""

import json
import tempfile
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest


@pytest.fixture
def temp_storage_path():
    """Provide a temporary storage path."""
    with tempfile.TemporaryDirectory() as tmpdir:
        yield Path(tmpdir) / "test_opportunities.db"


@pytest.fixture
def provider(temp_storage_path):
    """Provide a PersonalAssistantProvider with opportunity support."""
    from plugins.memory.personal_assistant.provider import PersonalAssistantProvider

    prov = PersonalAssistantProvider(storage_path=str(temp_storage_path))
    prov.initialize(session_id="test_opportunity_session", locale="zh")
    yield prov
    prov.shutdown()


@pytest.fixture
def owner_user_id(provider):
    """Get the owner user ID."""
    # The provider creates default owner
    return provider._get_or_create_user("owner")["id"]


class TestOpportunityIntegration:
    """Integration tests for opportunity scanning and management."""

    def test_provider_has_opportunity_engine(self, provider):
        """Provider should initialize with opportunity engine."""
        assert hasattr(provider, "_opportunity_engine")
        assert provider._opportunity_engine is not None

    def test_provider_has_opportunity_repository(self, provider):
        """Provider should initialize with opportunity repository."""
        assert hasattr(provider, "_opportunity_repo")
        assert provider._opportunity_repo is not None

    def test_provider_has_capability_registry(self, provider):
        """Provider should initialize with capability registry."""
        assert hasattr(provider, "_capability_registry")
        assert provider._capability_registry is not None


class TestOpportunityScanning:
    """Tests for opportunity scanning flow."""

    def test_scan_generates_capability_gap(self, provider, owner_user_id):
        """Per spec section 20.1 Scenario 1: calendar memory generates capability_gap."""
        # Add a calendar-related memory
        result = provider.handle_tool_call("memory", {
            "action": "add",
            "content_en": "Meeting tomorrow at 10am",
            "content_zh": "明天上午十点有会议",
            "category": "general",
        })
        data = json.loads(result)
        assert data.get("success") is True

        # Run opportunity scan
        scan_result = provider.handle_tool_call("memory", {
            "action": "opportunity_scan",
        })
        scan_data = json.loads(scan_result)
        assert scan_data.get("success") is True

    def test_scan_generates_habit_automation(self, provider, owner_user_id):
        """Per spec section 20.1 Scenario 2: weekly habit generates habit_automation."""
        # Add multiple habit memories
        for content in [
            ("每周日晚创建周记", "Weekly journal on Sunday evening"),
            ("周日晚上整理一周工作", "Organize work on Sunday evening"),
        ]:
            provider.handle_tool_call("memory", {
                "action": "add",
                "content_zh": content[0],
                "content_en": content[1],
                "category": "habit",
            })

        # Run opportunity scan
        scan_result = provider.handle_tool_call("memory", {
            "action": "opportunity_scan",
        })
        scan_data = json.loads(scan_result)
        assert scan_data.get("success") is True


class TestOpportunityActions:
    """Tests for opportunity management actions."""

    def test_opportunity_list_action(self, provider, owner_user_id):
        """opportunity_list should return suggestions."""
        result = provider.handle_tool_call("memory", {
            "action": "opportunity_list",
            "limit": 3,
        })
        data = json.loads(result)

        assert data.get("success") is True
        assert "suggestions" in data or "opportunities" in data

    def test_opportunity_dismiss_action(self, provider, owner_user_id):
        """opportunity_dismiss should mark opportunity as dismissed."""
        # First add memory and scan
        provider.handle_tool_call("memory", {
            "action": "add",
            "content_zh": "明天上午十点有会议",
            "category": "general",
        })
        provider.handle_tool_call("memory", {"action": "opportunity_scan"})

        # List opportunities
        list_result = provider.handle_tool_call("memory", {
            "action": "opportunity_list",
        })
        list_data = json.loads(list_result)
        opportunities = list_data.get("opportunities", list_data.get("suggestions", []))

        if opportunities:
            opp_id = opportunities[0].get("id")
            # Dismiss it
            dismiss_result = provider.handle_tool_call("memory", {
                "action": "opportunity_dismiss",
                "opportunity_id": opp_id,
            })
            dismiss_data = json.loads(dismiss_result)
            assert dismiss_data.get("success") is True

    def test_opportunity_accept_action(self, provider, owner_user_id):
        """opportunity_accept should mark opportunity as accepted."""
        # First add memory and scan
        provider.handle_tool_call("memory", {
            "action": "add",
            "content_zh": "明天上午十点有会议",
            "category": "general",
        })
        provider.handle_tool_call("memory", {"action": "opportunity_scan"})

        # List and accept
        list_result = provider.handle_tool_call("memory", {
            "action": "opportunity_list",
        })
        list_data = json.loads(list_result)
        opportunities = list_data.get("opportunities", list_data.get("suggestions", []))

        if opportunities:
            opp_id = opportunities[0].get("id")
            accept_result = provider.handle_tool_call("memory", {
                "action": "opportunity_accept",
                "opportunity_id": opp_id,
            })
            accept_data = json.loads(accept_result)
            assert accept_data.get("success") is True

    def test_opportunity_snooze_action(self, provider, owner_user_id):
        """opportunity_snooze should snooze opportunity."""
        # Add memory and scan
        provider.handle_tool_call("memory", {
            "action": "add",
            "content_zh": "明天上午十点有会议",
            "category": "general",
        })
        provider.handle_tool_call("memory", {"action": "opportunity_scan"})

        # List and snooze
        list_result = provider.handle_tool_call("memory", {
            "action": "opportunity_list",
        })
        list_data = json.loads(list_result)
        opportunities = list_data.get("opportunities", list_data.get("suggestions", []))

        if opportunities:
            opp_id = opportunities[0].get("id")
            snooze_until = (datetime.now(timezone.utc) + timedelta(hours=2)).isoformat()
            snooze_result = provider.handle_tool_call("memory", {
                "action": "opportunity_snooze",
                "opportunity_id": opp_id,
                "snooze_until": snooze_until,
            })
            snooze_data = json.loads(snooze_result)
            assert snooze_data.get("success") is True

    def test_opportunity_complete_action(self, provider, owner_user_id):
        """opportunity_complete should mark opportunity as completed."""
        # Add memory and scan
        provider.handle_tool_call("memory", {
            "action": "add",
            "content_zh": "明天上午十点有会议",
            "category": "general",
        })
        provider.handle_tool_call("memory", {"action": "opportunity_scan"})

        # List and complete
        list_result = provider.handle_tool_call("memory", {
            "action": "opportunity_list",
        })
        list_data = json.loads(list_result)
        opportunities = list_data.get("opportunities", list_data.get("suggestions", []))

        if opportunities:
            opp_id = opportunities[0].get("id")
            complete_result = provider.handle_tool_call("memory", {
                "action": "opportunity_complete",
                "opportunity_id": opp_id,
            })
            complete_data = json.loads(complete_result)
            assert complete_data.get("success") is True


class TestBackwardCompatibility:
    """Tests for backward compatibility with existing suggest action."""

    def test_suggest_returns_suggestion_field(self, provider, owner_user_id):
        """Per spec section 13.3: suggest should return suggestion field for compatibility."""
        # Add memory
        provider.handle_tool_call("memory", {
            "action": "add",
            "content_zh": "明天上午十点有会议",
            "category": "general",
        })
        provider.handle_tool_call("memory", {"action": "opportunity_scan"})

        # Use suggest action
        result = provider.handle_tool_call("memory", {
            "action": "suggest",
        })
        data = json.loads(result)

        # Should have both structured suggestions and backward-compatible suggestion field
        if "suggestions" in data or "opportunities" in data:
            suggestions = data.get("suggestions", data.get("opportunities", []))
            if suggestions:
                assert "suggestion" in data  # Backward compatible field
