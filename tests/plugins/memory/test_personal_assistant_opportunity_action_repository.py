"""TDD Tests for OpportunityActionRepository.

These tests define the expected behavior of the opportunity action repository
following the spec in docx/spec/主动机会动作闭环_spec.md section 11.

Phase 1: Schema & Repository
"""

import json
import tempfile
from datetime import datetime, timezone
from pathlib import Path

import pytest


@pytest.fixture
def temp_db():
    """Provide a temporary database with schema."""
    with tempfile.TemporaryDirectory() as tmpdir:
        db_path = Path(tmpdir) / "test_opportunity_actions.db"
        import sqlite3
        conn = sqlite3.connect(str(db_path))
        conn.row_factory = sqlite3.Row

        # Create base schema (app_users and memory_opportunities)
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

            CREATE UNIQUE INDEX IF NOT EXISTS ux_memory_opportunities_owner_key
            ON memory_opportunities(owner_user_id, opportunity_key);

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

            CREATE UNIQUE INDEX IF NOT EXISTS ux_memory_opportunity_actions_owner_key
            ON memory_opportunity_actions(owner_user_id, action_key);

            CREATE INDEX IF NOT EXISTS idx_memory_opportunity_actions_opportunity_status
            ON memory_opportunity_actions(opportunity_id, status);

            CREATE INDEX IF NOT EXISTS idx_memory_opportunity_actions_owner_status
            ON memory_opportunity_actions(owner_user_id, status, updated_at DESC);
        """)

        # Create test user
        conn.execute(
            "INSERT INTO app_users (username) VALUES (?)",
            ("test_owner",)
        )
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
    now = datetime.now(timezone.utc).isoformat()
    temp_db.execute("""
        INSERT INTO memory_opportunities (
            owner_user_id, opportunity_key, opportunity_type, status,
            title, reason, suggestion,
            required_capabilities_json, missing_capabilities_json,
            suggested_action, action_level,
            first_detected_at, last_detected_at
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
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
    ))
    temp_db.commit()
    cursor = temp_db.execute(
        "SELECT * FROM memory_opportunities WHERE opportunity_key = ?",
        ("habit_automation:general:none:sha1:test:weekly_journal",)
    )
    return dict(cursor.fetchone())


@pytest.fixture
def sample_candidate():
    """Provide a sample OpportunityActionCandidate for testing."""
    from dataclasses import dataclass, field
    from typing import Any

    @dataclass(frozen=True)
    class OpportunityActionCandidate:
        action_key: str
        opportunity_id: int
        owner_user_id: int
        action_type: str
        title: str
        description: str
        confirmation_prompt: str
        risk_level: str = "medium"
        action_level: int = 2
        execution_mode: str = "automation_create"
        required_capabilities: tuple[str, ...] = ("automation.create",)
        available_capabilities: tuple[str, ...] = ()
        missing_capabilities: tuple[str, ...] = ("automation.create",)
        arguments: dict = field(default_factory=dict)

    return OpportunityActionCandidate(
        action_key="42:create_automation:sha1:abc123",
        opportunity_id=1,
        owner_user_id=1,
        action_type="create_automation",
        title="每周日晚提醒创建周记",
        description="创建一个每周日晚的定时提醒。",
        confirmation_prompt="是否创建每周日晚提醒你创建周记的自动化？",
        risk_level="medium",
        action_level=2,
        execution_mode="automation_create",
        required_capabilities=("automation.create",),
        available_capabilities=(),
        missing_capabilities=("automation.create",),
        arguments={
            "title": "每周日晚提醒创建周记",
            "schedule_hint": {
                "frequency": "weekly",
                "day_of_week": "sunday",
                "time_of_day": "evening",
            },
        },
    )


class TestOpportunityActionRepositoryUpsert:
    """Tests for upsert_candidate method."""

    def test_upsert_creates_new_action(self, repo, owner_user_id, sample_opportunity):
        """Upsert should create a new action record."""
        from dataclasses import dataclass, field

        @dataclass(frozen=True)
        class OpportunityActionCandidate:
            action_key: str
            opportunity_id: int
            owner_user_id: int
            action_type: str
            title: str
            description: str
            confirmation_prompt: str
            risk_level: str = "medium"
            action_level: int = 2
            execution_mode: str = "automation_create"
            required_capabilities: tuple[str, ...] = ()
            available_capabilities: tuple[str, ...] = ()
            missing_capabilities: tuple[str, ...] = ()
            arguments: dict = field(default_factory=dict)

        candidate = OpportunityActionCandidate(
            action_key="1:create_automation:sha1:test123",
            opportunity_id=sample_opportunity["id"],
            owner_user_id=owner_user_id,
            action_type="create_automation",
            title="每周日晚提醒创建周记",
            description="创建每周日晚的定时提醒",
            confirmation_prompt="是否创建？",
        )

        action = repo.upsert_candidate(candidate)

        assert action.id is not None
        assert action.action_key == candidate.action_key
        assert action.action_type == "create_automation"
        assert action.status == "planned"
        assert action.title == candidate.title
        assert action.opportunity_id == candidate.opportunity_id

    def test_upsert_does_not_duplicate(self, repo, owner_user_id, sample_opportunity):
        """Upsert with same action_key should not create duplicate."""
        from dataclasses import dataclass, field

        @dataclass(frozen=True)
        class OpportunityActionCandidate:
            action_key: str
            opportunity_id: int
            owner_user_id: int
            action_type: str
            title: str
            description: str
            confirmation_prompt: str
            risk_level: str = "medium"
            action_level: int = 2
            execution_mode: str = "automation_create"
            required_capabilities: tuple[str, ...] = ()
            available_capabilities: tuple[str, ...] = ()
            missing_capabilities: tuple[str, ...] = ()
            arguments: dict = field(default_factory=dict)

        action_key = f"{sample_opportunity['id']}:create_automation:sha1:nodup"
        candidate = OpportunityActionCandidate(
            action_key=action_key,
            opportunity_id=sample_opportunity["id"],
            owner_user_id=owner_user_id,
            action_type="create_automation",
            title="第一次创建",
            description="描述1",
            confirmation_prompt="确认1？",
        )

        action1 = repo.upsert_candidate(candidate)

        # Same key, different title
        candidate2 = OpportunityActionCandidate(
            action_key=action_key,
            opportunity_id=sample_opportunity["id"],
            owner_user_id=owner_user_id,
            action_type="create_automation",
            title="第二次创建",
            description="描述2",
            confirmation_prompt="确认2？",
        )
        action2 = repo.upsert_candidate(candidate2)

        # Should return same action
        assert action1.id == action2.id
        # Title should not change on re-upsert
        assert action2.title == "第一次创建"


class TestOpportunityActionRepositoryGet:
    """Tests for get method."""

    def test_get_returns_action(self, repo, owner_user_id, sample_opportunity):
        """Get should return the action by ID."""
        from dataclasses import dataclass, field

        @dataclass(frozen=True)
        class OpportunityActionCandidate:
            action_key: str
            opportunity_id: int
            owner_user_id: int
            action_type: str
            title: str
            description: str
            confirmation_prompt: str
            risk_level: str = "medium"
            action_level: int = 2
            execution_mode: str = "automation_create"
            required_capabilities: tuple[str, ...] = ()
            available_capabilities: tuple[str, ...] = ()
            missing_capabilities: tuple[str, ...] = ()
            arguments: dict = field(default_factory=dict)

        candidate = OpportunityActionCandidate(
            action_key="1:get_test:sha1:test",
            opportunity_id=sample_opportunity["id"],
            owner_user_id=owner_user_id,
            action_type="ask_followup",
            title="测试获取",
            description="测试描述",
            confirmation_prompt="确认？",
        )
        created = repo.upsert_candidate(candidate)

        action = repo.get(created.id)

        assert action is not None
        assert action.id == created.id
        assert action.action_type == "ask_followup"

    def test_get_returns_none_for_nonexistent(self, repo):
        """Get should return None for non-existent action ID."""
        action = repo.get(99999)
        assert action is None


class TestOpportunityActionRepositoryListForOpportunity:
    """Tests for list_for_opportunity method."""

    def test_lists_actions_for_opportunity(self, repo, owner_user_id, sample_opportunity):
        """Should list all actions for a given opportunity."""
        from dataclasses import dataclass, field

        @dataclass(frozen=True)
        class OpportunityActionCandidate:
            action_key: str
            opportunity_id: int
            owner_user_id: int
            action_type: str
            title: str
            description: str
            confirmation_prompt: str
            risk_level: str = "low"
            action_level: int = 1
            execution_mode: str = "local_plan"
            required_capabilities: tuple[str, ...] = ()
            available_capabilities: tuple[str, ...] = ()
            missing_capabilities: tuple[str, ...] = ()
            arguments: dict = field(default_factory=dict)

        opp_id = sample_opportunity["id"]

        repo.upsert_candidate(OpportunityActionCandidate(
            action_key=f"{opp_id}:ask_followup:sha1:1",
            opportunity_id=opp_id,
            owner_user_id=owner_user_id,
            action_type="ask_followup",
            title="追问",
            description="追问描述",
            confirmation_prompt="确认追问？",
        ))
        repo.upsert_candidate(OpportunityActionCandidate(
            action_key=f"{opp_id}:create_automation:sha1:2",
            opportunity_id=opp_id,
            owner_user_id=owner_user_id,
            action_type="create_automation",
            title="创建自动化",
            description="自动化描述",
            confirmation_prompt="确认自动化？",
        ))

        actions = repo.list_for_opportunity(opp_id)

        assert len(actions) == 2
        action_types = {a.action_type for a in actions}
        assert action_types == {"ask_followup", "create_automation"}

    def test_excludes_terminal_by_default(self, repo, owner_user_id, sample_opportunity, temp_db):
        """Should exclude terminal actions by default."""
        from dataclasses import dataclass, field

        @dataclass(frozen=True)
        class OpportunityActionCandidate:
            action_key: str
            opportunity_id: int
            owner_user_id: int
            action_type: str
            title: str
            description: str
            confirmation_prompt: str
            risk_level: str = "low"
            action_level: int = 1
            execution_mode: str = "local_plan"
            required_capabilities: tuple[str, ...] = ()
            available_capabilities: tuple[str, ...] = ()
            missing_capabilities: tuple[str, ...] = ()
            arguments: dict = field(default_factory=dict)

        opp_id = sample_opportunity["id"]

        action = repo.upsert_candidate(OpportunityActionCandidate(
            action_key=f"{opp_id}:ask_followup:sha1:terminal",
            opportunity_id=opp_id,
            owner_user_id=owner_user_id,
            action_type="ask_followup",
            title="追问",
            description="描述",
            confirmation_prompt="确认？",
        ))

        # Manually set to terminal status
        temp_db.execute(
            "UPDATE memory_opportunity_actions SET status = 'completed' WHERE id = ?",
            (action.id,)
        )
        temp_db.commit()

        # Include terminal should return it
        all_actions = repo.list_for_opportunity(opp_id, include_terminal=True)
        assert len(all_actions) == 1

        # Exclude terminal (default)
        active_actions = repo.list_for_opportunity(opp_id, include_terminal=False)
        assert len(active_actions) == 0


class TestOpportunityActionRepositoryListActive:
    """Tests for list_active method."""

    def test_lists_active_actions_for_owner(self, repo, owner_user_id, sample_opportunity):
        """Should list active actions for an owner."""
        from dataclasses import dataclass, field

        @dataclass(frozen=True)
        class OpportunityActionCandidate:
            action_key: str
            opportunity_id: int
            owner_user_id: int
            action_type: str
            title: str
            description: str
            confirmation_prompt: str
            risk_level: str = "low"
            action_level: int = 1
            execution_mode: str = "local_plan"
            required_capabilities: tuple[str, ...] = ()
            available_capabilities: tuple[str, ...] = ()
            missing_capabilities: tuple[str, ...] = ()
            arguments: dict = field(default_factory=dict)

        opp_id = sample_opportunity["id"]

        repo.upsert_candidate(OpportunityActionCandidate(
            action_key=f"{opp_id}:ask_followup:sha1:active",
            opportunity_id=opp_id,
            owner_user_id=owner_user_id,
            action_type="ask_followup",
            title="追问",
            description="描述",
            confirmation_prompt="确认？",
        ))

        actions = repo.list_active(owner_user_id, limit=10)

        assert len(actions) >= 1
        assert all(a.status in ("planned", "confirmed") for a in actions)


class TestOpportunityActionRepositoryStatusTransitions:
    """Tests for status transition methods per spec section 7.3."""

    def test_mark_confirmed_transitions_planned(self, repo, owner_user_id, sample_opportunity):
        """planned -> confirmed should succeed."""
        from dataclasses import dataclass, field

        @dataclass(frozen=True)
        class OpportunityActionCandidate:
            action_key: str
            opportunity_id: int
            owner_user_id: int
            action_type: str
            title: str
            description: str
            confirmation_prompt: str
            risk_level: str = "low"
            action_level: int = 1
            execution_mode: str = "local_plan"
            required_capabilities: tuple[str, ...] = ()
            available_capabilities: tuple[str, ...] = ()
            missing_capabilities: tuple[str, ...] = ()
            arguments: dict = field(default_factory=dict)

        action = repo.upsert_candidate(OpportunityActionCandidate(
            action_key="1:confirm_test:sha1:plan",
            opportunity_id=sample_opportunity["id"],
            owner_user_id=owner_user_id,
            action_type="ask_followup",
            title="测试",
            description="描述",
            confirmation_prompt="确认？",
        ))

        confirmed = repo.mark_confirmed(action.id)

        assert confirmed.status == "confirmed"
        assert confirmed.confirmed_at is not None

    def test_mark_confirmed_rejects_completed(self, repo, owner_user_id, sample_opportunity, temp_db):
        """completed -> confirmed should fail per spec section 7.3."""
        from dataclasses import dataclass, field

        @dataclass(frozen=True)
        class OpportunityActionCandidate:
            action_key: str
            opportunity_id: int
            owner_user_id: int
            action_type: str
            title: str
            description: str
            confirmation_prompt: str
            risk_level: str = "low"
            action_level: int = 1
            execution_mode: str = "local_plan"
            required_capabilities: tuple[str, ...] = ()
            available_capabilities: tuple[str, ...] = ()
            missing_capabilities: tuple[str, ...] = ()
            arguments: dict = field(default_factory=dict)

        action = repo.upsert_candidate(OpportunityActionCandidate(
            action_key="1:confirm_test:sha1:completed",
            opportunity_id=sample_opportunity["id"],
            owner_user_id=owner_user_id,
            action_type="ask_followup",
            title="测试",
            description="描述",
            confirmation_prompt="确认？",
        ))

        # Manually set to completed
        temp_db.execute(
            "UPDATE memory_opportunity_actions SET status = 'completed' WHERE id = ?",
            (action.id,)
        )
        temp_db.commit()

        result = repo.mark_confirmed(action.id)

        # Should return error dict
        assert result["success"] is False
        assert result["error"]["code"] == "invalid_action_transition"

    def test_mark_running_transitions_confirmed(self, repo, owner_user_id, sample_opportunity):
        """confirmed -> running should succeed."""
        from dataclasses import dataclass, field

        @dataclass(frozen=True)
        class OpportunityActionCandidate:
            action_key: str
            opportunity_id: int
            owner_user_id: int
            action_type: str
            title: str
            description: str
            confirmation_prompt: str
            risk_level: str = "low"
            action_level: int = 1
            execution_mode: str = "local_plan"
            required_capabilities: tuple[str, ...] = ()
            available_capabilities: tuple[str, ...] = ()
            missing_capabilities: tuple[str, ...] = ()
            arguments: dict = field(default_factory=dict)

        action = repo.upsert_candidate(OpportunityActionCandidate(
            action_key="1:running_test:sha1:confirmed",
            opportunity_id=sample_opportunity["id"],
            owner_user_id=owner_user_id,
            action_type="ask_followup",
            title="测试",
            description="描述",
            confirmation_prompt="确认？",
        ))
        repo.mark_confirmed(action.id)

        running = repo.mark_running(action.id)

        assert running.status == "running"
        assert running.started_at is not None

    def test_mark_completed_transitions_running(self, repo, owner_user_id, sample_opportunity):
        """running -> completed should succeed with result."""
        from dataclasses import dataclass, field

        @dataclass(frozen=True)
        class OpportunityActionCandidate:
            action_key: str
            opportunity_id: int
            owner_user_id: int
            action_type: str
            title: str
            description: str
            confirmation_prompt: str
            risk_level: str = "low"
            action_level: int = 1
            execution_mode: str = "local_plan"
            required_capabilities: tuple[str, ...] = ()
            available_capabilities: tuple[str, ...] = ()
            missing_capabilities: tuple[str, ...] = ()
            arguments: dict = field(default_factory=dict)

        action = repo.upsert_candidate(OpportunityActionCandidate(
            action_key="1:completed_test:sha1:running",
            opportunity_id=sample_opportunity["id"],
            owner_user_id=owner_user_id,
            action_type="ask_followup",
            title="测试",
            description="描述",
            confirmation_prompt="确认？",
        ))
        repo.mark_confirmed(action.id)
        repo.mark_running(action.id)

        completed = repo.mark_completed(action.id, result={"success": True, "message": "Done"})

        assert completed.status == "completed"
        assert completed.completed_at is not None
        assert completed.result == {"success": True, "message": "Done"}

    def test_mark_needs_setup_transitions_confirmed(self, repo, owner_user_id, sample_opportunity):
        """confirmed -> needs_setup should succeed."""
        from dataclasses import dataclass, field

        @dataclass(frozen=True)
        class OpportunityActionCandidate:
            action_key: str
            opportunity_id: int
            owner_user_id: int
            action_type: str
            title: str
            description: str
            confirmation_prompt: str
            risk_level: str = "medium"
            action_level: int = 2
            execution_mode: str = "automation_create"
            required_capabilities: tuple[str, ...] = ("automation.create",)
            available_capabilities: tuple[str, ...] = ()
            missing_capabilities: tuple[str, ...] = ("automation.create",)
            arguments: dict = field(default_factory=dict)

        action = repo.upsert_candidate(OpportunityActionCandidate(
            action_key="1:needs_setup_test:sha1:confirmed",
            opportunity_id=sample_opportunity["id"],
            owner_user_id=owner_user_id,
            action_type="create_automation",
            title="测试",
            description="描述",
            confirmation_prompt="确认？",
        ))
        repo.mark_confirmed(action.id)

        needs_setup = repo.mark_needs_setup(
            action.id,
            missing_capabilities=["automation.create"],
            result={"message": "Need automation.create capability"},
        )

        assert needs_setup.status == "needs_setup"

    def test_mark_blocked_transitions_confirmed(self, repo, owner_user_id, sample_opportunity):
        """confirmed -> blocked should succeed."""
        from dataclasses import dataclass, field

        @dataclass(frozen=True)
        class OpportunityActionCandidate:
            action_key: str
            opportunity_id: int
            owner_user_id: int
            action_type: str
            title: str
            description: str
            confirmation_prompt: str
            risk_level: str = "high"
            action_level: int = 3
            execution_mode: str = "external_tool"
            required_capabilities: tuple[str, ...] = ()
            available_capabilities: tuple[str, ...] = ()
            missing_capabilities: tuple[str, ...] = ()
            arguments: dict = field(default_factory=dict)

        action = repo.upsert_candidate(OpportunityActionCandidate(
            action_key="1:blocked_test:sha1:confirmed",
            opportunity_id=sample_opportunity["id"],
            owner_user_id=owner_user_id,
            action_type="send_email",
            title="测试",
            description="描述",
            confirmation_prompt="确认？",
            risk_level="high",
            execution_mode="external_tool",
        ))
        repo.mark_confirmed(action.id)

        blocked = repo.mark_blocked(action.id, error={"code": "external_tool_not_allowed", "message": "MVP blocked"})

        assert blocked.status == "blocked"

    def test_cancel_transitions_planned(self, repo, owner_user_id, sample_opportunity):
        """planned -> cancelled should succeed."""
        from dataclasses import dataclass, field

        @dataclass(frozen=True)
        class OpportunityActionCandidate:
            action_key: str
            opportunity_id: int
            owner_user_id: int
            action_type: str
            title: str
            description: str
            confirmation_prompt: str
            risk_level: str = "low"
            action_level: int = 1
            execution_mode: str = "local_plan"
            required_capabilities: tuple[str, ...] = ()
            available_capabilities: tuple[str, ...] = ()
            missing_capabilities: tuple[str, ...] = ()
            arguments: dict = field(default_factory=dict)

        action = repo.upsert_candidate(OpportunityActionCandidate(
            action_key="1:cancel_test:sha1:planned",
            opportunity_id=sample_opportunity["id"],
            owner_user_id=owner_user_id,
            action_type="ask_followup",
            title="测试",
            description="描述",
            confirmation_prompt="确认？",
        ))

        cancelled = repo.cancel(action.id)

        assert cancelled.status == "cancelled"
        assert cancelled.cancelled_at is not None

    def test_cannot_run_completed_action(self, repo, owner_user_id, sample_opportunity, temp_db):
        """running -> completed on already completed action should fail per spec."""
        from dataclasses import dataclass, field

        @dataclass(frozen=True)
        class OpportunityActionCandidate:
            action_key: str
            opportunity_id: int
            owner_user_id: int
            action_type: str
            title: str
            description: str
            confirmation_prompt: str
            risk_level: str = "low"
            action_level: int = 1
            execution_mode: str = "local_plan"
            required_capabilities: tuple[str, ...] = ()
            available_capabilities: tuple[str, ...] = ()
            missing_capabilities: tuple[str, ...] = ()
            arguments: dict = field(default_factory=dict)

        action = repo.upsert_candidate(OpportunityActionCandidate(
            action_key="1:no_run_completed:sha1:completed",
            opportunity_id=sample_opportunity["id"],
            owner_user_id=owner_user_id,
            action_type="ask_followup",
            title="测试",
            description="描述",
            confirmation_prompt="确认？",
        ))
        repo.mark_confirmed(action.id)
        repo.mark_running(action.id)
        repo.mark_completed(action.id, result={})

        # Try to run again
        result = repo.mark_running(action.id)

        assert result["success"] is False
        assert result["error"]["code"] == "invalid_action_transition"


class TestOpportunityActionRepositoryTransaction:
    """Tests for transaction behavior per spec section 11.3."""

    def test_mark_completed_updates_result_json(self, repo, owner_user_id, sample_opportunity):
        """mark_completed should store result in result_json."""
        from dataclasses import dataclass, field

        @dataclass(frozen=True)
        class OpportunityActionCandidate:
            action_key: str
            opportunity_id: int
            owner_user_id: int
            action_type: str
            title: str
            description: str
            confirmation_prompt: str
            risk_level: str = "low"
            action_level: int = 1
            execution_mode: str = "local_plan"
            required_capabilities: tuple[str, ...] = ()
            available_capabilities: tuple[str, ...] = ()
            missing_capabilities: tuple[str, ...] = ()
            arguments: dict = field(default_factory=dict)

        action = repo.upsert_candidate(OpportunityActionCandidate(
            action_key="1:result_test:sha1:running",
            opportunity_id=sample_opportunity["id"],
            owner_user_id=owner_user_id,
            action_type="ask_followup",
            title="测试",
            description="描述",
            confirmation_prompt="确认？",
        ))
        repo.mark_confirmed(action.id)
        repo.mark_running(action.id)

        result_data = {
            "plan_created": True,
            "plan_type": "followup_question",
            "question": "你之前提到的计划进展如何？",
        }
        completed = repo.mark_completed(action.id, result=result_data)

        assert completed.result == result_data


class TestOpportunityActionRepositoryCapabilities:
    """Tests for capability-related fields."""

    def test_stores_capabilities_json(self, repo, owner_user_id, sample_opportunity):
        """Should store capabilities in JSON format."""
        from dataclasses import dataclass, field

        @dataclass(frozen=True)
        class OpportunityActionCandidate:
            action_key: str
            opportunity_id: int
            owner_user_id: int
            action_type: str
            title: str
            description: str
            confirmation_prompt: str
            risk_level: str = "medium"
            action_level: int = 2
            execution_mode: str = "automation_create"
            required_capabilities: tuple[str, ...] = ("automation.create",)
            available_capabilities: tuple[str, ...] = ()
            missing_capabilities: tuple[str, ...] = ("automation.create",)
            arguments: dict = field(default_factory=dict)

        action = repo.upsert_candidate(OpportunityActionCandidate(
            action_key="1:cap_test:sha1:caps",
            opportunity_id=sample_opportunity["id"],
            owner_user_id=owner_user_id,
            action_type="create_automation",
            title="测试",
            description="描述",
            confirmation_prompt="确认？",
            required_capabilities=("automation.create", "calendar.write"),
            available_capabilities=("calendar.write",),
            missing_capabilities=("automation.create",),
        ))

        assert action.required_capabilities == ("automation.create", "calendar.write")
        assert action.available_capabilities == ("calendar.write",)
        assert action.missing_capabilities == ("automation.create",)


class TestOpportunityActionRepositoryArguments:
    """Tests for arguments_json handling."""

    def test_stores_arguments_json(self, repo, owner_user_id, sample_opportunity):
        """Should store arguments in JSON format."""
        from dataclasses import dataclass, field

        @dataclass(frozen=True)
        class OpportunityActionCandidate:
            action_key: str
            opportunity_id: int
            owner_user_id: int
            action_type: str
            title: str
            description: str
            confirmation_prompt: str
            risk_level: str = "low"
            action_level: int = 1
            execution_mode: str = "local_plan"
            required_capabilities: tuple[str, ...] = ()
            available_capabilities: tuple[str, ...] = ()
            missing_capabilities: tuple[str, ...] = ()
            arguments: dict = field(default_factory=dict)

        args = {
            "title": "每周日晚提醒",
            "schedule_hint": {
                "frequency": "weekly",
                "day_of_week": "sunday",
            },
        }

        action = repo.upsert_candidate(OpportunityActionCandidate(
            action_key="1:args_test:sha1:args",
            opportunity_id=sample_opportunity["id"],
            owner_user_id=owner_user_id,
            action_type="create_automation",
            title="测试",
            description="描述",
            confirmation_prompt="确认？",
            arguments=args,
        ))

        assert action.arguments == args
