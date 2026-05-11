"""Tests for general memory learning extraction.

Per spec: docx/spec/通用记忆系统定位升级_spec.md section Phase 5
"""

import pytest

from plugins.memory.personal_assistant.learning_general import (
    extract_general_facts,
    is_rejected_content,
    _extract_tool_name,
    _extract_path_key,
)


class TestGeneralLearningExtraction:
    """Test general memory fact extraction per Phase 5 acceptance criteria."""

    def test_extracts_project_convention(self):
        """'以后 X 都用 Y' should extract project_convention."""
        facts = extract_general_facts("以后 hermes-agent 提交前都用 scripts/run_tests.sh。")

        assert len(facts) >= 1
        project_facts = [f for f in facts if f.category_code == "project_convention"]
        assert len(project_facts) >= 1
        assert project_facts[0].subject_type == "project"
        assert project_facts[0].subject_key == "hermes-agent"
        assert project_facts[0].trust_score > 0.7

    def test_extracts_workflow_preference(self):
        """'我习惯先 X 再 Y' should extract workflow_preference."""
        facts = extract_general_facts("我习惯先写 spec，再 TDD，再提交。")

        assert len(facts) >= 1
        workflow_facts = [f for f in facts if f.category_code == "workflow_preference"]
        assert len(workflow_facts) >= 1
        assert workflow_facts[0].subject_type == "workflow"
        assert workflow_facts[0].trust_score > 0.7

    def test_extracts_environment_config(self):
        """Database path should extract environment_config."""
        facts = extract_general_facts("私人助理数据库路径为 /Users/xzc/.hermes/plugins/personal_assistant/profile.db。")

        assert len(facts) >= 1
        env_facts = [f for f in facts if f.category_code == "environment_config"]
        assert len(env_facts) >= 1
        assert env_facts[0].subject_type == "environment"
        assert env_facts[0].trust_score > 0.8

    def test_extracts_workflow_preference_review(self):
        """'review 代码时先列 findings' should extract workflow_preference."""
        facts = extract_general_facts("review 代码时先列 findings。")

        assert len(facts) >= 1
        workflow_facts = [f for f in facts if f.category_code == "workflow_preference"]
        assert len(workflow_facts) >= 1


class TestRejectionPatterns:
    """Test that non-durable memories are rejected per Phase 5 spec."""

    def test_rejects_trial_error(self):
        """'试一下' should be rejected as trial/error."""
        assert is_rejected_content("我现在先试一下。") is True
        assert is_rejected_content("try it first") is True
        assert is_rejected_content("试试看") is True

    def test_rejects_guessing(self):
        """Guessing language should be rejected."""
        assert is_rejected_content("可能是因为某个参数。") is True
        assert is_rejected_content("maybe it's because") is True

    def test_rejects_assistant_thinking(self):
        """Assistant thinking content should be rejected."""
        assert is_rejected_content("你的 thinking 里提到了这个。") is True
        assert is_rejected_content("from thinking") is True

    def test_rejects_tool_logs(self):
        """Tool logs and code blocks should be rejected."""
        assert is_rejected_content("下面是测试日志：...") is True
        assert is_rejected_content("test output:") is True
        assert is_rejected_content("```bash\nls\n```") is True

    def test_accepts_durable_statements(self):
        """Durable statements should NOT be rejected."""
        assert is_rejected_content("以后都用 pnpm test") is False
        assert is_rejected_content("我习惯先写 spec 再写代码") is False
        assert is_rejected_content("数据库路径是 /path/to/db") is False


class TestHelperFunctions:
    """Test helper functions for extraction."""

    def test_extract_tool_name(self):
        """Tool names should be extracted from commands."""
        assert "pnpm" in _extract_tool_name("pnpm test")
        assert ".sh" in _extract_tool_name("scripts/run_tests.sh") or "run_tests" in _extract_tool_name("scripts/run_tests.sh")

    def test_extract_path_key(self):
        """Path keys should be extracted from paths."""
        key = _extract_path_key("/Users/xzc/.hermes/plugins/profile.db")
        assert "profile" in key.lower() or "hermes" in key.lower()
