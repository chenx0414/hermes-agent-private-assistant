"""Tests for train_models.py - immutable data objects for Train system."""

from __future__ import annotations

from plugins.memory.personal_assistant.train_models import (
    DEFAULT_EXCLUDE_PATTERNS,
    EvidenceSpan,
    MemoryCandidate,
    MemoryWritePlan,
    PersonCandidate,
    PersonResolution,
    TrainConfig,
    TrainReport,
    TrainRun,
    TrainSource,
)


class TestTrainRun:
    """TrainRun immutable dataclass tests."""

    def test_create_with_minimal_fields(self):
        run = TrainRun(run_id="tr_001", owner_user_id=1, source_path="/tmp/test", source_type="diary")
        assert run.run_id == "tr_001"
        assert run.owner_user_id == 1
        assert run.status == "draft"
        assert run.dry_run is True

    def test_create_with_all_fields(self):
        now = "2026-05-19T10:00:00"
        run = TrainRun(
            run_id="tr_002",
            owner_user_id=1,
            source_path="/tmp/test",
            source_type="project",
            status="applied",
            dry_run=False,
            config_json={"mode": "project", "git": True},
            summary_json={"files_scanned": 10},
            created_at=now,
            started_at=now,
            finished_at=now,
        )
        assert run.run_id == "tr_002"
        assert run.status == "applied"
        assert run.dry_run is False

    def test_status_valid_values(self):
        for status in ("draft", "scanning", "planned", "partially_applied", "applied", "failed", "rolled_back", "cancelled"):
            run = TrainRun(run_id="tr_003", owner_user_id=1, source_path="/tmp", source_type="diary", status=status)
            assert run.status == status

    def test_frozen_immutable(self):
        run = TrainRun(run_id="tr_004", owner_user_id=1, source_path="/tmp", source_type="diary")
        import pytest
        with pytest.raises(AttributeError):
            run.run_id = "changed"  # type: ignore[misc]


class TestTrainConfig:
    """TrainConfig dataclass tests."""

    def test_default_values(self):
        config = TrainConfig(path="/tmp/test")
        assert config.mode == "auto"
        assert config.dry_run is True
        assert config.apply is False
        assert config.include == ()
        assert config.exclude == ()

    def test_custom_values(self):
        config = TrainConfig(
            path="/tmp/test",
            mode="diary",
            since="2025-01-01",
            until="2026-01-01",
            max_files=100,
            max_bytes=1024 * 1024,
            dry_run=False,
            apply=True,
        )
        assert config.mode == "diary"
        assert config.since == "2025-01-01"
        assert config.max_files == 100

    def test_valid_modes(self):
        for mode in ("auto", "diary", "notes", "project", "chat", "mixed"):
            config = TrainConfig(path="/tmp/test", mode=mode)
            assert config.mode == mode


class TestTrainSource:
    """TrainSource dataclass tests."""

    def test_create_source(self):
        source = TrainSource(
            source_uri="/tmp/test/2025-01-01.md",
            source_kind="file",
            parser_type="markdown_diary",
        )
        assert source.source_uri.endswith("2025-01-01.md")
        assert source.source_kind == "file"
        assert source.parser_type == "markdown_diary"

    def test_with_metadata(self):
        source = TrainSource(
            source_uri="/tmp/test/entry.json",
            source_kind="json_record",
            parser_type="json_record",
            source_hash="abc123",
            source_mtime="2026-01-01T00:00:00",
            source_time="2026-01-01T00:00:00",
            metadata_json={"author": "owner"},
        )
        assert source.source_hash == "abc123"
        assert source.metadata_json["author"] == "owner"


class TestEvidenceSpan:
    """EvidenceSpan dataclass tests."""

    def test_create_evidence(self):
        evidence = EvidenceSpan(
            evidence_text="我喜欢吃日料",
            source_uri="/tmp/test/2025-08-01.md",
            occurred_at="2025-08-01",
        )
        assert evidence.evidence_text == "我喜欢吃日料"
        assert evidence.occurred_at == "2025-08-01"
        assert evidence.sensitivity == "normal"

    def test_with_locator(self):
        evidence = EvidenceSpan(
            evidence_text="我今天心情很好",
            source_uri="/tmp/test/2026-01-10.md",
            occurred_at="2026-01-10",
            locator_json={"path": "/tmp/test/2026-01-10.md", "line_start": 5, "line_end": 5},
        )
        assert evidence.locator_json["line_start"] == 5

    def test_different_sensitivity(self):
        for level in ("normal", "personal", "sensitive", "secret"):
            evidence = EvidenceSpan(
                evidence_text="test", source_uri="/tmp/test.md", occurred_at="2026-01-01",
                sensitivity=level,
            )
            assert evidence.sensitivity == level


class TestPersonCandidate:
    """PersonCandidate dataclass tests."""

    def test_create_person_candidate(self):
        cand = PersonCandidate(raw_reference="Emma", normalized_reference="emma")
        assert cand.raw_reference == "Emma"
        assert cand.normalized_reference == "emma"
        assert cand.candidate_type == "explicit_name"
        assert cand.resolution_status == "resolved"
        assert cand.confidence == 0.0

    def test_with_all_fields(self):
        cand = PersonCandidate(
            raw_reference="老段",
            normalized_reference="老段",
            relation_hint="leader",
            name_hint="段勇",
            candidate_type="alias",
            resolution_status="new_candidate",
            resolved_person_id=5,
            confidence=0.9,
            decision_reason="High confidence alias match",
            candidates_json=[{"person_id": 5, "name": "段勇", "confidence": 0.9}],
        )
        assert cand.relation_hint == "leader"
        assert cand.resolution_status == "new_candidate"
        assert cand.confidence == 0.9

    def test_candidate_types(self):
        for ct in ("explicit_name", "relation_name", "relation_only", "pronoun", "alias", "project_actor", "organization", "unknown"):
            cand = PersonCandidate(raw_reference="test", normalized_reference="test", candidate_type=ct)
            assert cand.candidate_type == ct

    def test_resolution_statuses(self):
        for rs in ("resolved", "new_candidate", "ambiguous", "insufficient", "skipped"):
            cand = PersonCandidate(raw_reference="test", normalized_reference="test", resolution_status=rs)
            assert cand.resolution_status == rs


class TestPersonResolution:
    """PersonResolution dataclass tests."""

    def test_create_resolution(self):
        resolution = PersonResolution(
            person_candidate=PersonCandidate(raw_reference="Emma", normalized_reference="emma"),
            resolution_status="resolved",
            resolved_person_id=1,
            confidence=0.95,
        )
        assert resolution.resolution_status == "resolved"
        assert resolution.resolved_person_id == 1
        assert resolution.confidence == 0.95

    def test_resolution_embeds_candidate(self):
        cand = PersonCandidate(
            raw_reference="Emma Chen", normalized_reference="emma chen",
            name_hint="Emma Chen", relation_hint="colleague",
        )
        resolution = PersonResolution(
            person_candidate=cand,
            resolution_status="new_candidate",
            confidence=0.7,
        )
        assert resolution.person_candidate.name_hint == "Emma Chen"
        assert resolution.resolution_status == "new_candidate"


class TestMemoryCandidate:
    """MemoryCandidate dataclass tests."""

    def test_create_memory_candidate(self):
        cand = MemoryCandidate(
            category_code="personal_basic",
            content_json={"zh": "我喜欢吃日料"},
            write_action="create_stream",
            evidence_text="我喜欢吃日料",
            source_uri="/tmp/test.md",
        )
        assert cand.category_code == "personal_basic"
        assert cand.write_action == "create_stream"
        assert cand.temporal_status == "current_candidate"
        assert cand.confidence == 0.0
        assert cand.decision_status == "planned"

    def test_with_subject_info(self):
        cand = MemoryCandidate(
            category_code="project_convention",
            content_json={"zh": "跑测试使用 scripts/run_tests.sh"},
            write_action="update_current",
            evidence_text="ALWAYS use scripts/run_tests.sh",
            source_uri="/tmp/hermes/CLAUDE.md",
            subject_kind="project",
            subject_key="hermes-agent",
        )
        assert cand.subject_kind == "project"
        assert cand.subject_key == "hermes-agent"

    def test_with_person_info(self):
        cand = MemoryCandidate(
            category_code="relationship",
            content_json={"zh": "段勇是用户的leader"},
            write_action="create_stream",
            evidence_text="段勇是我的leader",
            source_uri="/tmp/test.md",
            subject_person_id=1,
            related_person_id=2,
        )
        assert cand.subject_person_id == 1
        assert cand.related_person_id == 2

    def test_temporal_status_values(self):
        for ts in ("current_candidate", "historical", "stale_candidate", "superseded", "one_time_event", "uncertain"):
            cand = MemoryCandidate(
                category_code="personal_basic",
                content_json={"zh": "test"},
                write_action="create_stream",
                evidence_text="test",
                source_uri="/tmp/test.md",
                temporal_status=ts,
            )
            assert cand.temporal_status == ts

    def test_write_action_values(self):
        for wa in ("create_stream", "update_current", "add_historical_version", "backfill_relationship",
                    "create_person", "create_subject", "skip_duplicate", "skip_low_confidence",
                    "needs_review", "reject_sensitive", "reject_thinking"):
            cand = MemoryCandidate(
                category_code="personal_basic",
                content_json={"zh": "test"},
                write_action=wa,
                evidence_text="test",
                source_uri="/tmp/test.md",
            )
            assert cand.write_action == wa


class TestMemoryWritePlan:
    """MemoryWritePlan dataclass tests."""

    def test_create_plan(self):
        plan = MemoryWritePlan(candidates=[], safe_to_apply=[], needs_review=[], skipped=[], conflicts=[])
        assert plan.candidates == []
        assert plan.safe_to_apply == []
        assert len(plan.skipped) == 0

    def test_with_candidates(self):
        cand = MemoryCandidate(
            category_code="personal_basic",
            content_json={"zh": "test"},
            write_action="create_stream",
            evidence_text="test",
            source_uri="/tmp/test.md",
        )
        plan = MemoryWritePlan(
            candidates=[cand],
            safe_to_apply=[cand],
            needs_review=[],
            skipped=[],
            conflicts=[],
        )
        assert len(plan.candidates) == 1
        assert len(plan.safe_to_apply) == 1


class TestTrainReport:
    """TrainReport dataclass tests."""

    def test_create_report(self):
        report = TrainReport(
            run_id="tr_001",
            summary={"files_scanned": 10, "candidate_memories": 5},
        )
        assert report.run_id == "tr_001"
        assert report.summary["files_scanned"] == 10
        assert report.person_decisions == []
        assert report.subject_decisions == []


class TestDefaultExcludePatterns:
    """DEFAULT_EXCLUDE_PATTERNS validation tests."""

    def test_contains_expected_patterns(self):
        assert ".git/objects" in DEFAULT_EXCLUDE_PATTERNS
        assert "node_modules" in DEFAULT_EXCLUDE_PATTERNS
        assert "venv" in DEFAULT_EXCLUDE_PATTERNS
        assert "__pycache__" in DEFAULT_EXCLUDE_PATTERNS
        assert "*.png" in DEFAULT_EXCLUDE_PATTERNS
        assert "*.db" in DEFAULT_EXCLUDE_PATTERNS
        assert "*.env" in DEFAULT_EXCLUDE_PATTERNS

    def test_no_duplicates(self):
        assert len(DEFAULT_EXCLUDE_PATTERNS) == len(set(DEFAULT_EXCLUDE_PATTERNS))
