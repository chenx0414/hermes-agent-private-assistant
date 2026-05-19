#!/usr/bin/env python3
"""Smoke test diary Train with temp storage and optional real Hermes LLM flow.

The script never writes to the production personal_assistant database. It uses a
temporary HERMES_HOME and a temporary SQLite profile, scans the requested diary
path, applies only safe candidates, checks provider prefetch, and can then run
real AIAgent conversations through the active runtime provider.
"""

from __future__ import annotations

import argparse
import contextlib
import io
import json
import os
import shutil
import sys
import tempfile
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

DIARY_QUERIES = (
    "根据我的日记，我最近在做什么？",
    "根据我的日记，我最近在玩什么？",
    "根据我的日记，我最近有什么模型或工具偏好？",
    "我最近情绪怎么样？",
)
GENERIC_QUERY = "你能帮我吗？"


def _write_temp_config(temp_home: Path) -> None:
    """Copy non-secret model/memory config into temp HERMES_HOME if available."""
    try:
        from hermes_cli.config import load_config
        cfg = load_config()
    except Exception:
        cfg = {}

    model_cfg = cfg.get("model", {}) if isinstance(cfg, dict) else {}
    config = {
        "model": model_cfg if isinstance(model_cfg, dict) else {"default": model_cfg},
        "memory": {"provider": "personal_assistant"},
    }
    (temp_home / "config.yaml").write_text(
        json.dumps(config, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )


def _init_provider(temp_home: Path):
    from plugins.memory.personal_assistant.provider import PersonalAssistantProvider

    db_path = temp_home / "plugins" / "personal_assistant" / "profile.db"
    db_path.parent.mkdir(parents=True, exist_ok=True)
    provider = PersonalAssistantProvider(storage_path=str(db_path))
    provider.initialize(
        session_id="train-diary-real-smoke",
        platform="smoke",
        hermes_home=str(temp_home),
        user_id="smoke_user",
        user_name="SmokeUser",
        locale="zh",
    )
    return provider


def _scan_apply_and_assert(provider: Any, diary_path: Path) -> dict[str, Any]:
    scan = json.loads(provider.handle_tool_call("memory", {
        "action": "train_scan",
        "path": str(diary_path),
        "mode": "diary",
        "dry_run": True,
    }))
    if not scan.get("success"):
        raise AssertionError(f"train_scan failed: {scan}")

    summary = scan.get("summary", {})
    if summary.get("needs_review", 0) <= 0:
        raise AssertionError(f"expected needs_review > 0, got {summary}")
    if summary.get("safe_to_apply", 0) >= summary.get("candidate_memories", 0):
        raise AssertionError(f"expected safe_to_apply < candidate_memories, got {summary}")

    run_id = scan["run_id"]
    noise = {"醒来", "累累嘟", "刚刚", "整理", "记忆", "相关", "讨论", "电脑", "吃完饭啦", "每天限时", "第二天醒"}
    person_rows = provider._train_person_candidate_repo.list_by_run(run_id)
    raw_refs = {row["raw_reference"] for row in person_rows}
    noise_hits = sorted(raw_refs & noise)
    if noise_hits:
        raise AssertionError(f"noise person candidates found: {noise_hits}")

    apply = json.loads(provider.handle_tool_call("memory", {
        "action": "train_apply",
        "run_id": run_id,
    }))
    if not apply.get("success"):
        raise AssertionError(f"train_apply failed: {apply}")

    duplicate_people = [dict(row) for row in provider._conn.execute(
        "SELECT display_name, COUNT(*) AS cnt FROM persons "
        "WHERE is_primary = 0 GROUP BY display_name HAVING cnt > 1"
    )]
    if duplicate_people:
        raise AssertionError(f"duplicate people found: {duplicate_people}")

    prefetch = {query: provider.prefetch(query, session_id="train-diary-real-smoke") for query in DIARY_QUERIES}
    expected = {
        "doing": ("Hermes", "Train", "harness", "博客", "作业"),
        "playing": ("瓦", "lol", "游戏", "排位"),
        "tools": ("deepseek", "minimax", "Claude Code", "模型", "工具"),
        "emotion": ("焦虑", "累", "疲惫", "烦", "状态"),
    }
    hit_flags = {
        "doing": any(term in prefetch[DIARY_QUERIES[0]] for term in expected["doing"]),
        "playing": any(term in prefetch[DIARY_QUERIES[1]] for term in expected["playing"]),
        "tools": any(term in prefetch[DIARY_QUERIES[2]] for term in expected["tools"]),
        "emotion": any(term in prefetch[DIARY_QUERIES[3]] for term in expected["emotion"]),
    }
    if not all(hit_flags.values()):
        raise AssertionError(f"prefetch target misses: {hit_flags}")

    generic = provider.prefetch(GENERIC_QUERY, session_id="train-diary-real-smoke")
    if generic:
        raise AssertionError("generic help query unexpectedly injected diary memory")

    return {
        "scan": summary,
        "run_id": run_id,
        "applied": apply.get("applied", 0),
        "person_candidates": len(person_rows),
        "prefetch_hits": hit_flags,
    }


def _run_real_llm(provider: Any, temp_home: Path, requested_provider: str = "auto") -> dict[str, Any]:
    from agent.memory_manager import MemoryManager
    from hermes_cli.runtime_provider import resolve_runtime_provider
    from run_agent import AIAgent

    runtime = resolve_runtime_provider(requested=requested_provider)
    agent = AIAgent(
        provider=runtime.get("provider"),
        base_url=runtime.get("base_url"),
        api_key=runtime.get("api_key"),
        api_mode=runtime.get("api_mode"),
        model=runtime.get("model", ""),
        skip_memory=True,
        skip_context_files=True,
        quiet_mode=True,
        max_iterations=1,
        session_id="train-diary-real-llm-smoke",
    )
    manager = MemoryManager()
    manager.add_provider(provider)
    manager.initialize_all(
        session_id="train-diary-real-llm-smoke",
        platform="smoke",
        hermes_home=str(temp_home),
        user_id="smoke_user",
        user_name="SmokeUser",
        agent_context="primary",
    )
    agent._memory_manager = manager

    responses: dict[str, dict[str, Any]] = {}
    for query in (*DIARY_QUERIES, GENERIC_QUERY):
        captured_stdout = io.StringIO()
        captured_stderr = io.StringIO()
        with contextlib.redirect_stdout(captured_stdout), contextlib.redirect_stderr(captured_stderr):
            result = agent.run_conversation(user_message=query, system_message="你是 Hermes 测试助手，回答要简短。")
        final_response = result.get("final_response", "") or ""
        if "HTTP 401" in final_response or "invalid api key" in final_response.lower():
            raise RuntimeError("real LLM smoke failed: provider authentication was rejected")
        persisted_has_context = any(
            "<memory-context>" in (message.get("content", "") or "")
            for message in result.get("messages", [])
            if message.get("role") == "user"
        )
        responses[query] = {
            "response_preview": final_response[:160],
            "contains_target_hint": any(term in final_response for term in ("Hermes", "Train", "瓦", "lol", "deepseek", "minimax", "Claude Code", "焦虑", "疲惫")),
            "persisted_has_memory_context": persisted_has_context,
        }

    diary_hits = sum(1 for query in DIARY_QUERIES if responses[query]["contains_target_hint"])
    if diary_hits < 3:
        raise AssertionError(f"real LLM used target diary memory for only {diary_hits}/4 diary queries")
    if responses[GENERIC_QUERY]["contains_target_hint"]:
        raise AssertionError("generic help query leaked target diary memory in real LLM response")
    if any(item["persisted_has_memory_context"] for item in responses.values()):
        raise AssertionError("<memory-context> leaked into persisted messages")

    return {"diary_hits": diary_hits, "responses": responses}


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--path", default="/Users/xzc/Downloads/日记测试", help="Diary directory to scan")
    parser.add_argument("--provider", default="auto", help="Runtime provider for resolve_runtime_provider()")
    parser.add_argument("--skip-llm", action="store_true", help="Only run provider-level Train/prefetch assertions")
    parser.add_argument("--keep-home", action="store_true", help="Do not delete temporary HERMES_HOME after the run")
    args = parser.parse_args()

    diary_path = Path(args.path).expanduser().resolve()
    if not diary_path.exists():
        raise SystemExit(f"Diary path does not exist: {diary_path}")

    temp_home = Path(tempfile.mkdtemp(prefix="hermes_train_diary_smoke_"))
    previous_home = os.environ.get("HERMES_HOME")
    _write_temp_config(temp_home)
    os.environ["HERMES_HOME"] = str(temp_home)

    provider = None
    try:
        provider = _init_provider(temp_home)
        provider_result = _scan_apply_and_assert(provider, diary_path)
        result: dict[str, Any] = {
            "success": True,
            "hermes_home": str(temp_home),
            "provider": provider_result,
        }
        if not args.skip_llm:
            result["real_llm"] = _run_real_llm(provider, temp_home, args.provider)
        print(json.dumps(result, ensure_ascii=False, indent=2))
        return 0
    finally:
        if provider is not None:
            provider.shutdown()
        if previous_home is not None:
            os.environ["HERMES_HOME"] = previous_home
        else:
            os.environ.pop("HERMES_HOME", None)
        if not args.keep_home:
            shutil.rmtree(temp_home, ignore_errors=True)


if __name__ == "__main__":
    raise SystemExit(main())
