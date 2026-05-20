"""Memory observation consolidation (Hindsight-inspired).

Aggregates related facts from the same category into higher-level
"observations" — synthesized insights that summarize patterns.

Algorithm (simplified from Hindsight consolidator.py):
1. Group facts by category
2. For groups with >= 3 related facts, detect keyword overlap
3. Generate observations summarizing the pattern
4. Store observations as new memory streams (category: "observation")
"""

from __future__ import annotations

import json
import logging
import re
from dataclasses import dataclass, field
from enum import Enum
from typing import Any

logger = logging.getLogger(__name__)


class ObservationType(str, Enum):
    HABIT_PATTERN = "habit_pattern"
    PREFERENCE_SUMMARY = "preference_summary"
    KNOWLEDGE_SYNTHESIS = "knowledge_synthesis"
    CHANGE_DETECTION = "change_detection"


@dataclass(frozen=True)
class Observation:
    """A consolidated observation from multiple memory facts."""

    type: ObservationType
    summary_en: str
    summary_zh: str = ""
    source_stream_ids: list[int] = field(default_factory=list)
    evidence_count: int = 0
    confidence: float = 0.5
    keyword_overlap: float = 0.0

    def to_dict(self) -> dict[str, Any]:
        return {
            "type": self.type.value,
            "summary_en": self.summary_en,
            "summary_zh": self.summary_zh,
            "source_stream_ids": self.source_stream_ids,
            "evidence_count": self.evidence_count,
            "confidence": self.confidence,
        }


def _keyword_overlap_score(
    words1: list[str], words2: list[str]
) -> float:
    """Compute keyword overlap score between two word sets.

    Uses Jaccard-like similarity on significant words.
    """
    if not words1 or not words2:
        return 0.0

    set1 = set(w.lower() for w in words1 if len(w) > 2)
    set2 = set(w.lower() for w in words2 if len(w) > 2)

    if not set1 or not set2:
        return 0.0

    intersection = len(set1 & set2)
    union = len(set1 | set2)

    return intersection / union if union > 0 else 0.0


# Compiled regex for keyword extraction (H3: avoid per-call compilation)
_KEYWORD_RE = re.compile(r'[a-zA-Z]{3,}|[一-鿿]{1,}')

# Stop words filtered from keyword extraction
_STOP_WORDS = {
    "the", "and", "for", "with", "this", "that", "from", "have",
    "has", "had", "was", "are", "were", "been", "can", "will",
    "does", "did", "each", "every", "some", "any", "all", "both",
    "的", "了", "是", "在", "我", "有", "和", "就", "不", "人",
    "都", "一", "一个", "上", "也", "很", "到", "说", "要", "去",
}


def _extract_keywords(text: str) -> list[str]:
    """Extract significant keywords from text."""
    words = _KEYWORD_RE.findall(text.lower())
    return [w for w in words if w not in _STOP_WORDS]


def _infer_observation_type(category_code: str) -> ObservationType:
    """Map category code to observation type."""
    mapping = {
        "habit": ObservationType.HABIT_PATTERN,
        "preference": ObservationType.PREFERENCE_SUMMARY,
        "skill": ObservationType.KNOWLEDGE_SYNTHESIS,
        "project": ObservationType.KNOWLEDGE_SYNTHESIS,
    }
    return mapping.get(category_code, ObservationType.KNOWLEDGE_SYNTHESIS)


class MemoryConsolidator:
    """Consolidates individual memory facts into higher-level observations.

    Inspired by Hindsight's consolidation engine. Uses keyword-overlap
    detection to group related facts and generate summary observations.
    """

    def __init__(self, provider: Any) -> None:
        self._provider = provider

    def consolidate_all(self) -> list[Observation]:
        """Run consolidation on all eligible streams.

        Returns list of generated observations (may be empty).
        """
        observations: list[Observation] = []

        try:
            conn = self._provider._conn
            # Get current memory versions grouped by category (H4: LIMIT for safety)
            cursor = conn.execute("""
                SELECT m.stream_id, m.category_code, m.title, m.summary,
                       v.value_json
                FROM current_memory_versions m
                JOIN memory_versions v ON v.id = m.version_id
                WHERE m.category_code NOT IN ('observation', 'relationship')
                ORDER BY m.category_code, m.stream_id
                LIMIT 500
            """)

            rows = cursor.fetchall()
            if not rows:
                return observations

            # Group by category
            by_category: dict[str, list[dict]] = {}
            for row in rows:
                cat = row[1]
                if cat not in by_category:
                    by_category[cat] = []
                value_json = row[4]
                if isinstance(value_json, str):
                    try:
                        value_json = json.loads(value_json)
                    except json.JSONDecodeError:
                        value_json = {}
                content = value_json.get("content", {}) if isinstance(value_json, dict) else {}
                by_category[cat].append({
                    "stream_id": row[0],
                    "title": row[2],
                    "summary": row[3],
                    "content_en": content.get("en", ""),
                    "content_zh": content.get("zh", ""),
                })

            # For each category with >= 3 facts, look for patterns
            for category, facts in by_category.items():
                if len(facts) < 3:
                    continue

                # Extract keywords from all facts
                all_keywords: list[list[str]] = []
                for f in facts:
                    text = f["content_en"] + " " + f["content_zh"]
                    all_keywords.append(_extract_keywords(text))

                # Check pairwise overlaps
                overlaps_found = 0
                overlapping_streams: set[int] = set()
                for i in range(len(facts)):
                    for j in range(i + 1, len(facts)):
                        score = _keyword_overlap_score(
                            all_keywords[i], all_keywords[j]
                        )
                        if score > 0.25:
                            overlaps_found += 1
                            overlapping_streams.add(facts[i]["stream_id"])
                            overlapping_streams.add(facts[j]["stream_id"])

                # Need at least 2 overlapping pairs to generate observation
                if overlaps_found >= 2 and len(overlapping_streams) >= 2:
                    obs_type = _infer_observation_type(category)
                    summary_en, summary_zh = _generate_observation_summary(
                        facts, category, obs_type
                    )

                    obs = Observation(
                        type=obs_type,
                        summary_en=summary_en,
                        summary_zh=summary_zh,
                        source_stream_ids=sorted(overlapping_streams),
                        evidence_count=len(overlapping_streams),
                        confidence=min(0.5 + overlaps_found * 0.1, 0.95),
                    )
                    observations.append(obs)

                    # Store observation as a new memory
                    self._store_observation(obs, category)

        except Exception as e:
            logger.warning("Consolidation failed: %s", e)

        return observations

    def consolidate_stream(self, stream_id: int) -> Observation | None:
        """Try to consolidate a single stream into an observation.

        Only examines facts in the same category as the target stream
        (H3: targeted query instead of full consolidate_all).
        """
        try:
            conn = self._provider._conn
            # Get the target stream's category
            cursor = conn.execute(
                "SELECT category_code FROM current_memory_versions WHERE stream_id = ?",
                (stream_id,),
            )
            row = cursor.fetchone()
            if not row:
                return None
            category = row[0]

            # Get all facts in same category
            cursor = conn.execute(
                """SELECT m.stream_id, m.title, m.summary, v.value_json
                   FROM current_memory_versions m
                   JOIN memory_versions v ON v.id = m.version_id
                   WHERE m.category_code = ?
                   LIMIT 100""",
                (category,),
            )
            facts = []
            for r in cursor.fetchall():
                vj = r[3]
                if isinstance(vj, str):
                    try:
                        vj = json.loads(vj)
                    except json.JSONDecodeError:
                        vj = {}
                content = vj.get("content", {}) if isinstance(vj, dict) else {}
                facts.append({
                    "stream_id": r[0],
                    "title": r[1],
                    "summary": r[2],
                    "content_en": content.get("en", ""),
                    "content_zh": content.get("zh", ""),
                })

            if len(facts) < 3:
                return None

            # Check pairwise overlaps involving the target stream
            all_keywords = [_extract_keywords(f["content_en"] + " " + f["content_zh"]) for f in facts]
            target_idx = next((i for i, f in enumerate(facts) if f["stream_id"] == stream_id), None)
            if target_idx is None:
                return None

            overlapping_streams = {stream_id}
            for j in range(len(facts)):
                if j == target_idx:
                    continue
                score = _keyword_overlap_score(all_keywords[target_idx], all_keywords[j])
                if score > 0.25:
                    overlapping_streams.add(facts[j]["stream_id"])

            if len(overlapping_streams) >= 2:
                obs_type = _infer_observation_type(category)
                related_facts = [f for f in facts if f["stream_id"] in overlapping_streams]
                summary_en, summary_zh = _generate_observation_summary(related_facts, category, obs_type)
                return Observation(
                    type=obs_type,
                    summary_en=summary_en,
                    summary_zh=summary_zh,
                    source_stream_ids=sorted(overlapping_streams),
                    evidence_count=len(overlapping_streams),
                    confidence=min(0.5 + (len(overlapping_streams) - 2) * 0.15, 0.95),
                )
        except Exception as e:
            logger.warning("Stream consolidation failed for %s: %s", stream_id, e)

        return None

    def _store_observation(self, obs: Observation, category: str) -> None:
        """Store a consolidated observation as a new memory stream.

        Checks for existing observations with the same type and overlapping
        source streams to avoid duplicates (H2: dedup fix).
        """
        try:
            # Check for existing observation with same type
            conn = self._provider._conn
            cursor = conn.execute("""
                SELECT m.stream_id, v.value_json
                FROM current_memory_versions m
                JOIN memory_versions v ON v.id = m.version_id
                WHERE m.category_code = 'observation'
                LIMIT 100
            """)
            for row in cursor.fetchall():
                try:
                    vj = row[1]
                    if isinstance(vj, str):
                        vj = json.loads(vj)
                    if isinstance(vj, dict):
                        tags = vj.get("tags", [])
                        if obs.type.value in tags:
                            # Already have an observation of this type
                            source_ids = vj.get("content", {}).get("en", "")
                            if str(obs.source_stream_ids) in source_ids:
                                return  # Exact duplicate
                except Exception:
                    pass

            self._provider.handle_tool_call("memory", {
                "action": "add",
                "content_en": obs.summary_en,
                "content_zh": obs.summary_zh,
                "category_code": "observation",
                "tags": [obs.type.value, category, "consolidated"],
            })
        except Exception as e:
            logger.debug("Failed to store observation: %s", e)


def _generate_observation_summary(
    facts: list[dict], category: str, obs_type: ObservationType
) -> tuple[str, str]:
    """Generate human-readable observation summaries.

    Uses rule-based templates for different observation types.
    When LLM is available, a future enhancement could use it for more natural language.
    """
    titles = [f["title"] for f in facts if f["title"]]
    content_samples = [
        f["content_en"] or f["content_zh"]
        for f in facts[:3]
        if f["content_en"] or f["content_zh"]
    ]

    if obs_type == ObservationType.HABIT_PATTERN:
        en = f"User has a pattern of: {', '.join(s[:80] for s in content_samples[:3])}"
        zh = f"用户有以下习惯模式：{'、'.join(s[:80] for s in content_samples[:3])}"
    elif obs_type == ObservationType.PREFERENCE_SUMMARY:
        en = f"User prefers: {', '.join(s[:80] for s in content_samples[:3])}"
        zh = f"用户偏好：{'、'.join(s[:80] for s in content_samples[:3])}"
    elif obs_type == ObservationType.KNOWLEDGE_SYNTHESIS:
        en = f"User knowledge/works with: {', '.join(s[:80] for s in content_samples[:3])}"
        zh = f"用户知识/工作涉及：{'、'.join(s[:80] for s in content_samples[:3])}"
    else:
        en = f"Observation from {len(facts)} facts in {category}: {', '.join(s[:80] for s in content_samples[:2])}"
        zh = f"从{category}类别的{len(facts)}条记忆中观察到：{'、'.join(s[:80] for s in content_samples[:2])}"

    return en, zh
