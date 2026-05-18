"""Opportunity Action Adapters - Protocol, Registry, and real adapters.

Per spec section 6.2 and 7.1: defines the adapter protocol, registry,
and implementations including HermesAutomationAdapter.
"""

from __future__ import annotations

import logging
import re
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any, Mapping, Protocol

from .capabilities import ToolCapability
from .opportunity_actions import OpportunityAction
from .opportunity_schedule import ScheduleNormalizer

logger = logging.getLogger(__name__)

# Security: sensitive pattern detection (spec section 11.4)
SENSITIVE_PATTERNS = re.compile(
    r"(api[_-]?key|secret|token|password|sk-\w+|Bearer\s+\w+)",
    re.IGNORECASE,
)

# Max lengths per spec section 11.3
MAX_PROMPT_LENGTH = 2000
MAX_TITLE_LENGTH = 120


@dataclass(frozen=True)
class AdapterExecutionResult:
    """Result of executing an adapter action.

    Per spec section 7.1: standardized result format for all adapters.
    """

    success: bool
    status: str
    message: str
    result: Mapping[str, Any] = field(default_factory=dict)
    error: Mapping[str, Any] | None = None
    missing_capabilities: tuple[str, ...] = ()


class OpportunityActionAdapter(Protocol):
    """Protocol for opportunity action adapters per spec section 7.1."""

    @property
    def capability(self) -> str:
        """The capability this adapter provides."""
        ...

    @property
    def provider(self) -> str:
        """The provider name for this adapter."""
        ...

    def is_available(self) -> bool:
        """Check if the adapter is currently available."""
        ...

    def describe_capability(self) -> ToolCapability:
        """Return a ToolCapability describing this adapter."""
        ...

    def execute(self, action: OpportunityAction) -> AdapterExecutionResult:
        """Execute an opportunity action through this adapter."""
        ...


class OpportunityActionAdapterRegistry:
    """Registry for opportunity action adapters.

    Per spec section 7.2: maps capability names to adapter instances.
    Duplicate capabilities are overwritten by the last registered adapter.
    """

    def __init__(self) -> None:
        self._adapters: dict[str, OpportunityActionAdapter] = {}

    def register(self, adapter: OpportunityActionAdapter) -> None:
        """Register an adapter.

        Per spec: duplicate capability overwrites previous registration
        (last registered wins, per Phase 2 test requirement).
        """
        self._adapters[adapter.capability] = adapter

    def get(self, capability: str) -> OpportunityActionAdapter | None:
        """Get an adapter by capability name."""
        return self._adapters.get(capability)

    def has(self, capability: str) -> bool:
        """Check if a capability has a registered adapter."""
        return capability in self._adapters

    def list_capabilities(self) -> dict[str, str]:
        """List all registered capabilities and their providers."""
        return {
            name: adapter.provider
            for name, adapter in self._adapters.items()
        }

    def describe_capabilities(self) -> dict[str, ToolCapability]:
        """Get ToolCapability descriptions for all registered adapters."""
        return {
            name: adapter.describe_capability()
            for name, adapter in self._adapters.items()
        }

    @classmethod
    def default(cls) -> OpportunityActionAdapterRegistry:
        """Create a registry with default adapters.

        Per spec section 7.3: MVP starts with no real adapters by default
        so that automation.create reports as unavailable.
        """
        return cls()


class HermesAutomationAdapter:
    """Real Hermes cron automation adapter.

    Per spec section 9: creates Hermes cron jobs for habit automation.
    """

    def __init__(self, cron_service: Any = None) -> None:
        """Initialize the HermesAutomationAdapter.

        Args:
            cron_service: Optional cron service mock for testing.
                         When None, tries to import real cron.jobs.
        """
        self._cron_service = cron_service
        self._capability_name = "automation.create"
        self._provider_name = "hermes_cron"

    @property
    def capability(self) -> str:
        return self._capability_name

    @property
    def provider(self) -> str:
        return self._provider_name

    def is_available(self) -> bool:
        """Check if the adapter is available.

        Per spec section 9.1: checks if cron service is available
        (either injected for testing or real cron.jobs importable).
        """
        if self._cron_service is not None:
            return True
        return self._can_import_cron()

    def describe_capability(self) -> ToolCapability:
        """Describe this adapter's capability.

        Per spec section 7.5: returns ToolCapability with availability.
        """
        return ToolCapability(
            name=self._capability_name,
            available=self.is_available(),
            provider=self._provider_name,
            risk_level="medium",
            setup_hint="Hermes cron is available" if self.is_available()
            else "Enable Hermes cron automation",
        )

    def execute(self, action: OpportunityAction) -> AdapterExecutionResult:
        """Execute an automation.create action.

        Per spec section 9.2: creates a cron job via cron.jobs.create_job().
        """
        if action.action_type != "create_automation":
            return AdapterExecutionResult(
                success=False,
                status="blocked",
                message=f"Invalid action type: {action.action_type}",
                error={"code": "invalid_action_type",
                       "message": f"Expected create_automation, got {action.action_type}"},
            )

        if action.execution_mode != "automation_create":
            return AdapterExecutionResult(
                success=False,
                status="blocked",
                message=f"Invalid execution mode: {action.execution_mode}",
                error={"code": "invalid_execution_mode"},
            )

        # Extract arguments
        arguments = action.arguments
        title = arguments.get("title", action.title)
        prompt = arguments.get("prompt", action.description)
        schedule_hint = arguments.get("schedule_hint", {})

        # Sanitize title (spec section 11.3)
        truncated = False
        if len(title) > MAX_TITLE_LENGTH:
            title = title[:MAX_TITLE_LENGTH]
            truncated = True
        if len(prompt) > MAX_PROMPT_LENGTH:
            prompt = prompt[:MAX_PROMPT_LENGTH]
            truncated = True

        # Check for sensitive patterns (spec section 11.4)
        if SENSITIVE_PATTERNS.search(prompt):
            return AdapterExecutionResult(
                success=False,
                status="blocked",
                message="Prompt contains sensitive patterns and was rejected",
                error={"code": "sensitive_prompt_rejected"},
            )

        # Normalize schedule hint
        normalized = ScheduleNormalizer.normalize(schedule_hint)
        if not normalized["success"]:
            return AdapterExecutionResult(
                success=False,
                status="blocked",
                message=normalized.get("error", {}).get("message", "Invalid schedule"),
                error=dict(normalized.get("error", {})),
            )

        schedule = normalized["schedule"]
        schedule_display = normalized.get("display", schedule)

        # Check for existing job with same action_key (idempotency, spec section 10.2)
        existing_job = self._find_existing_job(action.action_key)
        if existing_job:
            return AdapterExecutionResult(
                success=True,
                status="completed",
                message="Automation already exists",
                result={
                    "adapter": self._provider_name,
                    "capability": self._capability_name,
                    "cron_job_id": existing_job["id"],
                    "already_exists": True,
                    "schedule": existing_job.get("schedule_display", schedule),
                    "schedule_display": existing_job.get("schedule_display", schedule_display),
                    "next_run_at": existing_job.get("next_run_at"),
                },
            )

        # Create the cron job
        try:
            job = self._create_cron_job(
                prompt=prompt,
                schedule=schedule,
                name=title,
                origin={
                    "source": "personal_assistant",
                    "opportunity_id": action.opportunity_id,
                    "action_id": action.id,
                    "action_key": action.action_key,
                },
            )
        except Exception as e:
            logger.exception("Failed to create cron job")
            return AdapterExecutionResult(
                success=False,
                status="failed",
                message=f"Failed to create cron job: {e}",
                error={"code": "cron_job_creation_failed", "detail": str(e)},
            )

        result_data = {
            "adapter": self._provider_name,
            "capability": self._capability_name,
            "cron_job_id": job["id"],
            "name": title,
            "schedule": schedule,
            "schedule_display": job.get("schedule_display", schedule_display),
            "prompt": prompt,
            "next_run_at": job.get("next_run_at"),
            "origin": {
                "source": "personal_assistant",
                "opportunity_id": action.opportunity_id,
                "action_id": action.id,
                "action_key": action.action_key,
            },
        }
        if truncated:
            result_data["truncated"] = True

        return AdapterExecutionResult(
            success=True,
            status="completed",
            message="Cron job created successfully",
            result=result_data,
        )

    def _find_existing_job(self, action_key: str) -> dict | None:
        """Find existing cron job with the same action_key.

        Per spec section 10.2: check if a job with the same origin.action_key
        already exists to prevent duplicate cron job creation.
        """
        try:
            jobs = self._list_cron_jobs()
            for job in jobs:
                origin = job.get("origin") or {}
                if (origin.get("source") == "personal_assistant"
                        and origin.get("action_key") == action_key
                        and job.get("enabled", True)):
                    return job
        except Exception:
            pass
        return None

    def _create_cron_job(
        self,
        prompt: str,
        schedule: str,
        name: str,
        origin: dict[str, Any],
    ) -> dict[str, Any]:
        """Create a cron job through the cron service or real cron.jobs."""
        if self._cron_service is not None:
            return self._cron_service.create_job(
                prompt=prompt,
                schedule=schedule,
                name=name,
                deliver="local",
                origin=origin,
            )
        return self._real_create_job(prompt, schedule, name, origin)

    def _list_cron_jobs(self) -> list[dict[str, Any]]:
        """List existing cron jobs."""
        if self._cron_service is not None:
            return self._cron_service.list_jobs()
        return self._real_list_jobs()

    def _can_import_cron(self) -> bool:
        """Check if cron.jobs module can be imported and used.

        Per spec section 9.1: requires croniter for cron expression support.
        Without croniter, create_job with cron expressions raises ValueError.
        """
        try:
            from cron import jobs as cron_jobs
            cron_jobs.create_job
            cron_jobs.parse_schedule
            # Without croniter, cron expression schedules will fail.
            # The adapter creates cron expressions via ScheduleNormalizer,
            # so we require croniter for availability.
            if not cron_jobs.HAS_CRONITER:
                return False
            return True
        except ImportError:
            return False

    def _real_create_job(
        self,
        prompt: str,
        schedule: str,
        name: str,
        origin: dict[str, Any],
    ) -> dict[str, Any]:
        """Create a cron job using the real cron.jobs module."""
        from cron import jobs as cron_jobs
        return cron_jobs.create_job(
            prompt=prompt,
            schedule=schedule,
            name=name,
            deliver="local",
            origin=origin,
        )

    def _real_list_jobs(self) -> list[dict[str, Any]]:
        """List jobs using the real cron.jobs module."""
        from cron import jobs as cron_jobs
        return cron_jobs.list_jobs()
