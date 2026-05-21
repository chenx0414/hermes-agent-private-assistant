"""Phase 2: Retrieval Quality Upgrades.

Components:
- QueryExpander: Multi-query expansion for better recall
- Reranker: Pluggable post-search reranking
- ProgressiveDisclosure: 3-layer memory presentation
"""

from __future__ import annotations

import json
import logging
from abc import ABC, abstractmethod
from typing import Any

logger = logging.getLogger(__name__)


# ============================================================================
# 2.1 Multi-Query Expansion
# ============================================================================

class QueryExpander:
    """Expand a user query into multiple variant formulations.

    Uses lightweight LLM when available, falls back to rule-based expansion.
    Inspired by GBrain's hybrid_retriever query rewriting.
    """

    def __init__(self, llm_client: Any = None):
        self._llm_client = llm_client

    def expand(self, query: str, n: int = 3, locale: str = "zh") -> list[str]:
        """Generate n variant queries for better recall.

        Args:
            query: Original user query.
            n: Number of variants to generate.
            locale: Language hint for expansion.

        Returns:
            List of query strings including the original.
        """
        variants = [query]

        if self._llm_client is not None:
            llm_variants = self._llm_expand(query, n - 1, locale)
            variants.extend(llm_variants)
        else:
            rule_variants = self._rule_expand(query, n - 1, locale)
            variants.extend(rule_variants)

        # Deduplicate while preserving order
        seen = set()
        result = []
        for v in variants:
            v_lower = v.lower().strip()
            if v_lower not in seen:
                seen.add(v_lower)
                result.append(v)
        return result

    def _llm_expand(self, query: str, n: int, locale: str) -> list[str]:
        """Use LLM to generate query variants. Placeholder for real LLM call."""
        return self._rule_expand(query, n, locale)

    def _rule_expand(self, query: str, n: int, locale: str) -> list[str]:
        """Rule-based query expansion using keyword substitution and paraphrasing."""
        variants: list[str] = []

        # Strategy 1: Add common modifiers
        if locale == "zh":
            modifiers = ["相关", "类似", "有关"]
            for mod in modifiers[:n]:
                if mod not in query:
                    variants.append(f"{query}{mod}")
        else:
            modifiers = ["related", "similar", "about"]
            for mod in modifiers[:n]:
                if mod not in query.lower():
                    variants.append(f"{query} {mod}")

        # Strategy 2: Question reformulation
        if locale == "zh":
            if "什么" not in query and "怎么" not in query:
                variants.append(f"{query}是什么")
        else:
            if "what" not in query.lower():
                variants.append(f"what is {query}")

        # Strategy 3: Category-based expansion
        category_hints = {
            "喜欢": "偏好",
            "会": "技能",
            "经常": "习惯",
            "工作": "项目",
            "用": "工具",
        }
        for keyword, hint in category_hints.items():
            if keyword in query and hint not in query:
                variants.append(f"{query} {hint}")
                break

        return variants[:n]


# ============================================================================
# 2.3 Pluggable Reranker
# ============================================================================

class Reranker(ABC):
    """Abstract base for post-search rerankers.

    Reranks the top-N candidates from initial search for better precision.
    """

    @abstractmethod
    def rerank(
        self, query: str, candidates: list[dict[str, Any]]
    ) -> list[dict[str, Any]]:
        """Rerank candidates by relevance to query.

        Args:
            query: Original user query.
            candidates: List of memory dicts with at least 'id' and 'summary' keys.

        Returns:
            Reranked list with updated scores.
        """


class LLMReranker(Reranker):
    """Use a lightweight LLM to re-rank top results.

    Sends top-N candidates to LLM with a scoring prompt and
    returns re-ranked results.
    """

    def __init__(self, llm_client: Any = None):
        self._llm_client = llm_client

    def rerank(
        self, query: str, candidates: list[dict[str, Any]]
    ) -> list[dict[str, Any]]:
        """Rerank using LLM when available, otherwise return unchanged."""
        if not candidates:
            return candidates

        if self._llm_client is not None:
            return self._llm_rerank(query, candidates)
        return self._score_rerank(query, candidates)

    def _llm_rerank(
        self, query: str, candidates: list[dict[str, Any]]
    ) -> list[dict[str, Any]]:
        """LLM-based reranking. Placeholder for real implementation."""
        return self._score_rerank(query, candidates)

    def _score_rerank(
        self, query: str, candidates: list[dict[str, Any]]
    ) -> list[dict[str, Any]]:
        """Simple TF-like scoring based on keyword overlap."""
        query_terms = set(query.lower().split())
        for c in candidates:
            text = (c.get("summary", "") + " " + c.get("title", "")).lower()
            text_terms = set(text.split())
            overlap = len(query_terms & text_terms)
            base_score = c.get("score", 0.5)
            c["score"] = base_score + overlap * 0.1
        return sorted(candidates, key=lambda x: x.get("score", 0), reverse=True)


class CrossEncoderReranker(Reranker):
    """Use a local cross-encoder model for zero-API-cost reranking.

    Placeholder: requires sentence-transformers or similar library.
    """

    def __init__(self, model_name: str = "cross-encoder/ms-marco-MiniLM-L-6-v2"):
        self._model_name = model_name
        self._model = None  # Lazy load

    def rerank(
        self, query: str, candidates: list[dict[str, Any]]
    ) -> list[dict[str, Any]]:
        """Cross-encoder reranking. Falls back to score-based if model unavailable."""
        if not candidates:
            return candidates
        # Fallback: simple score-based reranking
        return LLMReranker()._score_rerank(query, candidates)


# ============================================================================
# 2.4 Progressive Disclosure
# ============================================================================

class ProgressiveDisclosure:
    """3-layer memory presentation inspired by claude-mem.

    Layer 1: Compact index — minimal key facts (for system prompt budget)
    Layer 2: Timeline — temporal context (when requested)
    Layer 3: Full detail — complete memory data (on demand)

    This saves approximately 10x token consumption compared to always
    injecting full memory details.
    """

    def __init__(self, max_layer1_chars: int = 800, max_layer2_items: int = 10):
        self._max_layer1_chars = max_layer1_chars
        self._max_layer2_items = max_layer2_items

    def layer1_compact_index(
        self, memories: list[dict[str, Any]], locale: str = "zh"
    ) -> str:
        """Build compact memory index for system prompt injection.

        Each memory is reduced to one line: [category] key_fact
        """
        lines: list[str] = []
        char_count = 0

        for mem in memories:
            category = mem.get("category_code", mem.get("category", "general"))
            summary = mem.get("summary", "") or mem.get("title", "")
            if not summary:
                continue

            # Truncate summary to first sentence or 80 chars
            summary = summary.split(".")[0].split("。")[0][:80]

            line = f"[{category}] {summary}"
            if char_count + len(line) > self._max_layer1_chars:
                remaining = len(memories) - len(lines)
                if remaining > 0:
                    lines.append(f"... and {remaining} more memories")
                break

            lines.append(line)
            char_count += len(line) + 1

        return "\n".join(lines)

    def layer2_timeline(
        self, memories: list[dict[str, Any]], locale: str = "zh"
    ) -> str:
        """Build timeline view with temporal context."""
        sorted_mems = sorted(
            memories,
            key=lambda m: m.get("recorded_at", ""),
            reverse=True,
        )

        lines: list[str] = []
        for mem in sorted_mems[: self._max_layer2_items]:
            recorded = mem.get("recorded_at", "")[:10]
            summary = mem.get("summary", "") or mem.get("title", "")
            category = mem.get("category_code", mem.get("category", "general"))
            lines.append(f"[{recorded}] [{category}] {summary[:120]}")

        return "\n".join(lines)

    def layer3_full_detail(self, memory: dict[str, Any]) -> dict[str, Any]:
        """Return full memory detail for on-demand viewing."""
        return {
            "id": memory.get("id", memory.get("version_id", "")),
            "stream_id": memory.get("stream_id", ""),
            "title": memory.get("title", ""),
            "summary": memory.get("summary", ""),
            "category": memory.get("category_code", memory.get("category", "")),
            "content": memory.get("content", ""),
            "score": memory.get("score", 0),
            "recorded_at": memory.get("recorded_at", ""),
            "subject_person": memory.get("subject_person", {}),
            "tags": memory.get("tags", []),
        }

    def build_injection_block(
        self,
        memories: list[dict[str, Any]],
        *,
        query: str = "",
        locale: str = "zh",
        include_timeline: bool = False,
    ) -> str:
        """Build a progressive disclosure injection block.

        Always includes Layer 1 (compact index). Optionally includes
        Layer 2 (timeline) if include_timeline=True.
        """
        parts = []

        if locale == "zh":
            header = "<injected-memories"
            if query:
                header += f' reason="query matched \'{query[:50]}\'"'
            header += ">"
            parts.append(header)
            parts.append(self.layer1_compact_index(memories, locale))

            if include_timeline and memories:
                parts.append("---")
                parts.append(self.layer2_timeline(memories, locale))

            parts.append("</injected-memories>")
        else:
            header = "<injected-memories"
            if query:
                header += f' reason="query matched \'{query[:50]}\'"'
            header += ">"
            parts.append(header)
            parts.append(self.layer1_compact_index(memories, locale))

            if include_timeline and memories:
                parts.append("---")
                parts.append(self.layer2_timeline(memories, locale))

            parts.append("</injected-memories>")

        return "\n".join(parts)


# ============================================================================
# 2.2 Entity-Enhanced Search (lightweight integration)
# ============================================================================

def entity_enhanced_search(
    query: str,
    memories: list[dict[str, Any]],
    *,
    entity_keywords: list[str] | None = None,
) -> list[dict[str, Any]]:
    """Boost memories that match entity keywords from the query.

    Simple entity-aware re-scoring that can be used as an additional
    RRF path in HybridRetriever.

    Args:
        query: Search query.
        memories: Candidate memories.
        entity_keywords: Pre-extracted entity keywords. If None, does basic extraction.

    Returns:
        Re-scored memory list.
    """
    if entity_keywords is None:
        entity_keywords = _extract_entity_keywords(query)

    if not entity_keywords:
        return memories

    for mem in memories:
        text = (mem.get("title", "") + " " + mem.get("summary", "")).lower()
        bonus = 0.0
        for kw in entity_keywords:
            if kw.lower() in text:
                bonus += 0.15
        mem["entity_score"] = round(bonus, 3)
        mem["score"] = mem.get("score", 0.5) + bonus

    return sorted(memories, key=lambda x: x.get("score", 0), reverse=True)


def _extract_entity_keywords(text: str) -> list[str]:
    """Extract potential entity keywords from text (zero-dependency)."""
    import re
    # Match capitalized words, Chinese names (2-3 chars), and tech terms
    patterns = [
        r'\b[A-Z][a-z]{2,}\b',  # Capitalized English words
        r'[一-鿿]{2,3}',  # Chinese 2-3 char sequences
        r'\b[a-z]{4,}\b',  # Longer English words (potential tech terms)
    ]
    keywords: list[str] = []
    for pattern in patterns:
        matches = re.findall(pattern, text)
        keywords.extend(matches)
    return list(dict.fromkeys(keywords))[:10]  # Deduplicate, max 10
