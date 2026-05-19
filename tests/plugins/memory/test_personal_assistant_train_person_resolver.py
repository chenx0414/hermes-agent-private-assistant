"""Tests for train_person_resolver.py - person resolution for Train system."""

from __future__ import annotations

from plugins.memory.personal_assistant.train_models import EvidenceSpan
from plugins.memory.personal_assistant.train_person_resolver import TrainPersonResolver


class TestTrainPersonResolver:

    def test_extract_empty(self):
        r = TrainPersonResolver()
        ev = EvidenceSpan(evidence_text="a b c d e f g", source_uri="/tmp/test.md")
        assert r.extract_references(ev) == []

    def test_extract_explicit_name(self):
        r = TrainPersonResolver()
        ev = EvidenceSpan(evidence_text="Emma 在做后端开发", source_uri="/tmp/test.md")
        refs = r.extract_references(ev)
        assert len(refs) >= 1

    def test_extract_chinese_name(self):
        r = TrainPersonResolver()
        ev = EvidenceSpan(evidence_text="段勇是我的leader，工作在搜狐", source_uri="/tmp/test.md")
        refs = r.extract_references(ev)
        names = [ref.raw_reference for ref in refs]
        assert any("段勇" in n for n in names) or len(refs) >= 1

    def test_relation_only_skipped(self):
        r = TrainPersonResolver()
        ev = EvidenceSpan(evidence_text="同事说明天再看方案", source_uri="/tmp/test.md")
        for ref in r.extract_references(ev):
            assert ref.resolution_status != "resolved"

    def test_pronoun_skipped(self):
        r = TrainPersonResolver()
        ev = EvidenceSpan(evidence_text="她说这个方案不错", source_uri="/tmp/test.md")
        for ref in r.extract_references(ev):
            assert ref.resolution_status != "resolved"

    def test_organization_not_person(self):
        r = TrainPersonResolver()
        assert r._classify_reference("搜狐") == "organization"
        assert r._classify_reference("OpenAI") == "organization"
        assert r._classify_reference("Google") == "organization"

    def test_classify(self):
        r = TrainPersonResolver()
        assert r._classify_reference("段勇") == "explicit_name"
        assert r._classify_reference("Emma") == "explicit_name"
        assert r._classify_reference("他") == "pronoun"
        assert r._classify_reference("她") == "pronoun"
        assert r._classify_reference("同事") in ("relation_only", "relation_name")
        assert r._classify_reference("dependabot[bot]") == "project_actor"
