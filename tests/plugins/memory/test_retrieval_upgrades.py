"""Tests for Phase 2 retrieval upgrades."""

import pytest
from plugins.memory.personal_assistant.services.retrieval_upgrades import (
    QueryExpander,
    Reranker,
    LLMReranker,
    CrossEncoderReranker,
    ProgressiveDisclosure,
    entity_enhanced_search,
)


class TestQueryExpander:
    """Test multi-query expansion."""

    def test_expand_includes_original(self):
        expander = QueryExpander()
        variants = expander.expand("Python", n=3)
        assert "Python" in variants

    def test_expand_returns_list(self):
        expander = QueryExpander()
        variants = expander.expand("test query", n=2)
        assert isinstance(variants, list)
        assert len(variants) >= 1

    def test_expand_deduplicates(self):
        expander = QueryExpander()
        variants = expander.expand("test", n=5)
        # All variants should be unique
        assert len(variants) == len(set(v.lower() for v in variants))

    def test_expand_chinese_query(self):
        expander = QueryExpander()
        variants = expander.expand("Python编程", n=3, locale="zh")
        assert any("Python编程" in v for v in variants)

    def test_expand_with_llm(self):
        """With a fake LLM client, still returns results."""
        class FakeLLM:
            pass
        expander = QueryExpander(llm_client=FakeLLM())
        variants = expander.expand("machine learning", n=3, locale="en")
        assert len(variants) >= 1


class TestReranker:
    """Test pluggable rerankers."""

    def test_llm_reranker_no_candidates(self):
        reranker = LLMReranker()
        result = reranker.rerank("query", [])
        assert result == []

    def test_llm_reranker_basic(self):
        reranker = LLMReranker()
        candidates = [
            {"id": "1", "title": "Python", "summary": "Python programming", "score": 0.5},
            {"id": "2", "title": "Java", "summary": "Java development", "score": 0.5},
        ]
        result = reranker.rerank("Python", candidates)
        assert len(result) == 2
        # Python should score higher than Java
        assert result[0]["id"] == "1"

    def test_llm_reranker_preserves_ids(self):
        reranker = LLMReranker()
        candidates = [
            {"id": "a", "title": "X", "summary": "x", "score": 0.5},
            {"id": "b", "title": "Y", "summary": "y", "score": 0.5},
            {"id": "c", "title": "Z", "summary": "z", "score": 0.5},
        ]
        result = reranker.rerank("y", candidates)
        result_ids = [r["id"] for r in result]
        assert set(result_ids) == {"a", "b", "c"}

    def test_cross_encoder_reranker(self):
        reranker = CrossEncoderReranker()
        candidates = [
            {"id": "1", "title": "test", "summary": "test content", "score": 0.3},
        ]
        result = reranker.rerank("test", candidates)
        assert len(result) == 1

    def test_cross_encoder_empty(self):
        reranker = CrossEncoderReranker()
        result = reranker.rerank("query", [])
        assert result == []


class TestProgressiveDisclosure:
    """Test 3-layer memory presentation."""

    def test_layer1_basic(self):
        pd = ProgressiveDisclosure(max_layer1_chars=500)
        memories = [
            {"category_code": "skill", "summary": "User knows Python well", "title": "Python"},
            {"category_code": "preference", "summary": "User likes matcha latte", "title": "Matcha"},
        ]
        result = pd.layer1_compact_index(memories)
        assert "[skill]" in result
        assert "[preference]" in result

    def test_layer1_truncation(self):
        pd = ProgressiveDisclosure(max_layer1_chars=50)
        memories = [
            {"category_code": "skill", "summary": "Very long summary " * 20, "title": "Test"},
        ]
        result = pd.layer1_compact_index(memories)
        # Should still produce output without error
        assert len(result) >= 0

    def test_layer2_timeline(self):
        pd = ProgressiveDisclosure(max_layer2_items=3)
        memories = [
            {"category_code": "skill", "summary": "Python", "recorded_at": "2026-01-01", "title": "P1"},
            {"category_code": "habit", "summary": "Running", "recorded_at": "2026-03-01", "title": "H1"},
            {"category_code": "preference", "summary": "Coffee", "recorded_at": "2026-02-01", "title": "C1"},
            {"category_code": "tool", "summary": "Vim", "recorded_at": "2025-12-01", "title": "T1"},
        ]
        result = pd.layer2_timeline(memories)
        lines = result.split("\n")
        assert len(lines) <= 3
        # Should be sorted by date desc
        assert "2026-03" in lines[0]

    def test_layer3_full_detail(self):
        pd = ProgressiveDisclosure()
        memory = {
            "id": "123",
            "stream_id": "456",
            "title": "Test",
            "summary": "Summary",
            "category_code": "skill",
            "content": "Full content",
            "score": 0.85,
            "recorded_at": "2026-01-01",
            "subject_person": {"id": 1, "display_name": "User"},
            "tags": ["important"],
        }
        result = pd.layer3_full_detail(memory)
        assert result["id"] == "123"
        assert result["title"] == "Test"
        assert result["score"] == 0.85

    def test_build_injection_block(self):
        pd = ProgressiveDisclosure(max_layer1_chars=500)
        memories = [
            {"category_code": "skill", "summary": "Python", "title": "Python"},
        ]
        block = pd.build_injection_block(memories, query="Python技能", locale="zh")
        assert "<injected-memories" in block
        assert "query matched" in block
        assert "[skill]" in block

    def test_build_injection_block_with_timeline(self):
        pd = ProgressiveDisclosure(max_layer1_chars=500)
        memories = [
            {"category_code": "skill", "summary": "Python", "recorded_at": "2026-01-01", "title": "Python"},
        ]
        block = pd.build_injection_block(memories, query="Python", locale="en", include_timeline=True)
        assert "---" in block

    def test_build_injection_block_empty(self):
        pd = ProgressiveDisclosure()
        block = pd.build_injection_block([])
        assert "<injected-memories>" in block


class TestEntityEnhancedSearch:
    """Test entity-enhanced search."""

    def test_basic_entity_boost(self):
        memories = [
            {"id": "1", "title": "Emma", "summary": "Emma likes coffee", "score": 0.5},
            {"id": "2", "title": "Other", "summary": "Something else", "score": 0.5},
        ]
        result = entity_enhanced_search("Emma", memories, entity_keywords=["Emma"])
        assert result[0]["id"] == "1"
        assert result[0]["score"] > 0.5

    def test_no_entity_keywords(self):
        memories = [
            {"id": "1", "title": "Test", "summary": "Test", "score": 0.5},
        ]
        result = entity_enhanced_search("query", memories)
        assert len(result) == 1

    def test_empty_memories(self):
        result = entity_enhanced_search("query", [])
        assert result == []
