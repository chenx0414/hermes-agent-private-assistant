"""OpportunityRepository - SQLite persistence for proactive opportunity suggestions.

This module implements the repository pattern for memory_opportunities table
per spec section 12.
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any, Mapping, Optional

from .opportunity_models import Opportunity, OpportunityCandidate


@dataclass
class OpportunityRepository:
    """Repository for memory_opportunities table operations.

    Implements upsert, list, and status management per spec section 12.
    """

    _conn: Any  # SQLite connection

    def upsert_candidate(
        self,
        candidate: OpportunityCandidate,
        owner_user_id: int,
    ) -> Opportunity:
        """Insert or update an opportunity candidate.

        Behavior per spec section 12.2:
        - If opportunity_key doesn't exist: insert with pending status
        - If exists with status pending/shown/snoozed: update evidence and timestamps
        - If exists with status dismissed: do not reopen (preserve dismissed_count)
        - If exists with status completed/expired/invalidated: do not update
        """
        now = datetime.now(timezone.utc).isoformat()

        # Check if opportunity_key exists
        cursor = self._conn.execute(
            """
            SELECT id, status, dismissed_count, accepted_count, shown_count
            FROM memory_opportunities
            WHERE owner_user_id = ? AND opportunity_key = ?
            """,
            (owner_user_id, candidate.opportunity_key)
        )
        existing = cursor.fetchone()

        if existing is None:
            # Insert new opportunity
            cursor = self._conn.execute(
                """
                INSERT INTO memory_opportunities (
                    owner_user_id, opportunity_key, opportunity_type, status,
                    title, reason, suggestion,
                    subject_kind, subject_id, subject_name,
                    suggested_action, action_level, action_payload_json,
                    source_stream_ids_json, source_version_ids_json, evidence_json,
                    required_capabilities_json, available_capabilities_json,
                    missing_capabilities_json,
                    confidence, utility, urgency, intrusiveness,
                    risk_level, score, expires_at,
                    first_detected_at, last_detected_at
                ) VALUES (?, ?, ?, 'pending', ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    owner_user_id,
                    candidate.opportunity_key,
                    candidate.opportunity_type,
                    candidate.title,
                    candidate.reason,
                    candidate.suggestion,
                    candidate.subject_kind,
                    candidate.subject_id,
                    candidate.subject_name,
                    candidate.suggested_action,
                    candidate.action_level,
                    json.dumps(dict(candidate.action_payload)) if candidate.action_payload else None,
                    json.dumps(list(candidate.source_stream_ids)),
                    json.dumps(list(candidate.source_version_ids)),
                    json.dumps(list(candidate.evidence)),
                    json.dumps(list(candidate.required_capabilities)),
                    json.dumps(list(candidate.available_capabilities)),
                    json.dumps(list(candidate.missing_capabilities)),
                    candidate.confidence,
                    candidate.utility,
                    candidate.urgency,
                    candidate.intrusiveness,
                    candidate.risk_level,
                    self._calculate_score(candidate),
                    candidate.expires_at,
                    now,
                    now,
                )
            )
            self._conn.commit()
            return self.get(cursor.lastrowid)

        # Opportunity exists - check status
        existing_status = existing["status"]

        # Per spec: completed/expired/invalidated should not be reopened
        if existing_status in ("completed", "expired", "invalidated"):
            return self.get(existing["id"])

        # Per spec: dismissed should not be reopened (preserve dismissed_count)
        # But we may update if evidence strength increases significantly
        if existing_status == "dismissed":
            # Only update if significant evidence increase (simplified: always skip for MVP)
            return self.get(existing["id"])

        # Update existing pending/shown/snoozed opportunity
        self._conn.execute(
            """
            UPDATE memory_opportunities SET
                evidence_json = ?,
                source_stream_ids_json = ?,
                source_version_ids_json = ?,
                confidence = ?,
                utility = ?,
                urgency = ?,
                intrusiveness = ?,
                score = ?,
                last_detected_at = ?,
                updated_at = ?
            WHERE id = ?
            """,
            (
                json.dumps(list(candidate.evidence)),
                json.dumps(list(candidate.source_stream_ids)),
                json.dumps(list(candidate.source_version_ids)),
                candidate.confidence,
                candidate.utility,
                candidate.urgency,
                candidate.intrusiveness,
                self._calculate_score(candidate),
                now,
                now,
                existing["id"],
            )
        )
        self._conn.commit()
        return self.get(existing["id"])

    def list_active(
        self,
        owner_user_id: int,
        *,
        limit: int = 5,
        now: datetime | None = None,
        include_snoozed: bool = False,
        opportunity_type: str | None = None,
    ) -> list[Opportunity]:
        """List active opportunities for a user.

        Excludes: dismissed, completed, expired, invalidated
        Excludes snoozed by default (unless include_snoozed=True)

        Per spec section 11.3: ordered by score DESC
        """
        if now is None:
            now = datetime.now(timezone.utc)

        query = """
            SELECT * FROM memory_opportunities
            WHERE owner_user_id = ?
            AND status NOT IN ('dismissed', 'completed', 'expired', 'invalidated', 'accepted')
        """
        params: list[Any] = [owner_user_id]

        if not include_snoozed:
            # Exclude snoozed (unless snooze has expired, then include)
            query += """
            AND NOT (
                status = 'snoozed'
                AND (snooze_until IS NULL OR snooze_until > ?)
            )
            """
            params.append(now.isoformat())

        if opportunity_type:
            query += " AND opportunity_type = ?"
            params.append(opportunity_type)

        query += " ORDER BY score DESC LIMIT ?"
        params.append(limit)

        cursor = self._conn.execute(query, params)
        rows = cursor.fetchall()

        return [self._row_to_opportunity(row) for row in rows]

    def get(self, opportunity_id: int) -> Opportunity | None:
        """Get an opportunity by ID."""
        cursor = self._conn.execute(
            "SELECT * FROM memory_opportunities WHERE id = ?",
            (opportunity_id,)
        )
        row = cursor.fetchone()
        if row is None:
            return None
        return self._row_to_opportunity(row)

    def mark_shown(self, opportunity_id: int, *, shown_at: datetime) -> None:
        """Mark opportunity as shown to user.

        Increments shown_count and sets last_shown_at.
        Transitions status from pending to shown.
        """
        now_iso = datetime.now(timezone.utc).isoformat()
        shown_at_iso = shown_at.isoformat()

        self._conn.execute(
            """
            UPDATE memory_opportunities SET
                status = CASE WHEN status = 'pending' THEN 'shown' ELSE status END,
                shown_count = shown_count + 1,
                last_shown_at = ?,
                updated_at = ?
            WHERE id = ?
            """,
            (shown_at_iso, now_iso, opportunity_id)
        )
        self._conn.commit()

    def accept(self, opportunity_id: int) -> None:
        """Accept the opportunity suggestion.

        Transitions status to accepted and increments accepted_count.
        """
        now_iso = datetime.now(timezone.utc).isoformat()

        self._conn.execute(
            """
            UPDATE memory_opportunities SET
                status = 'accepted',
                accepted_count = accepted_count + 1,
                updated_at = ?
            WHERE id = ?
            """,
            (now_iso, opportunity_id)
        )
        self._conn.commit()

    def dismiss(self, opportunity_id: int) -> None:
        """Dismiss the opportunity suggestion.

        Transitions status to dismissed and increments dismissed_count.
        Per spec section 11.3: dismissed opportunities won't be shown for 7 days.
        """
        now_iso = datetime.now(timezone.utc).isoformat()

        self._conn.execute(
            """
            UPDATE memory_opportunities SET
                status = 'dismissed',
                dismissed_count = dismissed_count + 1,
                updated_at = ?
            WHERE id = ?
            """,
            (now_iso, opportunity_id)
        )
        self._conn.commit()

    def snooze(self, opportunity_id: int, *, until: datetime) -> None:
        """Snooze the opportunity until a future time.

        Sets snooze_until and status to snoozed.
        Per spec section 11.3: snoozed opportunities won't be shown until snooze_until.
        """
        now_iso = datetime.now(timezone.utc).isoformat()
        until_iso = until.isoformat()

        self._conn.execute(
            """
            UPDATE memory_opportunities SET
                status = 'snoozed',
                snooze_until = ?,
                updated_at = ?
            WHERE id = ?
            """,
            (until_iso, now_iso, opportunity_id)
        )
        self._conn.commit()

    def complete(self, opportunity_id: int) -> None:
        """Mark the opportunity as completed.

        Transitions status to completed and sets completed_at.
        """
        now_iso = datetime.now(timezone.utc).isoformat()

        self._conn.execute(
            """
            UPDATE memory_opportunities SET
                status = 'completed',
                completed_at = ?,
                updated_at = ?
            WHERE id = ?
            """,
            (now_iso, now_iso, opportunity_id)
        )
        self._conn.commit()

    def suppress_siblings(self, opportunity_id: int) -> int:
        """Accept other pending opportunities of the same type.

        Per spec: when one opportunity is acted upon, sibling opportunities
        of the same type should be suppressed so the user doesn't see
        duplicate suggestions. Returns count of suppressed siblings.
        """
        # Get the source opportunity to find its type
        cursor = self._conn.execute(
            "SELECT owner_user_id, opportunity_type FROM memory_opportunities WHERE id = ?",
            (opportunity_id,)
        )
        row = cursor.fetchone()
        if row is None:
            return 0

        now_iso = datetime.now(timezone.utc).isoformat()
        cursor = self._conn.execute(
            """
            UPDATE memory_opportunities SET
                status = 'accepted',
                accepted_count = accepted_count + 1,
                updated_at = ?
            WHERE owner_user_id = ?
              AND id != ?
              AND status IN ('pending', 'shown', 'snoozed')
              AND opportunity_type = ?
            """,
            (now_iso, row["owner_user_id"], opportunity_id, row["opportunity_type"])
        )
        self._conn.commit()
        return cursor.rowcount

    def expire_due(self, owner_user_id: int, *, now: datetime) -> int:
        """Expire opportunities past their expires_at.

        Returns the count of expired opportunities.
        """
        now_iso = now.isoformat()

        cursor = self._conn.execute(
            """
            UPDATE memory_opportunities
            SET status = 'expired', updated_at = ?
            WHERE owner_user_id = ?
            AND status NOT IN ('completed', 'expired', 'invalidated')
            AND expires_at IS NOT NULL
            AND expires_at <= ?
            """,
            (now_iso, owner_user_id, now_iso)
        )
        self._conn.commit()
        return cursor.rowcount

    def invalidate_by_stream(self, stream_id: int) -> int:
        """Invalidate opportunities that reference a deleted stream.

        Parses source_stream_ids_json to find matches.
        Returns the count of invalidated opportunities.
        """
        now_iso = datetime.now(timezone.utc).isoformat()

        # Find opportunities containing this stream_id
        cursor = self._conn.execute(
            "SELECT id, source_stream_ids_json FROM memory_opportunities"
        )
        rows = cursor.fetchall()

        to_invalidate = []
        for row in rows:
            if row["source_stream_ids_json"]:
                stream_ids = json.loads(row["source_stream_ids_json"])
                if stream_id in stream_ids:
                    to_invalidate.append(row["id"])

        if not to_invalidate:
            return 0

        placeholders = ",".join("?" * len(to_invalidate))
        cursor = self._conn.execute(
            f"""
            UPDATE memory_opportunities
            SET status = 'invalidated', invalidated_at = ?, updated_at = ?
            WHERE id IN ({placeholders})
            """,
            (now_iso, now_iso, *to_invalidate)
        )
        self._conn.commit()
        return cursor.rowcount

    def _calculate_score(self, candidate: OpportunityCandidate) -> float:
        """Calculate opportunity score per spec section 11.1.

        score =
          confidence * 0.35
        + utility * 0.25
        + urgency * 0.20
        + tool_readiness * 0.10
        - intrusiveness * 0.10
        - risk_penalty
        """
        # Calculate tool_readiness
        if not candidate.required_capabilities:
            tool_readiness = 1.0
        elif not candidate.missing_capabilities:
            tool_readiness = 1.0
        elif all(c in candidate.available_capabilities for c in candidate.required_capabilities):
            tool_readiness = 1.0
        elif any(c in candidate.available_capabilities for c in candidate.required_capabilities):
            tool_readiness = 0.5
        else:
            tool_readiness = 0.2

        # Calculate risk_penalty
        risk_penalty = {
            "low": 0.0,
            "medium": 0.15,
            "high": 0.35,
        }.get(candidate.risk_level, 0.0)

        score = (
            candidate.confidence * 0.35
            + candidate.utility * 0.25
            + candidate.urgency * 0.20
            + tool_readiness * 0.10
            - candidate.intrusiveness * 0.10
            - risk_penalty
        )

        return max(0.0, min(1.0, score))

    def _row_to_opportunity(self, row: Any) -> Opportunity:
        """Convert a database row to an Opportunity instance."""
        return Opportunity(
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
            action_payload=json.loads(row["action_payload_json"]) if row["action_payload_json"] else {},
            source_stream_ids=tuple(json.loads(row["source_stream_ids_json"])),
            source_version_ids=tuple(json.loads(row["source_version_ids_json"])),
            evidence=tuple(json.loads(row["evidence_json"])),
            required_capabilities=tuple(json.loads(row["required_capabilities_json"])),
            available_capabilities=tuple(json.loads(row["available_capabilities_json"])),
            missing_capabilities=tuple(json.loads(row["missing_capabilities_json"])),
            confidence=row["confidence"],
            utility=row["utility"],
            urgency=row["urgency"],
            intrusiveness=row["intrusiveness"],
            risk_level=row["risk_level"],
            score=row["score"],
            shown_count=row["shown_count"],
            accepted_count=row["accepted_count"],
            dismissed_count=row["dismissed_count"],
            first_detected_at=row["first_detected_at"],
            last_detected_at=row["last_detected_at"],
            last_shown_at=row["last_shown_at"],
            snooze_until=row["snooze_until"],
            expires_at=row["expires_at"],
            completed_at=row["completed_at"],
            invalidated_at=row["invalidated_at"],
            created_at=row["created_at"],
            updated_at=row["updated_at"],
        )
