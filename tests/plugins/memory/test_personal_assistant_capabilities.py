"""TDD Tests for CapabilityRegistry.

Tests per spec section 9.
"""

import pytest


class TestToolCapability:
    """Tests for ToolCapability dataclass."""

    def test_tool_capability_creation(self):
        """Create a ToolCapability."""
        from plugins.memory.personal_assistant.capabilities import ToolCapability

        cap = ToolCapability(
            name="calendar.write",
            available=True,
            provider="google_calendar",
            risk_level="medium",
        )

        assert cap.name == "calendar.write"
        assert cap.available is True
        assert cap.provider == "google_calendar"
        assert cap.risk_level == "medium"

    def test_tool_capability_defaults(self):
        """Default values per spec section 9.2."""
        from plugins.memory.personal_assistant.capabilities import ToolCapability

        cap = ToolCapability(name="test.tool", available=False)

        assert cap.provider is None
        assert cap.setup_hint is None
        assert cap.risk_level == "low"


class TestCapabilitySnapshot:
    """Tests for CapabilitySnapshot."""

    @pytest.fixture
    def snapshot(self):
        """Create a CapabilitySnapshot for testing."""
        from plugins.memory.personal_assistant.capabilities import (
            CapabilitySnapshot,
            ToolCapability,
        )

        caps = {
            "calendar.write": ToolCapability(name="calendar.write", available=False),
            "calendar.read": ToolCapability(name="calendar.read", available=True),
            "automation.create": ToolCapability(name="automation.create", available=True),
        }
        return CapabilitySnapshot(capabilities=caps)

    def test_has_capability(self, snapshot):
        """Check if capability is available."""
        assert snapshot.has("calendar.read") is True
        assert snapshot.has("calendar.write") is False
        assert snapshot.has("unknown.tool") is False

    def test_missing_capabilities(self, snapshot):
        """Check missing capabilities."""
        required = ["calendar.write", "email.send", "calendar.read"]
        missing = snapshot.missing(required)

        assert "calendar.write" in missing
        assert "email.send" in missing
        assert "calendar.read" not in missing

    def test_empty_required(self, snapshot):
        """Empty required list returns empty missing."""
        missing = snapshot.missing([])
        assert missing == ()

    def test_capability_access(self, snapshot):
        """Access capability by name."""
        cap = snapshot.capabilities.get("calendar.read")
        assert cap is not None
        assert cap.available is True


class TestCapabilityRegistry:
    """Tests for CapabilityRegistry."""

    @pytest.fixture
    def registry(self):
        """Create a CapabilityRegistry for testing."""
        from plugins.memory.personal_assistant.capabilities import CapabilityRegistry
        return CapabilityRegistry()

    def test_default_capabilities(self, registry):
        """Default capabilities defined per spec section 9.2."""
        snapshot = registry.get_snapshot()

        # Should have default capability definitions
        assert "calendar.read" in snapshot.capabilities
        assert "calendar.write" in snapshot.capabilities
        assert "automation.create" in snapshot.capabilities

    def test_default_available_false(self, registry):
        """Unknown capabilities default to unavailable."""
        snapshot = registry.get_snapshot()
        assert snapshot.has("totally.unknown.tool") is False

    def test_register_capability(self, registry):
        """Register a new capability."""
        from plugins.memory.personal_assistant.capabilities import ToolCapability

        registry.register(
            ToolCapability(name="github.issue.create", available=True, provider="github")
        )

        snapshot = registry.get_snapshot()
        assert snapshot.has("github.issue.create") is True
        assert snapshot.capabilities["github.issue.create"].provider == "github"

    def test_update_capability(self, registry):
        """Update an existing capability."""
        from plugins.memory.personal_assistant.capabilities import ToolCapability

        # Initially unavailable
        snapshot = registry.get_snapshot()
        assert snapshot.has("new.tool") is False

        # Register as available
        registry.register(
            ToolCapability(name="new.tool", available=True)
        )

        snapshot = registry.get_snapshot()
        assert snapshot.has("new.tool") is True

    def test_set_available(self, registry):
        """Mark capability as available."""
        from plugins.memory.personal_assistant.capabilities import ToolCapability

        # Register first
        registry.register(ToolCapability(name="test.tool", available=False))

        # Then make available
        registry.set_available("test.tool", True)

        snapshot = registry.get_snapshot()
        assert snapshot.has("test.tool") is True

    def test_missing_returns_tuple(self, registry):
        """missing() returns a tuple per spec section 9.4."""
        snapshot = registry.get_snapshot()
        result = snapshot.missing(["calendar.write", "email.send"])

        assert isinstance(result, tuple)

    def test_from_tool_schemas(self, registry):
        """Create capabilities from tool schemas."""
        schemas = [
            {"name": "my_tool", "description": "Does something"},
            {"name": "another_tool"},
        ]

        registry.from_tool_schemas(schemas)

        snapshot = registry.get_snapshot()
        assert snapshot.has("my_tool") is True
        assert snapshot.has("another_tool") is True

    def test_from_tool_schemas_no_duplicates(self, registry):
        """from_tool_schemas doesn't duplicate existing."""
        from plugins.memory.personal_assistant.capabilities import ToolCapability

        # Register with provider
        registry.register(
            ToolCapability(name="my_tool", available=True, provider="original")
        )

        # Should not overwrite with new schema
        schemas = [{"name": "my_tool"}]
        registry.from_tool_schemas(schemas)

        snapshot = registry.get_snapshot()
        # Should preserve original
        assert snapshot.capabilities["my_tool"].provider == "original"

    def test_get_all_available(self, registry):
        """Get list of all available capabilities."""
        from plugins.memory.personal_assistant.capabilities import ToolCapability

        registry.register(ToolCapability(name="tool.1", available=True))
        registry.register(ToolCapability(name="tool.2", available=True))
        registry.register(ToolCapability(name="tool.3", available=False))

        available = registry.get_all_available()

        assert "tool.1" in available
        assert "tool.2" in available
        assert "tool.3" not in available


class TestCapabilityDetection:
    """Tests for capability detection from MemoryManager."""

    def test_detect_from_memory_manager(self):
        """Detect capabilities from MemoryManager tool names."""
        from plugins.memory.personal_assistant.capabilities import CapabilityRegistry

        class MockMemoryManager:
            def get_all_tool_names(self):
                return ["personal_assistant", "another_tool"]

        registry = CapabilityRegistry()
        registry.detect_from_memory_manager(MockMemoryManager())

        snapshot = registry.get_snapshot()
        # Tools from MemoryManager are available
        assert snapshot.has("personal_assistant") is True
        assert snapshot.has("another_tool") is True

    def test_detect_handles_missing_memory_manager(self):
        """Handle case where MemoryManager is not available."""
        from plugins.memory.personal_assistant.capabilities import CapabilityRegistry

        registry = CapabilityRegistry()
        # Should not raise
        registry.detect_from_memory_manager(None)
