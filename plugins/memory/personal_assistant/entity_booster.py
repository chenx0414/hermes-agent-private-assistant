"""Entity-boosted retrieval (Mem0-inspired).

Uses pre-extracted entities from value_json._entities to boost retrieval
scores when query entities match stored memory entities.
"""

from __future__ import annotations

import json
import re
from typing import Any


def _extract_query_entities(query: str) -> set[str]:
    """Extract entity-like terms from a query string.

    Uses lightweight pattern matching (same approach as entity_extractor.py)
    to find potential entity references in queries.
    """
    if not query or not query.strip():
        return set()

    entities: set[str] = set()
    q = query.strip().lower()

    # Known tool/org names that might appear in queries
    known_terms = {
        "python", "javascript", "typescript", "react", "django", "fastapi",
        "docker", "kubernetes", "git", "github", "sqlite", "postgresql",
        "redis", "mongodb", "aws", "gcp", "azure", "linux", "macos",
        "vscode", "pytest", "playwright", "tailwind", "rust", "go",
        "google", "microsoft", "apple", "meta", "openai", "anthropic",
        "tencent", "alibaba", "bytedance", "sohu", "netease",
    }

    # Check known terms
    for term in known_terms:
        if term in q:
            entities.add(term)

    # Chinese names: 2-3 character patterns starting with common family names
    # Filter particles/verbs that shouldn't be part of names
    _zh_particles = set("的了是在和有就不人也都我到说要去会")
    zh_family = "王李张刘陈杨黄赵周吴徐孙马胡朱郭何罗高林郑梁谢宋唐韩曹许邓冯段彭苏潘蔡贾田董袁于余叶蒋杜丁姚姜崔任"
    for i, c in enumerate(q):
        if c in zh_family and i + 1 < len(q):
            n2 = q[i:i+2]
            # Only accept 2-char name if second char is not a particle
            if len(n2) == 2 and n2[1] not in _zh_particles:
                entities.add(n2)
            if i + 2 < len(q):
                n3 = q[i:i+3]
                # Reject if last char is a particle, or if chars 2-3 are both particles
                if len(n3) == 3 and n3[2] not in _zh_particles and not (n3[1] in _zh_particles and n3[2] in _zh_particles):
                    entities.add(n3)

    # Capitalized English names
    en_names = re.findall(r'\b([A-Z][a-z]+(?:\s+[A-Z][a-z]+)?)\b', query)
    for name in en_names:
        if len(name) >= 2:
            entities.add(name.lower())

    return entities


def compute_entity_boost(query: str, candidate_entities: list[dict]) -> float:
    """Compute entity-based score boost for a candidate memory.

    Args:
        query: The search query text
        candidate_entities: List of entities from the candidate memory
            (each dict has 'name', 'type', optional 'confidence')

    Returns:
        Boost factor between 0.0 and 0.5 (capped per Mem0 pattern)
    """
    if not query or not candidate_entities:
        return 0.0

    query_entities = _extract_query_entities(query)
    if not query_entities:
        return 0.0

    candidate_names = {e["name"].lower() for e in candidate_entities if e.get("name")}

    # Count overlapping entities
    overlap = query_entities & candidate_names

    if not overlap:
        return 0.0

    # Mem0-style: 0.15 per match, max 0.5
    boost = min(len(overlap) * 0.15, 0.5)

    return boost


def boost_retrieval_results(
    query: str, results: list[dict]
) -> list[dict]:
    """Apply entity-based boosting to retrieval results.

    Args:
        query: The search query text
        results: List of result dicts, each with 'score' and 'value_json' keys

    Returns:
        Results with entity-boosted scores, sorted by score descending
    """
    if not results:
        return results

    for result in results:
        # Extract stored entities from value_json
        value_json = result.get("value_json")
        if isinstance(value_json, str):
            try:
                value_json = json.loads(value_json)
            except (json.JSONDecodeError, TypeError):
                value_json = {}

        stored_entities = []
        if isinstance(value_json, dict):
            stored_entities = value_json.get("_entities", [])

        if stored_entities:
            boost = compute_entity_boost(query, stored_entities)
            if boost > 0:
                result["score"] = result.get("score", 0.0) + boost
                result["entity_boost"] = boost

    # Re-sort by score descending
    results.sort(key=lambda r: r.get("score", 0.0), reverse=True)
    return results
