"""TDD Tests for OpportunityActionPlanner.

These tests define the expected behavior of the opportunity action planner
following the spec in docx/spec/主动机会动作闭环_spec.md section 9.

Phase 2: Action Models & Planner
"""

import pytest


class TestOpportunityActionPlanner:
    """Tests for OpportunityActionPlanner."""

    def test_planner_for_capability_gap(self, repo, owner_user_id, sample_opportunity, temp_db):
        """capability_gap -> setup_capability per spec section 9.2."""
        from plugins.memory.personal_assistant.opportunity_action_planner import OpportunityActionPlanner
        from plugins.memory.personal_assistant.opportunity_models import Opportunity

        # Update opportunity to capability_gap type with missing capability
        temp_db.execute("""
            UPDATE memory_opportunities SET
                opportunity_type = 'capability_gap',
                suggested_action = 'setup_capability',
                missing_capabilities_json = '["calendar.write"]',
                title = '建议配置日历工具'
            WHERE id = ?
        """, (sample_opportunity["id"],))
        temp_db.commit()

        # Reload opportunity
        cursor = temp_db.execute(
            "SELECT * FROM memory_opportunities WHERE id = ?",
            (sample_opportunity["id"],)
        )
        row = dict(cursor.fetchone())
        opp = Opportunity(
            id=row["id"],
            owner_user_id=row["owner_user_id"],
            opportunity_key=row["opportunity_key"],
            opportunity_type=row["opportunity_type"],
            status=row["status"],
            title=row["title"],
            reason=row["reason"],
            suggestion=row["suggestion"],
            subject_kind=row["subject_kind"],
            subject_id=row["subject_id"],
            subject_name=row["subject_name"],
            suggested_action=row["suggested_action"],
            action_level=row["action_level"],
            action_payload={},
            source_stream_ids=(),
            source_version_ids=(),
            evidence=(),
            required_capabilities=tuple(),
            available_capabilities=tuple(),
            missing_capabilities=tuple(eval(row["missing_capabilities_json"])),
            confidence=0.8,
            utility=0.7,
            urgency=0.6,
            intrusiveness=0.1,
            risk_level="low",
            score=0.7,
            created_at=row["created_at"],
            updated_at=row["updated_at"],
        )

        planner = OpportunityActionPlanner()
        candidates = planner.plan(opp, locale="zh")

        assert len(candidates) >= 1
        # First action should be setup_capability
        action = candidates[0]
        assert action.action_type == "setup_capability"
        assert "calendar.write" in action.required_capabilities
        assert "calendar.write" in action.missing_capabilities
        assert action.execution_mode == "explain_only"

    def test_planner_for_habit_automation(self, repo, owner_user_id, sample_opportunity):
        """habit_automation -> create_automation per spec section 9.2."""
        from plugins.memory.personal_assistant.opportunity_action_planner import OpportunityActionPlanner
        from plugins.memory.personal_assistant.opportunity_models import Opportunity

        planner = OpportunityActionPlanner()
        opp = Opportunity(
            id=sample_opportunity["id"],
            owner_user_id=owner_user_id,
            opportunity_key="test:habit_automation:key1",
            opportunity_type="habit_automation",
            status="pending",
            title="每周日晚创建周记",
            reason="你每周日都创建周记。",
            suggestion="创建自动化提醒。",
            subject_kind="general",
            subject_id=None,
            subject_name=None,
            suggested_action="create_automation",
            action_level=2,
            action_payload={},
            source_stream_ids=(1, 2),
            source_version_ids=(),
            evidence=(),
            required_capabilities=("automation.create",),
            available_capabilities=(),
            missing_capabilities=("automation.create",),
            confidence=0.9,
            utility=0.8,
            urgency=0.5,
            intrusiveness=0.1,
            risk_level="medium",
            score=0.75,
            created_at="2024-01-01T00:00:00+00:00",
            updated_at="2024-01-01T00:00:00+00:00",
        )

        candidates = planner.plan(opp, locale="zh")

        assert len(candidates) >= 1
        action = candidates[0]
        assert action.action_type == "create_automation"
        assert action.execution_mode == "automation_create"
        assert "automation.create" in action.required_capabilities
        assert "title" in action.arguments

    def test_planner_for_forgotten_intent(self, repo, owner_user_id, sample_opportunity):
        """forgotten_intent -> ask_followup per spec section 9.2."""
        from plugins.memory.personal_assistant.opportunity_action_planner import OpportunityActionPlanner
        from plugins.memory.personal_assistant.opportunity_models import Opportunity

        planner = OpportunityActionPlanner()
        opp = Opportunity(
            id=sample_opportunity["id"],
            owner_user_id=owner_user_id,
            opportunity_key="test:forgotten_intent:key1",
            opportunity_type="forgotten_intent",
            status="pending",
            title="健身计划",
            reason="你之前提到想开始健身，现在没有后续。",
            suggestion="是否继续这个计划？",
            subject_kind="general",
            subject_id=None,
            subject_name=None,
            suggested_action="ask_followup",
            action_level=1,
            action_payload={},
            source_stream_ids=(1,),
            source_version_ids=(),
            evidence=(),
            required_capabilities=(),
            available_capabilities=(),
            missing_capabilities=(),
            confidence=0.7,
            utility=0.6,
            urgency=0.4,
            intrusiveness=0.2,
            risk_level="low",
            score=0.6,
            created_at="2024-01-01T00:00:00+00:00",
            updated_at="2024-01-01T00:00:00+00:00",
        )

        candidates = planner.plan(opp, locale="zh")

        assert len(candidates) >= 1
        action = candidates[0]
        assert action.action_type == "ask_followup"
        assert action.execution_mode == "local_plan"
        assert "question" in action.arguments

    def test_planner_for_progress_check(self, repo, owner_user_id, sample_opportunity):
        """progress_check -> ask_progress per spec section 9.2."""
        from plugins.memory.personal_assistant.opportunity_action_planner import OpportunityActionPlanner
        from plugins.memory.personal_assistant.opportunity_models import Opportunity

        planner = OpportunityActionPlanner()
        opp = Opportunity(
            id=sample_opportunity["id"],
            owner_user_id=owner_user_id,
            opportunity_key="test:progress_check:key1",
            opportunity_type="progress_check",
            status="pending",
            title="论文目标",
            reason="论文目标已经两周没有更新。",
            suggestion="当前进度如何？",
            subject_kind="general",
            subject_id=None,
            subject_name=None,
            suggested_action="ask_progress",
            action_level=1,
            action_payload={},
            source_stream_ids=(1,),
            source_version_ids=(),
            evidence=(),
            required_capabilities=(),
            available_capabilities=(),
            missing_capabilities=(),
            confidence=0.7,
            utility=0.7,
            urgency=0.5,
            intrusiveness=0.2,
            risk_level="low",
            score=0.65,
            created_at="2024-01-01T00:00:00+00:00",
            updated_at="2024-01-01T00:00:00+00:00",
        )

        candidates = planner.plan(opp, locale="zh")

        assert len(candidates) >= 1
        action = candidates[0]
        assert action.action_type == "ask_progress"
        assert action.execution_mode == "local_plan"
        assert "question" in action.arguments
        assert "followup_options" in action.arguments

    def test_planner_generates_stable_action_key(self, repo, owner_user_id, sample_opportunity):
        """action_key should be stable per spec section 7.2."""
        from plugins.memory.personal_assistant.opportunity_action_planner import OpportunityActionPlanner
        from plugins.memory.personal_assistant.opportunity_models import Opportunity

        planner = OpportunityActionPlanner()
        opp = Opportunity(
            id=sample_opportunity["id"],
            owner_user_id=owner_user_id,
            opportunity_key="test:habit:key1",
            opportunity_type="habit_automation",
            status="pending",
            title="每周日晚创建周记",
            reason="你每周日都创建周记。",
            suggestion="创建自动化提醒。",
            subject_kind="general",
            subject_id=None,
            subject_name=None,
            suggested_action="create_automation",
            action_level=2,
            action_payload={},
            source_stream_ids=(1, 2),
            source_version_ids=(),
            evidence=(),
            required_capabilities=("automation.create",),
            available_capabilities=(),
            missing_capabilities=("automation.create",),
            confidence=0.9,
            utility=0.8,
            urgency=0.5,
            intrusiveness=0.1,
            risk_level="medium",
            score=0.75,
            created_at="2024-01-01T00:00:00+00:00",
            updated_at="2024-01-01T00:00:00+00:00",
        )

        # Call plan twice with same opportunity
        candidates1 = planner.plan(opp, locale="zh")
        candidates2 = planner.plan(opp, locale="zh")

        assert len(candidates1) >= 1
        assert len(candidates2) >= 1
        # Action keys should be stable
        assert candidates1[0].action_key == candidates2[0].action_key

    def test_planner_includes_confirmation_prompt(self, repo, owner_user_id, sample_opportunity):
        """Action should have confirmation_prompt per spec section 8.1."""
        from plugins.memory.personal_assistant.opportunity_action_planner import OpportunityActionPlanner
        from plugins.memory.personal_assistant.opportunity_models import Opportunity

        planner = OpportunityActionPlanner()
        opp = Opportunity(
            id=sample_opportunity["id"],
            owner_user_id=owner_user_id,
            opportunity_key="test:habit:key2",
            opportunity_type="habit_automation",
            status="pending",
            title="每周日晚创建周记",
            reason="你每周日都创建周记。",
            suggestion="创建自动化提醒。",
            subject_kind="general",
            subject_id=None,
            subject_name=None,
            suggested_action="create_automation",
            action_level=2,
            action_payload={},
            source_stream_ids=(1, 2),
            source_version_ids=(),
            evidence=(),
            required_capabilities=("automation.create",),
            available_capabilities=(),
            missing_capabilities=("automation.create",),
            confidence=0.9,
            utility=0.8,
            urgency=0.5,
            intrusiveness=0.1,
            risk_level="medium",
            score=0.75,
            created_at="2024-01-01T00:00:00+00:00",
            updated_at="2024-01-01T00:00:00+00:00",
        )

        candidates = planner.plan(opp, locale="zh")

        assert len(candidates) >= 1
        action = candidates[0]
        assert action.confirmation_prompt is not None
        assert len(action.confirmation_prompt) > 0

    def test_planner_respects_capabilities(self, repo, owner_user_id, sample_opportunity):
        """Planner should compute available/missing capabilities correctly."""
        from plugins.memory.personal_assistant.opportunity_action_planner import OpportunityActionPlanner
        from plugins.memory.personal_assistant.opportunity_models import Opportunity

        # Create a capability snapshot
        class MockCapabilitySnapshot:
            def has_capability(self, cap: str) -> bool:
                return cap == "calendar.write"

            def get_available(self) -> list[str]:
                return ["calendar.write"]

        planner = OpportunityActionPlanner()
        opp = Opportunity(
            id=sample_opportunity["id"],
            owner_user_id=owner_user_id,
            opportunity_key="test:cap:key1",
            opportunity_type="capability_gap",
            status="pending",
            title="配置日历",
            reason="需要日历能力。",
            suggestion="配置日历。",
            subject_kind="general",
            subject_id=None,
            subject_name=None,
            suggested_action="setup_capability",
            action_level=1,
            action_payload={},
            source_stream_ids=(1,),
            source_version_ids=(),
            evidence=(),
            required_capabilities=("calendar.write", "automation.create"),
            available_capabilities=(),
            missing_capabilities=("calendar.write", "automation.create"),
            confidence=0.8,
            utility=0.7,
            urgency=0.6,
            intrusiveness=0.1,
            risk_level="low",
            score=0.7,
            created_at="2024-01-01T00:00:00+00:00",
            updated_at="2024-01-01T00:00:00+00:00",
        )

        caps = MockCapabilitySnapshot()
        candidates = planner.plan(opp, locale="zh", capabilities=caps)

        assert len(candidates) >= 1
        action = candidates[0]
        # calendar.write should be available, automation.create should be missing
        assert "calendar.write" in action.available_capabilities
        assert "automation.create" in action.missing_capabilities

    def test_planner_returns_empty_for_inactive_opportunity(self, repo, owner_user_id, sample_opportunity):
        """Low score or inactive opportunity should not generate action."""
        from plugins.memory.personal_assistant.opportunity_action_planner import OpportunityActionPlanner
        from plugins.memory.personal_assistant.opportunity_models import Opportunity

        planner = OpportunityActionPlanner()
        opp = Opportunity(
            id=sample_opportunity["id"],
            owner_user_id=owner_user_id,
            opportunity_key="test:low_score:key1",
            opportunity_type="habit_automation",
            status="dismissed",  # Inactive
            title="低分机会",
            reason="这是一个低分机会。",
            suggestion="忽略。",
            subject_kind="general",
            subject_id=None,
            subject_name=None,
            suggested_action="create_automation",
            action_level=2,
            action_payload={},
            source_stream_ids=(),
            source_version_ids=(),
            evidence=(),
            required_capabilities=(),
            available_capabilities=(),
            missing_capabilities=(),
            confidence=0.2,  # Low confidence
            utility=0.2,
            urgency=0.2,
            intrusiveness=0.8,
            risk_level="low",
            score=0.1,  # Very low score
            created_at="2024-01-01T00:00:00+00:00",
            updated_at="2024-01-01T00:00:00+00:00",
        )

        candidates = planner.plan(opp, locale="zh")

        # Should either return empty or skip generation
        # Per spec: low score/inactive should not generate action
        assert len(candidates) == 0

    def test_planner_chinese_locale(self, repo, owner_user_id, sample_opportunity):
        """Chinese locale should generate Chinese confirmation prompts."""
        from plugins.memory.personal_assistant.opportunity_action_planner import OpportunityActionPlanner
        from plugins.memory.personal_assistant.opportunity_models import Opportunity

        planner = OpportunityActionPlanner()
        opp = Opportunity(
            id=sample_opportunity["id"],
            owner_user_id=owner_user_id,
            opportunity_key="test:zh:key1",
            opportunity_type="forgotten_intent",
            status="pending",
            title="健身计划",
            reason="你之前提到想开始健身。",
            suggestion="是否继续？",
            subject_kind="general",
            subject_id=None,
            subject_name=None,
            suggested_action="ask_followup",
            action_level=1,
            action_payload={},
            source_stream_ids=(1,),
            source_version_ids=(),
            evidence=(),
            required_capabilities=(),
            available_capabilities=(),
            missing_capabilities=(),
            confidence=0.7,
            utility=0.6,
            urgency=0.4,
            intrusiveness=0.2,
            risk_level="low",
            score=0.6,
            created_at="2024-01-01T00:00:00+00:00",
            updated_at="2024-01-01T00:00:00+00:00",
        )

        candidates = planner.plan(opp, locale="zh")

        assert len(candidates) >= 1
        action = candidates[0]
        # Chinese locale should produce Chinese prompt
        assert any(c >= '一' and c <= '鿿' for c in action.confirmation_prompt)


# Fixtures
@pytest.fixture
def temp_db():
    """Provide a temporary database with schema."""
    import tempfile
    from pathlib import Path

    with tempfile.TemporaryDirectory() as tmpdir:
        db_path = Path(tmpdir) / "test_planner.db"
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
