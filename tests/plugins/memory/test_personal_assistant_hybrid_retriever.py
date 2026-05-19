"""TDD Tests for hybrid retriever with RRF fusion."""

from __future__ import annotations

import pytest


class TestReciprocalRankFusion:
    """Tests for RRF scoring function."""

    def test_fuses_two_result_sets(self):
        from plugins.memory.personal_assistant.hybrid_retriever import reciprocal_rank_fusion

        set1 = [{"id": 1, "score": 0.9}, {"id": 2, "score": 0.5}]
        set2 = [{"id": 2, "score": 0.8}, {"id": 3, "score": 0.4}]

        fused = reciprocal_rank_fusion([set1, set2])

        assert len(fused) == 3
        # Item 2 appears in both sets (rank 2 in set1, rank 1 in set2) - highest combined
        assert fused[0]["id"] == 2

    def test_single_set_returns_same_order(self):
        from plugins.memory.personal_assistant.hybrid_retriever import reciprocal_rank_fusion

        items = [{"id": "a"}, {"id": "b"}, {"id": "c"}]
        fused = reciprocal_rank_fusion([items])

        assert len(fused) == 3
        assert fused[0]["id"] == "a"

    def test_empty_sets_returns_empty(self):
        from plugins.memory.personal_assistant.hybrid_retriever import reciprocal_rank_fusion

        fused = reciprocal_rank_fusion([])
        assert fused == []

    def test_rrf_score_included(self):
        from plugins.memory.personal_assistant.hybrid_retriever import reciprocal_rank_fusion

        set1 = [{"id": 1}]
        set2 = [{"id": 1}]

        fused = reciprocal_rank_fusion([set1, set2])

        assert len(fused) == 1
        assert "_rrf_score" in fused[0]
        assert fused[0]["_rrf_score"] > 0

    def test_higher_ranks_get_higher_scores(self):
        from plugins.memory.personal_assistant.hybrid_retriever import reciprocal_rank_fusion

        # Item A ranked #1 in both paths, B ranked lower
        set1 = [{"id": "A"}, {"id": "B"}]
        set2 = [{"id": "A"}, {"id": "B"}]

        fused = reciprocal_rank_fusion([set1, set2])
        # A should have higher RRF than B since A is ranked higher in both
        scores = {item["id"]: item["_rrf_score"] for item in fused}
        assert scores["A"] > scores["B"]


class TestHybridRetriever:
    """Tests for HybridRetriever with provider integration."""

    @pytest.fixture
    def hybrid(self, temp_provider_for_hybrid):
        from plugins.memory.personal_assistant.hybrid_retriever import HybridRetriever
        return HybridRetriever(temp_provider_for_hybrid)

    def test_search_returns_results(self, hybrid):
        results = hybrid.search("test", locale="zh", limit=5)
        assert isinstance(results, list)

    def test_search_with_category_filter(self, hybrid):
        results = hybrid.search("test", locale="zh", limit=5, category_code="preference")
        assert isinstance(results, list)


@pytest.fixture
def temp_provider_for_hybrid():
    import tempfile
    from pathlib import Path
    tmpdir = tempfile.mkdtemp()
    hermes_home = Path(tmpdir)
    storage_path = str(hermes_home / "plugins" / "personal_assistant" / "profile.db")

    from plugins.memory.personal_assistant.provider import PersonalAssistantProvider
    prov = PersonalAssistantProvider(storage_path=storage_path)
    prov.initialize(session_id="test-hybrid", hermes_home=str(hermes_home), locale="zh")

    # Add some test data
    import json
    for i, (en, zh, cat) in enumerate([
        ("User likes coffee", "用户喜欢咖啡", "preference"),
        ("User works on Hermes", "用户开发Hermes", "project"),
        ("User lives in Beijing", "用户住在北京", "personal_basic"),
    ]):
        prov.handle_tool_call("memory", {
            "action": "add",
            "content_en": en,
            "content_zh": zh,
            "category_code": cat,
        })

    yield prov

    try:
        prov._conn.close()
    except Exception:
        pass
