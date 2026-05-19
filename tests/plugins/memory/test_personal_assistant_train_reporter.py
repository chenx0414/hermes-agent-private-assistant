"""Tests for train_reporter.py - report generation for Train system."""

from __future__ import annotations

from plugins.memory.personal_assistant.train_models import TrainReport
from plugins.memory.personal_assistant.train_reporter import TrainReporter


class TestTrainReporter:
    def test_generate_empty(self):
        r = TrainReporter()
        report = r.generate("tr_001", {})
        assert report.run_id == "tr_001"

    def test_generate_with_summary(self):
        r = TrainReporter()
        report = r.generate("tr_002", {"files_scanned": 10})
        assert report.summary["files_scanned"] == 10

    def test_format_cli(self):
        r = TrainReporter()
        report = TrainReport(run_id="tr_003", summary={"files_scanned": 15}, person_decisions=[{"name": "Emma", "status": "resolved"}])
        output = r.format_cli(report)
        assert "tr_003" in output and "Emma" in output

    def test_format_cli_empty(self):
        r = TrainReporter()
        output = r.format_cli(TrainReport(run_id="tr_e", summary={}))
        assert "tr_e" in output
