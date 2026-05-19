"""Hybrid retriever with multi-path fusion (FTS5 + vector + RRF).

Implements RAG-enhanced hybrid retrieval inspired by:
- Mem0: 3-path fusion (text + vector + graph)
- Hindsight: 4-path parallel + structured Facts
- TencentDB Agent Memory: FTS5 + vector + RRF fusion

RRF (Reciprocal Rank Fusion) score = sum(1 / (k + rank_i)) across paths
"""

from __future__ import annotations

import logging
from typing import Any

logger = logging.getLogger(__name__)

# RRF constant (standard value from literature)
RRF_K = 60


def reciprocal_rank_fusion(
    result_sets: list[list[dict[str, Any]]],
    k: int = RRF_K,
    id_key: str = "id",
) -> list[dict[str, Any]]:
    """Fuse multiple ranked result sets using Reciprocal Rank Fusion.

    Each result dict must have an id field. The score is:
        RRF_score = sum(1 / (k + rank_i)) for each path where the item appears.

    Args:
        result_sets: List of result lists from different search paths.
        k: RRF constant (default 60).
        id_key: Key to identify unique items.

    Returns:
        Fused list sorted by RRF score descending.
    """
    rrf_scores: dict[Any, float] = {}
    item_map: dict[Any, dict] = {}

    for path_results in result_sets:
        for rank, item in enumerate(path_results, start=1):
            item_id = item.get(id_key)
            if item_id is None:
                continue
            rrf_scores[item_id] = rrf_scores.get(item_id, 0.0) + 1.0 / (k + rank)
            if item_id not in item_map:
                item_map[item_id] = dict(item)

    fused = sorted(
        item_map.items(),
        key=lambda x: rrf_scores.get(x[0], 0.0),
        reverse=True,
    )
    result = []
    for item_id, item in fused:
        item["_rrf_score"] = round(rrf_scores[item_id], 6)
        result.append(item)
    return result


class HybridRetriever:
    """Multi-path memory retrieval with RRF fusion.

    Combines:
    1. FTS5 full-text search (exact + substring matching)
    2. Vector semantic search (embedding similarity)
    3. Category-filtered baseline (persona-weighted)
    """

    def __init__(
        self,
        provider: Any,  # PersonalAssistantProvider
    ) -> None:
        self._provider = provider

    def search(
        self,
        query: str,
        *,
        locale: str = "zh",
        limit: int = 10,
        category_code: str | None = None,
        use_fts: bool = True,
        use_semantic: bool = True,
    ) -> list[dict[str, Any]]:
        """Execute hybrid search across all available paths.

        Args:
            query: Search query text.
            locale: Language preference.
            limit: Maximum results to return.
            category_code: Optional category filter.
            use_fts: Enable FTS5 full-text search path.
            use_semantic: Enable vector semantic search path.

        Returns:
            Ranked list of memory fact dicts.
        """
        result_sets: list[list[dict]] = []

        # Path 1: FTS5 full-text search
        if use_fts:
            fts_results = self._search_fts(query, locale=locale, limit=limit * 2)
            if fts_results:
                result_sets.append(fts_results)

        # Path 2: Vector semantic search
        if use_semantic and self._provider._semantic_index_available:
            semantic_results = self._search_semantic(query, limit=limit * 2)
            if semantic_results:
                result_sets.append(semantic_results)

        # Path 3: Category-filtered baseline (always included)
        baseline_results = self._search_baseline(
            locale=locale, category_code=category_code, limit=limit
        )
        if baseline_results:
            result_sets.append(baseline_results)

        if not result_sets:
            return []

        if len(result_sets) == 1:
            return result_sets[0][:limit]

        # Fuse results from multiple paths
        fused = reciprocal_rank_fusion(result_sets)
        return fused[:limit]

    def _search_fts(
        self, query: str, *, locale: str = "zh", limit: int = 20
    ) -> list[dict[str, Any]]:
        """Search via FTS5 full-text index."""
        try:
            result_json = self._provider.handle_tool_call("personal_assistant", {
                "action": "search",
                "query": query,
                "locale": locale,
            })
            import json
            data = json.loads(result_json)
            return data.get("facts", [])
        except Exception as e:
            logger.debug("FTS search failed: %s", e)
            return []

    def _search_semantic(
        self, query: str, *, limit: int = 20
    ) -> list[dict[str, Any]]:
        """Search via vector semantic similarity."""
        if self._provider._semantic_index is None:
            return []
        try:
            results = self._provider._semantic_index.search(query, top_k=limit)
            return [dict(r) for r in results] if results else []
        except Exception as e:
            logger.debug("Semantic search failed: %s", e)
            return []

    def _search_baseline(
        self,
        *,
        locale: str = "zh",
        category_code: str | None = None,
        limit: int = 10,
    ) -> list[dict[str, Any]]:
        """Get category-filtered baseline memories."""
        try:
            action = "list"
            args: dict[str, Any] = {"action": action, "locale": locale}
            if category_code:
                args["category"] = category_code

            result_json = self._provider.handle_tool_call(
                "personal_assistant", args,
            )
            import json
            data = json.loads(result_json)
            facts = data.get("facts", [])
            return facts[:limit]
        except Exception as e:
            logger.debug("Baseline search failed: %s", e)
            return []
