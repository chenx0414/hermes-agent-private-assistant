"""Capability Registry for detecting available tools.

Per spec section 9.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass, field
from typing import Any, Iterable, Mapping

from .opportunity_models import OpportunityContext

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class ToolCapability:
    """Represents a tool capability per spec section 9.2."""

    name: str
    available: bool
    provider: str | None = None
    setup_hint: str | None = None
    risk_level: str = "low"


@dataclass(frozen=True)
class CapabilitySnapshot:
    """Snapshot of capabilities for a context per spec section 9.4."""

    capabilities: Mapping[str, ToolCapability]

    def has(self, capability: str) -> bool:
        """Check if capability is available."""
        cap = self.capabilities.get(capability)
        if cap is None:
            return False
        return cap.available

    def get_available(self) -> tuple[str, ...]:
        """Return all currently available capability names.

        Per spec section 12.3: used by planner to compute missing capabilities.
        """
        return tuple(
            name for name, cap in self.capabilities.items()
            if cap.available
        )

    def missing(self, required: Iterable[str]) -> tuple[str, ...]:
        """Return missing capabilities that are not available.

        Per spec section 9.4.
        """
        result = []
        for cap_name in required:
            if not self.has(cap_name):
                result.append(cap_name)
        return tuple(result)


class CapabilityRegistry:
    """Registry for detecting and managing available capabilities.

    Per spec section 9.
    """

    # Default capability definitions per spec section 9.2
    DEFAULT_CAPABILITIES: dict[str, dict] = {
        "calendar.read": {
            "available": False,
            "risk_level": "low",
            "setup_hint": "Configure a calendar integration",
        },
        "calendar.write": {
            "available": False,
            "risk_level": "medium",
            "setup_hint": "Configure a calendar integration with write access",
        },
        "automation.create": {
            "available": False,
            "risk_level": "medium",
            "setup_hint": "Enable automation capabilities",
        },
        "email.read": {
            "available": False,
            "risk_level": "low",
            "setup_hint": "Configure an email integration",
        },
        "email.send": {
            "available": False,
            "risk_level": "high",
            "setup_hint": "Configure an email integration with send access",
        },
        "github.issue.create": {
            "available": False,
            "risk_level": "medium",
            "setup_hint": "Configure GitHub integration",
        },
        "github.pr.review": {
            "available": False,
            "risk_level": "medium",
            "setup_hint": "Configure GitHub integration",
        },
        "filesystem.write": {
            "available": False,
            "risk_level": "medium",
            "setup_hint": "Enable filesystem write access",
        },
        "shell.run": {
            "available": False,
            "risk_level": "high",
            "setup_hint": "Enable shell access",
        },
        "memory.write": {
            "available": True,  # Always available for memory plugin
            "risk_level": "low",
        },
        "memory.search": {
            "available": True,  # Always available for memory plugin
            "risk_level": "low",
        },
        "browser.open": {
            "available": False,
            "risk_level": "medium",
            "setup_hint": "Configure browser integration",
        },
        "document.edit": {
            "available": False,
            "risk_level": "medium",
            "setup_hint": "Configure document editing integration",
        },
    }

    def __init__(self) -> None:
        """Initialize the registry with default capabilities."""
        self._capabilities: dict[str, ToolCapability] = {}
        for name, config in self.DEFAULT_CAPABILITIES.items():
            self._capabilities[name] = ToolCapability(
                name=name,
                available=config.get("available", False),
                risk_level=config.get("risk_level", "low"),
                setup_hint=config.get("setup_hint"),
            )

    def get_snapshot(self) -> CapabilitySnapshot:
        """Get a snapshot of current capabilities.

        Per spec section 9.4.
        """
        return CapabilitySnapshot(capabilities=self._capabilities)

    def register(self, capability: ToolCapability) -> None:
        """Register or update a capability."""
        self._capabilities[capability.name] = capability

    def set_available(self, name: str, available: bool) -> None:
        """Mark a capability as available or unavailable."""
        existing = self._capabilities.get(name)
        if existing:
            self._capabilities[name] = ToolCapability(
                name=name,
                available=available,
                provider=existing.provider,
                setup_hint=existing.setup_hint,
                risk_level=existing.risk_level,
            )
        else:
            self._capabilities[name] = ToolCapability(
                name=name,
                available=available,
            )

    def from_tool_schemas(self, schemas: list[dict]) -> None:
        """Register capabilities from tool schemas.

        Per spec section 9.3: AIAgent tool schemas.
        """
        for schema in schemas:
            name = schema.get("name", "")
            if not name:
                continue

            # Don't overwrite if already registered with specific provider
            existing = self._capabilities.get(name)
            if existing and existing.provider:
                continue

            self._capabilities[name] = ToolCapability(
                name=name,
                available=True,
                risk_level="low",
            )

    def detect_from_memory_manager(self, memory_manager: Any) -> None:
        """Detect capabilities from MemoryManager.

        Per spec section 9.3: MemoryManager.get_all_tool_names().

        This is lightweight and has no side effects per spec.
        """
        if memory_manager is None:
            return

        try:
            tool_names = memory_manager.get_all_tool_names()
            if tool_names:
                self.from_tool_schemas([{"name": name} for name in tool_names])
        except Exception:
            # Per spec: capability detection must be lightweight
            pass

    def register_adapter_capabilities(
        self,
        adapters: Iterable[Any],
    ) -> None:
        """Register capabilities from opportunity action adapters.

        Per spec section 7.5: each adapter's describe_capability() result
        is registered into the capability registry.

        Args:
            adapters: Iterable of OpportunityActionAdapter instances.
        """
        for adapter in adapters:
            try:
                cap = adapter.describe_capability()
                self.register(cap)
            except Exception:
                logger.warning(f"Failed to register capability from {adapter}")

    def get_all_available(self) -> tuple[str, ...]:
        """Get all available capability names."""
        return tuple(
            name
            for name, cap in self._capabilities.items()
            if cap.available
        )

    def get_capability(self, name: str) -> ToolCapability | None:
        """Get a specific capability."""
        return self._capabilities.get(name)
