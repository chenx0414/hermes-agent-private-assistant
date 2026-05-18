"""OpportunityActionRepository - SQLite persistence for opportunity actions.

This module implements the repository pattern for memory_opportunity_actions table
per spec section 11.
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any, Mapping, Sequence

from .opportunity_actions import OpportunityAction, OpportunityActionCandidate


# Valid action statuses per spec section 7.3
VALID_STATUSES = frozenset({
    "planned",
    "confirmed",
    "running",
    "needs_setup",
    "blocked",
    "completed",
    "failed",
    "cancelled",
    "expired",
})

# Terminal statuses per spec section 7.3
TERMINAL_STATUSES = frozenset({
    "completed",
    "cancelled",
    "expired",
    "blocked",
    "failed",
})

# Allowed state transitions per spec section 7.3
ALLOWED_TRANSITIONS: dict[str, set[str]] = {
    "planned": {"confirmed", "cancelled", "expired"},
    "confirmed": {"running", "needs_setup", "blocked", "cancelled"},
    "running": {"completed", "failed", "needs_setup", "blocked"},
    "needs_setup": {"confirmed", "cancelled"},
    "failed": {"confirmed", "cancelled"},
}


def _invalid_transition_error(from_status: str, to_status: str) -> dict[str, Any]:
    """Create a structured error for invalid state transitions."""
    return {
        "success": False,
        "error": {
            "code": "invalid_action_transition",
            "from": from_status,
            "to": to_status,
        },
    }


@dataclass
class OpportunityActionRepository:
    """Repository for memory_opportunity_actions table operations.

    Implements upsert, list, and status management per spec section 11.
    """

    _conn: Any  # SQLite connection

    def upsert_candidate(
        self,
        candidate: OpportunityActionCandidate,
    ) -> OpportunityAction:
        """Insert or update an opportunity action candidate.

        Behavior per spec section 11.1:
        - If action_key doesn't exist: insert with planned status
        - If exists: return existing action (no update for MVP)
        """
        now = datetime.now(timezone.utc).isoformat()

        # Check if action_key exists
        cursor = self._conn.execute(
            """
            SELECT id FROM memory_opportunity_actions
            WHERE owner_user_id = ? AND action_key = ?
            """,
            (candidate.owner_user_id, candidate.action_key)
        )
        existing = cursor.fetchone()

        if existing is None:
            # Insert new action
            cursor = self._conn.execute(
                """
                INSERT INTO memory_opportunity_actions (
                    owner_user_id, opportunity_id, action_key, action_type, status,
                    title, description, confirmation_prompt,
                    risk_level, action_level, execution_mode,
                    required_capabilities_json, available_capabilities_json,
                    missing_capabilities_json,
                    arguments_json,
                    planned_at, created_at, updated_at
                ) VALUES (?, ?, ?, ?, 'planned', ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    candidate.owner_user_id,
                    candidate.opportunity_id,
                    candidate.action_key,
                    candidate.action_type,
                    candidate.title,
                    candidate.description,
                    candidate.confirmation_prompt,
                    candidate.risk_level,
                    candidate.action_level,
                    candidate.execution_mode,
                    json.dumps(list(candidate.required_capabilities)),
                    json.dumps(list(candidate.available_capabilities)),
                    json.dumps(list(candidate.missing_capabilities)),
                    json.dumps(dict(candidate.arguments)) if candidate.arguments else "{}",
                    now,
                    now,
                    now,
                )
            )
            self._conn.commit()
            return self.get(cursor.lastrowid)

        # Action exists - return existing
        return self.get(existing["id"])

    def get(self, action_id: int) -> OpportunityAction | None:
        """Get an action by ID."""
        cursor = self._conn.execute(
            "SELECT * FROM memory_opportunity_actions WHERE id = ?",
            (action_id,)
        )
        row = cursor.fetchone()
        if row is None:
            return None
        return self._row_to_action(row)

    def list_for_opportunity(
        self,
        opportunity_id: int,
        *,
        include_terminal: bool = True,
    ) -> list[OpportunityAction]:
        """List actions for a given opportunity.

        Per spec section 11.1.
        """
        if include_terminal:
            query = """
                SELECT * FROM memory_opportunity_actions
                WHERE opportunity_id = ?
                ORDER BY created_at DESC
            """
            cursor = self._conn.execute(query, (opportunity_id,))
        else:
            placeholders = ",".join("?" * len(TERMINAL_STATUSES))
            query = f"""
                SELECT * FROM memory_opportunity_actions
                WHERE opportunity_id = ?
                AND status NOT IN ({placeholders})
                ORDER BY created_at DESC
            """
            cursor = self._conn.execute(
                query,
                (opportunity_id, *TERMINAL_STATUSES)
            )

        rows = cursor.fetchall()
        return [self._row_to_action(row) for row in rows]

    def list_active(
        self,
        owner_user_id: int,
        *,
        limit: int = 20,
    ) -> list[OpportunityAction]:
        """List active (non-terminal) actions for a user.

        Per spec section 11.1.
        """
        placeholders = ",".join("?" * len(TERMINAL_STATUSES))
        query = f"""
            SELECT * FROM memory_opportunity_actions
            WHERE owner_user_id = ?
            AND status NOT IN ({placeholders})
            ORDER BY updated_at DESC
            LIMIT ?
        """
        cursor = self._conn.execute(
            query,
            (owner_user_id, *TERMINAL_STATUSES, limit)
        )
        rows = cursor.fetchall()
        return [self._row_to_action(row) for row in rows]

    def _validate_transition(self, current_status: str, new_status: str) -> bool:
        """Validate that a status transition is allowed.

        Per spec section 7.3.
        """
        if current_status == new_status:
            return True  # No-op is allowed

        allowed = ALLOWED_TRANSITIONS.get(current_status, set())
        return new_status in allowed

    def mark_confirmed(self, action_id: int) -> OpportunityAction | dict[str, Any]:
        """Mark action as confirmed.

        Allowed transitions per spec section 7.3:
        - planned -> confirmed
        - needs_setup -> confirmed
        - failed -> confirmed
        """
        action = self.get(action_id)
        if action is None:
            return {"success": False, "error": {"code": "action_not_found"}}

        if not self._validate_transition(action.status, "confirmed"):
            return _invalid_transition_error(action.status, "confirmed")

        now = datetime.now(timezone.utc).isoformat()
        self._conn.execute(
            """
            UPDATE memory_opportunity_actions SET
                status = 'confirmed',
                confirmed_at = ?,
                updated_at = ?
            WHERE id = ?
            """,
            (now, now, action_id)
        )
        self._conn.commit()
        return self.get(action_id)

    def mark_running(self, action_id: int) -> OpportunityAction | dict[str, Any]:
        """Mark action as running.

        Allowed transitions per spec section 7.3:
        - confirmed -> running
        """
        action = self.get(action_id)
        if action is None:
            return {"success": False, "error": {"code": "action_not_found"}}

        if not self._validate_transition(action.status, "running"):
            return _invalid_transition_error(action.status, "running")

        now = datetime.now(timezone.utc).isoformat()
        self._conn.execute(
            """
            UPDATE memory_opportunity_actions SET
                status = 'running',
                started_at = ?,
                updated_at = ?
            WHERE id = ?
            """,
            (now, now, action_id)
        )
        self._conn.commit()
        return self.get(action_id)

    def mark_completed(
        self,
        action_id: int,
        *,
        result: Mapping[str, Any],
    ) -> OpportunityAction | dict[str, Any]:
        """Mark action as completed with result.

        Allowed transitions per spec section 7.3:
        - running -> completed
        """
        action = self.get(action_id)
        if action is None:
            return {"success": False, "error": {"code": "action_not_found"}}

        if not self._validate_transition(action.status, "completed"):
            return _invalid_transition_error(action.status, "completed")

        now = datetime.now(timezone.utc).isoformat()
        self._conn.execute(
            """
            UPDATE memory_opportunity_actions SET
                status = 'completed',
                result_json = ?,
                completed_at = ?,
                updated_at = ?
            WHERE id = ?
            """,
            (json.dumps(dict(result)), now, now, action_id)
        )
        self._conn.commit()
        return self.get(action_id)

    def mark_needs_setup(
        self,
        action_id: int,
        *,
        missing_capabilities: Sequence[str],
        result: Mapping[str, Any],
    ) -> OpportunityAction | dict[str, Any]:
        """Mark action as needs_setup.

        Per spec section 4.4: capability missing is not failure.

        Allowed transitions per spec section 7.3:
        - confirmed -> needs_setup
        - running -> needs_setup
        """
        action = self.get(action_id)
        if action is None:
            return {"success": False, "error": {"code": "action_not_found"}}

        if not self._validate_transition(action.status, "needs_setup"):
            return _invalid_transition_error(action.status, "needs_setup")

        now = datetime.now(timezone.utc).isoformat()
        self._conn.execute(
            """
            UPDATE memory_opportunity_actions SET
                status = 'needs_setup',
                missing_capabilities_json = ?,
                result_json = ?,
                updated_at = ?
            WHERE id = ?
            """,
            (
                json.dumps(list(missing_capabilities)),
                json.dumps(dict(result)),
                now,
                action_id,
            )
        )
        self._conn.commit()
        return self.get(action_id)

    def mark_blocked(
        self,
        action_id: int,
        *,
        error: Mapping[str, Any],
    ) -> OpportunityAction | dict[str, Any]:
        """Mark action as blocked.

        Per spec section 10.2: external_tool blocked in MVP.

        Allowed transitions per spec section 7.3:
        - confirmed -> blocked
        - running -> blocked
        """
        action = self.get(action_id)
        if action is None:
            return {"success": False, "error": {"code": "action_not_found"}}

        if not self._validate_transition(action.status, "blocked"):
            return _invalid_transition_error(action.status, "blocked")

        now = datetime.now(timezone.utc).isoformat()
        self._conn.execute(
            """
            UPDATE memory_opportunity_actions SET
                status = 'blocked',
                error_json = ?,
                updated_at = ?
            WHERE id = ?
            """,
            (json.dumps(dict(error)), now, action_id)
        )
        self._conn.commit()
        return self.get(action_id)

    def mark_failed(
        self,
        action_id: int,
        *,
        error: Mapping[str, Any],
    ) -> OpportunityAction | dict[str, Any]:
        """Mark action as failed.

        Allowed transitions per spec section 7.3:
        - running -> failed
        """
        action = self.get(action_id)
        if action is None:
            return {"success": False, "error": {"code": "action_not_found"}}

        if not self._validate_transition(action.status, "failed"):
            return _invalid_transition_error(action.status, "failed")

        now = datetime.now(timezone.utc).isoformat()
        self._conn.execute(
            """
            UPDATE memory_opportunity_actions SET
                status = 'failed',
                error_json = ?,
                failed_at = ?,
                updated_at = ?
            WHERE id = ?
            """,
            (json.dumps(dict(error)), now, now, action_id)
        )
        self._conn.commit()
        return self.get(action_id)

    def cancel(self, action_id: int) -> OpportunityAction | dict[str, Any]:
        """Cancel the action.

        Allowed transitions per spec section 7.3:
        - planned -> cancelled
        - confirmed -> cancelled
        - needs_setup -> cancelled
        - failed -> cancelled
        """
        action = self.get(action_id)
        if action is None:
            return {"success": False, "error": {"code": "action_not_found"}}

        if not self._validate_transition(action.status, "cancelled"):
            return _invalid_transition_error(action.status, "cancelled")

        now = datetime.now(timezone.utc).isoformat()
        self._conn.execute(
            """
            UPDATE memory_opportunity_actions SET
                status = 'cancelled',
                cancelled_at = ?,
                updated_at = ?
            WHERE id = ?
            """,
            (now, now, action_id)
        )
        self._conn.commit()
        return self.get(action_id)

    def _row_to_action(self, row: Any) -> OpportunityAction:
        """Convert a database row to an OpportunityAction instance."""
        return OpportunityAction(
            id=row["id"],
            owner_user_id=row["owner_user_id"],
            opportunity_id=row["opportunity_id"],
            action_key=row["action_key"],
            action_type=row["action_type"],
            status=row["status"],
            title=row["title"],
            description=row["description"],
            confirmation_prompt=row["confirmation_prompt"],
            risk_level=row["risk_level"],
            action_level=row["action_level"],
            execution_mode=row["execution_mode"],
            required_capabilities=tuple(json.loads(row["required_capabilities_json"])),
            available_capabilities=tuple(json.loads(row["available_capabilities_json"])),
            missing_capabilities=tuple(json.loads(row["missing_capabilities_json"])),
            arguments=json.loads(row["arguments_json"]) if row["arguments_json"] else {},
            result=json.loads(row["result_json"]) if row["result_json"] else {},
            error=json.loads(row["error_json"]) if row["error_json"] else {},
            planned_at=row["planned_at"],
            confirmed_at=row["confirmed_at"],
            started_at=row["started_at"],
            completed_at=row["completed_at"],
            failed_at=row["failed_at"],
            cancelled_at=row["cancelled_at"],
            created_at=row["created_at"],
            updated_at=row["updated_at"],
        )
