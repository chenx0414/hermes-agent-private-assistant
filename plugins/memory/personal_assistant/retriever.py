"""Retriever for Structured Memory Stream Retrieval.

This module retrieves and scores memory streams based on structured queries.

Per spec: docx/spec/结构化记忆流检索_spec.md section 6.2
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from .query_resolver import MemoryQueryResolution


# =============================================================================
# Data Types
# =============================================================================


@dataclass(frozen=True)
class MemorySearchResult:
    """A scored memory search result with stream context.

    Attributes:
        stream_id: The memory stream ID
        version_id: The current version ID
        subject_person_id: The subject person's ID
        subject_display_name: The subject person's display name
        related_person_id: The related person's ID (for relationship memories)
        related_display_name: The related person's display name
        category_code: The memory category code (e.g., "interest")
        category_name: The category display name
        stream_key: The stream key (e.g., "food.japanese")
        title: The memory title
        summary: The memory summary
        content: The memory content (from value_json)
        tags: Extracted tags
        value_json: Raw value JSON dict
        confidence: Confidence score
        importance: Importance score (0-10)
        valid_from: When this memory is valid from
        recorded_at: When this version was recorded
        score: Final computed score
        match_reasons: Tuple of reasons why this result matched
    """

    stream_id: int
    version_id: int
    subject_person_id: int
    subject_display_name: str
    related_person_id: int | None
    related_display_name: str | None
    category_code: str
    category_name: str
    stream_key: str
    title: str
    summary: str
    content: dict
    tags: list[str]
    value_json: dict
    confidence: float
    importance: int
    valid_from: str | None
    recorded_at: str | None
    score: float
    match_reasons: tuple[str, ...] = field(default_factory=tuple)
    semantic_score: float | None = None
    # General subject fields (for non-person memories)
    subject_kind: str | None = None
    subject_key: str | None = None


# =============================================================================
# Scoring Constants
# =============================================================================


# Base score for each match type
SCORE_SUBJECT_PERSON_EXACT = 50
SCORE_RELATED_PERSON_EXACT = 45
SCORE_RELATION_TYPE_MATCH = 40
SCORE_EXPLICIT_CATEGORY_MATCH = 35
SCORE_INFERRED_CATEGORY_MATCH = 15
SCORE_TITLE_MATCH = 25
SCORE_SUMMARY_MATCH = 20
SCORE_CONTENT_MATCH = 20
SCORE_TAG_MATCH = 15
SCORE_STREAM_KEY_MATCH = 10
SCORE_RELATIONSHIP_MODE_CATEGORY = 25
SCORE_PERSON_OVERVIEW_MODE_SUBJECT = 20

# FTS match scores (per spec section 11.3)
SCORE_FTS_MATCH = 25
SCORE_FTS_TITLE_PERSON_CATEGORY_STRONG = 10
SCORE_FTS_CJK_NGRAM_MATCH = 20


def _query_has_substance(query: str) -> bool:
    """Check if a query has enough substance to warrant FTS search.

    Generic queries like "帮我" or "hello" should not trigger full-text
    search which would match too broadly against private memories.
    """
    if not query or not query.strip():
        return False
    q = query.strip()
    if len(q) < 2:
        return False
    generic_cn = ["帮我", "你好", "谢谢", "再见", "请问", "能帮我", "你能帮我吗"]
    if q in generic_cn:
        return False
    has_cjk = any('一' <= c <= '鿿' for c in q)
    return len(q) >= 2 if has_cjk else len(q) >= 3


# =============================================================================
# Memory Retriever
# =============================================================================


class MemoryRetriever:
    """Retrieves and scores memory streams based on structured queries."""

    def __init__(self, conn: "Any") -> None:
        self.conn = conn

    def search_current(
        self,
        owner_user_id: int,
        resolution: "MemoryQueryResolution",
        *,
        limit: int = 10,
    ) -> list[MemorySearchResult]:
        """Search current memories based on query resolution.

        Implements candidate retrieval and scoring per spec section 9.
        If FTS5 is available, merges FTS candidates with structured candidates
        per spec section 11.

        Args:
            owner_user_id: The owner's user ID
            resolution: The resolved query from MemoryQueryResolver
            limit: Maximum number of results to return

        Returns:
            List of scored MemorySearchResult ordered by score descending
        """
        from .query_resolver import MemoryQueryResolver
        from .repositories import MemoryStreamRepository
        from .search_index import MemorySearchIndexRepository

        stream_repo = MemoryStreamRepository(self.conn)
        query_resolver = MemoryQueryResolver(self.conn)

        # Build structured candidates based on resolution
        if resolution.memory_subject_id is not None:
            # General subject query (project, tool, environment, etc.)
            structured_candidates = stream_repo.get_current_memories_for_owner(
                owner_user_id,
                memory_subject_id=resolution.memory_subject_id,
                category_code=resolution.category_code,
                limit=50,
            )
        elif resolution.subject_person_id is not None:
            structured_candidates = stream_repo.get_current_memories_for_owner(
                owner_user_id,
                subject_person_id=resolution.subject_person_id,
                category_code=resolution.category_code,
                limit=50,
            )
        elif resolution.related_person_id is not None:
            structured_candidates = stream_repo.get_current_memories_for_owner(
                owner_user_id,
                related_person_id=resolution.related_person_id,
                category_code=resolution.category_code,
                limit=50,
            )
        elif resolution.mode == "relationship":
            structured_candidates = stream_repo.get_current_memories_for_owner(
                owner_user_id,
                category_code="relationship",
                limit=50,
            )
        elif resolution.mode == "person_overview" and resolution.subject_person_id is None:
            return []
        else:
            structured_candidates = stream_repo.get_current_memories_for_owner(
                owner_user_id,
                category_code=resolution.category_code,
                limit=50,
            )

        # Try FTS search if available
        fts_candidates: list[dict] = []
        search_index = MemorySearchIndexRepository(self.conn)
        if search_index.is_available() and _query_has_substance(resolution.original_query):
            # When category was inferred from query text (not explicitly set),
            # don't filter FTS by inferred category. This allows cross-category
            # text matches (e.g. "日料" → inferred "interest", but memory stored
            # as "preference"). Explicit category filters are still applied.
            fts_category = resolution.category_code
            if resolution.query_terms and not resolution.category_is_explicit:
                fts_category = None
            fts_results = search_index.search(
                owner_user_id=owner_user_id,
                query=resolution.original_query,
                category_code=fts_category,
                subject_person_id=resolution.subject_person_id,
                related_person_id=resolution.related_person_id,
                limit=50,
            )
            if fts_results:
                # Enrich FTS results with full current context from current_memory_versions
                fts_stream_ids = {r["stream_id"] for r in fts_results}
                if fts_stream_ids:
                    enriched_rows = stream_repo.get_current_memories_for_owner(
                        owner_user_id,
                        limit=50,
                    )
                    enriched_map = {r["stream_id"]: r for r in enriched_rows}

                    for fts_row in fts_results:
                        sid = fts_row["stream_id"]
                        # Record fts_rank before enrichment (enriched row loses it)
                        fts_row_rank = fts_row.get("fts_rank", 0)
                        if sid in enriched_map:
                            enriched = dict(enriched_map[sid])
                            enriched["fts_rank"] = fts_row_rank
                            fts_candidates.append(enriched)
                        else:
                            fts_candidates.append(fts_row)

        # Try semantic search if available (Phase 5: Retriever Fusion)
        semantic_candidates: list[dict] = []
        semantic_scores: dict[tuple[int, int], float] = {}
        try:
            from .semantic_index import MemoryEmbeddingIndexRepository
            from .embeddings import build_embedding_provider, EmbeddingConfig

            # Build config from environment
            import os
            enabled = os.environ.get("HERMES_EMBEDDING_ENABLED", "false").lower() == "true"
            if enabled:
                config = EmbeddingConfig(
                    enabled=True,
                    provider=os.environ.get("HERMES_EMBEDDING_PROVIDER", "fake"),
                    model=os.environ.get("HERMES_EMBEDDING_MODEL", "fake-model"),
                    base_url=os.environ.get("HERMES_EMBEDDING_BASE_URL", ""),
                    api_key_env=os.environ.get("HERMES_EMBEDDING_API_KEY_ENV", ""),
                )
                provider = build_embedding_provider(config)
                semantic_repo = MemoryEmbeddingIndexRepository(self.conn, provider, config)

                if semantic_repo.is_available():
                    semantic_results = semantic_repo.search(
                        owner_user_id=owner_user_id,
                        query=resolution.original_query,
                        category_code=resolution.category_code,
                        subject_person_id=resolution.subject_person_id,
                        related_person_id=resolution.related_person_id,
                        limit=50,
                    )
                    if semantic_results:
                        # Enrich semantic results with full context
                        enriched_rows = stream_repo.get_current_memories_for_owner(
                            owner_user_id,
                            limit=50,
                        )
                        enriched_map = {r["stream_id"]: r for r in enriched_rows}

                        for sem_row in semantic_results:
                            sid = sem_row["stream_id"]
                            sem_score = sem_row.get("semantic_score", 0.0)
                            if sid in enriched_map:
                                enriched = dict(enriched_map[sid])
                                enriched["semantic_score"] = sem_score
                                semantic_candidates.append(enriched)
                            else:
                                semantic_candidates.append(sem_row)
                            semantic_scores[(sid, sem_row.get("version_id", sid))] = sem_score
        except Exception:
            # Semantic search failures should not break retrieval
            pass

        # Merge candidates using (stream_id, version_id) deduplication
        # Per spec section 11.2: structured candidates are primary, FTS supplements
        # Track FTS rank per candidate for variable boost (lower bm25 = more relevant)
        fts_ranks: dict[tuple[int, int], float] = {}
        for r in fts_candidates:
            key = (r["stream_id"], r["version_id"])
            # Use the better (lower) bm25 rank if multiple FTS results for same key
            if key not in fts_ranks:
                fts_ranks[key] = r.get("fts_rank", 0)
            else:
                fts_ranks[key] = min(fts_ranks[key], r.get("fts_rank", 0))

        candidate_map: dict[tuple[int, int], dict] = {}
        for row in structured_candidates:
            key = (row["stream_id"], row["version_id"])
            candidate_map[key] = row

        for row in fts_candidates:
            key = (row["stream_id"], row["version_id"])
            if key not in candidate_map:
                candidate_map[key] = row

        # Add semantic candidates (Phase 5: Retriever Fusion)
        for row in semantic_candidates:
            key = (row["stream_id"], row["version_id"])
            if key not in candidate_map:
                candidate_map[key] = row
            else:
                # Key already exists (from structured or FTS) - merge semantic_score
                existing = candidate_map[key]
                sem_score = row.get("semantic_score")
                if sem_score is not None:
                    existing["semantic_score"] = sem_score

        # Score and filter all candidates
        scored: list[tuple[float, MemorySearchResult]] = []
        for key, row in candidate_map.items():
            score, reasons = self._score_result(row, resolution)

            # Apply variable FTS score boost based on bm25 rank
            # SQLite FTS5 bm25: lower (more negative) = more relevant
            # Convert to positive boost: more relevant = higher boost
            # Using rank position: 1st=30, 2nd=15, 3rd=10, 4th=7.5, ... (diminishing)
            if key in fts_ranks:
                fts_rank = fts_ranks[key]
                # Rank position: sort all fts_rank values, position[0]=best
                all_ranks = sorted(set(fts_ranks.values()))
                if fts_rank in all_ranks:
                    rank_pos = all_ranks.index(fts_rank) + 1
                    fts_boost = max(1.0, 30.0 / rank_pos)
                else:
                    fts_boost = 5.0
                score += fts_boost
                reasons = reasons + ("fts",)

            # Apply semantic score boost (Phase 5: Retriever Fusion)
            # Semantic score is cosine similarity (0-1), scaled to comparable range
            if key in semantic_scores:
                sem_score = semantic_scores[key]
                # Scale semantic score: 0.35-0.5 similarity -> 15-40 point boost
                sem_boost = (sem_score - 0.35) * 100 if sem_score >= 0.35 else 0
                score += sem_boost
                reasons = reasons + ("semantic",)

            # Apply entity-based boost (Phase 3b: Mem0-inspired)
            try:
                from plugins.memory.personal_assistant.entity_booster import (
                    compute_entity_boost,
                )
                value_json = row.get("value_json")
                if isinstance(value_json, str):
                    try:
                        value_json = json.loads(value_json)
                    except Exception:
                        value_json = {}
                entities = value_json.get("_entities", []) if isinstance(value_json, dict) else []
                if entities:
                    entity_boost = compute_entity_boost(
                        resolution.original_query, entities
                    )
                    if entity_boost > 0:
                        # Scale to same ~0-15 range as FTS boost (max boost 0.5 * 30 = 15)
                        ENTITY_BOOST_SCALE = 30
                        score += entity_boost * ENTITY_BOOST_SCALE
                        reasons = reasons + ("entity",)
            except Exception:
                pass  # Entity boosting is best-effort

            if score > 0:
                result = self._row_to_result(row, score, reasons)
                scored.append((score, result))

        scored.sort(key=lambda x: x[0], reverse=True)
        return [r for _, r in scored[:limit]]

    def list_current(
        self,
        owner_user_id: int,
        *,
        scope: str = "all",
        category_code: str | None = None,
        subject_person_id: int | None = None,
        limit: int | None = None,
    ) -> list[MemorySearchResult]:
        """List current memories with optional filters.

        Args:
            owner_user_id: The owner's user ID
            scope: Search scope (all, primary, person)
            category_code: Filter by category code
            subject_person_id: Filter by specific person
            limit: Maximum number of results (default 50)

        Returns:
            List of MemorySearchResult ordered by importance
        """
        from .repositories import MemoryStreamRepository

        stream_repo = MemoryStreamRepository(self.conn)

        # Determine subject_person_id filter based on scope
        filter_subject_id = subject_person_id
        if scope == "primary":
            from .repositories import PersonRepository
            person_repo = PersonRepository(self.conn)
            primary = person_repo.get_primary(owner_user_id)
            filter_subject_id = primary["id"] if primary else None
        elif scope == "person" and subject_person_id is None:
            # Single person scope without specific person - return empty
            return []

        results: list[MemorySearchResult] = []
        rows = stream_repo.get_current_memories_for_owner(
            owner_user_id,
            category_code=category_code,
            subject_person_id=filter_subject_id,
            limit=limit or 50,
        )

        for row in rows:
            score = row.get("importance", 0) / 10.0 * 10  # Base importance score
            reasons = ("importance",)
            results.append(self._row_to_result(row, score, reasons))

        # Sort by importance descending, then by recorded_at descending
        results.sort(key=lambda r: (r.importance, r.recorded_at or ""), reverse=True)

        return results

    def get_stream_history(
        self,
        owner_user_id: int,
        stream_id: int,
    ) -> list[dict]:
        """Get all versions of a stream with context.

        Args:
            owner_user_id: The owner's user ID (for authorization)
            stream_id: The stream ID to get history for

        Returns:
            List of version dicts with stream/person/category context
        """
        from .repositories import MemoryStreamRepository

        stream_repo = MemoryStreamRepository(self.conn)
        return stream_repo.get_stream_history_with_context(owner_user_id, stream_id)

    def format_prefetch(
        self,
        results: list[MemorySearchResult],
        *,
        locale: str = "zh",
        limit: int = 5,
    ) -> str:
        """Format search results for prefetch context injection.

        Produces labeled output like:
        - [Owner / interest] Likes photography.
        - [女朋友 / interest] 喜欢日料。
        - [Owner -> 女朋友 / relationship] romantic_partner。

        Args:
            results: List of MemorySearchResult to format
            locale: Language code ('zh' or 'en')
            limit: Maximum number of lines to output

        Returns:
            Formatted prefetch string
        """
        if not results:
            return ""

        lines: list[str] = []
        for r in results[:limit]:
            if r.category_code == "relationship":
                # Relationship memory: [Owner -> Girlfriend / relationship]
                subject = self._safe_subject_name(r, locale)
                related = r.related_display_name or ""
                category = r.category_code
                summary = r.summary or ""
                line = f"- [{subject} -> {related} / {category}] {summary}"
            else:
                # Regular memory: [Girlfriend / interest]
                subject = self._safe_subject_name(r, locale)
                category = r.category_code
                summary = r.summary or ""
                line = f"- [{subject} / {category}] {summary}"

            lines.append(line)

        return "\n".join(lines)

    def _safe_subject_name(self, r: MemorySearchResult, locale: str) -> str:
        """Get safe subject name for display."""
        if r.subject_display_name == "Myself":
            return "Owner" if locale == "en" else "Owner"
        return r.subject_display_name

    def _row_to_result(
        self, row: dict, score: float, reasons: tuple[str, ...]
    ) -> MemorySearchResult:
        """Convert a database row to MemorySearchResult."""
        # Parse value_json if string
        value_json = row.get("value_json", {})
        if isinstance(value_json, str):
            try:
                value_json = json.loads(value_json)
            except json.JSONDecodeError:
                value_json = {}

        # Extract content from value_json (simple extraction)
        content = value_json if isinstance(value_json, dict) else {}

        # Extract tags from value_json if present
        tags = value_json.get("tags", []) if isinstance(value_json, dict) else []

        # Handle related_display_name: may be in row as actual column or not present
        related_display = row.get("related_display_name")

        return MemorySearchResult(
            stream_id=row["stream_id"],
            version_id=row["version_id"],
            subject_person_id=row["subject_person_id"],
            subject_display_name=row.get("subject_display_name", "Unknown"),
            related_person_id=row.get("related_person_id"),
            related_display_name=related_display,
            category_code=row.get("category_code", "unknown"),
            category_name=row.get("category_name", "Unknown"),
            stream_key=row.get("stream_key", ""),
            title=row.get("title", ""),
            summary=row.get("summary", ""),
            content=content,
            tags=tags,
            value_json=value_json,
            confidence=row.get("confidence", 1.0),
            importance=row.get("importance", 0),
            valid_from=row.get("valid_from"),
            recorded_at=row.get("recorded_at"),
            score=round(score, 1),
            match_reasons=reasons,
            semantic_score=row.get("semantic_score"),
            subject_kind=row.get("subject_kind"),
            subject_key=row.get("subject_key"),
        )

    def _score_result(
        self, row: dict, resolution: "MemoryQueryResolution"
    ) -> tuple[float, tuple[str, ...]]:
        """Score a single candidate result against the query resolution.

        Returns (score, reasons_tuple).
        """
        score = 0.0
        reasons: list[str] = []

        subject_id = row.get("subject_person_id")
        related_id = row.get("related_person_id")
        category_code = row.get("category_code", "")
        summary = row.get("summary", "").lower()
        value_json_str = row.get("value_json", "{}")

        # Parse value_json for content text matching (handles \uXXXX escaped CJK)
        value_json_text = ""
        if isinstance(value_json_str, str):
            try:
                value_dict = json.loads(value_json_str)
                if isinstance(value_dict, dict):
                    content = value_dict.get("content", "")
                    if isinstance(content, dict):
                        value_json_text = " ".join(
                            v for v in content.values() if isinstance(v, str)
                        )
                    elif isinstance(content, str):
                        value_json_text = content
            except (json.JSONDecodeError, TypeError):
                value_json_text = value_json_str
        value_json_lower = value_json_text.lower()

        query_text = resolution.normalized_query.lower()
        query_terms = resolution.query_terms

        # Subject person match (+50)
        if resolution.subject_person_id is not None and subject_id == resolution.subject_person_id:
            score += SCORE_SUBJECT_PERSON_EXACT
            reasons.append("subject_person")

        # Related person match (+45)
        if (
            resolution.related_person_id is not None
            and related_id == resolution.related_person_id
        ):
            score += SCORE_RELATED_PERSON_EXACT
            reasons.append("related_person")

        # Relation type match (+40)
        if (
            resolution.relation_type is not None
            and "relation_type" in value_json_lower
            and resolution.relation_type in value_json_lower
        ):
            score += SCORE_RELATION_TYPE_MATCH
            reasons.append("relation_type")

        # Explicit category match (+35)
        if (
            resolution.category_code is not None
            and category_code == resolution.category_code
        ):
            score += SCORE_EXPLICIT_CATEGORY_MATCH
            reasons.append("category")

        # Inferred category match (+15)
        elif resolution.category_code is None:
            inferred_cat = self._infer_category_from_keywords(query_text)
            if inferred_cat and category_code == inferred_cat:
                score += SCORE_INFERRED_CATEGORY_MATCH
                reasons.append("inferred_category")

        # Relationship mode + relationship category (+25)
        if resolution.mode == "relationship" and category_code == "relationship":
            score += SCORE_RELATIONSHIP_MODE_CATEGORY
            reasons.append("relationship_mode")

        # Person overview mode + subject matches (+20)
        if resolution.mode == "person_overview" and subject_id == resolution.subject_person_id:
            score += SCORE_PERSON_OVERVIEW_MODE_SUBJECT
            reasons.append("person_overview")

        # Title match (+18)
        title = row.get("title", "").lower()
        if query_terms:
            for term in query_terms:
                if term.lower() in title:
                    score += SCORE_TITLE_MATCH
                    reasons.append("title")
                    break

        # Summary match (+20)
        if query_terms:
            for term in query_terms:
                if term.lower() in summary:
                    score += SCORE_SUMMARY_MATCH
                    reasons.append("summary")
                    break

        # Content/value_json match (+20)
        if query_terms:
            for term in query_terms:
                if term.lower() in value_json_lower:
                    score += SCORE_CONTENT_MATCH
                    reasons.append("content")
                    break

        # Quality weighting: importance/10 * importance_weight
        importance = row.get("importance", 0)
        score += importance / 10.0 * 2  # Small importance boost

        # Confidence weighting
        confidence = row.get("confidence", 1.0)
        score += confidence * 2

        # Ensure non-negative
        score = max(0.0, score)

        # Filter: if query has text terms AND no structural filter (person, relationship mode),
        # require at least one text match (summary, content, or FTS).
        # When person or relationship mode IS set, category match is valid without text.
        # This prevents "日料" (pure category, no person) from returning category-only matches,
        # while allowing "Emma" (person is structural) or "relationship" (mode is structural).
        if query_terms:
            has_structural = (
                resolution.subject_person_id is not None
                or resolution.related_person_id is not None
                or resolution.mode == "relationship"
            )
            if not has_structural:
                text_reasons = {"summary", "content", "fts", "title"}
                has_text_match = any(r in text_reasons for r in reasons)
                if not has_text_match:
                    return (0.0, ())

        return (score, tuple(reasons))

    def _infer_category_from_keywords(self, text: str) -> str | None:
        """Infer category from query text keywords."""
        from .query_resolver import _CATEGORY_KEYWORDS

        text_lower = text.lower()
        scores: dict[str, int] = {}

        for cat, keywords in _CATEGORY_KEYWORDS.items():
            for kw in keywords:
                if kw.lower() in text_lower:
                    scores[cat] = scores.get(cat, 0) + 1

        if not scores:
            return None

        return max(scores, key=scores.get)  # type: ignore
