"""Provider internal method coverage tests."""

import json, tempfile
from pathlib import Path
import pytest


@pytest.fixture
def p():
    with tempfile.TemporaryDirectory() as d:
        hh = Path(d); pd = hh / "plugins" / "personal_assistant"; pd.mkdir(parents=True)
        sp = str(pd / "profile.db")
        from plugins.memory.personal_assistant.provider import PersonalAssistantProvider
        prov = PersonalAssistantProvider(storage_path=sp)
        prov.initialize(session_id="s", hermes_home=str(hh), locale="zh")
        yield prov
        try: prov._conn.close()
        except: pass


def _r(prov, tool, args):
    r = prov.handle_tool_call(tool, args)
    return json.loads(r) if isinstance(r, str) else r


class TestProviderInternals:
    def test_get_default_user_id(self, p):
        uid = p._get_default_user_id()
        assert isinstance(uid, int) and uid > 0

    def test_get_category_id_known(self, p):
        cid = p._get_category_id("preference")
        assert isinstance(cid, int) and cid > 0

    def test_get_category_id_unknown_creates(self, p):
        cid = p._get_category_id("nonexistent_cat_xyz")
        assert isinstance(cid, int) and cid > 0

    def test_get_or_create_stream_new(self, p):
        pp = p._get_or_create_primary_person("owner2")
        s = p._get_or_create_stream(pp["id"], "interest", "unique stream title")
        assert s is not None and "id" in s

    def test_get_user_id_for_person(self, p):
        pp = p._get_or_create_primary_person("owner")
        uid = p._get_user_id_for_person(pp["id"])
        assert isinstance(uid, int)

    def test_create_related_person(self, p):
        pp = p._get_or_create_primary_person("owner")
        rp = p._create_related_person(pp["owner_user_id"], "Test Friend", "friend")
        assert rp is not None
        assert rp.get("is_primary") == 0

    def test_ensure_relationship_memory(self, p):
        pp = p._get_or_create_primary_person("owner")
        rp = p._create_related_person(pp["owner_user_id"], "Test Colleague", "colleague")
        p._ensure_relationship_memory(pp["owner_user_id"], pp["id"], rp["id"], "colleague")

    def test_active_facts_from_repositories(self, p):
        _r(p, "memory", {"action":"add","content_en":"test fact","content_zh":"测试","category_code":"preference"})
        facts = p._active_facts_from_repositories()
        assert len(facts) >= 1

    def test_sync_fts_for_stream(self, p):
        r = _r(p, "memory", {"action":"add","content_en":"fts test","content_zh":"全文测试","category_code":"habit"})
        p._sync_fts_for_stream(r.get("stream_id", 0))

    def test_check_content_dedup_no_versions(self, p):
        result = p._check_content_dedup(99999, {"en":"test","zh":"测试"})
        assert result is None

    def test_save_fact_via_repositories_basic(self, p):
        r = p._save_fact_via_repositories(
            content={"en":"save test","zh":"保存测试"},
            category_code="preference", tags=["test"], trust_score=0.8,
            source_turn=1, user_id="test_user", input_text="save test",
        )
        assert r.get("success")

    def test_save_fact_via_repositories_general(self, p):
        r = p._save_fact_via_repositories(
            content={"en":"general test","zh":"通用测试"},
            category_code="project", tags=["test"], trust_score=0.7,
            source_turn=1, user_id="test_user", input_text="project test",
            is_general_memory=True,
        )
        assert isinstance(r, dict)

    def test_system_prompt_block_no_persona(self, p):
        block = p.system_prompt_block()
        assert len(block) > 0
        assert "Personal" in block or "个人" in block

    def test_initialize_is_idempotent(self, p):
        p.initialize(session_id="s2", hermes_home=str(Path(tempfile.mkdtemp())), locale="en")
        assert p._initialized
