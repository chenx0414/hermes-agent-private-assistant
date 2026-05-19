"""Regression tests for real diary Train quality issues.

These tests cover the acceptance criteria from
docx/spec/Train日记真实验收问题修复_spec.md:
- Diary person extraction must not create nonsense person candidates.
- Diary mode must be conservative by default and route sensitive/ambiguous
  diary memories to review.
- High-value diary facts should still be extracted and retrievable after apply.
"""

from __future__ import annotations

import json
import tempfile
from pathlib import Path

import pytest


@pytest.fixture
def provider():
    with tempfile.TemporaryDirectory() as tmpdir:
        db_path = Path(tmpdir) / "diary_quality.db"
        from plugins.memory.personal_assistant.provider import PersonalAssistantProvider

        prov = PersonalAssistantProvider(storage_path=str(db_path))
        prov.initialize(session_id="train-diary-quality", locale="zh")
        yield prov
        prov.shutdown()


@pytest.fixture
def realistic_diary_dir():
    with tempfile.TemporaryDirectory() as tmpdir:
        base = Path(tmpdir)
        (base / "2026-05-01.md").write_text(
            "\n".join([
                "# 2026-05-01",
                "今天醒来有点累，整理记忆相关讨论，电脑有点卡。",
                "晚上和 asai、小宝宝一起玩瓦，又和 leader 聊了 Hermes Train 的方案。",
                "我最近在玩瓦和 lol，感觉瓦更放松。",
            ]),
            encoding="utf-8",
        )
        (base / "2026-05-02.md").write_text(
            "\n".join([
                "# 2026-05-02",
                "我今天有点焦虑，也有点疲惫，但继续推进 Hermes 的 Train 功能。",
                "deepseek 写代码很快，minimax 聊天更自然，Claude Code 适合处理复杂代码。",
                "每天限时整理日记，避免记录 AI 自己的 thinking 过程。",
            ]),
            encoding="utf-8",
        )
        (base / "2026-05-03.md").write_text(
            "\n".join([
                "# 2026-05-03",
                "段勇是我的 leader，工作在搜狐。",
                "今天吃完饭啦，刚刚讨论 harness 的真实验收。",
            ]),
            encoding="utf-8",
        )
        yield base


def _scan(provider, diary_dir: Path) -> dict:
    return json.loads(provider.handle_tool_call("memory", {
        "action": "train_scan",
        "path": str(diary_dir),
        "mode": "diary",
        "dry_run": True,
    }))


def _memory_rows(provider, run_id: str) -> list[dict]:
    rows = provider._train_memory_candidate_repo.list_by_run(run_id)
    for row in rows:
        if isinstance(row.get("content_json"), str):
            row["content"] = json.loads(row["content_json"])
        else:
            row["content"] = row.get("content_json") or {}
    return rows


def test_diary_person_filter_rejects_noise_candidates(provider, realistic_diary_dir):
    result = _scan(provider, realistic_diary_dir)
    assert result["success"] is True

    person_rows = provider._train_person_candidate_repo.list_by_run(result["run_id"])
    raw_refs = {row["raw_reference"] for row in person_rows}

    assert {"段勇", "asai", "小宝宝", "leader"} & raw_refs
    assert raw_refs.isdisjoint({
        "醒来",
        "累累嘟",
        "刚刚",
        "整理",
        "记忆",
        "相关",
        "讨论",
        "电脑",
        "吃完饭啦",
        "每天限时",
        "第二天醒",
    })


def test_diary_scan_defaults_to_review_gate(provider, realistic_diary_dir):
    result = _scan(provider, realistic_diary_dir)
    summary = result["summary"]

    assert summary["candidate_memories"] > 0
    assert summary["needs_review"] > 0
    assert summary["safe_to_apply"] < summary["candidate_memories"]

    rows = _memory_rows(provider, result["run_id"])
    review_text = " ".join(json.dumps(row["content"], ensure_ascii=False) for row in rows if row["write_action"] == "needs_review")
    assert "焦虑" in review_text
    assert "asai" in review_text or "小宝宝" in review_text


def test_diary_extracts_high_value_activity_tool_emotion_and_project(provider, realistic_diary_dir):
    result = _scan(provider, realistic_diary_dir)
    rows = _memory_rows(provider, result["run_id"])
    combined = " ".join(json.dumps(row["content"], ensure_ascii=False) for row in rows)
    categories = {row["category_code"] for row in rows}

    assert "interest" in categories
    assert "tool_habit" in categories
    assert "emotion" in categories
    assert "project" in categories

    assert "瓦" in combined
    assert "lol" in combined
    assert "deepseek" in combined
    assert "minimax" in combined
    assert "Claude Code" in combined
    assert "Hermes" in combined
    assert "Train" in combined


def test_diary_apply_prefetch_answers_core_diary_questions(provider, realistic_diary_dir):
    scan = _scan(provider, realistic_diary_dir)
    apply_result = json.loads(provider.handle_tool_call("memory", {
        "action": "train_apply",
        "run_id": scan["run_id"],
    }))
    assert apply_result["success"] is True
    assert apply_result["applied"] > 0

    doing = provider.prefetch("根据我的日记，我最近在做什么？", session_id="diary-quality")
    playing = provider.prefetch("根据我的日记，我最近在玩什么？", session_id="diary-quality")
    tools = provider.prefetch("根据我的日记，我最近有什么模型或工具偏好？", session_id="diary-quality")
    emotion = provider.prefetch("我最近情绪怎么样？", session_id="diary-quality")

    assert "Hermes" in doing or "Train" in doing or "harness" in doing
    assert "瓦" in playing or "lol" in playing
    assert "deepseek" in tools or "minimax" in tools or "Claude Code" in tools
    assert "焦虑" in emotion or "疲惫" in emotion or "累" in emotion


def test_diary_apply_does_not_create_duplicate_people(provider, realistic_diary_dir):
    scan = _scan(provider, realistic_diary_dir)
    apply_result = json.loads(provider.handle_tool_call("memory", {
        "action": "train_apply",
        "run_id": scan["run_id"],
    }))
    assert apply_result["success"] is True

    rows = provider._conn.execute(
        "SELECT display_name, COUNT(*) AS cnt FROM persons "
        "WHERE is_primary = 0 GROUP BY display_name HAVING cnt > 1"
    ).fetchall()
    assert rows == []


def test_diary_apply_dedupes_repeated_named_relation_person(provider, tmp_path):
    (tmp_path / "2026-05-01.md").write_text(
        "# 2026-05-01\n段勇是我的 leader，工作在搜狐。",
        encoding="utf-8",
    )
    (tmp_path / "2026-05-02.md").write_text(
        "# 2026-05-02\n段勇是我的 leader，今天讨论 Hermes Train。",
        encoding="utf-8",
    )

    scan = _scan(provider, tmp_path)
    apply_result = json.loads(provider.handle_tool_call("memory", {
        "action": "train_apply",
        "run_id": scan["run_id"],
    }))
    assert apply_result["success"] is True

    count = provider._conn.execute(
        "SELECT COUNT(*) AS cnt FROM persons WHERE display_name = '段勇'"
    ).fetchone()["cnt"]
    assert count == 1
