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

    Supports two construction patterns:
    - New (preferred): pass search_index, semantic_index, and repositories directly
    - Legacy: pass a provider reference (deprecated, backward-compatible)
    """

    def __init__(
        self,
        provider: Any = None,
        *,
        search_index: Any = None,
        semantic_index: Any = None,
        semantic_index_available: bool = False,
        stream_repo: Any = None,
        version_repo: Any = None,
        conn: Any = None,
    ) -> None:
        # Support legacy provider-based construction
        if provider is not None:
            self._search_index = getattr(provider, "_search_index", None)
            self._semantic_index = getattr(provider, "_semantic_index", None)
            self._semantic_index_available = getattr(provider, "_semantic_index_available", False)
            self._stream_repo = getattr(provider, "_stream_repo", None)
            self._version_repo = getattr(provider, "_version_repo", None)
            self._conn = getattr(provider, "_conn", None)
            self._provider = provider  # Keep ref for _search_fts legacy path
        else:
            self._search_index = search_index
            self._semantic_index = semantic_index
            self._semantic_index_available = semantic_index_available
            self._stream_repo = stream_repo
            self._version_repo = version_repo
            self._conn = conn
            self._provider = None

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
        """Search via FTS5 full-text index.

        Uses search_index directly (new path) or falls back to provider
        handle_tool_call (legacy path) for backward compatibility.
        """
        # New path: use search_index directly (no circular dep)
        if self._search_index is not None and hasattr(self._search_index, "search"):
            try:
                results = self._search_index.search(query, limit=limit)
                if results:
                    return [
                        {
                            "id": str(getattr(r, "version_id", getattr(r, "id", ""))),
                            "stream_id": str(getattr(r, "stream_id", "")),
                            "version_id": str(getattr(r, "version_id", "")),
                            "category": getattr(r, "category_name", ""),
                            "category_code": getattr(r, "category_code", ""),
                            "content": getattr(r, "summary", ""),
                            "summary": getattr(r, "summary", ""),
                            "title": getattr(r, "title", ""),
                            "tags": [],
                            "score": getattr(r, "score", 0.0),
                            "match_reasons": list(getattr(r, "match_reasons", []) or []),
                            "subject_person": {
                                "id": getattr(r, "subject_person_id", 0),
                                "display_name": getattr(r, "subject_display_name", ""),
                                "is_primary": False,
                            },
                            "related_person": None,
                            "valid_from": str(getattr(r, "valid_from", "")),
                            "recorded_at": str(getattr(r, "recorded_at", "")),
                            "is_current": True,
                        }
                        for r in results
                    ]
            except Exception as e:
                logger.debug("FTS search via search_index failed: %s", e)

        # Legacy path: go through provider (backward compatibility)
        if self._provider is not None:
            try:
                import json
                result_json = self._provider.handle_tool_call("personal_assistant", {
                    "action": "search",
                    "query": query,
                    "locale": locale,
                })
                data = json.loads(result_json)
                return data.get("facts", [])
            except Exception as e:
                logger.debug("FTS search via provider failed: %s", e)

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
        """Get category-filtered baseline memories.

        Uses stream_repo/version_repo directly (new path) or falls back to
        provider handle_tool_call (legacy path).
        """
        # New path: use repositories directly (no circular dep)
        if self._stream_repo is not None and self._version_repo is not None and self._conn is not None:
            try:
                cursor = self._conn.execute(
                    """
                    SELECT ms.stream_id, mv.version_id, mv.title, mv.summary,
                           mv.value_json, mv.recorded_at, mv.valid_from,
                           ms.subject_person_id, ms.related_person_id,
                           ms.category_id, mc.code AS category_code, mc.name AS category_name,
                           sp.display_name AS subject_display_name
                    FROM memory_streams ms
                    JOIN current_memory_versions mv ON mv.stream_id = ms.stream_id
                    JOIN memory_categories mc ON mc.id = ms.category_id
                    LEFT JOIN persons sp ON sp.id = ms.subject_person_id
                    WHERE ms.is_active = 1
                    ORDER BY mv.recorded_at DESC
                    LIMIT ?
                    """,
                    (limit * 2,),
                )
                rows = cursor.fetchall()
                cols = [desc[0] for desc in cursor.description]
                results = []
                for row in rows:
                    r = dict(zip(cols, row))
                    results.append({
                        "id": str(r.get("version_id", "")),
                        "stream_id": str(r.get("stream_id", "")),
                        "version_id": str(r.get("version_id", "")),
                        "category": r.get("category_name", "General"),
                        "category_code": r.get("category_code", "general"),
                        "content": r.get("summary", ""),
                        "summary": r.get("summary", ""),
                        "title": r.get("title", ""),
                        "tags": [],
                        "score": 0.3,
                        "match_reasons": ["baseline"],
                        "subject_person": {
                            "id": r.get("subject_person_id", 0),
                            "display_name": r.get("subject_display_name", ""),
                            "is_primary": False,
                        },
                        "related_person": None,
                        "valid_from": str(r.get("valid_from", "")),
                        "recorded_at": str(r.get("recorded_at", "")),
                        "is_current": True,
                    })
                if category_code:
                    results = [r for r in results if r.get("category_code") == category_code]
                return results[:limit]
            except Exception as e:
                logger.debug("Baseline search via repositories failed: %s", e)

        # Legacy path: go through provider (backward compatibility)
        if self._provider is not None:
            try:
                import json
                action = "list"
                args: dict[str, Any] = {"action": action, "locale": locale}
                if category_code:
                    args["category"] = category_code
                result_json = self._provider.handle_tool_call(
                    "personal_assistant", args,
                )
                data = json.loads(result_json)
                facts = data.get("facts", [])
                return facts[:limit]
            except Exception as e:
                logger.debug("Baseline search via provider failed: %s", e)

        return []
