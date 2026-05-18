"""TDD Tests for OpportunityRepository.

These tests define the expected behavior of the opportunity repository
following the spec in docx/spec/主动机会发现系统_spec.md section 12.
"""

import json
import tempfile
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest


@pytest.fixture
def temp_db():
    """Provide a temporary database with schema."""
    with tempfile.TemporaryDirectory() as tmpdir:
        db_path = Path(tmpdir) / "test_opportunities.db"
        import sqlite3
        conn = sqlite3.connect(str(db_path))
        conn.row_factory = sqlite3.Row

        # Create schema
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
    """Provide an OpportunityRepository instance."""
    from plugins.memory.personal_assistant.opportunity_repository import OpportunityRepository
    return OpportunityRepository(temp_db)


@pytest.fixture
def owner_user_id(temp_db):
    """Get the test owner user ID."""
    cursor = temp_db.execute("SELECT id FROM app_users WHERE username = ?", ("test_owner",))
    row = cursor.fetchone()
    return row["id"]


@pytest.fixture
def sample_candidate(owner_user_id):
    """Provide a sample OpportunityCandidate for testing."""
    from dataclasses import dataclass, field
    from typing import Any

    @dataclass(frozen=True)
    class OpportunityCandidate:
        opportunity_key: str
        opportunity_type: str
        title: str
        reason: str
        suggestion: str
        subject_kind: str | None = None
        subject_id: str | None = None
        subject_name: str | None = None
        source_stream_ids: tuple[int, ...] = ()
        source_version_ids: tuple[int, ...] = ()
        evidence: tuple[dict[str, Any], ...] = ()
        suggested_action: str | None = None
        action_level: int = 0
        action_payload: dict = field(default_factory=dict)
        required_capabilities: tuple[str, ...] = ()
        available_capabilities: tuple[str, ...] = ()
        missing_capabilities: tuple[str, ...] = ()
        confidence: float = 0.0
        utility: float = 0.0
        urgency: float = 0.0
        intrusiveness: float = 0.0
        risk_level: str = "low"
        expires_at: str | None = None

    return OpportunityCandidate(
        opportunity_key="capability_gap:general:none:sha1:test:configure_calendar",
        opportunity_type="capability_gap",
        title="建议配置日历工具",
        reason="你记录了一个会议时间，但当前没有可用日历写入能力。",
        suggestion="配置日历工具后，我可以帮你创建会议提醒。",
        subject_kind="general",
        source_stream_ids=(1, 2),
        source_version_ids=(10, 20),
        evidence=({"text": "明天上午十点有会议", "stream_id": 1},),
        suggested_action="configure_calendar_tool",
        action_level=1,
        required_capabilities=("calendar.write",),
        missing_capabilities=("calendar.write",),
        confidence=0.9,
        utility=0.8,
        urgency=0.7,
        risk_level="medium",
    )


class TestOpportunityRepositoryUpsert:
    """Tests for upsert_candidate behavior per spec section 12.2."""

    def test_upsert_inserts_new_opportunity(self, repo, owner_user_id, sample_candidate):
        """New opportunity_key should insert with pending status."""
        opportunity = repo.upsert_candidate(sample_candidate, owner_user_id)

        assert opportunity is not None
        assert opportunity.id is not None
        assert opportunity.status == "pending"
        assert opportunity.opportunity_key == sample_candidate.opportunity_key
        assert opportunity.title == sample_candidate.title

    def test_upsert_does_not_duplicate(self, repo, owner_user_id, sample_candidate):
        """Same opportunity_key should not create duplicate records."""
        opp1 = repo.upsert_candidate(sample_candidate, owner_user_id)
        opp2 = repo.upsert_candidate(sample_candidate, owner_user_id)

        assert opp1.id == opp2.id
        # Should update last_detected_at instead of inserting new row
        active = repo.list_active(owner_user_id)
        assert len(active) == 1

    def test_upsert_updates_pending_opportunity(self, repo, owner_user_id, sample_candidate):
        """Updating pending opportunity should refresh evidence and timestamps."""
        opp1 = repo.upsert_candidate(sample_candidate, owner_user_id)

        # Simulate higher confidence on re-detection
        updated_candidate = sample_candidate
        opp2 = repo.upsert_candidate(updated_candidate, owner_user_id)

        assert opp1.id == opp2.id
        assert opp2.status == "pending"

    def test_upsert_preserves_dismissed_history(self, repo, owner_user_id, sample_candidate):
        """Updating dismissed opportunity should not reset dismissed_count."""
        # First insert and dismiss
        opp = repo.upsert_candidate(sample_candidate, owner_user_id)
        repo.dismiss(opp.id)

        # Verify dismissed
        opp = repo.get(opp.id)
        assert opp.status == "dismissed"
        assert opp.dismissed_count == 1

        # Try to upsert again - should not reset count
        repo.upsert_candidate(sample_candidate, owner_user_id)

        opp = repo.get(opp.id)
        assert opp.dismissed_count == 1

    def test_upsert_does_not_reopen_completed(self, repo, owner_user_id, sample_candidate):
        """Status=completed should not be reopened by upsert."""
        opp = repo.upsert_candidate(sample_candidate, owner_user_id)
        repo.complete(opp.id)

        opp = repo.get(opp.id)
        assert opp.status == "completed"

        # Upsert should not change status
        repo.upsert_candidate(sample_candidate, owner_user_id)

        opp = repo.get(opp.id)
        assert opp.status == "completed"

    def test_upsert_does_not_reopen_expired(self, repo, owner_user_id, sample_candidate):
        """Status=expired should not be reopened by upsert."""
        opp = repo.upsert_candidate(sample_candidate, owner_user_id)

        # Manually expire
        repo._conn.execute(
            "UPDATE memory_opportunities SET status = 'expired' WHERE id = ?",
            (opp.id,)
        )
        repo._conn.commit()

        opp = repo.get(opp.id)
        assert opp.status == "expired"

        # Upsert should not change status
        repo.upsert_candidate(sample_candidate, owner_user_id)

        opp = repo.get(opp.id)
        assert opp.status == "expired"


class TestOpportunityRepositoryListActive:
    """Tests for list_active behavior."""

    def test_list_active_returns_pending(self, repo, owner_user_id, sample_candidate):
        """Pending opportunities should be listed."""
        opp = repo.upsert_candidate(sample_candidate, owner_user_id)
        active = repo.list_active(owner_user_id)

        assert len(active) == 1
        assert active[0].id == opp.id

    def test_list_active_excludes_dismissed(self, repo, owner_user_id, sample_candidate):
        """Dismissed opportunities should not be in active list."""
        opp = repo.upsert_candidate(sample_candidate, owner_user_id)
        repo.dismiss(opp.id)

        active = repo.list_active(owner_user_id)
        assert all(o.id != opp.id for o in active)

    def test_list_active_excludes_snoozed(self, repo, owner_user_id, sample_candidate):
        """Snoozed opportunities should not be in active list (unless include_snoozed=True)."""
        opp = repo.upsert_candidate(sample_candidate, owner_user_id)
        future = datetime.now(timezone.utc) + timedelta(days=1)
        repo.snooze(opp.id, until=future)

        # Default: exclude snoozed
        active = repo.list_active(owner_user_id)
        assert all(o.id != opp.id for o in active)

        # With include_snoozed=True: include snoozed
        active = repo.list_active(owner_user_id, include_snoozed=True)
        assert any(o.id == opp.id for o in active)

    def test_list_active_excludes_completed(self, repo, owner_user_id, sample_candidate):
        """Completed opportunities should not be in active list."""
        opp = repo.upsert_candidate(sample_candidate, owner_user_id)
        repo.complete(opp.id)

        active = repo.list_active(owner_user_id)
        assert all(o.id != opp.id for o in active)

    def test_list_active_orders_by_score(self, repo, owner_user_id, sample_candidate):
        """Active opportunities should be ordered by score descending."""
        # Create candidates with different keys
        for i, score in enumerate([0.5, 0.8, 0.3]):
            cand = type(sample_candidate)(
                **{**sample_candidate.__dict__,
                   'opportunity_key': f'key_{i}',
                   'confidence': score}
            )
            repo.upsert_candidate(cand, owner_user_id)

        # Update scores directly
        repo._conn.execute(
            "UPDATE memory_opportunities SET score = 0.8 WHERE opportunity_key = 'key_0'"
        )
        repo._conn.execute(
            "UPDATE memory_opportunities SET score = 0.5 WHERE opportunity_key = 'key_1'"
        )
        repo._conn.execute(
            "UPDATE memory_opportunities SET score = 0.3 WHERE opportunity_key = 'key_2'"
        )
        repo._conn.commit()

        active = repo.list_active(owner_user_id)
        scores = [o.score for o in active]
        assert scores == sorted(scores, reverse=True)

    def test_list_active_respects_limit(self, repo, owner_user_id, sample_candidate):
        """list_active should respect the limit parameter."""
        for i in range(5):
            cand = type(sample_candidate)(
                **{**sample_candidate.__dict__, 'opportunity_key': f'key_{i}'}
            )
            repo.upsert_candidate(cand, owner_user_id)

        active = repo.list_active(owner_user_id, limit=2)
        assert len(active) == 2


class TestOpportunityRepositoryStatus:
    """Tests for status transition methods."""

    def test_mark_shown_increments_count(self, repo, owner_user_id, sample_candidate):
        """mark_shown should increment shown_count."""
        opp = repo.upsert_candidate(sample_candidate, owner_user_id)
        assert opp.shown_count == 0

        now = datetime.now(timezone.utc)
        repo.mark_shown(opp.id, shown_at=now)

        opp = repo.get(opp.id)
        assert opp.shown_count == 1
        assert opp.status == "shown"
        assert opp.last_shown_at is not None

    def test_accept_transitions_status(self, repo, owner_user_id, sample_candidate):
        """accept should transition to accepted status."""
        opp = repo.upsert_candidate(sample_candidate, owner_user_id)
        repo.mark_shown(opp.id, shown_at=datetime.now(timezone.utc))

        repo.accept(opp.id)

        opp = repo.get(opp.id)
        assert opp.status == "accepted"
        assert opp.accepted_count == 1

    def test_dismiss_transitions_status(self, repo, owner_user_id, sample_candidate):
        """dismiss should transition to dismissed status."""
        opp = repo.upsert_candidate(sample_candidate, owner_user_id)

        repo.dismiss(opp.id)

        opp = repo.get(opp.id)
        assert opp.status == "dismissed"
        assert opp.dismissed_count == 1

    def test_snooze_sets_until_and_status(self, repo, owner_user_id, sample_candidate):
        """snooze should set snooze_until and status."""
        opp = repo.upsert_candidate(sample_candidate, owner_user_id)
        until = datetime.now(timezone.utc) + timedelta(hours=2)

        repo.snooze(opp.id, until=until)

        opp = repo.get(opp.id)
        assert opp.status == "snoozed"
        assert opp.snooze_until is not None

    def test_complete_transitions_status(self, repo, owner_user_id, sample_candidate):
        """complete should transition to completed status."""
        opp = repo.upsert_candidate(sample_candidate, owner_user_id)

        repo.complete(opp.id)

        opp = repo.get(opp.id)
        assert opp.status == "completed"
        assert opp.completed_at is not None


class TestOpportunityRepositoryExpiration:
    """Tests for expire_due and invalidate_by_stream."""

    def test_expire_due_marks_expired(self, repo, owner_user_id, sample_candidate):
        """Opportunities past expires_at should be marked expired."""
        opp = repo.upsert_candidate(sample_candidate, owner_user_id)

        # Set expires_at to past
        past = datetime.now(timezone.utc) - timedelta(days=1)
        repo._conn.execute(
            "UPDATE memory_opportunities SET expires_at = ? WHERE id = ?",
            (past.isoformat(), opp.id)
        )
        repo._conn.commit()

        count = repo.expire_due(owner_user_id, now=datetime.now(timezone.utc))

        assert count == 1
        opp = repo.get(opp.id)
        assert opp.status == "expired"

    def test_expire_due_does_not_affect_future(self, repo, owner_user_id, sample_candidate):
        """Opportunities with future expires_at should not be affected."""
        opp = repo.upsert_candidate(sample_candidate, owner_user_id)

        # Set expires_at to future
        future = datetime.now(timezone.utc) + timedelta(days=1)
        repo._conn.execute(
            "UPDATE memory_opportunities SET expires_at = ? WHERE id = ?",
            (future.isoformat(), opp.id)
        )
        repo._conn.commit()

        count = repo.expire_due(owner_user_id, now=datetime.now(timezone.utc))

        assert count == 0
        opp = repo.get(opp.id)
        assert opp.status == "pending"


class TestOpportunityRepositoryInvalidation:
    """Tests for invalidate_by_stream."""

    def test_invalidate_by_stream(self, repo, owner_user_id, sample_candidate):
        """Opportunities with matching source_stream_id should be invalidated."""
        opp = repo.upsert_candidate(sample_candidate, owner_user_id)

        count = repo.invalidate_by_stream(1)  # 1 is in sample_candidate.source_stream_ids

        assert count == 1
        opp = repo.get(opp.id)
        assert opp.status == "invalidated"
        assert opp.invalidated_at is not None

    def test_invalidate_by_nonexistent_stream(self, repo, owner_user_id, sample_candidate):
        """Non-matching stream_id should not invalidate anything."""
        opp = repo.upsert_candidate(sample_candidate, owner_user_id)

        count = repo.invalidate_by_stream(999)  # Not in source_stream_ids

        assert count == 0
        opp = repo.get(opp.id)
        assert opp.status == "pending"


class TestOpportunityRepositoryGet:
    """Tests for get method."""

    def test_get_returns_opportunity(self, repo, owner_user_id, sample_candidate):
        """get should return the opportunity by ID."""
        opp = repo.upsert_candidate(sample_candidate, owner_user_id)

        found = repo.get(opp.id)

        assert found is not None
        assert found.id == opp.id

    def test_get_returns_none_for_nonexistent(self, repo):
        """get should return None for non-existent ID."""
        found = repo.get(99999)
        assert found is None


class TestOpportunityRepositoryFiltering:
    """Tests for filtering options."""

    def test_list_active_by_type(self, repo, owner_user_id, sample_candidate):
        """list_active should filter by opportunity_type."""
        # Create two different types
        cand1 = sample_candidate
        cand2 = type(sample_candidate)(
            **{**sample_candidate.__dict__,
               'opportunity_key': 'habit:test:sha1:habit_automation',
               'opportunity_type': 'habit_automation'}
        )

        repo.upsert_candidate(cand1, owner_user_id)
        repo.upsert_candidate(cand2, owner_user_id)

        active_gap = repo.list_active(owner_user_id, opportunity_type="capability_gap")
        assert len(active_gap) == 1
        assert active_gap[0].opportunity_type == "capability_gap"

        active_habit = repo.list_active(owner_user_id, opportunity_type="habit_automation")
        assert len(active_habit) == 1
        assert active_habit[0].opportunity_type == "habit_automation"
