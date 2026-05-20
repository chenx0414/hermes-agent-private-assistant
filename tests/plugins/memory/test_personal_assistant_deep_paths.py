"""Deep coverage tests exercising actual code paths in core modules."""

from __future__ import annotations

import json
import tempfile
from pathlib import Path

import pytest


def _call(prov, tool, args):
    """Call provider and parse result if string."""
    r = prov.handle_tool_call(tool, args)
    if isinstance(r, str):
        return json.loads(r)
    return r


@pytest.fixture
def prov():
    with tempfile.TemporaryDirectory() as d:
        hh = Path(d)
        sp = str(hh / "plugins" / "personal_assistant" / "profile.db")
        from plugins.memory.personal_assistant.provider import PersonalAssistantProvider
        p = PersonalAssistantProvider(storage_path=sp)
        p.initialize(session_id="s", hermes_home=str(hh), locale="zh")
        yield p
        try: p._conn.close()
        except: pass


class TestProviderDeepPaths:
    def test_add_with_tags(self, prov):
        r = _call(prov, "memory", {"action": "add", "content_en": "test",
            "content_zh": "测试", "category_code": "preference", "tags": ["test", "example"]})
        assert r["success"]

    def test_add_update_cycle(self, prov):
        r = _call(prov, "memory", {"action": "add", "content_en": "update test",
            "content_zh": "更新测试", "category_code": "habit"})
        assert r["success"]
        fid = r["fact_id"]
        r2 = _call(prov, "personal_assistant", {"action": "update", "fact_id": fid,
            "updates": {"content": {"en": "updated", "zh": "已更新"}}})
        assert r2["success"]

    def test_remove_fact(self, prov):
        r = _call(prov, "memory", {"action": "add", "content_en": "to remove",
            "content_zh": "待删除", "category_code": "personal_basic"})
        assert r["success"]
        r2 = _call(prov, "personal_assistant", {"action": "remove", "fact_id": r["fact_id"]})
        assert r2["success"]

    def test_evolve(self, prov):
        r = _call(prov, "personal_assistant", {"action": "evolve"})
        assert isinstance(r, dict)

    def test_search_non_matching(self, prov):
        r = _call(prov, "personal_assistant", {"action": "search",
            "query": "xyz_nonexistent_12345", "locale": "zh"})
        assert "facts" in r

    def test_list_by_category(self, prov):
        _call(prov, "memory", {"action": "add", "content_en": "habit test",
            "content_zh": "习惯测试", "category_code": "habit"})
        r = _call(prov, "personal_assistant", {"action": "list",
            "category": "habit", "locale": "zh"})
        assert "facts" in r

    def test_sync_turn(self, prov):
        prov.sync_turn("I like Python", "Great!", session_id="s1")

    def test_tool_schemas(self, prov):
        schemas = prov.get_tool_schemas()
        assert isinstance(schemas, list) and len(schemas) > 0

    def test_name_and_available(self, prov):
        assert prov.name == "personal_assistant"
        assert prov.is_available() is True


class TestPersonaDeepPaths:
    def test_list_builtins(self, prov):
        r = _call(prov, "memory", {"action": "persona_list"})
        assert r["success"] and len(r["personas"]) >= 3

    def test_get_invalid_persona(self, prov):
        r = _call(prov, "memory", {"action": "persona_get", "persona_key": "no_such"})
        assert not r["success"]

    def test_set_invalid_persona(self, prov):
        r = _call(prov, "memory", {"action": "persona_set",
            "persona_key": "no_such", "persona_scope": "default"})
        assert not r["success"]

    def test_style_requires_persona(self, prov):
        r = _call(prov, "memory", {"action": "persona_update_style",
            "persona_key": "", "style": {}})
        assert not r["success"]


class TestTrainDeepPaths:
    def test_train_list(self, prov):
        r = _call(prov, "memory", {"action": "train_list", "limit": 5})
        assert isinstance(r, dict)

    def test_train_scan_no_path(self, prov):
        r = _call(prov, "memory", {"action": "train_scan", "path": "", "mode": "auto"})
        assert isinstance(r, dict)


class TestOpportunityDeepPaths:
    def test_list(self, prov):
        r = _call(prov, "memory", {"action": "opportunity_list",
            "limit": 5, "locale": "zh"})
        assert isinstance(r, dict)

    def test_scan(self, prov):
        r = _call(prov, "memory", {"action": "opportunity_scan", "locale": "zh"})
        assert isinstance(r, dict)


class TestGeneralMemoryCategories:
    def test_various_categories(self, prov):
        for cat in ["project", "requirement", "tool_habit", "coding_convention",
                     "git_preference", "review_preference", "workflow_preference"]:
            r = _call(prov, "memory", {"action": "add",
                "content_en": f"test {cat}", "content_zh": f"测试{cat}",
                "category_code": cat})
            assert r.get("success"), f"Failed for {cat}: {r}"
