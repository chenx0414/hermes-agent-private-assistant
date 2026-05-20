"""Massive CLI handler coverage test - exercises all CLI code paths."""

import json, tempfile, sys, io
from pathlib import Path
from unittest.mock import MagicMock, patch
import pytest


@pytest.fixture
def cli_prov():
    with tempfile.TemporaryDirectory() as d:
        hh = Path(d); pd = hh / "plugins" / "personal_assistant"; pd.mkdir(parents=True)
        sp = str(pd / "profile.db")
        from plugins.memory.personal_assistant.provider import PersonalAssistantProvider
        p = PersonalAssistantProvider(storage_path=sp)
        p.initialize(session_id="cli-test", hermes_home=str(hh), locale="zh")
        yield p
        try: p._conn.close()
        except: pass


def _call(prov, tool, args):
    r = prov.handle_tool_call(tool, args)
    return json.loads(r) if isinstance(r, str) else r


class TestCLIHandlersComprehensive:
    """Exercise all CLI handler functions directly."""

    def test_handle_list(self, cli_prov):
        from plugins.memory.personal_assistant.cli import _handle_list
        args = MagicMock(); args.category = None; args.locale = "en"
        _handle_list(cli_prov, args)  # Should not crash

    def test_handle_list_with_category(self, cli_prov):
        from plugins.memory.personal_assistant.cli import _handle_list
        _call(cli_prov, "memory", {"action":"add","content_en":"test","content_zh":"测试","category_code":"preference"})
        args = MagicMock(); args.category = "preference"; args.locale = "en"
        _handle_list(cli_prov, args)

    def test_handle_add(self, cli_prov):
        from plugins.memory.personal_assistant.cli import _handle_add
        args = MagicMock(); args.en = "test en"; args.zh = "测试"; args.category = "preference"; args.tags = "a,b"
        _handle_add(cli_prov, args)

    def test_handle_remove(self, cli_prov):
        from plugins.memory.personal_assistant.cli import _handle_remove
        r = _call(cli_prov, "memory", {"action":"add","content_en":"to del","category_code":"personal_basic"})
        args = MagicMock(); args.fact_id = r["fact_id"]
        _handle_remove(cli_prov, args)

    def test_handle_stats(self, cli_prov):
        from plugins.memory.personal_assistant.cli import _handle_stats
        args = MagicMock(); args.locale = "en"
        _handle_stats(cli_prov, args)

    def test_handle_suggest(self, cli_prov):
        from plugins.memory.personal_assistant.cli import _handle_suggest
        _call(cli_prov, "memory", {"action":"add","content_en":"coffee","content_zh":"咖啡","category_code":"preference"})
        args = MagicMock(); args.time = "morning"; args.day = "Monday"; args.locale = "en"
        _handle_suggest(cli_prov, args)

    def test_handle_search(self, cli_prov):
        from plugins.memory.personal_assistant.cli import _handle_search
        _call(cli_prov, "memory", {"action":"add","content_en":"python","content_zh":"蟒蛇","category_code":"skill"})
        args = MagicMock(); args.query = "python"; args.locale = "en"
        _handle_search(cli_prov, args)

    def test_handle_evolve(self, cli_prov):
        from plugins.memory.personal_assistant.cli import _handle_evolve
        _call(cli_prov, "memory", {"action":"add","content_en":"test","content_zh":"测试","category_code":"preference"})
        _handle_evolve(cli_prov, MagicMock())

    def test_handle_update(self, cli_prov):
        from plugins.memory.personal_assistant.cli import _handle_update
        r = _call(cli_prov, "memory", {"action":"add","content_en":"old","content_zh":"旧","category_code":"preference"})
        args = MagicMock(); args.id = r["fact_id"]; args.en = "new en"; args.zh = None; args.category = None
        _handle_update(cli_prov, args)

    def test_handle_persona_list(self, cli_prov):
        from plugins.memory.personal_assistant.cli import _handle_persona
        args = MagicMock(); args.persona_command = "list"; args.include_inactive = False; args.locale = "en"
        _handle_persona(cli_prov, args)

    def test_handle_persona_get(self, cli_prov):
        from plugins.memory.personal_assistant.cli import _handle_persona
        args = MagicMock(); args.persona_command = "get"; args.persona_key = "ai_companion"; args.locale = "en"
        _handle_persona(cli_prov, args)

    def test_handle_persona_set(self, cli_prov):
        from plugins.memory.personal_assistant.cli import _handle_persona
        args = MagicMock(); args.persona_command = "set"; args.persona_key = "intern"
        args.default = True; args.session = None; args.locale = "en"
        _handle_persona(cli_prov, args)

    def test_handle_persona_style(self, cli_prov):
        from plugins.memory.personal_assistant.cli import _handle_persona
        args = MagicMock(); args.persona_command = "style"; args.persona_key = "ai_companion"
        args.tone = "test"; args.verbosity = None; args.initiative = None; args.user_address = None
        _handle_persona(cli_prov, args)

    def test_handle_persona_preview(self, cli_prov):
        from plugins.memory.personal_assistant.cli import _handle_persona
        args = MagicMock(); args.persona_command = "preview"; args.persona_key = "ai_companion"
        args.limit = 3; args.locale = "en"
        _handle_persona(cli_prov, args)

    def test_handle_persona_reset(self, cli_prov):
        from plugins.memory.personal_assistant.cli import _handle_persona
        args = MagicMock(); args.persona_command = "reset"; args.persona_key = "ai_companion"
        _handle_persona(cli_prov, args)

    def test_handle_persona_create(self, cli_prov):
        from plugins.memory.personal_assistant.cli import _handle_persona
        args = MagicMock(); args.persona_command = "create"
        args.key = "cli_test_p"; args.name = "CLI Test"; args.description = "desc"
        args.base_prompt = "prompt"; args.tone = "neutral"; args.verbosity = "medium"
        args.initiative = "moderate"; args.locale = "en"
        _handle_persona(cli_prov, args)
        # Cleanup
        _call(cli_prov, "memory", {"action":"persona_delete","persona_key":"cli_test_p"})

    def test_handle_persona_delete(self, cli_prov):
        from plugins.memory.personal_assistant.cli import _handle_persona
        _call(cli_prov,"memory",{"action":"persona_create","persona_key":"to_del_cli","display_name":"Del"})
        args = MagicMock(); args.persona_command = "delete"; args.persona_key = "to_del_cli"
        _handle_persona(cli_prov, args)

    def test_handle_person_add(self, cli_prov):
        from plugins.memory.personal_assistant.cli import _handle_person
        args = MagicMock(); args.person_command = "add"
        args.name = "TestPerson"; args.relation = "friend"; args.alias = []; args.note = None
        args.locale = "en"; args.dry_run = False; args.json = False
        _handle_person(cli_prov, args)
        from plugins.memory.personal_assistant.cli import _handle_train
        args = MagicMock(); args.train_command = "list"; args.limit = 5
        _handle_train(cli_prov, args)

    def test_handle_train_status(self, cli_prov):
        from plugins.memory.personal_assistant.cli import _handle_train
        args = MagicMock(); args.train_command = "status"; args.run_id = "nonexistent"
        _handle_train(cli_prov, args)

    def test_handle_opportunities_list(self, cli_prov):
        from plugins.memory.personal_assistant.cli import _handle_opportunities
        args = MagicMock(); args.opportunities_command = "list"
        args.limit = 5; args.type = None; args.locale = "en"
        _handle_opportunities(cli_prov, args)

    def test_handle_opportunities_scan(self, cli_prov):
        from plugins.memory.personal_assistant.cli import _handle_opportunities
        args = MagicMock(); args.opportunities_command = "scan"; args.locale = "en"
        _handle_opportunities(cli_prov, args)

    def test_get_locale_from_args(self):
        from plugins.memory.personal_assistant.cli import get_locale_from_args
        args = MagicMock(); args.locale = "zh"
        assert get_locale_from_args(args) == "zh"
        args.locale = "fr"
        assert get_locale_from_args(args) == "en"

    def test_personal_assistant_command_help(self, cli_prov):
        from plugins.memory.personal_assistant.cli import personal_assistant_command
        args = MagicMock()
        args.personal_assistant_command = "nonexistent_cmd"
        args.locale = "en"
        orig_stdout = sys.stdout
        sys.stdout = io.StringIO()
        try:
            personal_assistant_command(args)
        except SystemExit:
            pass
        sys.stdout = orig_stdout


class TestPersonaCmdComprehensive:
    """Exercise hermes_cli persona_cmd module."""

    def test_parse_status(self):
        from hermes_cli.persona_cmd import parse_persona_command
        r = parse_persona_command("")
        assert r["action"] == "persona_status"

    def test_parse_list(self):
        from hermes_cli.persona_cmd import parse_persona_command
        r = parse_persona_command("list --all")
        assert r["action"] == "persona_list"
        assert r["args"]["include_inactive"] is True

    def test_parse_get(self):
        from hermes_cli.persona_cmd import parse_persona_command
        r = parse_persona_command("get ai_companion")
        assert r["action"] == "persona_get"
        assert r["args"]["persona_key"] == "ai_companion"

    def test_parse_set(self):
        from hermes_cli.persona_cmd import parse_persona_command
        r = parse_persona_command("set intern --next")
        assert r["action"] == "persona_set"
        assert r["args"]["persona_key"] == "intern"

    def test_parse_style(self):
        from hermes_cli.persona_cmd import parse_persona_command
        r = parse_persona_command("style ai_companion --tone test --verbosity concise")
        assert r["action"] == "persona_update_style"
        assert r["args"]["style"]["tone"] == "test"

    def test_parse_preview(self):
        from hermes_cli.persona_cmd import parse_persona_command
        r = parse_persona_command("preview intern --limit 5")
        assert r["action"] == "persona_preview"

    def test_parse_reset(self):
        from hermes_cli.persona_cmd import parse_persona_command
        r = parse_persona_command("reset ai_companion")
        assert r["action"] == "persona_reset"

    def test_parse_create(self):
        from hermes_cli.persona_cmd import parse_persona_command
        r = parse_persona_command("create --key my_p --name MyP")
        assert r["action"] == "persona_create"

    def test_parse_delete(self):
        from hermes_cli.persona_cmd import parse_persona_command
        r = parse_persona_command("delete my_p")
        assert r["action"] == "persona_delete"

    def test_parse_unknown(self):
        from hermes_cli.persona_cmd import parse_persona_command
        r = parse_persona_command("unknown_cmd")
        assert "error" in r

    def test_format_list_result(self):
        from hermes_cli.persona_cmd import format_persona_result
        r = format_persona_result("persona_list", {
            "success": True,
            "personas": [{"key":"test","display_name":"Test","description":"desc"}],
        })
        assert "Test" in r

    def test_format_simple_result(self):
        from hermes_cli.persona_cmd import format_persona_result
        r = format_persona_result("persona_reset", {"success": True, "message": "OK"})
        assert r == "OK"

    def test_format_error(self):
        from hermes_cli.persona_cmd import format_persona_result
        r = format_persona_result("persona_get", {"success": False, "error": "not_found"})
        assert "not_found" in r or "error" in r.lower()

    def test_try_int(self):
        from hermes_cli.persona_cmd import _try_int
        assert _try_int("5", 3) == 5
        assert _try_int("abc", 3) == 3
