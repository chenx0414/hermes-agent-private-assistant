"""Memory Quality Scoring Service.

Provides multi-dimensional quality scoring for memory facts:
  - Atomicity: how well the fact captures a single atomic piece of information
  - Retrievability: how findable the fact is given the retrieval infrastructure
  - Privacy Risk: likelihood the fact contains sensitive information
  - Expiry Risk: how close the fact is to becoming outdated
  - Confidence: how reliable the fact's content is

Used by the Dream Cycle's quality_score phase and exposed via diagnose_query.
"""

from __future__ import annotations

import json
import logging
import re
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any

logger = logging.getLogger(__name__)

# ---------------------------------------------------------------------------
# Patterns
# ---------------------------------------------------------------------------

_PRIVACY_PATTERNS: list[tuple[str, str]] = [
    # (regex, description)
    (r"\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}\b", "email"),
    (r"\b\d{3}[-.]?\d{4}[-.]?\d{4}\b", "phone_number"),
    (r"\b\d{15,19}\b", "credit_card_or_id"),
    (r"\b(sk-[a-zA-Z0-9_-]{20,})\b", "api_key"),
    (r"\b(eyJ[a-zA-Z0-9_-]{10,})\b", "jwt_token"),
    (r"\bpassword\s*[:=]\s*\S+", "password_inline"),
    (r"\b\d{6}(19|20)\d{2}(0[1-9]|1[0-2])(0[1-9]|[12]\d|3[01])\d{3}[\dXx]\b", "cn_id_number"),
    (r"\b(1[3-9]\d)\d{4}\d{4}\b", "cn_mobile_full"),
]

# Keywords indicating temporary/transient facts
_TEMPORARY_KEYWORDS = {
    "今天", "明天", "昨天", "本周", "下周", "上周", "这个月", "下个月",
    "今晚", "明早", "暂时", "当前", "目前", "现在", "最近",
    "today", "tomorrow", "yesterday", "this week", "next week",
    "currently", "temporarily", "right now",
}

# Keywords indicating high-value durable facts
_DURABLE_KEYWORDS = {
    "喜欢", "偏好", "习惯", "总是", "经常", "擅长", "专业", "工作",
    "住在", "家乡", "生日", "毕业", "家庭成员", " allergic",
    "prefer", "always", "usually", "skilled", "graduated", "lives in",
}

# Noise keywords — facts that look like filler
_NOISE_KEYWORDS = {
    "好的", "收到", "明白", "知道了", "ok", "okay", "got it",
    "嗯", "哦", "啊", "哈哈", "呵呵",
}


# ---------------------------------------------------------------------------
# Data class
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class MemoryQualityScores:
    """Multi-dimensional quality scores for a single memory fact."""

    stream_id: int
    version_id: int
    category_code: str
    atomicity: float          # 0.0 - 1.0, higher = more focused
    retrievability: float     # 0.0 - 1.0, higher = easier to find
    privacy_risk: float       # 0.0 - 1.0, higher = more risky
    expiry_risk: float        # 0.0 - 1.0, higher = closer to expiry
    confidence: float         # 0.0 - 1.0, higher = more reliable
    overall: float            # 0.0 - 1.0, weighted composite
    flags: tuple[str, ...] = ()  # Warning flags (noise, duplicate_risk, etc.)

    def to_dict(self) -> dict[str, Any]:
        return {
            "stream_id": self.stream_id,
            "version_id": self.version_id,
            "category_code": self.category_code,
            "atomicity": round(self.atomicity, 3),
            "retrievability": round(self.retrievability, 3),
            "privacy_risk": round(self.privacy_risk, 3),
            "expiry_risk": round(self.expiry_risk, 3),
            "confidence": round(self.confidence, 3),
            "overall": round(self.overall, 3),
            "flags": list(self.flags),
        }


# ---------------------------------------------------------------------------
# Quality scorer
# ---------------------------------------------------------------------------


class MemoryQualityScorer:
    """Scores memory facts across five quality dimensions.

    Designed to be called from:
    - Dream Cycle quality_score phase (batch scoring)
    - Provider write path (single memory scoring)
    - diagnose_query (exposing quality alongside retrieval results)
    """

    # Weights for overall composite score
    _WEIGHTS = {
        "atomicity": 0.20,
        "retrievability": 0.25,
        "privacy_risk": -0.15,   # Negative: higher privacy risk lowers overall
        "expiry_risk": -0.10,    # Negative: higher expiry risk lowers overall
        "confidence": 0.30,
    }

    def score_memory(self, row: dict[str, Any]) -> MemoryQualityScores:
        """Score a single memory fact from a DB row dict."""
        stream_id = int(row.get("stream_id", 0))
        version_id = int(row.get("version_id", 0))
        category_code = str(row.get("category_code", "general"))

        # Extract content text
        content_text = self._extract_content_text(row)
        summary = str(row.get("summary", "") or "")
        title = str(row.get("title", "") or "")
        full_text = f"{title} {summary} {content_text}"

        # Compute dimensions
        atomicity = self.score_atomicity(full_text, row)
        retrievability = self.score_retrievability(row)
        privacy_risk = self.score_privacy_risk(full_text, category_code, row)
        expiry_risk = self.score_expiry_risk(row, category_code)
        confidence = self.score_confidence(row)

        # Detect flags
        flags = self._detect_flags(full_text, row)

        # Weighted composite (adjusting for negative weights)
        overall = (
            atomicity * abs(self._WEIGHTS["atomicity"])
            + retrievability * abs(self._WEIGHTS["retrievability"])
            + (1.0 - privacy_risk) * abs(self._WEIGHTS["privacy_risk"])
            + (1.0 - expiry_risk) * abs(self._WEIGHTS["expiry_risk"])
            + confidence * abs(self._WEIGHTS["confidence"])
        ) / sum(abs(w) for w in self._WEIGHTS.values())

        return MemoryQualityScores(
            stream_id=stream_id,
            version_id=version_id,
            category_code=category_code,
            atomicity=min(1.0, max(0.0, atomicity)),
            retrievability=min(1.0, max(0.0, retrievability)),
            privacy_risk=min(1.0, max(0.0, privacy_risk)),
            expiry_risk=min(1.0, max(0.0, expiry_risk)),
            confidence=min(1.0, max(0.0, confidence)),
            overall=min(1.0, max(0.0, overall)),
            flags=tuple(flags),
        )

    def score_batch(self, conn: Any, limit: int = 500) -> list[MemoryQualityScores]:
        """Score all current memory versions up to limit."""
        cursor = conn.execute(
            """
            SELECT
                m.stream_id, m.version_id, m.owner_user_id,
                m.title, m.summary, m.value_json,
                m.recorded_at, m.valid_from,
                m.confidence AS trust_score,
                m.subject_person_id, m.related_person_id,
                m.category_id,
                c.code AS category_code, c.name AS category_name,
                sp.display_name AS subject_display_name
            FROM current_memory_versions m
            JOIN memory_categories c ON c.id = m.category_id
            LEFT JOIN persons sp ON sp.id = m.subject_person_id
            ORDER BY m.recorded_at DESC
            LIMIT ?
            """,
            (limit,),
        )
        columns = [desc[0] for desc in cursor.description]
        scores: list[MemoryQualityScores] = []
        for row_tuple in cursor.fetchall():
            row = dict(zip(columns, row_tuple))
            try:
                scores.append(self.score_memory(row))
            except Exception:
                continue
        return scores

    # ---- Dimension scorers ----

    def score_atomicity(self, text: str, row: dict[str, Any]) -> float:
        """Score how atomic (single-fact-focused) the memory is.

        High atomicity: short, focused, mentions 1-2 entities.
        Low atomicity: long, mentions many distinct entities or topics.
        """
        if not text or len(text) < 3:
            return 0.3  # Too short to evaluate

        text_len = len(text)

        # Ideal: 15-80 chars (focused fact)
        if 15 <= text_len <= 80:
            length_score = 1.0
        elif text_len < 15:
            length_score = 0.6  # Too short, may lack context
        elif text_len <= 200:
            length_score = 0.7
        else:
            length_score = 0.3  # Too long, likely multiple facts

        # Count distinct named entities as a proxy for topic count
        entity_count = 0
        # Count capitalized words as person/place proxies
        caps_words = len(re.findall(r"\b[A-Z][a-z]{2,}\b", text))
        entity_count += caps_words

        # Count CJK proper names (simple heuristic: 2-3 char sequences)
        cjk_names = len(re.findall(r"[一-鿿]{2,3}", text))
        entity_count += min(cjk_names, 5)  # Cap to avoid penalizing Chinese text

        entity_score = 1.0 if entity_count <= 2 else (0.7 if entity_count <= 4 else 0.3)

        return (length_score * 0.5 + entity_score * 0.5)

    def score_retrievability(self, row: dict[str, Any]) -> float:
        """Score how findable this memory is.

        High: has subject person, category, descriptive title/summary, indexed.
        Low: missing subject, vague title, uncategorized, unindexed.
        """
        score = 0.5  # Baseline

        # Has subject person — large boost
        if row.get("subject_person_id"):
            score += 0.25

        # Has meaningful title or summary
        title = str(row.get("title", "") or "")
        summary = str(row.get("summary", "") or "")
        if len(title) > 2:
            score += 0.1
        if len(summary) > 5:
            score += 0.1

        # Has tags or keywords
        value_json = row.get("value_json")
        if isinstance(value_json, str):
            try:
                value_json = json.loads(value_json)
            except (json.JSONDecodeError, TypeError):
                value_json = {}
        if isinstance(value_json, dict):
            tags = value_json.get("tags", [])
            if tags and len(tags) > 0:
                score += 0.05

        return min(1.0, score)

    def score_privacy_risk(self, text: str, category_code: str, row: dict[str, Any]) -> float:
        """Score the privacy risk of this memory.

        High risk: contains emails, phone numbers, API keys, ID numbers.
        Sensitive categories (health, contact) get elevated baseline.
        """
        risk = 0.0

        # Pattern-based detection
        for pattern, ptype in _PRIVACY_PATTERNS:
            if re.search(pattern, text, re.IGNORECASE):
                risk += 0.25

        # Category-based baseline
        if category_code in ("health", "health_status"):
            risk += 0.15
        elif category_code == "contact":
            risk += 0.2

        # Check content for explicit sensitive markers
        sensitive_markers = ["密码", "password", "token", "secret", "密钥"]
        for marker in sensitive_markers:
            if marker.lower() in text.lower():
                risk += 0.15
                break

        return min(1.0, risk)

    def score_expiry_risk(self, row: dict[str, Any], category_code: str) -> float:
        """Score how close this memory is to expiry.

        High risk: contains temporary keywords, old timestamp, short-TTL category.
        Low risk: durable fact keywords, recent timestamp, long-TTL category.
        """
        risk = 0.3  # Baseline

        # Category TTL impact
        _CATEGORY_TTL_DAYS = {
            "temporary_state": 7, "health_status": 30, "health": 30,
            "preference": 90, "interest": 90, "skill": 90,
            "habit": 90, "tool_habit": 90, "project": 90,
            "work": 90, "personal_basic": 180, "relationship": 180,
        }
        ttl_days = _CATEGORY_TTL_DAYS.get(category_code, 90)

        # Age factor
        recorded_at = row.get("recorded_at")
        if recorded_at:
            try:
                dt_str = str(recorded_at).replace("Z", "+00:00")
                if "T" in dt_str:
                    recorded_dt = datetime.fromisoformat(dt_str)
                else:
                    recorded_dt = datetime.strptime(dt_str[:10], "%Y-%m-%d").replace(tzinfo=timezone.utc)
                age_days = (datetime.now(timezone.utc) - recorded_dt).days
                elapsed_ratio = age_days / ttl_days if ttl_days > 0 else 1.0
                risk += elapsed_ratio * 0.4
            except (ValueError, TypeError):
                pass

        # Temporary keyword detection
        content_text = self._extract_content_text(row)
        text_lower = content_text.lower()
        temp_hits = sum(1 for kw in _TEMPORARY_KEYWORDS if kw.lower() in text_lower)
        if temp_hits >= 2:
            risk += 0.2
        elif temp_hits == 1:
            risk += 0.1

        # Durable keyword bonus (reduces risk)
        durable_hits = sum(1 for kw in _DURABLE_KEYWORDS if kw.lower() in text_lower)
        if durable_hits >= 1:
            risk -= 0.15

        return min(1.0, max(0.0, risk))

    def score_confidence(self, row: dict[str, Any]) -> float:
        """Score confidence in this memory's content accuracy.

        High: high trust_score, LLM-extracted, recent, user-confirmed.
        Low: low trust_score, regex-extracted, very old, never accessed.
        """
        confidence = 0.5  # Baseline

        # Trust score from DB
        trust = float(row.get("trust_score", 0) or row.get("confidence", 0) or 0.5)
        confidence += trust * 0.3

        # Has subject person (more structured = more reliable)
        if row.get("subject_person_id"):
            confidence += 0.1

        # Category has value
        if row.get("category_code"):
            confidence += 0.05

        # Has both en and zh content
        value_json = row.get("value_json")
        if isinstance(value_json, str):
            try:
                value_json = json.loads(value_json)
            except (json.JSONDecodeError, TypeError):
                value_json = {}
        if isinstance(value_json, dict):
            content = value_json.get("content", {})
            if isinstance(content, dict) and content.get("en") and content.get("zh"):
                confidence += 0.05

        return min(1.0, confidence)

    # ---- Helpers ----

    def _extract_content_text(self, row: dict[str, Any]) -> str:
        """Extract plain text content from a row's value_json."""
        value_json = row.get("value_json")
        if isinstance(value_json, str):
            try:
                value_json = json.loads(value_json)
            except (json.JSONDecodeError, TypeError):
                value_json = {}
        if isinstance(value_json, dict):
            content = value_json.get("content", {})
            if isinstance(content, dict):
                return content.get("zh", "") or content.get("en", "") or ""
            if isinstance(content, str):
                return content
        return ""

    def _detect_flags(self, text: str, row: dict[str, Any]) -> list[str]:
        """Detect warning flags for a memory."""
        flags: list[str] = []

        text_lower = text.lower()

        # Noise check
        noise_hits = [kw for kw in _NOISE_KEYWORDS if kw.lower() == text_lower.strip()]
        if noise_hits:
            flags.append("noise")

        # Too short
        if len(text) < 10:
            flags.append("too_short")

        # Missing both subject and title (vague memory)
        if not row.get("subject_person_id") and not row.get("title"):
            flags.append("vague")

        # Potential duplicate risk: very similar to another memory
        # (lightweight check — full dedup is done by content_hash)

        return flags


# ---------------------------------------------------------------------------
# Dream Cycle quality_score phase integration
# ---------------------------------------------------------------------------


def run_quality_score_phase(conn: Any, limit: int = 500) -> dict[str, Any]:
    """Run quality scoring on all current memories.

    Designed to be called as a Dream Cycle phase or standalone.
    Returns summary statistics.
    """
    scorer = MemoryQualityScorer()
    scores = scorer.score_batch(conn, limit=limit)

    if not scores:
        return {"scored": 0, "avg_overall": 0.0, "low_quality_count": 0, "high_risk_count": 0}

    avg_overall = sum(s.overall for s in scores) / len(scores)
    low_quality = [s for s in scores if s.overall < 0.4]
    high_risk = [s for s in scores if s.privacy_risk > 0.5]

    return {
        "scored": len(scores),
        "avg_overall": round(avg_overall, 3),
        "low_quality_count": len(low_quality),
        "high_risk_count": len(high_risk),
        "low_quality_ids": [s.stream_id for s in low_quality[:10]],
        "high_risk_ids": [s.stream_id for s in high_risk[:10]],
    }
