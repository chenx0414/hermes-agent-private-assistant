"""Tests for memory experience diagnostics and scenario evaluation."""

from __future__ import annotations

import json
import tempfile
from pathlib import Path
from types import SimpleNamespace

import pytest


@pytest.fixture
def provider():
    """Provide a temporary PersonalAssistantProvider."""
    with tempfile.TemporaryDirectory() as tmpdir:
        from plugins.memory.personal_assistant.provider import PersonalAssistantProvider

        storage_path = Path(tmpdir) / "experience.db"
        prov = PersonalAssistantProvider(storage_path=str(storage_path))
        prov.initialize(session_id="experience-test", locale="zh")
        yield prov
        prov.shutdown()


def _add_girlfriend_profile(provider):
    return provider.handle_tool_call("memory", {
        "action": "person_add",
        "name": "女朋友",
        "relation": "女朋友",
        "aliases": ["女朋友"],
        "locale": "zh",
    })


def _add_girlfriend_food_memory(provider):
    return provider.handle_tool_call("memory", {
        "action": "add",
        "content_zh": "女朋友喜欢日料",
        "content_en": "Girlfriend likes Japanese food",
        "category_code": "interest",
        "person_name": "女朋友",
        "relation": "女朋友",
        "locale": "zh",
    })


def test_diagnose_query_explains_successful_injection(provider):
    """diagnose_query reports the injection decision and selected memories."""
    assert json.loads(_add_girlfriend_profile(provider))["success"] is True
    assert json.loads(_add_girlfriend_food_memory(provider))["success"] is True

    result = provider.handle_tool_call("memory", {
        "action": "diagnose_query",
        "query": "女朋友喜欢吃什么？",
        "locale": "zh",
    })

    data = json.loads(result)
    assert data["success"] is True
    assert data["should_inject"] is True
    assert data["reason"] == "formatted"
    assert "日料" in data["context"]
    assert data["results"][0]["summary"]
    assert "resolution" in data


def test_diagnose_query_explains_skip_without_leaking(provider):
    """Generic help queries should be diagnosed as skipped with no private context."""
    assert json.loads(_add_girlfriend_profile(provider))["success"] is True
    assert json.loads(_add_girlfriend_food_memory(provider))["success"] is True

    result = provider.handle_tool_call("memory", {
        "action": "diagnose_query",
        "query": "你能帮我吗？",
        "locale": "zh",
    })

    data = json.loads(result)
    assert data["success"] is True
    assert data["should_inject"] is False
    assert data["reason"] == "skip_query"
    assert data["context"] == ""
    assert "日料" not in json.dumps(data, ensure_ascii=False)
    assert data["recommendations"]


def test_builtin_experience_suite_scores_seeded_demo(provider):
    """The built-in suite catches recall and no-leak behavior."""
    from plugins.memory.personal_assistant.experience_eval import (
        run_builtin_experience_suite,
        seed_demo_memories,
    )

    seed_results = seed_demo_memories(provider)
    assert all(r.get("success") is True for r in seed_results)

    report = run_builtin_experience_suite(provider, session_id="experience-suite")

    assert report["success"] is True
    assert report["scenario_count"] >= 3
    assert report["score"] >= 0.75

    by_name = {s["name"]: s for s in report["scenarios"]}
    assert by_name["girlfriend_food"]["passed"] is True
    assert by_name["project_test_command"]["passed"] is True
    assert by_name["generic_help_no_leak"]["passed"] is True


def test_experience_eval_action_returns_report(provider):
    """Provider exposes the experience evaluation as a tool action."""
    result = provider.handle_tool_call("memory", {
        "action": "experience_eval",
        "seed_demo": True,
        "locale": "zh",
    })

    data = json.loads(result)
    assert data["success"] is True
    assert data["scenario_count"] >= 3
    assert data["passed_count"] >= 3
    assert all(r.get("success") is True for r in data["seeded"])
    assert "recommendations" in data


def test_experience_cli_registration_parses_explain_and_eval():
    """CLI exposes experience explain/eval commands."""
    import argparse

    from plugins.memory.personal_assistant.cli import register_cli

    parser = argparse.ArgumentParser(prog="hermes")
    sub = parser.add_subparsers(dest="command")
    pa_sub = sub.add_parser("personal_assistant")
    pa_subparsers = pa_sub.add_subparsers(dest="personal_assistant_command")
    register_cli(pa_subparsers)

    explain_args = parser.parse_args([
        "personal_assistant",
        "experience",
        "explain",
        "--query",
        "女朋友喜欢吃什么？",
    ])
    assert explain_args.personal_assistant_command == "experience"
    assert explain_args.experience_command == "explain"

    eval_args = parser.parse_args([
        "personal_assistant",
        "experience",
        "eval",
        "--seed-demo",
    ])
    assert eval_args.experience_command == "eval"
    assert eval_args.seed_demo is True


def test_experience_cli_explain_outputs_diagnosis_json(provider, capsys):
    """CLI explain surfaces diagnose_query output."""
    from plugins.memory.personal_assistant.cli import _handle_experience

    assert json.loads(_add_girlfriend_profile(provider))["success"] is True
    assert json.loads(_add_girlfriend_food_memory(provider))["success"] is True

    _handle_experience(provider, SimpleNamespace(
        experience_command="explain",
        query="女朋友喜欢吃什么？",
        session="experience-cli",
        locale="zh",
        json=True,
    ))

    output = capsys.readouterr().out
    data = json.loads(output)
    assert data["success"] is True
    assert data["should_inject"] is True
    assert "日料" in data["context"]


def test_experience_cli_eval_outputs_report_json(provider, capsys):
    """CLI eval runs the built-in experience suite."""
    from plugins.memory.personal_assistant.cli import _handle_experience

    _handle_experience(provider, SimpleNamespace(
        experience_command="eval",
        seed_demo=True,
        session="experience-cli-eval",
        locale="zh",
        json=True,
    ))

    output = capsys.readouterr().out
    data = json.loads(output)
    assert data["success"] is True
    assert data["passed_count"] >= 3
