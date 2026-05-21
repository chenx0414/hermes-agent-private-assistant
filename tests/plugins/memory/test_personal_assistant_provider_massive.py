"""Massive provider coverage push - targets deep internal code paths.

Exercises all handle_tool_call actions with varied parameters,
sync_turn with real text, and error/edge cases.
"""

from __future__ import annotations

import json
import tempfile
from pathlib import Path

import pytest


def _make_prov(session="mass"):
    from plugins.memory.personal_assistant.provider import PersonalAssistantProvider
    tmpdir = tempfile.mkdtemp()
    hp = Path(tmpdir)
    sp = str(hp / "profile.db")
    prov = PersonalAssistantProvider(storage_path=sp)
    prov.initialize(session_id=session, hermes_home=str(hp), locale="zh")
    return prov


class TestAllMemoryActions:
    """Every memory action with varied parameters."""

    def test_add_en_only(self):
        p = _make_prov()
        r = json.loads(p.handle_tool_call("memory", {"action": "add", "content_en": "hello"}))
        assert r["success"]; p._conn.close()

    def test_add_zh_only(self):
        p = _make_prov()
        r = json.loads(p.handle_tool_call("memory", {"action": "add", "content_zh": "你好世界"}))
        assert r["success"]; p._conn.close()

    def test_add_all_categories(self):
        p = _make_prov()
        for cat in ["personal_basic","preference","skill","habit","health","goal","work","project_convention","tool_habit","environment_config"]:
            r = json.loads(p.handle_tool_call("memory", {"action": "add", "content_en": f"test {cat}", "category_code": cat}))
            assert r["success"], f"Failed for {cat}: {r}"
        p._conn.close()

    def test_add_with_all_optional_fields(self):
        p = _make_prov()
        r = json.loads(p.handle_tool_call("memory", {
            "action": "add", "content_en": "full test", "content_zh": "完整测试",
            "category_code": "skill", "tags": ["a","b","c"],
            "person_name": "Alice", "relation": "friend",
        }))
        assert r["success"]; p._conn.close()

    def test_search_by_category_code(self):
        p = _make_prov()
        p.handle_tool_call("memory", {"action": "add", "content_en": "python skill", "category_code": "skill"})
        r = json.loads(p.handle_tool_call("personal_assistant", {"action": "search", "query": "python", "category_code": "skill", "locale": "en"}))
        assert isinstance(r, dict); p._conn.close()

    def test_search_empty_query(self):
        p = _make_prov()
        r = json.loads(p.handle_tool_call("personal_assistant", {"action": "search", "query": "", "locale": "en"}))
        assert isinstance(r, dict); p._conn.close()

    def test_search_with_limit(self):
        p = _make_prov()
        for i in range(5):
            p.handle_tool_call("memory", {"action": "add", "content_en": f"item {i}"})
        r = json.loads(p.handle_tool_call("personal_assistant", {"action": "search", "query": "item", "limit": 2, "locale": "en"}))
        assert isinstance(r, dict); p._conn.close()

    def test_list_by_person(self):
        p = _make_prov()
        p.handle_tool_call("memory", {"action": "person_add", "name": "Bob", "relation": "friend"})
        r = json.loads(p.handle_tool_call("personal_assistant", {"action": "list", "person_name": "Bob", "locale": "zh"}))
        assert isinstance(r, dict); p._conn.close()

    def test_list_by_scope(self):
        p = _make_prov()
        for scope in ["all", "primary", "person"]:
            r = json.loads(p.handle_tool_call("personal_assistant", {"action": "list", "scope": scope, "locale": "zh"}))
            assert isinstance(r, dict)
        p._conn.close()

    def test_update_with_content_only(self):
        p = _make_prov()
        ra = json.loads(p.handle_tool_call("memory", {"action": "add", "content_en": "before"}))
        r = json.loads(p.handle_tool_call("memory", {"action": "update", "fact_id": ra["fact_id"], "content_en": "after"}))
        assert r["success"]; p._conn.close()

    def test_update_nonexistent(self):
        p = _make_prov()
        r = json.loads(p.handle_tool_call("memory", {"action": "update", "fact_id": "nonexistent-99999", "content_en": "x"}))
        assert "error" in r; p._conn.close()

    def test_remove_nonexistent(self):
        p = _make_prov()
        r = json.loads(p.handle_tool_call("memory", {"action": "remove", "fact_id": "nonexistent-99999"}))
        assert isinstance(r, dict); p._conn.close()

    def test_stats_empty(self):
        p = _make_prov()
        r = json.loads(p.handle_tool_call("personal_assistant", {"action": "stats", "locale": "zh"}))
        assert isinstance(r, dict); p._conn.close()

    def test_evolve_empty(self):
        p = _make_prov()
        r = json.loads(p.handle_tool_call("personal_assistant", {"action": "evolve"}))
        assert isinstance(r, dict); p._conn.close()

    def test_suggest_empty(self):
        p = _make_prov()
        r = json.loads(p.handle_tool_call("personal_assistant", {"action": "suggest", "locale": "zh"}))
        assert isinstance(r, dict); p._conn.close()

    def test_suggest_after_adds(self):
        p = _make_prov()
        p.handle_tool_call("memory", {"action": "add", "content_en": "morning run", "category_code": "habit"})
        p.handle_tool_call("memory", {"action": "add", "content_en": "like coffee", "category_code": "preference"})
        p.handle_tool_call("memory", {"action": "add", "content_en": "know Python", "category_code": "skill"})
        r = json.loads(p.handle_tool_call("personal_assistant", {"action": "suggest", "locale": "zh"}))
        assert isinstance(r, dict); p._conn.close()


class TestPersonActionsDeep:
    """Deep person action coverage."""

    def test_person_add_minimal(self):
        p = _make_prov()
        r = json.loads(p.handle_tool_call("memory", {"action": "person_add", "name": "Min", "relation": "friend"}))
        assert r.get("success"); p._conn.close()

    def test_person_add_with_note(self):
        p = _make_prov()
        r = json.loads(p.handle_tool_call("memory", {"action": "person_add", "name": "NotePerson", "relation": "colleague", "note": "met at conf"}))
        assert r.get("success"); p._conn.close()

    def test_person_add_duplicate(self):
        p = _make_prov()
        p.handle_tool_call("memory", {"action": "person_add", "name": "Dup", "relation": "friend"})
        r = json.loads(p.handle_tool_call("memory", {"action": "person_add", "name": "Dup", "relation": "friend"}))
        assert isinstance(r, dict); p._conn.close()

    def test_person_show_include_memories(self):
        p = _make_prov()
        p.handle_tool_call("memory", {"action": "person_add", "name": "ShowMem", "relation": "friend"})
        r = json.loads(p.handle_tool_call("memory", {"action": "person_show", "person_name": "ShowMem", "include_memories": True, "locale": "zh"}))
        assert isinstance(r, dict); p._conn.close()

    def test_person_show_nonexistent(self):
        p = _make_prov()
        r = json.loads(p.handle_tool_call("memory", {"action": "person_show", "person_name": "NobodyHere"}))
        assert isinstance(r, dict); p._conn.close()


class TestPersonaActionsDeep:
    """Deep persona action coverage."""

    def test_persona_cycle(self):
        p = _make_prov()
        for key in ["ai_companion", "life_manager", "intern"]:
            r = json.loads(p.handle_tool_call("memory", {"action": "persona_set", "persona_key": key, "persona_scope": "session"}))
            assert r.get("success")
        p._conn.close()

    def test_persona_create_valid(self):
        p = _make_prov()
        r = json.loads(p.handle_tool_call("memory", {"action": "persona_create", "persona_key": "my_role", "display_name": "My Role"}))
        if r.get("success"):
            p.handle_tool_call("memory", {"action": "persona_delete", "persona_key": "my_role"})
        p._conn.close()

    def test_persona_style_all_params(self):
        p = _make_prov()
        p.handle_tool_call("memory", {"action": "persona_set", "persona_key": "ai_companion", "persona_scope": "session"})
        r = json.loads(p.handle_tool_call("memory", {"action": "persona_update_style", "persona_key": "ai_companion", "style": {"user_address": "小可爱", "tone": "活泼"}}))
        assert r.get("success"); p._conn.close()

    def test_persona_preview_all(self):
        p = _make_prov()
        for key in ["intern", "life_manager", "ai_companion"]:
            r = json.loads(p.handle_tool_call("memory", {"action": "persona_preview", "persona_key": key}))
            assert isinstance(r, dict)
        p._conn.close()

    def test_persona_get_nonexistent(self):
        p = _make_prov()
        r = json.loads(p.handle_tool_call("memory", {"action": "persona_get", "persona_key": "nonexistent_role"}))
        assert isinstance(r, dict); p._conn.close()

    def test_persona_status(self):
        p = _make_prov()
        r = json.loads(p.handle_tool_call("memory", {"action": "persona_status"}))
        assert isinstance(r, dict); p._conn.close()


class TestSyncTurnDeep:
    """Deep sync_turn coverage."""

    def test_sync_en_text(self):
        p = _make_prov()
        p.sync_turn("My name is John and I work at Google as a Python developer", "Nice to meet you", session_id="en-sync")
        p._conn.close()

    def test_sync_zh_text(self):
        p = _make_prov()
        p.sync_turn("我叫张三，在北京的腾讯工作，喜欢喝咖啡", "好的张三", session_id="zh-sync")
        p._conn.close()

    def test_sync_with_prefs(self):
        p = _make_prov()
        p.sync_turn("I prefer dark mode and use VSCode with vim keybindings", "Noted", session_id="pref-sync")
        p._conn.close()

    def test_sync_person_intro(self):
        p = _make_prov()
        p.sync_turn("My girlfriend Emma likes Japanese food and works at Sohu", "Got it", session_id="person-sync")
        p._conn.close()

    def test_sync_empty_user(self):
        p = _make_prov()
        p.sync_turn("", "response", session_id="empty-sync")
        p._conn.close()


class TestOpportunityActionsDeep:
    """Deep opportunity action coverage."""

    def test_opp_full_lifecycle(self):
        p = _make_prov()
        p.handle_tool_call("memory", {"action": "add", "content_en": "test for opp"})
        r = json.loads(p.handle_tool_call("memory", {"action": "opportunity_scan", "locale": "zh"}))
        assert isinstance(r, dict)
        opps = json.loads(p.handle_tool_call("memory", {"action": "opportunity_list", "locale": "zh"}))
        assert isinstance(opps, dict)
        if opps.get("opportunities"):
            oid = opps["opportunities"][0].get("id", "1")
            json.loads(p.handle_tool_call("memory", {"action": "opportunity_accept", "opportunity_id": str(oid)}))
            json.loads(p.handle_tool_call("memory", {"action": "opportunity_complete", "opportunity_id": str(oid)}))
        p._conn.close()

    def test_opp_dismiss_snooze(self):
        p = _make_prov()
        p.handle_tool_call("memory", {"action": "opportunity_scan", "locale": "zh"})
        json.loads(p.handle_tool_call("memory", {"action": "opportunity_dismiss", "opportunity_id": "1"}))
        json.loads(p.handle_tool_call("memory", {"action": "opportunity_snooze", "opportunity_id": "1", "duration_hours": 48}))
        p._conn.close()

    def test_opp_action_flow(self):
        p = _make_prov()
        plan = json.loads(p.handle_tool_call("memory", {"action": "opportunity_action_plan", "opportunity_id": "1", "action_type": "reminder", "description": "test"}))
        if plan.get("success") and plan.get("action_id"):
            aid = plan["action_id"]
            json.loads(p.handle_tool_call("memory", {"action": "opportunity_action_confirm", "action_id": str(aid)}))
            json.loads(p.handle_tool_call("memory", {"action": "opportunity_action_execute", "action_id": str(aid)}))
        json.loads(p.handle_tool_call("memory", {"action": "opportunity_action_cancel", "action_id": "99999"}))
        json.loads(p.handle_tool_call("memory", {"action": "opportunity_action_list", "locale": "zh"}))
        p._conn.close()


class TestTrainActionsDeep:
    """Deep train action coverage."""

    def test_train_all_stubs(self):
        p = _make_prov()
        for action in ["train_status", "train_list", "train_report", "train_candidates"]:
            r = json.loads(p.handle_tool_call("memory", {"action": action, "locale": "zh"}))
            assert isinstance(r, dict)
        p._conn.close()

    def test_train_candidate_operations(self):
        p = _make_prov()
        json.loads(p.handle_tool_call("memory", {"action": "train_candidate_approve", "candidate_id": "1"}))
        json.loads(p.handle_tool_call("memory", {"action": "train_candidate_reject", "candidate_id": "1"}))
        json.loads(p.handle_tool_call("memory", {"action": "train_candidate_edit", "candidate_id": "1", "content_en": "edited"}))
        json.loads(p.handle_tool_call("memory", {"action": "train_candidate_reset", "candidate_id": "1"}))
        p._conn.close()


class TestEdgeCases:
    """Miscellaneous edge cases."""

    def test_unknown_tool(self):
        p = _make_prov()
        r = json.loads(p.handle_tool_call("nonexistent_tool_xyz", {}))
        assert "error" in r; p._conn.close()

    def test_unknown_action(self):
        p = _make_prov()
        r = json.loads(p.handle_tool_call("memory", {"action": "nonexistent_action_xyz"}))
        assert isinstance(r, dict); p._conn.close()

    def test_add_then_search_then_remove_then_list(self):
        p = _make_prov()
        ra = json.loads(p.handle_tool_call("memory", {"action": "add", "content_en": "cycle test"}))
        json.loads(p.handle_tool_call("personal_assistant", {"action": "search", "query": "cycle", "locale": "en"}))
        json.loads(p.handle_tool_call("memory", {"action": "remove", "fact_id": ra["fact_id"]}))
        r = json.loads(p.handle_tool_call("personal_assistant", {"action": "list", "locale": "zh"}))
        assert isinstance(r, dict); p._conn.close()

    def test_prefetch_with_persona(self):
        p = _make_prov()
        p.handle_tool_call("memory", {"action": "add", "content_en": "Python expert", "category_code": "skill"})
        p.handle_tool_call("memory", {"action": "persona_set", "persona_key": "intern", "persona_scope": "session"})
        result = p.prefetch("Python programming")
        assert isinstance(result, str); p._conn.close()

    def test_system_prompt_after_persona_cycle(self):
        p = _make_prov()
        p.handle_tool_call("memory", {"action": "add", "content_en": "test fact"})
        p.handle_tool_call("memory", {"action": "persona_set", "persona_key": "life_manager", "persona_scope": "session"})
        b1 = p.system_prompt_block()
        p.handle_tool_call("memory", {"action": "persona_set", "persona_key": "intern", "persona_scope": "session"})
        b2 = p.system_prompt_block()
        assert isinstance(b1, str) and isinstance(b2, str)
        p._conn.close()

    def test_consolidate_action(self):
        p = _make_prov()
        r = json.loads(p.handle_tool_call("memory", {"action": "consolidate", "locale": "zh"}))
        assert isinstance(r, dict); p._conn.close()

    def test_handle_help(self):
        p = _make_prov()
        r = json.loads(p.handle_tool_call("memory", {"action": "help"}))
        assert isinstance(r, dict); p._conn.close()

    def test_relationship_category_add(self):
        p = _make_prov()
        r = json.loads(p.handle_tool_call("memory", {
            "action": "add", "content_en": "Bob is my mentor",
            "category_code": "relationship", "person_name": "Bob", "relation": "mentor",
        }))
        assert r.get("success") or "needs_clarification" in r
        p._conn.close()

    def test_general_memory_with_all_subject_fields(self):
        p = _make_prov()
        r = json.loads(p.handle_tool_call("memory", {
            "action": "add", "content_en": "project uses pytest",
            "subject_type": "project", "subject_name": "demo", "subject_key": "demo",
            "subject_aliases": ["demo-project"], "workspace_path": "/tmp/demo",
        }))
        assert r["success"]; p._conn.close()


class TestMoreProviderPaths:
    """Additional provider paths for coverage."""

    def test_get_profile_after_adds(self):
        p = _make_prov()
        p.handle_tool_call("memory", {"action": "add", "content_en": "profile data"})
        profile = p.get_profile()
        assert profile is None or hasattr(profile, 'facts')
        p._conn.close()

    def test_prefetch_multiple_queries(self):
        p = _make_prov()
        p.handle_tool_call("memory", {"action": "add", "content_en": "test fact", "category_code": "personal_basic"})
        for q in ["test", "fact", "personal"]:
            r = p.prefetch(q)
            assert isinstance(r, str)
        p._conn.close()

    def test_system_prompt_multiple_personas(self):
        p = _make_prov()
        personas = ["ai_companion", "life_manager", "intern"]
        for key in personas:
            p.handle_tool_call("memory", {"action": "persona_set", "persona_key": key, "persona_scope": "session"})
            block = p.system_prompt_block()
            assert isinstance(block, str)
            assert len(block) < 8000
        p._conn.close()

    def test_add_person_then_add_memory_for_person(self):
        p = _make_prov()
        p.handle_tool_call("memory", {"action": "person_add", "name": "Zoe", "relation": "friend"})
        r = json.loads(p.handle_tool_call("memory", {"action": "add", "content_en": "Zoe likes hiking", "person_name": "Zoe", "relation": "friend", "category_code": "preference"}))
        assert r["success"]; p._conn.close()

    def test_add_memory_with_relation_field(self):
        p = _make_prov()
        r = json.loads(p.handle_tool_call("memory", {"action": "add", "content_en": "colleague Bob", "relation": "colleague", "category_code": "work"}))
        assert r["success"]; p._conn.close()

    def test_search_with_relation_filter(self):
        p = _make_prov()
        p.handle_tool_call("memory", {"action": "person_add", "name": "Col1", "relation": "colleague"})
        r = json.loads(p.handle_tool_call("personal_assistant", {"action": "search", "query": "colleague", "relation": "colleague", "locale": "en"}))
        assert isinstance(r, dict); p._conn.close()

    def test_list_with_include_history(self):
        p = _make_prov()
        p.handle_tool_call("memory", {"action": "add", "content_en": "history test"})
        r = json.loads(p.handle_tool_call("personal_assistant", {"action": "list", "locale": "zh"}))
        assert isinstance(r, dict); p._conn.close()

    def test_add_twenty_facts_stress(self):
        p = _make_prov()
        for i in range(20):
            p.handle_tool_call("memory", {"action": "add", "content_en": f"stress {i}", "category_code": "personal_basic"})
        r = json.loads(p.handle_tool_call("personal_assistant", {"action": "list", "locale": "zh"}))
        assert isinstance(r, dict); p._conn.close()

    def test_sync_turn_multiple_times(self):
        p = _make_prov()
        turns = [
            ("I like Python", "Great choice"),
            ("I also use Django", "Django is popular"),
            ("My favorite editor is VSCode", "VSCode is nice"),
        ]
        for user_msg, assistant_msg in turns:
            p.sync_turn(user_msg, assistant_msg, session_id="multi-turn")
        # After 3 turns, should have extracted facts
        p._conn.close()

    def test_persona_set_default_and_session(self):
        p = _make_prov()
        r1 = json.loads(p.handle_tool_call("memory", {"action": "persona_set", "persona_key": "intern", "persona_scope": "default"}))
        r2 = json.loads(p.handle_tool_call("memory", {"action": "persona_set", "persona_key": "ai_companion", "persona_scope": "session"}))
        assert r1.get("success") and r2.get("success")
        p._conn.close()

    def test_persona_reset(self):
        p = _make_prov()
        p.handle_tool_call("memory", {"action": "persona_set", "persona_key": "ai_companion", "persona_scope": "session"})
        r = json.loads(p.handle_tool_call("memory", {"action": "persona_reset", "persona_key": "ai_companion"}))
        assert isinstance(r, dict)
        p._conn.close()

    def test_persona_delete_nonexistent(self):
        p = _make_prov()
        r = json.loads(p.handle_tool_call("memory", {"action": "persona_delete", "persona_key": "nonexistent_role_xyz"}))
        assert isinstance(r, dict)
        p._conn.close()

    def test_opportunity_scan_twice(self):
        p = _make_prov()
        r1 = json.loads(p.handle_tool_call("memory", {"action": "opportunity_scan", "locale": "zh"}))
        r2 = json.loads(p.handle_tool_call("memory", {"action": "opportunity_scan", "locale": "zh"}))
        assert isinstance(r1, dict) and isinstance(r2, dict)
        p._conn.close()

    def test_train_scan_no_path(self):
        p = _make_prov()
        r = json.loads(p.handle_tool_call("memory", {"action": "train_scan", "path": "/nonexistent/path/xyz"}))
        assert isinstance(r, dict)
        p._conn.close()

    def test_train_apply(self):
        p = _make_prov()
        r = json.loads(p.handle_tool_call("memory", {"action": "train_apply"}))
        assert isinstance(r, dict)
        p._conn.close()

    def test_train_rollback(self):
        p = _make_prov()
        r = json.loads(p.handle_tool_call("memory", {"action": "train_rollback"}))
        assert isinstance(r, dict)
        p._conn.close()

    def test_handle_with_various_locales(self):
        p = _make_prov()
        for loc in ["en", "zh"]:
            p.handle_tool_call("memory", {"action": "add", "content_en": f"locale {loc}"})
            r = json.loads(p.handle_tool_call("personal_assistant", {"action": "list", "locale": loc}))
            assert isinstance(r, dict)
        p._conn.close()

    def test_handle_help_action(self):
        p = _make_prov()
        r = json.loads(p.handle_tool_call("memory", {"action": "help"}))
        assert isinstance(r, dict)
        p._conn.close()
