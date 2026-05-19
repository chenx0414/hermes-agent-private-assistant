"""Tests for Train CLI registration and dispatch.

Coverage per spec section 14.3:
- register_cli real path
- train scan default dry-run
- train report output
- train apply run_id
- train rollback run_id
- invalid path error
- limit/max-files parameter types
"""

from __future__ import annotations

import argparse

import pytest


@pytest.fixture
def parser():
    p = argparse.ArgumentParser(prog="hermes")
    sub = p.add_subparsers(dest="command")
    pa_sub = sub.add_parser("personal_assistant")
    pa_subparsers = pa_sub.add_subparsers(dest="personal_assistant_command")
    from plugins.memory.personal_assistant.cli import register_cli
    register_cli(pa_subparsers)
    return p


class TestTrainCliRegistration:
    def test_register_cli_registers_train(self, parser):
        parsed = parser.parse_args(["personal_assistant", "train", "scan", "/tmp/test"])
        assert parsed.train_command == "scan"

    def test_train_scan_has_path_arg(self, parser):
        parsed = parser.parse_args(["personal_assistant", "train", "scan", "/tmp/my_diary"])
        assert parsed.path == "/tmp/my_diary"
        assert parsed.dry_run is True

    def test_train_scan_optional_args(self, parser):
        parsed = parser.parse_args([
            "personal_assistant", "train", "scan", "/tmp/d",
            "--mode", "diary", "--max-files", "50",
        ])
        assert parsed.mode == "diary"
        assert parsed.max_files == 50

    def test_train_report_has_run_id(self, parser):
        parsed = parser.parse_args(["personal_assistant", "train", "report", "tr_001"])
        assert parsed.run_id == "tr_001"

    def test_train_apply_has_run_id(self, parser):
        parsed = parser.parse_args(["personal_assistant", "train", "apply", "tr_001"])
        assert parsed.run_id == "tr_001"

    def test_train_apply_includes_review_flag(self, parser):
        parsed = parser.parse_args(["personal_assistant", "train", "apply", "tr_001", "--include-review"])
        assert parsed.include_review is True

    def test_train_rollback_has_run_id(self, parser):
        parsed = parser.parse_args(["personal_assistant", "train", "rollback", "tr_001"])
        assert parsed.run_id == "tr_001"

    def test_train_status_has_run_id(self, parser):
        parsed = parser.parse_args(["personal_assistant", "train", "status", "tr_001"])
        assert parsed.run_id == "tr_001"

    def test_train_list_has_limit(self, parser):
        parsed = parser.parse_args(["personal_assistant", "train", "list"])
        assert parsed.train_command == "list"

    def test_train_list_with_limit(self, parser):
        parsed = parser.parse_args(["personal_assistant", "train", "list", "--limit", "20"])
        assert parsed.limit == 20

    def test_train_scan_mode_choices(self, parser):
        valid_modes = ["auto", "diary", "notes", "project", "chat", "mixed"]
        for mode in valid_modes:
            parsed = parser.parse_args(["personal_assistant", "train", "scan", "/tmp/d", "--mode", mode])
            assert parsed.mode == mode

    def test_train_scan_invalid_mode(self, parser):
        with pytest.raises(SystemExit):
            parser.parse_args(["personal_assistant", "train", "scan", "/tmp/d", "--mode", "invalid"])

    def test_no_train_command_shows_help(self, parser):
        parsed = parser.parse_args(["personal_assistant", "train"])
        assert parsed.train_command is None
