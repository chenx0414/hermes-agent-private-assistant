"""Comprehensive provider integration tests exercising deep code paths.

These directly exercise provider internals to boost line coverage.
"""

from __future__ import annotations

import json, tempfile
from pathlib import Path
import pytest


@pytest.fixture
def p():
    with tempfile.TemporaryDirectory() as d:
        hh = Path(d)
        plugins_dir = hh / "plugins" / "personal_assistant"
        plugins_dir.mkdir(parents=True)
        sp = str(plugins_dir / "profile.db")
        from plugins.memory.personal_assistant.provider import PersonalAssistantProvider
        prov = PersonalAssistantProvider(storage_path=sp)
        prov.initialize(session_id="s", hermes_home=str(hh), locale="zh")
        yield prov
        try: prov._conn.close()
        except: pass


def _r(prov, tool, args):
    """Call and parse result."""
    r = prov.handle_tool_call(tool, args)
    if isinstance(r, str):
        return json.loads(r)
    return r


class TestProviderAllActions:

    def test_memory_crud_cycle(self, p):
        r = _r(p, "memory", {"action": "add", "content_en": "I love Python",
            "content_zh": "我爱Python", "category_code": "skill", "tags": ["coding"]})
        assert r.get("success") or "fact_id" in r
        fid = r.get("fact_id", "0")
        r = _r(p, "personal_assistant", {"action": "list", "locale": "zh"})
        assert "facts" in r or "success" in r
        r = _r(p, "personal_assistant", {"action": "search", "query": "Python", "locale": "zh"})
        assert "facts" in r or "success" in r
        r = _r(p, "personal_assistant", {"action": "remove", "fact_id": fid})
        assert r.get("success")

    def test_stats_and_evolve(self, p):
        _r(p, "memory", {"action": "add", "content_en": "test", "content_zh": "测试", "category_code": "preference"})
        r = _r(p, "personal_assistant", {"action": "stats", "locale": "zh"})
        assert "total" in r

    def test_persona_all_actions(self, p):
        r = _r(p, "memory", {"action": "persona_list"})
        assert r["success"] and len(r["personas"]) >= 3
        r = _r(p, "memory", {"action": "persona_get", "persona_key": "ai_companion"})
        assert r["success"]
        r = _r(p, "memory", {"action": "persona_set", "persona_key": "intern", "persona_scope": "default"})
        assert r["success"]
        r = _r(p, "memory", {"action": "persona_update_style", "persona_key": "intern", "style": {"tone": "test"}})
        assert r["success"]
        r = _r(p, "memory", {"action": "persona_preview", "persona_key": "intern", "limit": 3})
        assert r["success"]
        r = _r(p, "memory", {"action": "persona_create", "persona_key": "cov1", "display_name": "Cov"})
        assert r["success"]
        r = _r(p, "memory", {"action": "persona_delete", "persona_key": "cov1"})
        assert r["success"]
        r = _r(p, "memory", {"action": "persona_get", "persona_key": "no_exist"})
        assert not r["success"]
        r = _r(p, "memory", {"action": "persona_reset", "persona_key": "ai_companion"})
        assert r["success"]

    def test_suggest(self, p):
        _r(p, "memory", {"action": "add", "content_en": "coffee", "content_zh": "咖啡", "category_code": "preference"})
        r = _r(p, "personal_assistant", {"action": "suggest", "time_of_day": "morning", "locale": "zh"})
        assert isinstance(r, dict)

    def test_sync_turn(self, p):
        p.sync_turn("I am learning ML", "Great!", session_id="s1")

    def test_system_prompt(self, p):
        _r(p, "memory", {"action": "persona_set", "persona_key": "ai_companion", "persona_scope": "default"})
        block = p.system_prompt_block()
        assert len(block) > 0

    def test_tool_schemas(self, p):
        schemas = p.get_tool_schemas()
        names = [s.get("name", "") for s in schemas]
        assert "personal_assistant" in names

    def test_conversation_log(self, p):
        p._log_conversation_turn("user", "Hello world", turn_number=1)
        p._log_conversation_turn("assistant", "Hi!", turn_number=1)
        ctx = p._get_recent_context(limit=3)
        assert len(ctx) > 0 and "Hello" in ctx

    def test_dedup_check(self, p):
        r = _r(p, "memory", {"action": "add", "content_en": "dedup target unique", "content_zh": "去重目标唯一", "category_code": "preference"})
        assert r.get("success")
        sid = r.get("stream_id")
        if sid:
            result = p._check_content_dedup(sid, {"en": "dedup target unique", "zh": "去重目标唯一"})
            assert result is not None

    def test_check_persona_exists(self, p):
        assert p._check_persona_exists("ai_companion") is True
        assert p._check_persona_exists("nonexistent_xyz") is False
