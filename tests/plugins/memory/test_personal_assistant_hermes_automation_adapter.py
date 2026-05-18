"""TDD Tests for HermesAutomationAdapter per spec Phase 3.

Tests cover:
1. Adapter available + valid schedule -> creates cron job
2. Result contains cron_job_id, schedule, display, origin
3. deliver defaults to local
4. origin contains action_id, opportunity_id, action_key
5. Same action_key doesn't create second job (idempotency)
6. Schedule hint insufficient -> blocked
7. Prompt too long truncation
8. Sensitive prompt rejection
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any

import pytest

from plugins.memory.personal_assistant.opportunity_action_adapters import (
    HermesAutomationAdapter,
    AdapterExecutionResult,
)
from plugins.memory.personal_assistant.opportunity_actions import OpportunityAction


class FakeCronService:
    """Fake cron service for testing HermesAutomationAdapter.

    Simulates cron.jobs.create_job() and cron.jobs.list_jobs()
    without touching the real filesystem.
    """

    def __init__(self) -> None:
        self.jobs: list[dict[str, Any]] = []
        self._next_id = 0

    def create_job(
        self,
        prompt: str,
        schedule: str,
        name: str | None = None,
        deliver: str | None = None,
        origin: dict[str, Any] | None = None,
        **kwargs: Any,
    ) -> dict[str, Any]:
        """Simulate cron.jobs.create_job()."""
        self._next_id += 1
        job_id = f"fake-job-{self._next_id}"
        now = datetime.now(timezone.utc).isoformat()
        job = {
            "id": job_id,
            "name": name or prompt[:50],
            "prompt": prompt,
            "schedule_display": schedule,
            "schedule": {"kind": "cron", "expr": schedule, "display": schedule},
            "deliver": deliver or "local",
            "origin": origin,
            "enabled": True,
            "created_at": now,
            "next_run_at": now,
        }
        self.jobs.append(job)
        return job

    def list_jobs(self) -> list[dict[str, Any]]:
        """Simulate cron.jobs.list_jobs()."""
        return list(self.jobs)


def _make_action(
    *,
    action_key: str = "test:create_automation:sha1:test1234",
    opportunity_id: int = 1,
    owner_user_id: int = 1,
    action_type: str = "create_automation",
    execution_mode: str = "automation_create",
    title: str = "周日提醒写周记",
    description: str = "每周日晚写周记提醒",
    confirmation_prompt: str = "是否创建提醒？",
    arguments: dict[str, Any] | None = None,
) -> OpportunityAction:
    """Helper to create an OpportunityAction for testing."""
    if arguments is None:
        arguments = {
            "automation_kind": "recurring_reminder",
            "title": "周日提醒写周记",
            "prompt": "记得写周记",
            "schedule_hint": {
                "frequency": "weekly",
                "day_of_week": "sunday",
                "time_of_day": "evening",
            },
        }
    return OpportunityAction(
        id=1,
        action_key=action_key,
        opportunity_id=opportunity_id,
        owner_user_id=owner_user_id,
        action_type=action_type,
        status="confirmed",
        title=title,
        description=description,
        confirmation_prompt=confirmation_prompt,
        risk_level="medium",
        action_level=2,
        execution_mode=execution_mode,
        required_capabilities=("automation.create",),
        available_capabilities=(),
        missing_capabilities=(),
        arguments=arguments,
        result={},
        error={},
        planned_at="2026-01-01T00:00:00+00:00",
        confirmed_at="2026-01-01T00:00:01+00:00",
        started_at=None,
        completed_at=None,
        failed_at=None,
        cancelled_at=None,
        created_at="2026-01-01T00:00:00+00:00",
        updated_at="2026-01-01T00:00:01+00:00",
    )


class TestHermesAutomationAdapter:
    """Tests for HermesAutomationAdapter."""

    def test_create_job_success(self):
        """Available adapter with valid schedule should create job."""
        fake_cron = FakeCronService()
        adapter = HermesAutomationAdapter(cron_service=fake_cron)
        action = _make_action()

        result = adapter.execute(action)

        assert result.success is True
        assert result.status == "completed"
        assert result.result.get("adapter") == "hermes_cron"
        assert "cron_job_id" in result.result
        assert "schedule" in result.result
        assert "schedule_display" in result.result

        # Verify job was created in fake service
        assert len(fake_cron.jobs) == 1
        assert fake_cron.jobs[0]["id"] == result.result["cron_job_id"]

    def test_result_contains_schedule_and_display(self):
        """Result should include schedule and display from real backend."""
        fake_cron = FakeCronService()
        adapter = HermesAutomationAdapter(cron_service=fake_cron)
        action = _make_action()

        result = adapter.execute(action)

        assert result.result["schedule"] == "0 20 * * 0"
        # schedule_display now comes from the backend (preferred over normalizer)
        assert "schedule_display" in result.result

    def test_result_contains_next_run_at(self):
        """Result should include next_run_at from cron job."""
        fake_cron = FakeCronService()
        adapter = HermesAutomationAdapter(cron_service=fake_cron)
        action = _make_action()

        result = adapter.execute(action)

        assert "next_run_at" in result.result
        assert result.result["next_run_at"] is not None

    def test_deliver_defaults_to_local(self):
        """deliver should default to local."""
        fake_cron = FakeCronService()
        adapter = HermesAutomationAdapter(cron_service=fake_cron)
        action = _make_action()

        adapter.execute(action)

        assert fake_cron.jobs[0]["deliver"] == "local"

    def test_origin_contains_action_metadata(self):
        """origin should contain action_id, opportunity_id, action_key."""
        fake_cron = FakeCronService()
        adapter = HermesAutomationAdapter(cron_service=fake_cron)
        action = _make_action()

        adapter.execute(action)

        origin = fake_cron.jobs[0].get("origin", {})
        assert origin.get("source") == "personal_assistant"
        assert origin.get("opportunity_id") == action.opportunity_id
        assert origin.get("action_id") == action.id
        assert origin.get("action_key") == action.action_key

    def test_is_available_when_cron_service_provided(self):
        """is_available should return True when cron service is provided."""
        adapter = HermesAutomationAdapter(cron_service=FakeCronService())
        assert adapter.is_available() is True

    def test_is_available_false_when_no_croniter(self):
        """Without cron_service, is_available must check HAS_CRONITER.

        Per spec section 9.1: croniter is required for cron expression
        schedules. Without it, the adapter must report as unavailable
        so the system degrades to needs_setup instead of failed.
        """
        from unittest.mock import patch
        import cron.jobs

        adapter = HermesAutomationAdapter()
        # When cron.jobs is importable but HAS_CRONITER is False
        with patch.object(cron.jobs, 'HAS_CRONITER', False):
            assert adapter.is_available() is False

        # When cron.jobs is importable and HAS_CRONITER is True
        with patch.object(cron.jobs, 'HAS_CRONITER', True):
            assert adapter.is_available() is True

    def test_describe_capability_available(self):
        """describe_capability should show available when service is provided."""
        adapter = HermesAutomationAdapter(cron_service=FakeCronService())
        cap = adapter.describe_capability()
        assert cap.name == "automation.create"
        assert cap.available is True
        assert cap.provider == "hermes_cron"
        assert cap.risk_level == "medium"

    def test_schedule_hint_insufficient_returns_blocked(self):
        """Missing time should return blocked with schedule_hint_insufficient."""
        fake_cron = FakeCronService()
        adapter = HermesAutomationAdapter(cron_service=fake_cron)
        action = _make_action(arguments={
            "automation_kind": "recurring_reminder",
            "title": "提醒",
            "prompt": "提醒内容",
            "schedule_hint": {"frequency": "weekly"},
        })

        result = adapter.execute(action)

        assert result.success is False
        assert result.status == "blocked"
        assert result.error is not None
        assert result.error.get("code") == "schedule_hint_insufficient"

        # No cron job should be created
        assert len(fake_cron.jobs) == 0

    def test_prompt_truncated_when_too_long(self):
        """Prompt longer than 2000 chars should be truncated."""
        fake_cron = FakeCronService()
        adapter = HermesAutomationAdapter(cron_service=fake_cron)
        action = _make_action(arguments={
            "automation_kind": "recurring_reminder",
            "title": "提醒",
            "prompt": "x" * 3000,
            "schedule_hint": {
                "frequency": "daily",
                "time": "09:00",
            },
        })

        result = adapter.execute(action)

        assert result.success is True
        assert result.result.get("truncated") is True
        # Prompt in job should be truncated to 2000
        assert len(fake_cron.jobs[0]["prompt"]) == 2000

    def test_title_truncated_when_too_long(self):
        """Title longer than 120 chars should be truncated."""
        fake_cron = FakeCronService()
        adapter = HermesAutomationAdapter(cron_service=fake_cron)
        action = _make_action(arguments={
            "automation_kind": "recurring_reminder",
            "title": "x" * 200,
            "prompt": "提醒内容",
            "schedule_hint": {
                "frequency": "daily",
                "time": "09:00",
            },
        })

        result = adapter.execute(action)

        assert result.success is True
        assert len(fake_cron.jobs[0]["name"]) == 120
        assert result.result.get("truncated") is True

    def test_sensitive_prompt_rejected(self):
        """Prompt with sensitive patterns should be rejected."""
        fake_cron = FakeCronService()
        adapter = HermesAutomationAdapter(cron_service=fake_cron)

        sensitive_patterns = [
            "my api_key is sk-abc123",
            "secret=my-password-123",
            "token=my-secret-token",
            "password=correct-horse",
            "Bearer eyJhbGci",
        ]
        for sensitive in sensitive_patterns:
            action = _make_action(arguments={
                "automation_kind": "recurring_reminder",
                "title": "提醒",
                "prompt": sensitive,
                "schedule_hint": {
                    "frequency": "daily",
                    "time": "09:00",
                },
            })

            result = adapter.execute(action)

            assert result.success is False, f"Should reject: {sensitive}"
            assert result.status == "blocked"
            assert result.error.get("code") == "sensitive_prompt_rejected"
            assert len(fake_cron.jobs) == 0

    def test_normal_prompt_not_rejected(self):
        """Normal prompt without sensitive patterns should pass through."""
        fake_cron = FakeCronService()
        adapter = HermesAutomationAdapter(cron_service=fake_cron)
        action = _make_action(arguments={
            "automation_kind": "recurring_reminder",
            "title": "周记提醒",
            "prompt": "提醒我创建周记，并询问本周完成了什么、下周关注什么。",
            "schedule_hint": {
                "frequency": "weekly",
                "day_of_week": "sunday",
                "time_of_day": "evening",
            },
        })

        result = adapter.execute(action)

        assert result.success is True
        assert result.status == "completed"
        assert len(fake_cron.jobs) == 1

    def test_capability_and_provider(self):
        """Capability should be automation.create, provider hermes_cron."""
        adapter = HermesAutomationAdapter(cron_service=FakeCronService())
        assert adapter.capability == "automation.create"
        assert adapter.provider == "hermes_cron"

    def test_wrong_action_type_returns_error(self):
        """Non-create_automation action should return error."""
        fake_cron = FakeCronService()
        adapter = HermesAutomationAdapter(cron_service=fake_cron)
        action = _make_action(
            action_type="ask_followup",
            execution_mode="local_plan",
        )

        result = adapter.execute(action)

        assert result.success is False
        assert result.status == "blocked"
        assert result.error.get("code") == "invalid_action_type"
        assert len(fake_cron.jobs) == 0

    def test_wrong_execution_mode_returns_error(self):
        """Non-automation_create execution mode should return error."""
        fake_cron = FakeCronService()
        adapter = HermesAutomationAdapter(cron_service=fake_cron)
        action = _make_action(
            execution_mode="external_tool",
        )

        result = adapter.execute(action)

        assert result.success is False
        assert result.status == "blocked"
        assert len(fake_cron.jobs) == 0

    def test_interval_passthrough(self):
        """Interval schedule should pass through to create_job."""
        fake_cron = FakeCronService()
        adapter = HermesAutomationAdapter(cron_service=fake_cron)
        action = _make_action(arguments={
            "automation_kind": "recurring_reminder",
            "title": "提醒",
            "prompt": "提醒内容",
            "schedule_hint": {"interval": "every 30m"},
        })

        result = adapter.execute(action)

        assert result.success is True
        assert result.status == "completed"
        assert fake_cron.jobs[0]["schedule_display"] == "every 30m"
