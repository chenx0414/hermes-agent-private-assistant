from __future__ import annotations

from pathlib import Path

import yaml

from tools.skill_manager_tool import _validate_frontmatter


REPO_ROOT = Path(__file__).resolve().parents[2]
SKILL_PATH = REPO_ROOT / "skills" / "productivity" / "personal-assistant-memory" / "SKILL.md"


def _read_skill() -> str:
    return SKILL_PATH.read_text(encoding="utf-8")


def _frontmatter(content: str) -> dict:
    _, raw, _ = content.split("---", 2)
    return yaml.safe_load(raw) or {}


def test_personal_assistant_memory_skill_has_valid_frontmatter() -> None:
    content = _read_skill()

    assert _validate_frontmatter(content) is None
    metadata = _frontmatter(content)
    assert metadata["name"] == "personal-assistant-memory"
    assert "personal_assistant" in metadata["description"]
    assert "web search" in metadata["description"]


def test_personal_assistant_memory_skill_prioritizes_private_memory_before_web() -> None:
    content = _read_skill()

    assert "web search only for public/current external facts" in content
    assert "Do not web search first" in content
    assert '{"action": "search", "query": "段勇是谁"' in content
    assert '"scope": "all"' in content


def test_personal_assistant_memory_skill_documents_person_onboarding() -> None:
    content = _read_skill()

    assert '"action": "person_add"' in content
    assert 'hermes personal_assistant person add --name "段勇"' in content
    assert "If the relationship is unknown" in content
    assert "这个人和你是什么关系" in content


def test_personal_assistant_memory_skill_blocks_bad_writes() -> None:
    content = _read_skill()

    assert "assistant reasoning, thinking, plans, or guesses" in content
    assert "under Owner" in content
    assert "do not save or inject personal memories" in content
    assert '"person_name": "段勇"' in content
    assert '"relation": "leader"' in content
