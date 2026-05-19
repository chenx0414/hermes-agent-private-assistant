"""Stream matcher for Train batch memory training.

Per spec section 11: decides whether a candidate should create a new stream,
update current, add historical, skip duplicate, or needs_review.
"""

from __future__ import annotations

import hashlib
import json
import sqlite3
from dataclasses import dataclass


@dataclass(frozen=True)
class StreamMatchResult:
    action: str  # new_stream | update_current | add_historical | skip_duplicate | needs_review
    target_stream_id: int = 0
    confidence: float = 0.0
    reason: str = ""
    conflict: bool = False


_SAFE_THRESHOLD = 0.85
_DUPLICATE_SIMILARITY = 0.92


def _normalize_for_comparison(content_json: dict | str) -> str:
    """Normalize content for similarity comparison."""
    if isinstance(content_json, dict):
        text = content_json.get("zh") or content_json.get("en") or json.dumps(content_json, sort_keys=True)
    else:
        text = str(content_json)
    return text.lower().strip()


def _content_similarity(a: str, b: str) -> float:
    """Compute rough similarity between two content strings."""
    if not a or not b:
        return 0.0
    a_words = set(a.lower().split())
    b_words = set(b.lower().split())
    if not a_words or not b_words:
        return 0.0
    intersection = len(a_words & b_words)
    union = len(a_words | b_words)
    return intersection / union if union > 0 else 0.0


def _make_stream_key(candidate) -> str:
    """Build a stable stream key from candidate fields."""
    subject_kind = candidate.subject_kind or "unknown"
    subject_key = candidate.subject_key or "unknown"
    category = candidate.category_code or "general"
    # Use first 50 chars of content as a content key
    content = _normalize_for_comparison(candidate.content_json)
    content_key = hashlib.md5(content.encode()).hexdigest()[:12]
    return f"{subject_kind}:{subject_key}:{category}:{content_key}"


class TrainStreamMatcher:
    """Matches candidates to existing streams or decides on new stream creation."""

    def __init__(self, conn: sqlite3.Connection):
        self.conn = conn

    def match(self, candidate, owner_user_id: int) -> StreamMatchResult:
        """Decide the stream action for a candidate."""
        stream_key = _make_stream_key(candidate)

        # Look for existing stream with this key
        cur = self.conn.execute(
            "SELECT id FROM memory_streams WHERE owner_user_id = ? AND stream_key = ? AND status = 'active' LIMIT 1",
            (owner_user_id, stream_key),
        )
        existing = cur.fetchone()

        if existing:
            return self._match_existing_stream(candidate, existing["id"])

        return self._decide_new_stream(candidate)

    def _match_existing_stream(
        self, candidate, stream_id: int
    ) -> StreamMatchResult:
        """Handle candidate matching an existing stream."""
        # Get current version
        cur = self.conn.execute(
            "SELECT summary, value_json, valid_to FROM memory_versions WHERE stream_id = ? AND valid_to IS NULL LIMIT 1",
            (stream_id,),
        )
        current_version = cur.fetchone()

        if not current_version:
            return StreamMatchResult(
                action="add_historical",
                target_stream_id=stream_id,
                confidence=0.9,
                reason="no current version, add historical",
            )

        # Check for duplicate
        old_content = current_version["summary"] or ""
        new_content = _normalize_for_comparison(candidate.content_json)
        similarity = _content_similarity(old_content, new_content)

        if similarity >= _DUPLICATE_SIMILARITY:
            return StreamMatchResult(
                action="skip_duplicate",
                target_stream_id=stream_id,
                confidence=similarity,
                reason=f"content similarity {similarity:.2f} >= {_DUPLICATE_SIMILARITY}",
            )

        # Check temporal status
        if candidate.temporal_status in ("historical_candidate", "stale_candidate"):
            return StreamMatchResult(
                action="add_historical",
                target_stream_id=stream_id,
                confidence=0.75,
                reason="historical evidence, add as historical version",
            )

        if candidate.temporal_status == "current_candidate":
            return StreamMatchResult(
                action="update_current",
                target_stream_id=stream_id,
                confidence=0.9,
                reason="current evidence, update current version",
            )

        # Check confidence
        if candidate.confidence < _SAFE_THRESHOLD:
            return StreamMatchResult(
                action="needs_review",
                target_stream_id=stream_id,
                confidence=candidate.confidence,
                reason="low confidence, needs review",
                conflict=True,
            )

        return StreamMatchResult(
            action="update_current",
            target_stream_id=stream_id,
            confidence=candidate.confidence,
            reason="default update current",
        )

    def _decide_new_stream(self, candidate) -> StreamMatchResult:
        """Decide action for a candidate with no existing stream."""
        # Historical evidence gets lower priority
        if candidate.temporal_status in ("historical_candidate", "stale_candidate"):
            return StreamMatchResult(
                action="needs_review",
                confidence=candidate.confidence,
                reason="historical evidence with no existing stream, needs review",
                conflict=True,
            )

        # Low confidence gets review
        if candidate.confidence < _SAFE_THRESHOLD:
            return StreamMatchResult(
                action="needs_review",
                confidence=candidate.confidence,
                reason="low confidence, needs review",
                conflict=True,
            )

        return StreamMatchResult(
            action="new_stream",
            confidence=candidate.confidence,
            reason="new stream for high-confidence current candidate",
        )
