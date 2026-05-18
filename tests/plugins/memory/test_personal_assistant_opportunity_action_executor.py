"""TDD Tests for OpportunityActionExecutor.

These tests define the expected behavior of the opportunity action executor
following the spec in docx/spec/主动机会动作闭环_spec.md section 10.

Phase 3: Executor & Adapter
"""

import pytest


class TestOpportunityActionExecutor:
    """Tests for OpportunityActionExecutor."""

    def test_execute_explain_only_completes(self, repo, owner_user_id, sample_opportunity):
        """explain_only mode should complete without side effects per spec section 10.2."""
        from plugins.memory.personal_assistant.opportunity_action_executor import OpportunityActionExecutor
        from plugins.memory.personal_assistant.opportunity_actions import OpportunityActionCandidate

        # Create an explain_only action
        candidate = OpportunityActionCandidate(
            action_key="1:explain:sha1:test",
            opportunity_id=sample_opportunity["id"],
            owner_user_id=owner_user_id,
            action_type="setup_capability",
            title="配置日历",
            description="需要配置日历能力",
            confirmation_prompt="是否查看配置说明？",
            risk_level="low",
            action_level=1,
            execution_mode="explain_only",
            required_capabilities=("calendar.write",),
            available_capabilities=(),
            missing_capabilities=("calendar.write",),
        )
        action = repo.upsert_candidate(candidate)
        repo.mark_confirmed(action.id)
        action = repo.get(action.id)  # Re-fetch to get updated status

        executor = OpportunityActionExecutor()
        result = executor.execute(action, repo)

        assert result.success is True
        assert result.status == "completed"
        assert "calendar.write" in result.message

    def test_execute_local_plan_completes_with_result(self, repo, owner_user_id, sample_opportunity):
        """local_plan mode should write result_json per spec section 10.2."""
        from plugins.memory.personal_assistant.opportunity_action_executor import OpportunityActionExecutor
        from plugins.memory.personal_assistant.opportunity_actions import OpportunityActionCandidate

        candidate = OpportunityActionCandidate(
            action_key="1:local:sha1:test",
            opportunity_id=sample_opportunity["id"],
            owner_user_id=owner_user_id,
            action_type="ask_followup",
            title="追问",
            description="询问进展",
            confirmation_prompt="是否询问？",
            risk_level="low",
            action_level=1,
            execution_mode="local_plan",
            required_capabilities=(),
            available_capabilities=(),
            missing_capabilities=(),
            arguments={
                "question": "你之前提到的计划进展如何？",
            },
        )
        action = repo.upsert_candidate(candidate)
        repo.mark_confirmed(action.id)
        action = repo.get(action.id)  # Re-fetch to get updated status

        executor = OpportunityActionExecutor()
        result = executor.execute(action, repo)

        assert result.success is True
        assert result.status == "completed"
        assert result.result.get("plan_created") is True
        assert "question" in result.result

    def test_execute_automation_missing_capability_returns_needs_setup(
        self, repo, owner_user_id, sample_opportunity
    ):
        """automation_create with missing capability should return needs_setup per spec section 10.2."""
        from plugins.memory.personal_assistant.opportunity_action_executor import OpportunityActionExecutor
        from plugins.memory.personal_assistant.opportunity_actions import OpportunityActionCandidate

        candidate = OpportunityActionCandidate(
            action_key="1:automation:sha1:test",
            opportunity_id=sample_opportunity["id"],
            owner_user_id=owner_user_id,
            action_type="create_automation",
            title="每周日晚提醒",
            description="创建自动化提醒",
            confirmation_prompt="是否创建？",
            risk_level="medium",
            action_level=2,
            execution_mode="automation_create",
            required_capabilities=("automation.create",),
            available_capabilities=(),
            missing_capabilities=("automation.create",),
            arguments={
                "title": "每周日晚提醒",
                "schedule_hint": {"frequency": "weekly", "day_of_week": "sunday"},
            },
        )
        action = repo.upsert_candidate(candidate)
        repo.mark_confirmed(action.id)
        action = repo.get(action.id)  # Re-fetch to get updated status

        executor = OpportunityActionExecutor()
        result = executor.execute(action, repo)

        assert result.success is False
        assert result.status == "needs_setup"
        assert "automation.create" in result.missing_capabilities

    def test_execute_external_tool_returns_blocked(self, repo, owner_user_id, sample_opportunity):
        """external_tool mode should be blocked per spec section 10.2."""
        from plugins.memory.personal_assistant.opportunity_action_executor import OpportunityActionExecutor
        from plugins.memory.personal_assistant.opportunity_actions import OpportunityActionCandidate

        candidate = OpportunityActionCandidate(
            action_key="1:external:sha1:test",
            opportunity_id=sample_opportunity["id"],
            owner_user_id=owner_user_id,
            action_type="send_email",
            title="发送邮件",
            description="发送通知邮件",
            confirmation_prompt="是否发送？",
            risk_level="high",
            action_level=3,
            execution_mode="external_tool",
            required_capabilities=(),
            available_capabilities=(),
            missing_capabilities=(),
        )
        action = repo.upsert_candidate(candidate)
        repo.mark_confirmed(action.id)
        action = repo.get(action.id)  # Re-fetch to get updated status

        executor = OpportunityActionExecutor()
        result = executor.execute(action, repo)

        assert result.success is False
        assert result.status == "blocked"
        assert result.error.get("code") == "external_tool_execution_not_supported"

    def test_execute_with_fake_adapter_completes(
        self, repo, owner_user_id, sample_opportunity
    ):
        """With FakeAutomationAdapter, automation_create should complete per spec section 10.2."""
        from plugins.memory.personal_assistant.opportunity_action_executor import (
            OpportunityActionExecutor,
            FakeAutomationAdapter,
        )
        from plugins.memory.personal_assistant.opportunity_actions import OpportunityActionCandidate

        candidate = OpportunityActionCandidate(
            action_key="1:fake_adapter:sha1:test",
            opportunity_id=sample_opportunity["id"],
            owner_user_id=owner_user_id,
            action_type="create_automation",
            title="每周日晚提醒",
            description="创建自动化提醒",
            confirmation_prompt="是否创建？",
            risk_level="medium",
            action_level=2,
            execution_mode="automation_create",
            required_capabilities=("automation.create",),
            available_capabilities=("automation.create",),
            missing_capabilities=(),
            arguments={
                "title": "每周日晚提醒",
                "schedule_hint": {"frequency": "weekly", "day_of_week": "sunday"},
            },
        )
        action = repo.upsert_candidate(candidate)
        repo.mark_confirmed(action.id)
        action = repo.get(action.id)  # Re-fetch to get updated status

        fake_adapter = FakeAutomationAdapter()
        executor = OpportunityActionExecutor(automation_adapter=fake_adapter)
        result = executor.execute(action, repo)

        assert result.success is True
        assert result.status == "completed"
        assert result.result.get("automation_id") == "fake-123"

    def test_execute_rejects_unconfirmed_action(self, repo, owner_user_id, sample_opportunity):
        """Executing unconfirmed (planned) action should fail per spec section 10.1."""
        from plugins.memory.personal_assistant.opportunity_action_executor import OpportunityActionExecutor
        from plugins.memory.personal_assistant.opportunity_actions import OpportunityActionCandidate

        candidate = OpportunityActionCandidate(
            action_key="1:unconfirmed:sha1:test",
            opportunity_id=sample_opportunity["id"],
            owner_user_id=owner_user_id,
            action_type="ask_followup",
            title="追问",
            description="描述",
            confirmation_prompt="确认？",
            risk_level="low",
            action_level=1,
            execution_mode="local_plan",
            required_capabilities=(),
            available_capabilities=(),
            missing_capabilities=(),
        )
        action = repo.upsert_candidate(candidate)
        # Don't confirm - stay in planned status

        executor = OpportunityActionExecutor()
        result = executor.execute(action, repo)

        assert result.success is False
        assert result.status == "blocked"
        assert "confirmed" in result.error.get("message", "").lower()

    def test_execute_automation_create_with_registry_completed(
        self, repo, owner_user_id, sample_opportunity
    ):
        """automation_create via registry adapter should complete."""
        from plugins.memory.personal_assistant.opportunity_action_executor import OpportunityActionExecutor
        from plugins.memory.personal_assistant.opportunity_action_adapters import (
            HermesAutomationAdapter,
            OpportunityActionAdapterRegistry,
        )
        from plugins.memory.personal_assistant.opportunity_actions import OpportunityActionCandidate

        candidate = OpportunityActionCandidate(
            action_key="1:registry_ok:sha1:test",
            opportunity_id=sample_opportunity["id"],
            owner_user_id=owner_user_id,
            action_type="create_automation",
            title="测试提醒",
            description="测试",
            confirmation_prompt="确认？",
            risk_level="medium",
            action_level=2,
            execution_mode="automation_create",
            required_capabilities=("automation.create",),
            available_capabilities=("automation.create",),
            missing_capabilities=(),
            arguments={
                "title": "测试提醒",
                "prompt": "测试提醒内容",
                "schedule_hint": {"frequency": "daily", "time": "09:00"},
            },
        )
        action = repo.upsert_candidate(candidate)
        repo.mark_confirmed(action.id)
        action = repo.get(action.id)

        # Build registry with a fake cron service
        class FakeCronForExecutor:
            def __init__(self):
                self.jobs = []
            def create_job(self, prompt, schedule, name=None, deliver=None, origin=None, **kw):
                job = {"id": "executor-test-job", "name": name or prompt}
                self.jobs.append(job)
                return job
            def list_jobs(self):
                return self.jobs

        registry = OpportunityActionAdapterRegistry()
        registry.register(HermesAutomationAdapter(cron_service=FakeCronForExecutor()))
        executor = OpportunityActionExecutor(adapter_registry=registry)
        result = executor.execute(action, repo)

        assert result.success is True
        assert result.status == "completed"
        assert "cron_job_id" in result.result

    def test_execute_automation_create_with_registry_needs_setup(
        self, repo, owner_user_id, sample_opportunity
    ):
        """automation_create via registry with unavailable adapter -> needs_setup."""
        from plugins.memory.personal_assistant.opportunity_action_executor import OpportunityActionExecutor
        from plugins.memory.personal_assistant.opportunity_action_adapters import (
            OpportunityActionAdapterRegistry,
        )
        from plugins.memory.personal_assistant.capabilities import ToolCapability
        from plugins.memory.personal_assistant.opportunity_actions import OpportunityActionCandidate
        from plugins.memory.personal_assistant.opportunity_action_adapters import AdapterExecutionResult

        class UnavailableRegistryAdapter:
            capability_name = "automation.create"
            provider_name = "test"

            @property
            def capability(self): return "automation.create"

            @property
            def provider(self): return "test"

            def is_available(self): return False

            def describe_capability(self):
                return ToolCapability(name="automation.create", available=False)

            def execute(self, action):
                return AdapterExecutionResult(
                    success=False, status="needs_setup", message="Not available",
                    missing_capabilities=("automation.create",),
                )

        candidate = OpportunityActionCandidate(
            action_key="1:registry_nosetup:sha1:test",
            opportunity_id=sample_opportunity["id"],
            owner_user_id=owner_user_id,
            action_type="create_automation",
            title="测试",
            description="测试",
            confirmation_prompt="确认？",
            risk_level="medium",
            action_level=2,
            execution_mode="automation_create",
            required_capabilities=("automation.create",),
            available_capabilities=(),
            missing_capabilities=("automation.create",),
        )
        action = repo.upsert_candidate(candidate)
        repo.mark_confirmed(action.id)
        action = repo.get(action.id)

        registry = OpportunityActionAdapterRegistry()
        registry.register(UnavailableRegistryAdapter())
        executor = OpportunityActionExecutor(adapter_registry=registry)
        result = executor.execute(action, repo)

        assert result.success is False
        assert result.status == "needs_setup"
        assert "automation.create" in result.missing_capabilities

    def test_execute_revalidates_capabilities(self, repo, owner_user_id, sample_opportunity):
        """Executor should revalidate capabilities per spec section 16.1."""
        from plugins.memory.personal_assistant.opportunity_action_executor import (
            OpportunityActionExecutor,
            NoopAutomationAdapter,
        )
        from plugins.memory.personal_assistant.opportunity_actions import OpportunityActionCandidate

        # Create action with missing capability (from old snapshot)
        candidate = OpportunityActionCandidate(
            action_key="1:revalidate:sha1:test",
            opportunity_id=sample_opportunity["id"],
            owner_user_id=owner_user_id,
            action_type="create_automation",
            title="测试",
            description="描述",
            confirmation_prompt="确认？",
            risk_level="medium",
            action_level=2,
            execution_mode="automation_create",
            # Action was planned when automation.create was missing
            required_capabilities=("automation.create",),
            available_capabilities=(),
            missing_capabilities=("automation.create",),
        )
        action = repo.upsert_candidate(candidate)
        repo.mark_confirmed(action.id)
        action = repo.get(action.id)  # Re-fetch to get updated status

        # Noop adapter reports unavailable
        noop_adapter = NoopAutomationAdapter()
        executor = OpportunityActionExecutor(automation_adapter=noop_adapter)
        result = executor.execute(action, repo)

        # Should be needs_setup since adapter is unavailable
        assert result.success is False
        assert result.status == "needs_setup"


class TestNoopAutomationAdapter:
    """Tests for NoopAutomationAdapter."""

    def test_adapter_not_available(self):
        """Noop adapter should report unavailable per spec section 16.3."""
        from plugins.memory.personal_assistant.opportunity_action_executor import NoopAutomationAdapter

        adapter = NoopAutomationAdapter()
        assert adapter.is_available() is False

    def test_adapter_capability(self):
        """Noop adapter should have correct capability per spec section 16.3."""
        from plugins.memory.personal_assistant.opportunity_action_executor import NoopAutomationAdapter

        adapter = NoopAutomationAdapter()
        assert adapter.capability == "automation.create"


class TestFakeAutomationAdapter:
    """Tests for FakeAutomationAdapter."""

    def test_fake_adapter_available(self):
        """Fake adapter should report available per spec section 16.3."""
        from plugins.memory.personal_assistant.opportunity_action_executor import FakeAutomationAdapter

        adapter = FakeAutomationAdapter()
        assert adapter.is_available() is True

    def test_fake_adapter_creates_automation(self):
        """Fake adapter should create automation with result per spec section 16.3."""
        from plugins.memory.personal_assistant.opportunity_action_executor import FakeAutomationAdapter

        adapter = FakeAutomationAdapter()
        result = adapter.create_recurring(
            title="测试提醒",
            prompt="测试",
            schedule_hint={"frequency": "weekly"},
        )

        assert result["success"] is True
        assert "automation_id" in result


# Fixtures
@pytest.fixture
def temp_db():
    """Provide a temporary database with schema."""
    import tempfile
    from pathlib import Path

    with tempfile.TemporaryDirectory() as tmpdir:
        db_path = Path(tmpdir) / "test_executor.db"
        import sqlite3
        conn = sqlite3.connect(str(db_path))
        conn.row_factory = sqlite3.Row

        conn.executescript("""
            CREATE TABLE IF NOT EXISTS app_users (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                username TEXT NOT NULL UNIQUE,
                display_name TEXT,
                timezone TEXT NOT NULL DEFAULT 'Asia/Shanghai',
                created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
            );

            CREATE TABLE IF NOT EXISTS memory_opportunities (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                owner_user_id INTEGER NOT NULL,
                opportunity_key TEXT NOT NULL,
                opportunity_type TEXT NOT NULL,
                status TEXT NOT NULL DEFAULT 'pending',
                title TEXT NOT NULL,
                reason TEXT NOT NULL,
                suggestion TEXT NOT NULL,
                subject_kind TEXT,
                subject_id TEXT,
                subject_name TEXT,
                suggested_action TEXT,
                action_level INTEGER NOT NULL DEFAULT 0,
                action_payload_json TEXT,
                source_stream_ids_json TEXT NOT NULL DEFAULT '[]',
                source_version_ids_json TEXT NOT NULL DEFAULT '[]',
                evidence_json TEXT NOT NULL DEFAULT '[]',
                required_capabilities_json TEXT NOT NULL DEFAULT '[]',
                available_capabilities_json TEXT NOT NULL DEFAULT '[]',
                missing_capabilities_json TEXT NOT NULL DEFAULT '[]',
                confidence REAL NOT NULL DEFAULT 0.0,
                utility REAL NOT NULL DEFAULT 0.0,
                urgency REAL NOT NULL DEFAULT 0.0,
                intrusiveness REAL NOT NULL DEFAULT 0.0,
                risk_level TEXT NOT NULL DEFAULT 'low',
                score REAL NOT NULL DEFAULT 0.0,
                shown_count INTEGER NOT NULL DEFAULT 0,
                accepted_count INTEGER NOT NULL DEFAULT 0,
                dismissed_count INTEGER NOT NULL DEFAULT 0,
                first_detected_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                last_detected_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                last_shown_at TEXT,
                snooze_until TEXT,
                expires_at TEXT,
                completed_at TEXT,
                invalidated_at TEXT,
                created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                FOREIGN KEY(owner_user_id) REFERENCES app_users(id)
            );

            CREATE TABLE IF NOT EXISTS memory_opportunity_actions (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                owner_user_id INTEGER NOT NULL,
                opportunity_id INTEGER NOT NULL,
                action_key TEXT NOT NULL,
                action_type TEXT NOT NULL,
                status TEXT NOT NULL DEFAULT 'planned',
                title TEXT NOT NULL,
                description TEXT NOT NULL,
                confirmation_prompt TEXT NOT NULL,
                risk_level TEXT NOT NULL DEFAULT 'low',
                action_level INTEGER NOT NULL DEFAULT 1,
                execution_mode TEXT NOT NULL DEFAULT 'local_plan',
                required_capabilities_json TEXT NOT NULL DEFAULT '[]',
                available_capabilities_json TEXT NOT NULL DEFAULT '[]',
                missing_capabilities_json TEXT NOT NULL DEFAULT '[]',
                arguments_json TEXT NOT NULL DEFAULT '{}',
                result_json TEXT NOT NULL DEFAULT '{}',
                error_json TEXT NOT NULL DEFAULT '{}',
                planned_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                confirmed_at TEXT,
                started_at TEXT,
                completed_at TEXT,
                failed_at TEXT,
                cancelled_at TEXT,
                created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                FOREIGN KEY(owner_user_id) REFERENCES app_users(id),
                FOREIGN KEY(opportunity_id) REFERENCES memory_opportunities(id)
            );
        """)

        conn.execute("INSERT INTO app_users (username) VALUES (?)", ("test_owner",))
        conn.commit()

        yield conn
        conn.close()


@pytest.fixture
def repo(temp_db):
    """Provide an OpportunityActionRepository instance."""
    from plugins.memory.personal_assistant.opportunity_action_repository import OpportunityActionRepository
    return OpportunityActionRepository(temp_db)


@pytest.fixture
def owner_user_id(temp_db):
    """Get the test owner user ID."""
    cursor = temp_db.execute("SELECT id FROM app_users WHERE username = ?", ("test_owner",))
    row = cursor.fetchone()
    return row["id"]


@pytest.fixture
def sample_opportunity(temp_db, owner_user_id):
    """Create a sample opportunity for testing."""
    from datetime import datetime, timezone

    now = datetime.now(timezone.utc).isoformat()
    temp_db.execute("""
        INSERT INTO memory_opportunities (
            owner_user_id, opportunity_key, opportunity_type, status,
            title, reason, suggestion,
            required_capabilities_json, missing_capabilities_json,
            suggested_action, action_level,
            first_detected_at, last_detected_at,
            created_at, updated_at
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
    """, (
        owner_user_id,
        "habit_automation:general:none:sha1:test:weekly_journal",
        "habit_automation",
        "pending",
        "每周日晚创建周记",
        "你每周日都创建周记整理工作。",
        "我可以帮你创建每周日晚的提醒。",
        '["automation.create"]',
        '["automation.create"]',
        "create_automation",
        2,
        now,
        now,
        now,
        now,
    ))
    temp_db.commit()
    cursor = temp_db.execute(
        "SELECT * FROM memory_opportunities WHERE opportunity_key = ?",
        ("habit_automation:general:none:sha1:test:weekly_journal",)
    )
    return dict(cursor.fetchone())
