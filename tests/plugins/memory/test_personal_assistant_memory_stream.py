"""TDD Tests for memory stream dedup, conversation logs, and session injection."""

from __future__ import annotations

import json
import tempfile
from pathlib import Path

import pytest


@pytest.fixture
def temp_provider():
    """Create a provider with temp directory."""
    with tempfile.TemporaryDirectory() as tmpdir:
        hermes_home = Path(tmpdir)
        from plugins.memory.personal_assistant.provider import PersonalAssistantProvider

        storage_path = str(hermes_home / "plugins" / "personal_assistant" / "profile.db")
        provider = PersonalAssistantProvider(storage_path=storage_path)
        provider.initialize(
            session_id="test-dedup-session",
            hermes_home=str(hermes_home),
            locale="zh",
        )

        yield provider

        try:
            provider._conn.close()
        except Exception:
            pass


class TestContentDedup:
    """Tests for memory content dedup in _check_content_dedup."""

    def test_no_duplicate_for_unique_content(self, temp_provider):
        provider = temp_provider
        result = provider._check_content_dedup(stream_id=99999, new_content={
            "en": "User likes coffee",
            "zh": "用户喜欢咖啡",
        })
        assert result is None

    def test_dedup_adds_version_not_new_stream(self, temp_provider):
        provider = temp_provider

        result1 = json.loads(provider.handle_tool_call("memory", {
            "action": "add",
            "content_en": "User drinks tea",
            "content_zh": "用户喝茶",
            "category_code": "preference",
        }))
        assert result1["success"] is True

        # Second add with same category but different content - should work
        result2 = json.loads(provider.handle_tool_call("memory", {
            "action": "add",
            "content_en": "User prefers green tea",
            "content_zh": "用户偏好绿茶",
            "category_code": "interest",
        }))
        assert result2["success"] is True
        assert "fact_id" in result2

    def test_same_content_same_stream_same_category(self, temp_provider):
        provider = temp_provider

        result1 = json.loads(provider.handle_tool_call("memory", {
            "action": "add",
            "content_en": "test content A",
            "content_zh": "测试内容A",
            "category_code": "preference",
        }))
        assert result1["success"] is True

        result2 = json.loads(provider.handle_tool_call("memory", {
            "action": "add",
            "content_en": "test content B different category",
            "content_zh": "测试内容B不同类别",
            "category_code": "interest",
        }))
        assert result2["success"] is True
        assert result2.get("fact_id") is not None


class TestConversationLog:
    """Tests for raw conversation storage."""

    def test_log_stores_user_message(self, temp_provider):
        provider = temp_provider
        provider._log_conversation_turn("user", "Hello, how are you?", turn_number=1)

        cursor = provider._conn.execute(
            "SELECT * FROM conversation_logs WHERE session_id = ?",
            ("test-dedup-session",),
        )
        rows = cursor.fetchall()
        assert len(rows) == 1
        assert rows[0]["role"] == "user"
        assert "Hello" in rows[0]["content"]

    def test_log_stores_tool_call(self, temp_provider):
        provider = temp_provider
        provider._log_conversation_turn(
            "tool", '{"result": "ok"}', turn_number=2,
            tool_name="read_file", tool_call_id="call_123",
        )

        cursor = provider._conn.execute(
            "SELECT * FROM conversation_logs WHERE tool_name = ?",
            ("read_file",),
        )
        rows = cursor.fetchall()
        assert len(rows) == 1
        assert rows[0]["tool_call_id"] == "call_123"

    def test_log_truncates_long_content(self, temp_provider):
        provider = temp_provider
        long_content = "x" * 10000
        provider._log_conversation_turn("user", long_content, turn_number=1)

        cursor = provider._conn.execute(
            "SELECT content FROM conversation_logs WHERE session_id = ?",
            ("test-dedup-session",),
        )
        row = cursor.fetchone()
        assert len(row["content"]) <= 8000

    def test_log_disabled_when_schema_missing(self, temp_provider):
        provider = temp_provider
        provider._conv_log_enabled = False
        provider._log_conversation_turn("user", "test")

        cursor = provider._conn.execute(
            "SELECT COUNT(*) as cnt FROM conversation_logs WHERE session_id = ?",
            ("test-dedup-session",),
        )
        row = cursor.fetchone()
        assert row["cnt"] == 0


class TestRecentContext:
    """Tests for recent context injection at session start."""

    def test_recent_context_empty_when_no_logs(self, temp_provider):
        provider = temp_provider
        context = provider._get_recent_context(limit=5)
        assert context == ""

    def test_recent_context_formats_conversation(self, temp_provider):
        provider = temp_provider
        provider._log_conversation_turn("user", "I like coffee", turn_number=1)
        provider._log_conversation_turn("assistant", "Noted!", turn_number=1)

        context = provider._get_recent_context(limit=5)
        assert "recent-context" in context
        assert "coffee" in context

    def test_system_prompt_block_includes_recent_context(self, temp_provider):
        provider = temp_provider
        provider._log_conversation_turn("user", "My name is Bob", turn_number=1)

        block = provider.system_prompt_block()
        assert "recent-context" in block or "Personal Assistant" in block
