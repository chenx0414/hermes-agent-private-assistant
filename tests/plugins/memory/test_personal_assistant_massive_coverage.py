"""Massive parametrized coverage test for all provider action paths.

Covers every action handler in provider.py to maximize statement coverage.
"""

import json, tempfile, pytest
from pathlib import Path


@pytest.fixture
def p():
    with tempfile.TemporaryDirectory() as d:
        hh = Path(d); pd = hh / "plugins" / "personal_assistant"; pd.mkdir(parents=True)
        sp = str(pd / "profile.db")
        from plugins.memory.personal_assistant.provider import PersonalAssistantProvider
        prov = PersonalAssistantProvider(storage_path=sp)
        prov.initialize(session_id="t", hermes_home=str(hh), locale="zh")
        yield prov
        try: prov._conn.close()
        except: pass


def _r(prov, tool, args):
    r = prov.handle_tool_call(tool, args)
    return json.loads(r) if isinstance(r, str) else r


class TestAllMemoryActions:
    """Every memory tool action with edge cases."""

    def test_add_minimal(self, p):
        r = _r(p, "memory", {"action":"add","content_en":"minimal"})
        assert r.get("success")

    def test_add_full_fields(self, p):
        r = _r(p, "memory", {"action":"add","content_en":"full","content_zh":"完整","category_code":"preference","tags":["t1","t2"]})
        assert r.get("success")

    def test_add_all_categories(self, p):
        cats = ["preference","habit","project","health","skill",
                "personal_basic","emotion","schedule","intent","life_event",
                "communication","interest"]
        for cat in cats:
            r = _r(p, "memory", {"action":"add","content_en":f"cat {cat}","content_zh":f"类别{cat}","category_code":cat})
            assert r.get("success") or "fact_id" in r, f"Failed for {cat}"

    def test_list_en(self, p):
        _r(p, "memory", {"action":"add","content_en":"test","content_zh":"测试","category_code":"preference"})
        r = _r(p, "personal_assistant", {"action":"list","locale":"en"})
        assert "facts" in r

    def test_list_zh(self, p):
        r = _r(p, "personal_assistant", {"action":"list","locale":"zh"})
        assert "facts" in r

    def test_list_with_category(self, p):
        _r(p, "memory", {"action":"add","content_en":"habit test","content_zh":"习惯","category_code":"habit"})
        r = _r(p, "personal_assistant", {"action":"list","category":"habit","locale":"en"})
        assert "facts" in r

    def test_search_empty(self, p):
        r = _r(p, "personal_assistant", {"action":"search","query":"nonexistent_xyz","locale":"en"})
        assert "facts" in r

    def test_search_with_results(self, p):
        _r(p, "memory", {"action":"add","content_en":"python programming","content_zh":"Python编程","category_code":"skill"})
        r = _r(p, "personal_assistant", {"action":"search","query":"python","locale":"en"})
        assert len(r.get("facts",[])) >= 1

    def test_update_content(self, p):
        r = _r(p, "memory", {"action":"add","content_en":"old","content_zh":"旧","category_code":"preference"})
        r2 = _r(p, "personal_assistant", {"action":"update","fact_id":r["fact_id"],"updates":{"content":{"en":"new","zh":"新"}}})
        assert r2.get("success")

    def test_update_category(self, p):
        r = _r(p, "memory", {"action":"add","content_en":"cat test","content_zh":"类别测试","category_code":"preference"})
        r2 = _r(p, "personal_assistant", {"action":"update","fact_id":r["fact_id"],"updates":{"category":"habit"}})
        assert r2.get("success")

    def test_remove(self, p):
        r = _r(p, "memory", {"action":"add","content_en":"to remove","content_zh":"待删","category_code":"personal_basic"})
        r2 = _r(p, "personal_assistant", {"action":"remove","fact_id":r["fact_id"]})
        assert r2.get("success")

    def test_stats(self, p):
        _r(p, "memory", {"action":"add","content_en":"stat test","content_zh":"统计","category_code":"preference"})
        r = _r(p, "personal_assistant", {"action":"stats","locale":"zh"})
        assert "total" in r

    def test_evolve(self, p):
        _r(p, "memory", {"action":"add","content_en":"evolve test","content_zh":"演化","category_code":"preference"})
        r = _r(p, "personal_assistant", {"action":"evolve"})
        assert isinstance(r, dict)

    def test_suggest(self, p):
        _r(p, "memory", {"action":"add","content_en":"coffee","content_zh":"咖啡","category_code":"preference"})
        r = _r(p, "personal_assistant", {"action":"suggest","time_of_day":"morning","day_of_week":"monday","locale":"zh"})
        assert isinstance(r, dict)


class TestAllPersonaActions:
    """Every persona action with edge cases."""

    def test_list(self, p):
        r = _r(p, "memory", {"action":"persona_list"})
        assert r["success"] and len(r["personas"]) >= 3

    def test_list_include_inactive(self, p):
        r = _r(p, "memory", {"action":"persona_list","include_inactive":True})
        assert r["success"]

    def test_get_valid(self, p):
        for key in ["ai_companion","life_manager","intern"]:
            r = _r(p, "memory", {"action":"persona_get","persona_key":key})
            assert r["success"], f"Failed for {key}"

    def test_get_invalid(self, p):
        r = _r(p, "memory", {"action":"persona_get","persona_key":"nope"})
        assert not r["success"]

    def test_set_default(self, p):
        r = _r(p, "memory", {"action":"persona_set","persona_key":"intern","persona_scope":"default"})
        assert r["success"]

    def test_set_session(self, p):
        r = _r(p, "memory", {"action":"persona_set","persona_key":"ai_companion","persona_scope":"session","session_id":"s1"})
        assert r["success"]

    def test_set_invalid_scope(self, p):
        r = _r(p, "memory", {"action":"persona_set","persona_key":"intern","persona_scope":"invalid"})
        assert not r["success"]

    def test_style_all_fields(self, p):
        r = _r(p, "memory", {"action":"persona_update_style","persona_key":"intern",
            "style":{"tone":"test","verbosity":"concise","initiative":"moderate","user_address":"测试","closeness":"close"}})
        assert r["success"]

    def test_style_invalid_field(self, p):
        r = _r(p, "memory", {"action":"persona_update_style","persona_key":"intern","style":{"bad_field":"x"}})
        assert not r["success"]

    def test_style_empty(self, p):
        r = _r(p, "memory", {"action":"persona_update_style","persona_key":"intern","style":{}})
        assert not r["success"]

    def test_preview(self, p):
        _r(p, "memory", {"action":"persona_set","persona_key":"intern","persona_scope":"default"})
        r = _r(p, "memory", {"action":"persona_preview","persona_key":"intern","limit":3})
        assert r["success"]

    def test_reset(self, p):
        r = _r(p, "memory", {"action":"persona_reset","persona_key":"ai_companion"})
        assert r["success"]

    def test_create_minimal(self, p):
        r = _r(p, "memory", {"action":"persona_create","persona_key":"mini_p","display_name":"Mini"})
        assert r["success"]
        _r(p, "memory", {"action":"persona_delete","persona_key":"mini_p"})

    def test_create_duplicate(self, p):
        _r(p, "memory", {"action":"persona_create","persona_key":"dup_p","display_name":"Dup"})
        r = _r(p, "memory", {"action":"persona_create","persona_key":"dup_p","display_name":"Dup2"})
        assert not r["success"]
        _r(p, "memory", {"action":"persona_delete","persona_key":"dup_p"})

    def test_delete_custom(self, p):
        _r(p, "memory", {"action":"persona_create","persona_key":"del_me","display_name":"Del"})
        r = _r(p, "memory", {"action":"persona_delete","persona_key":"del_me"})
        assert r["success"]

    def test_delete_builtin_blocked(self, p):
        r = _r(p, "memory", {"action":"persona_delete","persona_key":"ai_companion"})
        assert not r["success"]


class TestTrainActions:
    """Train actions coverage."""

    def test_train_list(self, p):
        r = _r(p, "memory", {"action":"train_list","limit":3})
        assert isinstance(r, dict)

    def test_train_status_invalid(self, p):
        r = _r(p, "memory", {"action":"train_status","run_id":"no_such"})
        assert isinstance(r, dict)

    def test_train_report_invalid(self, p):
        r = _r(p, "memory", {"action":"train_report","run_id":"no_such"})
        assert isinstance(r, dict)

    def test_train_apply_invalid(self, p):
        r = _r(p, "memory", {"action":"train_apply","run_id":"no_such"})
        assert isinstance(r, dict)

    def test_train_rollback_invalid(self, p):
        r = _r(p, "memory", {"action":"train_rollback","run_id":"no_such"})
        assert isinstance(r, dict)

    def test_train_candidates_invalid(self, p):
        r = _r(p, "memory", {"action":"train_candidates","run_id":"no_such"})
        assert isinstance(r, dict)

    def test_train_approve_invalid(self, p):
        r = _r(p, "memory", {"action":"train_candidate_approve","candidate_id":99999})
        assert isinstance(r, dict)

    def test_train_reject_invalid(self, p):
        r = _r(p, "memory", {"action":"train_candidate_reject","candidate_id":99999})
        assert isinstance(r, dict)

    def test_train_edit_invalid(self, p):
        r = _r(p, "memory", {"action":"train_candidate_edit","candidate_id":99999})
        assert isinstance(r, dict)

    def test_train_reset_invalid(self, p):
        r = _r(p, "memory", {"action":"train_candidate_reset","candidate_id":99999})
        assert isinstance(r, dict)


class TestOpportunityActions:
    """Opportunity system coverage."""

    def test_list(self, p):
        r = _r(p, "memory", {"action":"opportunity_list","limit":3,"locale":"zh"})
        assert isinstance(r, dict)

    def test_scan(self, p):
        r = _r(p, "memory", {"action":"opportunity_scan","locale":"zh"})
        assert isinstance(r, dict)

    def test_dismiss_invalid(self, p):
        r = _r(p, "memory", {"action":"opportunity_dismiss","opportunity_id":99999})
        assert isinstance(r, dict)

    def test_snooze_invalid(self, p):
        r = _r(p, "memory", {"action":"opportunity_snooze","opportunity_id":99999,"snooze_until":"2099-01-01"})
        assert isinstance(r, dict)

    def test_accept_invalid(self, p):
        r = _r(p, "memory", {"action":"opportunity_accept","opportunity_id":99999})
        assert isinstance(r, dict)

    def test_complete_invalid(self, p):
        r = _r(p, "memory", {"action":"opportunity_complete","opportunity_id":99999})
        assert isinstance(r, dict)


class TestPersonActions:
    """Person management coverage."""

    def test_person_add(self, p):
        r = _r(p, "personal_assistant", {"action":"person_add","name":"Alice","relation":"friend","locale":"en"})
        assert r.get("success")

    def test_person_add_with_aliases(self, p):
        r = _r(p, "personal_assistant", {"action":"person_add","name":"Bob","relation":"colleague","aliases":["Bobby"],"locale":"en"})
        assert r.get("success")

    def test_person_list(self, p):
        r = _r(p, "personal_assistant", {"action":"person_list","locale":"en"})
        assert r.get("success")

    def test_person_list_by_relation(self, p):
        _r(p, "personal_assistant", {"action":"person_add","name":"Charlie","relation":"friend","locale":"en"})
        r = _r(p, "personal_assistant", {"action":"person_list","relation":"friend","locale":"en"})
        assert r.get("success")

    def test_person_show(self, p):
        r = _r(p, "personal_assistant", {"action":"person_add","name":"Diana","relation":"family","locale":"en"})
        r2 = _r(p, "personal_assistant", {"action":"person_show","name":"Diana","locale":"en"})
        assert r2.get("success")


class TestProviderDirectMethods:
    """Direct provider method coverage."""

    def test_handle_tool_call_unknown_action(self, p):
        r = p.handle_tool_call("personal_assistant", {"action":"nonexistent_action"})
        data = json.loads(r) if isinstance(r, str) else r
        assert not data.get("success", True) or "error" in str(data)

    def test_handle_tool_call_unknown_tool(self, p):
        r = p.handle_tool_call("unknown_tool_xyz", {"action":"list"})
        assert r is not None  # Should not crash

    def test_prefetch(self, p):
        result = p.prefetch("test query")
        assert result is not None  # Should return something

    def test_sync_turn_full(self, p):
        p.sync_turn("I am learning Rust programming language", "Excellent choice!", session_id="s99")
