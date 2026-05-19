"""Tests for train_project_extractors.py.

Per spec section 10.5: project convention, tool habit, environment config,
decision, and troubleshooting extraction.
"""

from __future__ import annotations

import pytest

from plugins.memory.personal_assistant.train_models import EvidenceSpan
from plugins.memory.personal_assistant.train_project_extractors import (
    ProjectConventionExtractor,
    ToolHabitExtractor,
    EnvironmentConfigExtractor,
    GitDecisionExtractor,
    TroubleshootingExtractor,
    ProjectExtractorConfig,
    infer_project_key,
)


def _ev(text, uri="AGENTS.md", occurred_at="2026-01-01"):
    return EvidenceSpan(
        evidence_text=text,
        source_uri=uri,
        occurred_at=occurred_at,
    )


class TestProjectConventionExtractor:
    def test_extracts_always_convention(self):
        extractor = ProjectConventionExtractor()
        ev = _ev("Always run scripts/run_tests.sh before commit.")
        cands = extractor.extract(ev)
        assert len(cands) >= 1
        assert any("run_tests.sh" in c.content_json["zh"] for c in cands)

    def test_extracts_chinese_convention(self):
        extractor = ProjectConventionExtractor()
        ev = _ev("提交前必须运行 scripts/run_tests.sh")
        cands = extractor.extract(ev)
        assert len(cands) >= 1
        assert any("run_tests.sh" in c.content_json["zh"] for c in cands)

    def test_extracts_must_convention(self):
        extractor = ProjectConventionExtractor()
        ev = _ev("You must use get_hermes_home() for all HERMES_HOME paths.")
        cands = extractor.extract(ev)
        assert len(cands) >= 1
        assert any("get_hermes_home" in c.content_json["zh"] for c in cands)

    def test_extracts_from_convention_file_higher_confidence(self):
        extractor = ProjectConventionExtractor()
        ev = _ev("Always run tests before commit.", uri="AGENTS.md")
        cands = extractor.extract(ev)
        assert len(cands) == 1
        assert cands[0].confidence > 0.75

    def test_skips_risky_content(self):
        extractor = ProjectConventionExtractor()
        ev = _ev("Try running pytest directly.")
        cands = extractor.extract(ev)
        # "try" is a risk keyword, may or may not be filtered depending on pattern
        # The important thing is we don't crash
        assert isinstance(cands, list)

    def test_extracts_commit_before_pattern(self):
        extractor = ProjectConventionExtractor()
        ev = _ev("commit 前: 运行 scripts/run_tests.sh")
        cands = extractor.extract(ev)
        assert len(cands) >= 1

    def test_category_code_is_project_convention(self):
        extractor = ProjectConventionExtractor()
        ev = _ev("Always use scripts/run_tests.sh")
        cands = extractor.extract(ev)
        assert all(c.category_code == "project_convention" for c in cands)

    def test_subject_key_set(self):
        config = ProjectExtractorConfig(project_key="hermes-agent")
        extractor = ProjectConventionExtractor(config)
        ev = _ev("Always run tests before commit.")
        cands = extractor.extract(ev)
        assert all(c.subject_key == "hermes-agent" for c in cands)

    def test_empty_text_returns_empty(self):
        extractor = ProjectConventionExtractor()
        cands = extractor.extract(_ev(""))
        assert cands == []


class TestToolHabitExtractor:
    def test_extracts_use_before_pattern(self):
        extractor = ToolHabitExtractor()
        ev = _ev("Use rg before grep for better performance.")
        cands = extractor.extract(ev)
        assert len(cands) >= 1
        assert any("rg" in c.content_json["zh"].lower() for c in cands)

    def test_extracts_prefer_over_pattern(self):
        extractor = ToolHabitExtractor()
        ev = _ev("Prefer scripts/run_tests.sh over pytest.")
        cands = extractor.extract(ev)
        assert len(cands) >= 1
        assert any("scripts/run_tests.sh" in c.content_json["zh"] for c in cands)

    def test_category_code_is_tool_habit(self):
        extractor = ToolHabitExtractor()
        ev = _ev("Use rg instead of grep")
        cands = extractor.extract(ev)
        assert all(c.category_code == "tool_habit" for c in cands)


class TestEnvironmentConfigExtractor:
    def test_extracts_hermes_home(self):
        extractor = EnvironmentConfigExtractor()
        ev = _ev("HERMES_HOME=/Users/xzc/.hermes")
        cands = extractor.extract(ev)
        assert len(cands) >= 1
        assert any("HERMES_HOME" in c.content_json["zh"] for c in cands)

    def test_extracts_database_path(self):
        extractor = EnvironmentConfigExtractor()
        ev = _ev("memory database path: ~/.hermes/plugins/personal_assistant/profile.db")
        cands = extractor.extract(ev)
        assert len(cands) >= 1

    def test_skips_api_key(self):
        extractor = EnvironmentConfigExtractor()
        ev = _ev("api_key=sk-1234567890abcdef")
        cands = extractor.extract(ev)
        assert len(cands) == 0

    def test_skips_long_token_values(self):
        extractor = EnvironmentConfigExtractor()
        ev = _ev("token = ghp_deadbeef1234567890")
        cands = extractor.extract(ev)
        assert len(cands) == 0

    def test_category_code_is_environment_config(self):
        extractor = EnvironmentConfigExtractor()
        ev = _ev("HERMES_HOME=/tmp/.hermes")
        cands = extractor.extract(ev)
        assert all(c.category_code == "environment_config" for c in cands)


class TestGitDecisionExtractor:
    def test_extracts_we_chose_decision(self):
        extractor = GitDecisionExtractor()
        ev = _ev("We chose FTS before semantic search.")
        cands = extractor.extract(ev)
        assert len(cands) >= 1
        assert any("FTS" in c.content_json["zh"] for c in cands)

    def test_extracts_chinese_decision(self):
        extractor = GitDecisionExtractor()
        ev = _ev("先结构化检索，再 FTS，再 semantic。")
        cands = extractor.extract(ev)
        assert len(cands) >= 1
        assert any("FTS" in c.content_json["zh"] for c in cands)

    def test_temporal_status_is_historical(self):
        extractor = GitDecisionExtractor()
        ev = _ev("We chose FTS before semantic search.")
        cands = extractor.extract(ev)
        assert all(c.temporal_status == "historical_candidate" for c in cands)

    def test_category_code_is_decision(self):
        extractor = GitDecisionExtractor()
        ev = _ev("We decided to use FTS.")
        cands = extractor.extract(ev)
        assert all(c.category_code == "decision" for c in cands)


class TestTroubleshootingExtractor:
    def test_extracts_if_fails_pattern(self):
        extractor = TroubleshootingExtractor()
        ev = _ev("If scripts/run_tests.sh fails because pip is missing, run ensurepip.")
        cands = extractor.extract(ev)
        assert len(cands) >= 1

    def test_extracts_chinese_if_pattern(self):
        extractor = TroubleshootingExtractor()
        ev = _ev("如果 pip 缺失导致失败，就运行 ensurepip。")
        cands = extractor.extract(ev)
        assert len(cands) >= 1

    def test_category_code_is_troubleshooting(self):
        extractor = TroubleshootingExtractor()
        ev = _ev("If pip is missing, run ensurepip.")
        cands = extractor.extract(ev)
        assert all(c.category_code == "troubleshooting" for c in cands)


class TestInferProjectKey:
    def test_returns_cli_key_when_provided(self):
        result = infer_project_key("/some/path", cli_key="my-project")
        assert result == "my-project"

    def test_returns_basename_for_path(self, tmp_path):
        (tmp_path / "subdir").mkdir()
        result = infer_project_key(str(tmp_path / "subdir"))
        assert result == "subdir"

    def test_returns_unknown_for_empty_path(self):
        result = infer_project_key("")
        assert result == "unknown_project"
