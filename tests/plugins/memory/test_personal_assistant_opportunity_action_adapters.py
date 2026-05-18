"""TDD Tests for Adapter Protocol + Registry per spec Phase 2.

Tests cover:
1. Registry can register an adapter
2. Registry can get adapter by capability
3. Unavailable adapter -> ToolCapability(available=False)
4. Available adapter -> ToolCapability(available=True)
5. Duplicate capability: last registered wins
"""

import pytest
from dataclasses import dataclass
from typing import Any

from plugins.memory.personal_assistant.opportunity_action_adapters import (
    AdapterExecutionResult,
    OpportunityActionAdapterRegistry,
    OpportunityActionAdapter,
)
from plugins.memory.personal_assistant.capabilities import ToolCapability


# Helper adapters for testing


class AvailableTestAdapter:
    """Test adapter that reports available."""

    capability_name = "test.capability"
    provider_name = "test_provider"

    @property
    def capability(self) -> str:
        return self.capability_name

    @property
    def provider(self) -> str:
        return self.provider_name

    def is_available(self) -> bool:
        return True

    def describe_capability(self) -> ToolCapability:
        return ToolCapability(
            name=self.capability,
            available=True,
            provider=self.provider,
            risk_level="low",
        )

    def execute(self, action: Any) -> AdapterExecutionResult:
        return AdapterExecutionResult(
            success=True,
            status="completed",
            message="Test adapter executed",
            result={"test": True},
        )


class UnavailableTestAdapter:
    """Test adapter that reports unavailable."""

    capability_name = "test.unavailable"
    provider_name = "test_provider"

    @property
    def capability(self) -> str:
        return self.capability_name

    @property
    def provider(self) -> str:
        return self.provider_name

    def is_available(self) -> bool:
        return False

    def describe_capability(self) -> ToolCapability:
        return ToolCapability(
            name=self.capability,
            available=False,
            provider=self.provider,
            risk_level="medium",
            setup_hint="Configure test capability",
        )

    def execute(self, action: Any) -> AdapterExecutionResult:
        return AdapterExecutionResult(
            success=False,
            status="needs_setup",
            message="Not available",
            missing_capabilities=(self.capability,),
        )


class TestAdapterExecutionResult:
    """Tests for AdapterExecutionResult dataclass."""

    def test_success_result(self):
        """Success result should store fields correctly."""
        result = AdapterExecutionResult(
            success=True,
            status="completed",
            message="Done",
            result={"job_id": "abc123"},
        )
        assert result.success is True
        assert result.status == "completed"
        assert result.message == "Done"
        assert result.result == {"job_id": "abc123"}
        assert result.error is None
        assert result.missing_capabilities == ()

    def test_error_result(self):
        """Error result should store error fields correctly."""
        result = AdapterExecutionResult(
            success=False,
            status="failed",
            message="Something went wrong",
            error={"code": "execution_error"},
            missing_capabilities=("test.missing",),
        )
        assert result.success is False
        assert result.status == "failed"
        assert result.error == {"code": "execution_error"}
        assert result.missing_capabilities == ("test.missing",)


class TestOpportunityActionAdapterRegistry:
    """Tests for OpportunityActionAdapterRegistry."""

    def test_register_and_get_adapter(self):
        """Registry should store and retrieve an adapter by capability."""
        registry = OpportunityActionAdapterRegistry()
        adapter = AvailableTestAdapter()
        registry.register(adapter)

        retrieved = registry.get("test.capability")
        assert retrieved is not None
        assert retrieved.capability == "test.capability"
        assert retrieved.provider == "test_provider"
        assert retrieved.is_available() is True

    def test_get_nonexistent_adapter_returns_none(self):
        """Getting a nonexistent capability should return None."""
        registry = OpportunityActionAdapterRegistry()
        assert registry.get("nonexistent.capability") is None

    def test_duplicate_capability_overwrites(self):
        """Duplicate capability should be overwritten by last registered."""
        registry = OpportunityActionAdapterRegistry()

        first = AvailableTestAdapter()
        registry.register(first)

        class OverrideAdapter:
            capability_name = "test.capability"
            provider_name = "override_provider"

            @property
            def capability(self) -> str:
                return "test.capability"

            @property
            def provider(self) -> str:
                return "override_provider"

            def is_available(self) -> bool:
                return False

            def describe_capability(self) -> ToolCapability:
                return ToolCapability(name="test.capability", available=False)

            def execute(self, action: Any) -> AdapterExecutionResult:
                return AdapterExecutionResult(
                    success=False, status="blocked", message="Overridden"
                )

        registry.register(OverrideAdapter())

        retrieved = registry.get("test.capability")
        assert retrieved.provider == "override_provider"
        assert retrieved.is_available() is False

    def test_registry_list_capabilities(self):
        """Registry should list all registered capabilities."""
        registry = OpportunityActionAdapterRegistry()
        registry.register(AvailableTestAdapter())
        registry.register(UnavailableTestAdapter())

        caps = registry.list_capabilities()
        assert "test.capability" in caps
        assert "test.unavailable" in caps
        assert len(caps) == 2

    def test_available_adapter_describe_capability(self):
        """Available adapter should produce ToolCapability(available=True)."""
        registry = OpportunityActionAdapterRegistry()
        adapter = AvailableTestAdapter()
        registry.register(adapter)

        caps = registry.describe_capabilities()
        cap = caps.get("test.capability")
        assert cap is not None
        assert cap.available is True
        assert cap.provider == "test_provider"
        assert cap.risk_level == "low"

    def test_unavailable_adapter_describe_capability(self):
        """Unavailable adapter should produce ToolCapability(available=False)."""
        registry = OpportunityActionAdapterRegistry()
        adapter = UnavailableTestAdapter()
        registry.register(adapter)

        caps = registry.describe_capabilities()
        cap = caps.get("test.unavailable")
        assert cap is not None
        assert cap.available is False
        assert cap.setup_hint == "Configure test capability"

    def test_has_capability(self):
        """Registry should report whether a capability is registered."""
        registry = OpportunityActionAdapterRegistry()
        registry.register(AvailableTestAdapter())

        assert registry.has("test.capability") is True
        assert registry.has("nonexistent") is False

    def test_empty_registry_describe(self):
        """Empty registry should return empty dicts."""
        registry = OpportunityActionAdapterRegistry()
        assert registry.list_capabilities() == {}
        assert registry.describe_capabilities() == {}
