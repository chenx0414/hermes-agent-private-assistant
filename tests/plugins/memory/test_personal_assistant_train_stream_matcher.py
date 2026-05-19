"""Tests for train_stream_matcher.py.

Per spec section 11.6: stream matching and merge decisions.
"""

from __future__ import annotations

import json
import tempfile
from pathlib import Path

import pytest

from plugins.memory.personal_assistant.train_models import MemoryCandidate
from plugins.memory.personal_assistant.train_stream_matcher import (
    TrainStreamMatcher,
    StreamMatchResult,
    _normalize_for_comparison,
    _content_similarity,
    _make_stream_key,
)


def _mc(category="food_preference", content_json=None, subject_key="owner", subject_kind="owner",
        temporal_status="current_candidate", confidence=0.85, write_action="needs_review",
        subject_person_id=0, memory_subject_id=0, related_person_id=0):
    if content_json is None:
        content_json = {"zh": "我喜欢三文鱼"}
    return MemoryCandidate(
        category_code=category,
        content_json=content_json,
        write_action=write_action,
        evidence_text="I love sushi",
        source_uri="/tmp/test.txt",
        subject_kind=subject_kind,
        subject_key=subject_key,
        subject_person_id=subject_person_id,
        memory_subject_id=memory_subject_id,
        related_person_id=related_person_id,
        occurred_at="2026-01-01",
        confidence=confidence,
        temporal_status=temporal_status,
    )


@pytest.fixture
def db_conn():
    with tempfile.TemporaryDirectory() as tmpdir:
        db = Path(tmpdir) / "test_stream_matcher.db"
        conn = __import__("sqlite3").connect(str(db))
        conn.row_factory = __import__("sqlite3").Row
        base_dir = Path(__file__).parents[3] / "plugins" / "memory" / "personal_assistant"
        conn.executescript((base_dir / "001_init_memory_schema.sql").read_text())
        # Create user and person for stream FK
        conn.execute(
            "INSERT INTO app_users (username, display_name) VALUES ('owner', 'Owner')"
        )
        conn.commit()
        conn.execute(
            "INSERT INTO persons (owner_user_id, display_name, is_primary) VALUES (1, 'Owner', 1)"
        )
        conn.commit()
        # Create a category for stream FK
        conn.execute(
            "INSERT INTO memory_categories (code, name, sort_order) VALUES ('food_preference', 'Food Preference', 1)"
        )
        conn.commit()
        yield conn
        conn.close()


@pytest.fixture
def matcher(db_conn):
    return TrainStreamMatcher(db_conn)


def _insert_stream(conn, owner_user_id, stream_key, subject_person_id=1, category_id=1, title=None):
    if title is None:
        title = stream_key
    conn.execute(
        "INSERT INTO memory_streams (owner_user_id, subject_person_id, category_id, stream_key, title, status) VALUES (?, ?, ?, ?, ?, 'active')",
        (owner_user_id, subject_person_id, category_id, stream_key, title),
    )
    conn.commit()
    return conn.execute("SELECT last_insert_rowid()").fetchone()[0]


def _insert_version(conn, stream_id, summary, valid_from="2026-01-01"):
    conn.execute(
        "INSERT INTO memory_versions (stream_id, version_no, valid_from, summary, value_json, operation) VALUES (?, 1, ?, ?, '{}', 'set')",
        (stream_id, valid_from, summary),
    )
    conn.commit()


class TestContentNormalization:
    def test_normalize_dict_zh(self):
        result = _normalize_for_comparison({"zh": "我喜欢三文鱼"})
        assert "三文鱼" in result

    def test_normalize_string(self):
        result = _normalize_for_comparison("some text")
        assert result == "some text"

    def test_normalize_lowercase(self):
        result = _normalize_for_comparison({"zh": "I LIKE SUSHI"})
        assert result == "i like sushi"


class TestContentSimilarity:
    def test_identical_content_high_similarity(self):
        sim = _content_similarity("hello world", "hello world")
        assert sim >= 0.9

    def test_totally_different_low_similarity(self):
        sim = _content_similarity("hello world", "foo bar baz")
        assert sim < 0.3

    def test_partial_overlap(self):
        sim = _content_similarity("I like sushi and ramen", "I like sushi")
        assert 0.3 < sim < 0.9

    def test_empty_returns_zero(self):
        assert _content_similarity("", "hello") == 0.0
        assert _content_similarity("hello", "") == 0.0


class TestMakeStreamKey:
    def test_stream_key_includes_subject_kind(self):
        mc = _mc(subject_kind="project", subject_key="hermes")
        key = _make_stream_key(mc)
        assert "project:hermes" in key

    def test_different_categories_different_keys(self):
        mc1 = _mc(category="food_preference")
        mc2 = _mc(category="tool_habit")
        key1 = _make_stream_key(mc1)
        key2 = _make_stream_key(mc2)
        assert key1 != key2

    def test_stream_key_is_deterministic(self):
        mc = _mc()
        key1 = _make_stream_key(mc)
        key2 = _make_stream_key(mc)
        assert key1 == key2


class TestTrainStreamMatcher:
    def test_new_stream_action_when_no_existing_stream(self, matcher, db_conn):
        mc = _mc()
        result = matcher.match(mc, owner_user_id=1)
        assert result.action == "new_stream"
        assert result.target_stream_id == 0

    def test_skip_duplicate_when_content_is_similar(self, matcher, db_conn):
        # Create a candidate first to get its stream key
        mc = _mc(content_json={"zh": "I love salmon sushi"})
        stream_key = _make_stream_key(mc)
        stream_id = _insert_stream(db_conn, 1, stream_key)
        _insert_version(db_conn, stream_id, "I love salmon sushi")

        # Now create candidate with very similar content (should skip)
        mc2 = _mc(content_json={"zh": "I love salmon sushi"})
        result = matcher.match(mc2, owner_user_id=1)
        assert result.action == "skip_duplicate"
        assert result.target_stream_id == stream_id

    def test_update_current_when_current_candidate(self, matcher, db_conn):
        mc = _mc(temporal_status="current_candidate")
        stream_key = _make_stream_key(mc)
        stream_id = _insert_stream(db_conn, 1, stream_key)
        _insert_version(db_conn, stream_id, "I like sushi")

        result = matcher.match(mc, owner_user_id=1)
        assert result.action == "update_current"
        assert result.target_stream_id == stream_id

    def test_add_historical_when_historical_evidence(self, matcher, db_conn):
        mc = _mc(temporal_status="historical_candidate")
        stream_key = _make_stream_key(mc)
        stream_id = _insert_stream(db_conn, 1, stream_key)
        _insert_version(db_conn, stream_id, "old content")

        result = matcher.match(mc, owner_user_id=1)
        assert result.action == "add_historical"
        assert result.target_stream_id == stream_id

    def test_needs_review_when_low_confidence(self, matcher, db_conn):
        mc = _mc(confidence=0.5)
        result = matcher.match(mc, owner_user_id=1)
        assert result.action == "needs_review"
        assert result.conflict is True

    def test_needs_review_when_historical_no_existing_stream(self, matcher, db_conn):
        mc = _mc(temporal_status="historical_candidate")
        result = matcher.match(mc, owner_user_id=1)
        assert result.action == "needs_review"
        assert result.conflict is True

    def test_new_stream_high_confidence_current(self, matcher, db_conn):
        mc = _mc(confidence=0.95, temporal_status="current_candidate")
        result = matcher.match(mc, owner_user_id=1)
        assert result.action == "new_stream"
        assert result.target_stream_id == 0

    def test_result_has_reason(self, matcher, db_conn):
        mc = _mc()
        result = matcher.match(mc, owner_user_id=1)
        assert len(result.reason) > 0


class TestStreamMatchResult:
    def test_default_values(self):
        result = StreamMatchResult(action="new_stream")
        assert result.target_stream_id == 0
        assert result.confidence == 0.0
        assert result.reason == ""
        assert result.conflict is False
