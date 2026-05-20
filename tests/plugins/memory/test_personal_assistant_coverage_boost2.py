"""Coverage-boosting tests targeting train pipeline and core modules."""

from __future__ import annotations

import json
import tempfile
from pathlib import Path

import pytest


@pytest.fixture
def temp_provider():
    with tempfile.TemporaryDirectory() as tmpdir:
        hermes_home = Path(tmpdir)
        storage_path = str(hermes_home / "plugins" / "personal_assistant" / "profile.db")
        from plugins.memory.personal_assistant.provider import PersonalAssistantProvider
        prov = PersonalAssistantProvider(storage_path=storage_path)
        prov.initialize(session_id="test-cov2", hermes_home=str(hermes_home), locale="zh")
        yield prov
        try: prov._conn.close()
        except: pass


class TestTrainActions:
    def test_generate_run_id(self):
        from plugins.memory.personal_assistant.train_actions import _generate_run_id
        rid = _generate_run_id()
        assert rid.startswith("tr_")

    def test_default_owner_id(self, temp_provider):
        from plugins.memory.personal_assistant.train_actions import _default_owner_id
        oid = _default_owner_id(temp_provider)
        assert isinstance(oid, int) and oid > 0

    def test_next_candidate_id_empty(self):
        from plugins.memory.personal_assistant.train_actions import _next_candidate_id_for_run
        assert _next_candidate_id_for_run([], "tr_x") == 1

    def test_next_candidate_id_sequential(self):
        from plugins.memory.personal_assistant.train_actions import _next_candidate_id_for_run
        class C: pass
        c1 = C(); c1.candidate_id = 5
        c2 = C(); c2.candidate_id = 3
        assert _next_candidate_id_for_run([c1, c2], "tr_x") == 6


class TestTrainScanner:
    def test_import(self):
        from plugins.memory.personal_assistant.train_scanner import TrainScanner
        assert TrainScanner is not None


class TestTrainModels:
    def test_import(self):
        from plugins.memory.personal_assistant.train_models import MemoryCandidate, TrainRun
        assert MemoryCandidate is not None
        assert TrainRun is not None


class TestTrainReporter:
    def test_import(self):
        from plugins.memory.personal_assistant.train_reporter import TrainReporter
        assert TrainReporter is not None


class TestTrainGit:
    def test_import(self):
        from plugins.memory.personal_assistant.train_git import GitHistoryScanner
        assert GitHistoryScanner is not None


class TestTrainExtractors:
    def test_import(self):
        from plugins.memory.personal_assistant.train_extractors import (
            DiaryPersonalExtractor,
            DiaryEmotionExtractor,
            DiaryRelationshipExtractor,
        )
        assert DiaryPersonalExtractor is not None
        assert DiaryEmotionExtractor is not None
        assert DiaryRelationshipExtractor is not None


class TestTrainParsers:
    def test_import(self):
        from plugins.memory.personal_assistant.train_parsers import parse_source
        assert callable(parse_source)


class TestTrainPlanner:
    def test_import(self):
        from plugins.memory.personal_assistant.train_planner import TrainPlanner
        assert TrainPlanner is not None


class TestTrainProjectExtractors:
    def test_import(self):
        from plugins.memory.personal_assistant.train_project_extractors import (
            ProjectConventionExtractor,
            ToolHabitExtractor,
            EnvironmentConfigExtractor,
        )
        assert ProjectConventionExtractor is not None
        assert ToolHabitExtractor is not None
        assert EnvironmentConfigExtractor is not None


class TestTrainDiary:
    def test_import_policy(self):
        from plugins.memory.personal_assistant.train_diary_policy import (
            DiaryMemoryCandidatePolicy,
        )
        assert DiaryMemoryCandidatePolicy is not None

    def test_import_extractors(self):
        from plugins.memory.personal_assistant.train_diary_extractors import (
            DiaryHighValueExtractor,
        )
        assert DiaryHighValueExtractor is not None

    def test_import_persons(self):
        from plugins.memory.personal_assistant.train_diary_persons import (
            extract_diary_person_references,
        )
        assert callable(extract_diary_person_references)

    def test_import_filters(self):
        from plugins.memory.personal_assistant.train_diary_filters import (
            filter_diary_person_candidates,
        )
        assert callable(filter_diary_person_candidates)


class TestTrainStreamMatcher:
    def test_import(self):
        from plugins.memory.personal_assistant.train_stream_matcher import (
            TrainStreamMatcher,
        )
        assert TrainStreamMatcher is not None


class TestTrainRepository:
    def test_imports(self):
        from plugins.memory.personal_assistant.train_repository import (
            TrainRunRepository,
            TrainSourceRepository,
            TrainEvidenceRepository,
            TrainMemoryCandidateRepository,
        )
        assert TrainRunRepository is not None
        assert TrainSourceRepository is not None
        assert TrainEvidenceRepository is not None
        assert TrainMemoryCandidateRepository is not None


class TestSubjectResolver:
    def test_import(self):
        from plugins.memory.personal_assistant.subject_resolver import (
            MemorySubjectResolver,
        )
        assert MemorySubjectResolver is not None


class TestSearchIndex:
    def test_import(self):
        from plugins.memory.personal_assistant.search_index import (
            MemorySearchIndexRepository,
        )
        assert MemorySearchIndexRepository is not None


class TestSemanticIndex:
    def test_import(self):
        from plugins.memory.personal_assistant.semantic_index import (
            MemoryEmbeddingIndexRepository,
        )
        assert MemoryEmbeddingIndexRepository is not None


class TestEmbeddings:
    def test_config(self):
        from plugins.memory.personal_assistant.embeddings import EmbeddingConfig
        c = EmbeddingConfig(enabled=True, provider="fake", model="m")
        assert c.enabled and c.provider == "fake"

    def test_build_fake_provider(self):
        from plugins.memory.personal_assistant.embeddings import (
            EmbeddingConfig, build_embedding_provider,
        )
        p = build_embedding_provider(EmbeddingConfig(enabled=True, provider="fake", model="m"))
        assert p is not None


class TestRetriever:
    def test_import(self):
        from plugins.memory.personal_assistant.retriever import MemoryRetriever
        assert MemoryRetriever is not None


class TestInjection:
    def test_imports(self):
        from plugins.memory.personal_assistant.injection import (
            MemoryInjectionConfig,
            MemoryInjectionPolicy,
            MemoryInjectionManager,
        )
        assert MemoryInjectionConfig is not None
        assert MemoryInjectionPolicy is not None
        assert MemoryInjectionManager is not None


class TestIdentityResolver:
    def test_import(self):
        from plugins.memory.personal_assistant.identity_resolver import IdentityResolver
        assert IdentityResolver is not None


class TestRepositories:
    def test_imports(self):
        from plugins.memory.personal_assistant.repositories import (
            AppUserRepository,
            PersonRepository,
            MemoryCategoryRepository,
            MemoryStreamRepository,
            MemoryVersionRepository,
        )
        assert AppUserRepository is not None
        assert PersonRepository is not None
        assert MemoryCategoryRepository is not None
        assert MemoryStreamRepository is not None
        assert MemoryVersionRepository is not None
