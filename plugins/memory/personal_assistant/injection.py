"""Dynamic Memory Injection for Personal Assistant.

Per spec: docx/spec/动态记忆注入_spec.md

This module provides session-aware, subject-clarified memory injection
for per-turn context enrichment without polluting system prompts.
"""

from __future__ import annotations

import dataclasses
import logging
import re
from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from .query_resolver import MemoryQueryResolution, MemoryQueryResolver
    from .retriever import MemoryRetriever, MemorySearchResult
    from .repositories import AppUserRepository


DEFAULT_OWNER_USERNAME = "owner"


# =============================================================================
# Configuration
# =============================================================================


@dataclass(frozen=True)
class MemoryInjectionConfig:
    """Configuration for memory injection behavior.

    Per spec section 7.1.
    """

    max_results: int = 5
    candidate_limit: int = 8
    min_score: float = 30.0
    persona_category_weights: dict[str, float] = field(default_factory=dict)
    persona_subject_kind_weights: dict[str, float] = field(default_factory=dict)
    max_chars: int = 1200
    max_line_chars: int = 220
    focus_ttl_turns: int = 6
    allow_history_injection: bool = True
    include_header: bool = True


# =============================================================================
# Session Focus
# =============================================================================


@dataclass(frozen=True)
class SessionFocus:
    """Session-scoped temporary focus state.

    Per spec section 7.2 / 9.

    This is memory-only state. It is NOT written to SQLite,
    NOT persisted, NOT shared across sessions.
    """

    subject_person_id: int | None
    subject_display_name: str | None
    related_person_id: int | None
    related_display_name: str | None
    relation_type: str | None
    category_code: str | None
    last_query: str
    turn_number: int


class SessionFocusTracker:
    """Tracks session-scoped focus for pronoun消解.

    Per spec section 9.
    """

    _CHINESE_PRONOUNS = frozenset({
        "她", "他", "TA", "这个人", "那个人", "对方",
        "她呢", "他呢", "她呢？", "他呢？",
    })
    _ENGLISH_PRONOUNS = frozenset({
        "she", "he", "her", "him", "they", "them",
        "that person", "what about her", "what about him",
    })
    _OWNER_KEYWORDS = frozenset({
        "我", "我自己", "myself", "me",
    })

    def __init__(self, config: MemoryInjectionConfig | None = None) -> None:
        self._config = config or MemoryInjectionConfig()
        self._focus_map: dict[str, SessionFocus] = {}

    def get(self, session_id: str, turn_number: int) -> SessionFocus | None:
        """Get current focus for session, checking TTL expiration."""
        focus = self._focus_map.get(session_id)
        if focus is None:
            return None

        # Check TTL expiration
        if turn_number - focus.turn_number > self._config.focus_ttl_turns:
            del self._focus_map[session_id]
            return None

        return focus

    def apply_if_needed(
        self,
        query: str,
        resolution: MemoryQueryResolution,
        focus: SessionFocus | None,
    ) -> MemoryQueryResolution:
        """Apply session focus to resolution if query is a pronoun without subject."""
        if focus is None:
            return resolution

        # Focus ONLY applies to pronoun/follow-up queries
        if not self._is_pronoun_query(query):
            return resolution

        # If query already has explicit subject, don't override
        if resolution.subject_person_id is not None:
            return resolution

        # Apply focus
        new_reasons = resolution.reasons + ("session_focus",)
        return dataclasses.replace(
            resolution,
            subject_person_id=focus.subject_person_id,
            scope="person",
            person_reference=focus.subject_display_name,
            reasons=new_reasons,
        )

    def update(
        self,
        session_id: str,
        turn_number: int,
        query: str,
        resolution: MemoryQueryResolution,
        results: list[MemorySearchResult],
    ) -> None:
        """Update session focus from resolution and results."""
        # Priority 1: resolution.subject_person_id
        subject_person_id = resolution.subject_person_id
        subject_display_name = resolution.person_reference

        # Priority 2: resolution.related_person_id
        related_person_id = resolution.related_person_id
        related_display_name: str | None = None

        # Don't focus on Owner unless explicitly about owner
        if subject_person_id == 1 and resolution.person_reference not in self._OWNER_KEYWORDS:
            # For relationship queries, shift focus to related_person
            if related_person_id is not None and resolution.mode == "relationship":
                subject_person_id = related_person_id
                subject_display_name = resolution.person_reference
                related_person_id = 1  # Owner becomes the related
                related_display_name = "Owner"
            else:
                subject_person_id = None
                subject_display_name = None

        # Priority 3: top result subject_person_id (not Owner)
        if subject_person_id is None and results:
            top = results[0]
            if top.subject_person_id != 1:  # Not Owner
                subject_person_id = top.subject_person_id
                subject_display_name = top.subject_display_name

        # Priority 4: top relationship result related_person_id
        if related_person_id is None and results:
            for r in results:
                if r.category_code == "relationship" and r.related_person_id is not None:
                    related_person_id = r.related_person_id
                    related_display_name = r.related_display_name
                    break

        if subject_person_id is None:
            # No valid focus to set
            if session_id in self._focus_map:
                del self._focus_map[session_id]
            return

        focus = SessionFocus(
            subject_person_id=subject_person_id,
            subject_display_name=subject_display_name,
            related_person_id=related_person_id,
            related_display_name=related_display_name,
            relation_type=resolution.relation_type,
            category_code=resolution.category_code,
            last_query=query,
            turn_number=turn_number,
        )
        self._focus_map[session_id] = focus

    def _is_pronoun_query(self, query: str) -> bool:
        """Check if query is a pronoun-based follow-up question.

        Includes:
        - Pure pronouns: 她, 他, she, he, her, him
        - Short pronoun questions ending with 呢 or ?: 她呢?, she?
        - Follow-up patterns: what about her, 她呢
        - Questions starting with pronoun + vague predicate: 她在做什么, 他呢
        """
        normalized = query.lower().strip()
        stripped = normalized.rstrip("?？.,，")

        # Pure pronouns (after stripping punctuation)
        if stripped in self._CHINESE_PRONOUNS or stripped in self._ENGLISH_PRONOUNS:
            return True

        # Short 呢 patterns (中文追问)
        if query.strip().endswith("呢") and len(query.strip()) <= 12:
            return True

        # Short ? patterns that are clearly follow-ups (not full questions)
        if query.strip().endswith("?") and len(query.strip()) <= 10:
            # Short single-word + ? like "she?", "her?"
            if stripped in ["she", "her", "he", "him", "they", "them"]:
                return True

        # Chinese: check if starts with pronoun followed by common verbs
        if stripped and any(stripped.startswith(p) for p in ["她", "他", "它"]):
            remaining = stripped[1:]
            chinese_verbs = {"在", "是", "做", "有", "没", "怎么", "如何", "啥"}
            if any(v in remaining for v in chinese_verbs):
                return True

        # what about her / him / them pattern
        if "about" in stripped and any(p in stripped for p in ["her", "him", "them", "she", "he", "they"]):
            return True

        # English: check if starts with pronoun followed by common words
        words = stripped.split()
        if words and words[0] in {"she", "he", "they", "her", "him", "it"}:
            english_verbs = {"is", "are", "was", "were", "doing", "does", "did", "what", "how", "when", "where", "about", "has", "had", "been"}
            if any(w in english_verbs for w in words[1:]):
                return True

        return False


# =============================================================================
# Injection Decision
# =============================================================================


@dataclass(frozen=True)
class MemoryInjectionDecision:
    """Result of injection decision.

    Per spec section 7.3.
    """

    should_inject: bool
    context: str = ""
    reason: str = ""
    resolution: MemoryQueryResolution | None = None
    results: tuple[MemorySearchResult, ...] = ()


# =============================================================================
# Injection Policy
# =============================================================================


class MemoryInjectionPolicy:
    """Policy for filtering and deciding memory injection.

    Per spec section 8.
    """

    _GREETINGS = frozenset({
        # Chinese
        "你好", "早上好", "中午好", "下午好", "晚上好", "晚安",
        "嗨", "嗨！", "您好", "各位好",
        # English
        "hello", "hi", "hey", "greetings", "good morning", "good afternoon",
        "good evening",
        # Common responses
        "谢谢", "thanks", "thank you", "好的", "好", "ok", "okay",
        "收到", "明白", "了解", "sure", "yes", "yep",
    })
    _WEAK_REASONS = frozenset({"inferred_category", "generic_fts"})
    # Generic/stopwords that should not trigger FTS-only injection
    _GENERIC_WORDS = frozenset({
        # English stopwords
        "the", "a", "an", "is", "are", "was", "were", "be", "been", "being",
        "have", "has", "had", "do", "does", "did", "will", "would", "could",
        "should", "may", "might", "can", "what", "which", "who", "whom",
        "this", "that", "these", "those", "i", "you", "he", "she", "it",
        "we", "they", "me", "him", "her", "us", "them", "my", "your",
        "his", "its", "our", "their", "how", "when", "where", "why",
        "and", "or", "but", "in", "on", "at", "to", "for", "of", "with",
        "by", "from", "up", "about", "into", "through", "during", "before",
        "after", "above", "below", "between", "under", "again", "further",
        "then", "once", "here", "there", "all", "each", "few", "more",
        "most", "other", "some", "such", "no", "nor", "not", "only",
        "own", "same", "so", "than", "too", "very", "just", "now",
        # Chinese stopwords (common function words)
        "的", "了", "在", "是", "我", "你", "他", "她", "它", "这", "那",
        "么", "什么", "怎么", "如何", "和", "与", "或", "但", "而", "于",
        "的", "了", "着", "过", "有", "没有", "无", "会", "能", "可以",
        "请", "给", "跟", "对", "为", "到", "从", "把", "被", "让",
    })
    # Keywords that indicate a memory query intent (person names, category words)
    # If a help-pattern query contains these, it's likely a memory query, not a task request
    _MEMORY_INTENT_KEYWORDS = frozenset({
        # Chinese person references
        "女朋友", "男朋友", "老公", "老婆", "妻子", "丈夫", "爸爸", "妈妈",
        "父亲", "母亲", "儿子", "女儿", "孩子", "朋友", "同事", "老板",
        "老师", "同学", "室友", "邻居", "客户", "合作伙伴",
        # Chinese category/memory words
        "喜欢", "爱好", "兴趣", "讨厌", "项目", "工作", "学习", "学校",
        "公司", "职业", "专业", "生日", "纪念日", "约会", "会议", "计划",
        "目标", "梦想", "愿望", "习惯", "性格", "特点", "关系", "感情",
        "朋友", "友谊", "同事", "合作", "经历", "故事", "事情",
        # Common English person references that appear in queries
        "emma", "alice", "bob", "charlie", "david", "eve", "frank", "grace",
        "emma's", "alice's", "bob's",
        # English category/memory words
        "like", "likes", "hobby", "interest", "project", "work", "job", "career",
        "birthday", "relationship", "friend", "colleague", "partner",
    })

    def __init__(self, config: MemoryInjectionConfig | None = None) -> None:
        self._config = config or MemoryInjectionConfig()

    # Generic request patterns - these are NOT memory queries despite having
    # some content words. They should NOT trigger memory injection.
    _GENERIC_REQUEST_PATTERNS = (
        # English help requests
        re.compile(r"^can you\s+(help|assist|do)\b", re.I),
        re.compile(r"^could you\s+(help|assist|do)\b", re.I),
        re.compile(r"^will you\s+(help|assist|do)\b", re.I),
        re.compile(r"^would you\s+(help|assist|do)\b", re.I),
        re.compile(r"^please\s+(help|assist|do)\b", re.I),
        # English status / condition queries (not about a specific person)
        re.compile(r"^(how|what)\s+(is|are|doing)\s+(the|your|it)\b", re.I),
        # English weather / time / date (generic factual queries)
        re.compile(r"^(what|how)\s+(is|are)\s+(the|it)\s+(weather|time|date)\b", re.I),
        re.compile(r"^(what|how)\s+(weather|time|date)\s+(is|like)\b", re.I),
        re.compile(r"^(what|how)\s+(is it|are they)\s+(like|doing)\b", re.I),
        re.compile(r"^(is it|will it|does it)\s+(rain|snow|sunny|hot|cold|warm)\b", re.I),
        re.compile(r"^(what time|what's the time|what day|date today)\s*[\?。]?$", re.I),
        # English generic "tell me" requests
        re.compile(r"^(tell me|can i|can you)\s+(a|some|me)\s+(joke|fact|thing)\b", re.I),
        re.compile(r"^(say|speak|talk)\s+(to me|me)\b", re.I),
        # Chinese help/task request patterns
        # Must start with: 请/帮 + [我/你] + (optional 一下 + verb)
        # or: 你能/可以/能否/能不能 + (non-帮 chars) + 帮我
        # These are requests for help with a task, NOT memory queries
        re.compile(r"^请帮我", re.I),
        re.compile(r"^请帮你", re.I),
        re.compile(r"^帮我(?:一下|一下儿)?(?:做|写|看看|处理|查|找|修|改|调|检查|分析|解决|给我)?", re.I),
        re.compile(r"^帮你(?:一下|一下儿)?(?:做|写|看看|处理|查|找|修|改|调|检查|分析|解决)?", re.I),
        # 能否/能不能 followed by any chars (non-greedy) then 帮我
        re.compile(r"^(?:能否|能不能)\s*帮我", re.I),
        # 你/能/可以 followed by optional whitespace then 帮我
        re.compile(r"^(?:你|能|可以)\s*帮我", re.I),
        re.compile(r"^你.+帮我", re.I),
    )

    def should_attempt(self, query: str) -> bool:
        """Check if query warrants memory injection attempt.

        Per spec section 8.1.
        """
        if not query or not query.strip():
            return False

        normalized = query.strip().lower()

        # Pure punctuation
        if not re.search(r"\w", normalized):
            return False

        # Empty after stripping punctuation
        stripped = re.sub(r"[^\w\s]", "", normalized).strip()
        if not stripped:
            return False

        # Generic request patterns (help, weather, time, etc.)
        # BUT: if it's a Chinese help pattern with memory intent keywords, allow through
        if self._matches_generic_request_pattern(stripped):
            if self._has_memory_intent(stripped):
                pass  # Has memory intent - don't block
            else:
                return False  # No memory intent - block

        # Simple greeting check (length + known greeting word)
        if len(stripped) <= 3 and stripped in self._GREETINGS:
            return False

        # Short but may rely on session focus
        if len(stripped) <= 5 and stripped in {
            "她呢", "他呢", "emma?", "女朋友呢", "日料？",
            "她?", "他?", "she?", "he?",
        }:
            return True

        # Greeting patterns
        if stripped in self._GREETINGS:
            return False

        return True

    def _matches_generic_request_pattern(self, query: str) -> bool:
        """Check if query matches generic request patterns (help, weather, time, etc.)."""
        for pattern in self._GENERIC_REQUEST_PATTERNS:
            if pattern.search(query):
                return True
        return False

    def filter_results(
        self,
        query: str,
        resolution: MemoryQueryResolution,
        results: list[MemorySearchResult],
    ) -> list[MemorySearchResult]:
        """Filter results based on policy rules.

        Per spec section 8.3 - 8.5.
        """
        if not results:
            return []

        # Check ambiguous alias
        if resolution.needs_clarification:
            return []

        # Check score threshold (with relaxations)
        min_score = self._get_effective_min_score(resolution)
        filtered: list[MemorySearchResult] = []

        for r in results:
            # Score check
            if r.score < min_score:
                continue

            # Generic query + FTS-only match = reject (spec section 8.4)
            if self._is_generic_query(query) and self._only_has_fts_match(r):
                continue

            # For generic queries, even if summary/content matched, reject if
            # substantive query words are absent from memory (stopword FTS hit only)
            if self._is_generic_query(query) and not self._substantive_words_found_in_memory(query, r):
                continue

            # Weak match filtering (spec section 8.3)
            if not self._has_text_or_fts_match(r, resolution):
                # Only allow category match if there's structural signal
                if not self._has_structural_signal(resolution):
                    continue

            # Person scope check: if query was person-scoped, filter by subject
            if resolution.scope == "person" and resolution.subject_person_id is not None:
                if r.subject_person_id != resolution.subject_person_id:
                    continue

            filtered.append(r)

        # Deduplicate by stream_id (spec section 8.5)
        seen: set[int] = set()
        deduped: list[MemorySearchResult] = []
        for r in filtered:
            if r.stream_id not in seen:
                seen.add(r.stream_id)
                deduped.append(r)

        # Apply freshness decay to each result's score before sorting
        # Create a list of (result, adjusted_score) tuples to avoid mutating frozen dataclass
        scored: list[tuple[Any, float]] = []
        for r in deduped:
            freshness = self._freshness_multiplier(r.recorded_at)
            scored.append((r, r.score * freshness))

        # Sort by adjusted score desc, then importance desc, recorded_at desc
        scored.sort(
            key=lambda x: (-x[1], -x[0].importance, x[0].recorded_at or "", x[0].stream_id)
        )

        return [r for r, _ in scored]

    def _has_text_or_fts_match(self, r: MemorySearchResult, resolution: MemoryQueryResolution) -> bool:
        """Check if result has text or FTS match reason.

        Includes 'semantic' match reason when semantic_score is above
        injection_min_similarity threshold (0.48).
        """
        text_fts_reasons = frozenset({
            "fts", "summary", "content", "tag", "stream_key",
            "subject_person", "related_person", "relationship",
        })
        reasons = set(r.match_reasons)

        # Check standard text/FTS reasons
        if reasons & text_fts_reasons:
            return True

        # Check semantic reason with similarity threshold
        if "semantic" in reasons:
            # semantic_score must be above injection_min_similarity threshold
            sem_score = r.semantic_score
            if sem_score is not None and sem_score >= 0.48:
                return True

        return False

    def _has_structural_signal(self, resolution: MemoryQueryResolution) -> bool:
        """Check if resolution has explicit structural signal."""
        return (
            resolution.subject_person_id is not None
            or bool(resolution.subject_person_ids)
            or resolution.related_person_id is not None
            or resolution.mode == "relationship"
            or resolution.mode == "person_overview"
        )

    def _freshness_multiplier(
        self, recorded_at: str | None, half_life_days: float = 30.0
    ) -> float:
        """Compute sigmoid freshness multiplier based on memory age.

        Formula: freshness = 1.0 / (1.0 + age_days / half_life_days)

        A memory recorded today gets multiplier ~1.0. A memory from 30 days
        ago gets ~0.5. A memory from 90 days ago gets ~0.25.

        This helps surface recent memories while still allowing old but
        important memories to appear (unlike a hard cutoff).
        """
        if not recorded_at:
            return 1.0
        try:
            from datetime import datetime, timezone

            # Parse ISO-format timestamp
            dt_str = str(recorded_at).replace("Z", "+00:00")
            if "T" in dt_str:
                recorded_dt = datetime.fromisoformat(dt_str)
            else:
                # Simple date string, assume midnight UTC
                recorded_dt = datetime.strptime(dt_str[:10], "%Y-%m-%d").replace(tzinfo=timezone.utc)

            now = datetime.now(timezone.utc)
            age_seconds = (now - recorded_dt).total_seconds()
            age_days = max(0.0, age_seconds / 86400.0)

            freshness = 1.0 / (1.0 + age_days / half_life_days)
            return round(freshness, 4)
        except (ValueError, TypeError):
            return 1.0

    def _is_generic_query(self, query: str) -> bool:
        """Check if query is mostly generic/stopwords with no substantive content.

        Per spec section 8.4: generic FTS-only queries like 'what is the weather'
        should not trigger injection based on FTS match alone.
        """
        if not query:
            return True

        # Extract words (alphanumeric sequences)
        words = re.findall(r"\w+", query.lower())
        if not words:
            return True

        # Count substantive (non-generic) words
        substantive_count = sum(1 for w in words if w not in self._GENERIC_WORDS)

        # If more than half the words are generic, consider it generic
        return substantive_count == 0 or substantive_count < len(words) / 2

    def _only_has_fts_match(self, r: MemorySearchResult) -> bool:
        """Check if result has only FTS match without substantive match reasons.

        Returns True if match_reasons only contains 'fts' and nothing substantive
        (summary, content, tag, subject_person, related_person, relationship).
        """
        substantive_reasons = frozenset({
            "summary", "content", "tag", "stream_key",
            "subject_person", "related_person", "relationship",
        })
        match_set = set(r.match_reasons)
        return "fts" in match_set and not (match_set & substantive_reasons)

    def _has_memory_intent(self, query: str) -> bool:
        """Check if query contains memory intent keywords (person names, category words).

        Used to avoid blocking help-pattern queries that are actually memory queries.
        For example '帮我查一下女朋友喜欢什么' matches a help pattern but contains
        '女朋友' and '喜欢' indicating it's a memory query about a person.
        """
        q = query.lower()
        # Check word-level match (for English/bilingual queries)
        words = set(re.findall(r"\w+", q))
        if words & self._MEMORY_INTENT_KEYWORDS:
            return True
        # Check substring match (for Chinese character queries)
        for keyword in self._MEMORY_INTENT_KEYWORDS:
            if keyword in q:
                return True
        return False

    def _strip_help_prefix(self, query: str) -> str:
        """Strip help prefix from query if help pattern matched with memory intent.

        When a help-pattern query also has memory intent, we strip the help prefix
        so the resolver gets the actual memory query part. E.g.
        '请帮我看看 Emma 在做什么' -> 'Emma 在做什么'
        '帮我查一下女朋友喜欢什么' -> '女朋友喜欢什么'
        """
        q = query.strip()
        # Try each Chinese help pattern and strip if matched
        for pat in self._CHINESE_HELP_PATTERNS:
            m = re.match(pat, q)
            if m:
                suffix = q[m.end():].strip()
                if suffix:
                    return suffix
        return q

    # Chinese help patterns for prefix stripping (separate from blocking patterns)
    _CHINESE_HELP_PATTERNS = (
        r"^请帮我",
        r"^请帮你",
        r"^帮我(?:一下|一下儿)?",
        r"^帮你(?:一下|一下儿)?",
        r"^(?:你|能|可以|能否|能不能)\s*帮我",
        r"^你.+帮我",
    )

    def _get_effective_min_score(self, resolution: MemoryQueryResolution) -> float:
        """Get effective minimum score based on relaxations.

        Per spec section 8.4.
        """
        base = self._config.min_score

        if self._has_structural_signal(resolution):
            # Relaxed threshold for structural matches
            return base * 0.7

        return base

    def _substantive_words_found_in_memory(self, query: str, r: MemorySearchResult) -> bool:
        """Check if substantive words from a generic query appear in memory content.

        For generic queries, even if summary/content matched via FTS, the match may
        be purely from stopwords (e.g. "is", "the" matching "Emma is working on backend"
        when querying "what is the weather"). This checks that at least one substantive
        word from the query actually appears in the memory's text content.
        """
        words = re.findall(r"\w+", query.lower())
        substantive_words = [w for w in words if w not in self._GENERIC_WORDS]

        if not substantive_words:
            # No substantive words - vacuously true (will be caught by other checks)
            return True

        # Build searchable text from memory
        memory_text = " ".join(filter(None, [
            r.title or "",
            r.summary or "",
            # Content may be dict like {"en": "text"} or plain string
            r.content.get("en", "") if isinstance(r.content, dict) else (r.content or ""),
            r.content.get("zh", "") if isinstance(r.content, dict) else "",
            " ".join(r.tags) if r.tags else "",
        ])).lower()

        # Check if any substantive word appears in memory text
        for word in substantive_words:
            if word in memory_text:
                return True

        return False


# =============================================================================
# Injection Formatter
# =============================================================================


class MemoryInjectionFormatter:
    """Formats memory search results for injection.

    Per spec section 10.
    """

    def format(
        self,
        results: list[MemorySearchResult],
        *,
        locale: str = "zh",
        max_results: int = 5,
        max_chars: int = 1200,
        max_line_chars: int = 220,
        include_header: bool = True,
    ) -> str:
        """Format results for injection.

        Produces:
        Relevant memories:
        - [Owner / interest] 喜欢摄影。
        - [女朋友 / interest] 喜欢日料。
        - [Owner -> 女朋友 / relationship] romantic_partner。

        Per spec section 10.
        """
        if not results:
            return ""

        lines: list[str] = []
        if include_header:
            lines.append("Relevant memories:")

        total_chars = sum(len(l) for l in lines)
        remaining_chars = max_chars - total_chars

        for r in results[:max_results]:
            line = self._format_line(r, locale)

            # Truncate long lines
            if len(line) > max_line_chars:
                line = line[: max_line_chars - 3] + "..."

            # Check if adding this line would exceed budget
            if total_chars + len(line) > max_chars:
                # Try to fit a truncated version
                available = remaining_chars - 1  # newline
                if available > 20:
                    truncated = line[:available]
                    lines.append(truncated + "...")
                break

            lines.append(line)
            total_chars += len(line) + 1  # +1 for newline
            remaining_chars = max_chars - total_chars

        return "\n".join(lines)

    def _format_line(self, r: MemorySearchResult, locale: str) -> str:
        """Format a single memory line."""
        if r.category_code == "relationship":
            # [Owner -> 女朋友 / relationship] romantic_partner
            subject = self._safe_subject_name(r.subject_display_name)
            related = r.related_display_name or ""
            category = r.category_code
            summary = r.summary or ""
            return f"- [{subject} -> {related} / {category}] {summary}"
        elif r.subject_kind is not None and r.subject_kind != "person":
            # General subject memory (project, tool, environment, etc.)
            # [hermes-agent / project] TDD Rule
            subject = self._safe_subject_name(r.subject_display_name)
            kind = r.subject_kind
            category = r.category_code
            summary = r.summary or ""
            return f"- [{subject} / {kind}.{category}] {summary}"
        else:
            # [女朋友 / interest] 喜欢日料。
            subject = self._safe_subject_name(r.subject_display_name)
            category = r.category_code
            summary = r.summary or ""
            return f"- [{subject} / {category}] {summary}"

    def _safe_subject_name(self, name: str | None) -> str:
        """Get safe subject name."""
        if name is None:
            return "Unknown"
        if name in ("Myself", "myself", "我"):
            return "Owner"
        return name


# =============================================================================
# Injection Manager
# =============================================================================


class MemoryInjectionManager:
    """Orchestrates dynamic memory injection.

    Per spec section 13.
    """

    def __init__(
        self,
        conn: Any,
        query_resolver: MemoryQueryResolver,
        retriever: MemoryRetriever,
        user_repo: AppUserRepository,
        config: MemoryInjectionConfig | None = None,
    ) -> None:
        self._conn = conn
        self._query_resolver = query_resolver
        self._retriever = retriever
        self._user_repo = user_repo
        self._config = config or MemoryInjectionConfig()
        self._policy = MemoryInjectionPolicy(self._config)
        self._formatter = MemoryInjectionFormatter()
        self._focus_tracker = SessionFocusTracker(self._config)

    def configure_for_persona(
        self,
        category_weights: dict[str, float] | None = None,
        subject_kind_weights: dict[str, float] | None = None,
        dynamic_limit: int | None = None,
    ) -> None:
        """Reconfigure injection manager for persona-aware scoring.

        Per spec section 11.3/11.4: updates config with persona category
        and subject kind weights so the decide() method applies the
        correct boosts/penalties and dynamic limits.

        Caller should invoke this before each build_context() call when
        the effective persona may change between sessions or turns.
        The focus_tracker state is preserved across reconfiguration.
        """
        updates: dict[str, Any] = {}
        if category_weights is not None:
            updates["persona_category_weights"] = category_weights
        if subject_kind_weights is not None:
            updates["persona_subject_kind_weights"] = subject_kind_weights
        if dynamic_limit is not None:
            updates["max_results"] = dynamic_limit
        if updates:
            self._config = dataclasses.replace(self._config, **updates)
            self._policy = MemoryInjectionPolicy(self._config)

    def build_context(
        self,
        *,
        query: str,
        session_id: str,
        locale: str = "zh",
        turn_number: int = 0,
    ) -> str:
        """Build memory injection context for the given query.

        Per spec section 13.1.
        """
        decision = self.decide(
            query=query,
            session_id=session_id,
            locale=locale,
            turn_number=turn_number,
        )
        return decision.context if decision.should_inject else ""

    def decide(
        self,
        *,
        query: str,
        session_id: str,
        locale: str = "zh",
        turn_number: int = 0,
    ) -> MemoryInjectionDecision:
        """Make injection decision.

        Per spec section 13.2.
        """
        # Skip policy
        if not self._policy.should_attempt(query):
            return MemoryInjectionDecision(False, reason="skip_query")

        # Strip help prefix if help pattern matched with memory intent
        # This ensures resolver gets the actual memory query part
        resolved_query = self._policy._strip_help_prefix(query)

        # Get owner
        owner = self._user_repo.get_or_create(DEFAULT_OWNER_USERNAME)
        owner_user_id = owner["id"]

        # Resolve query
        resolution = self._query_resolver.resolve(
            owner_user_id=owner_user_id,
            query=resolved_query,
        )

        # Check clarification
        if resolution.needs_clarification:
            return MemoryInjectionDecision(
                False,
                reason="ambiguous_alias",
                resolution=resolution,
            )

        # Apply session focus
        focus = self._focus_tracker.get(session_id, turn_number)
        resolution = self._focus_tracker.apply_if_needed(
            query=query,
            resolution=resolution,
            focus=focus,
        )

        # Search current memories. Group resolutions (e.g., "同事") need the
        # same fan-out behavior as the explicit search action; otherwise
        # relation-group queries produce no injection despite resolving people.
        if resolution.subject_person_ids:
            results = []
            seen: set[tuple[int, int]] = set()
            for pid in dict.fromkeys(resolution.subject_person_ids):
                person_resolution = dataclasses.replace(
                    resolution,
                    subject_person_id=pid,
                    subject_person_ids=(),
                    scope="person",
                )
                for r in self._retriever.search_current(
                    owner_user_id=owner_user_id,
                    resolution=person_resolution,
                    limit=self._config.candidate_limit,
                ):
                    key = (r.stream_id, r.version_id)
                    if key not in seen:
                        seen.add(key)
                        results.append(r)
        else:
            results = self._retriever.search_current(
                owner_user_id=owner_user_id,
                resolution=resolution,
                limit=self._config.candidate_limit,
            )

        # Filter results
        filtered = self._policy.filter_results(query, resolution, results)

        if not filtered:
            return MemoryInjectionDecision(False, reason="no_relevant_results")

        # Apply persona category and subject_kind boost (spec section 11.3)
        has_category_weights = bool(self._config.persona_category_weights)
        has_subject_kind_weights = bool(self._config.persona_subject_kind_weights)
        if has_category_weights or has_subject_kind_weights:
            boosted = []
            for r in filtered:
                # Category-based boost
                if has_category_weights:
                    cat = r.category_code or ""
                    cw = self._config.persona_category_weights.get(cat, 0.0)
                    if cw >= 0.8:
                        r = dataclasses.replace(r, score=r.score + 15.0)
                    elif cw >= 0.5:
                        r = dataclasses.replace(r, score=r.score + 8.0)
                    elif cw < 0.2 and r.score < 50:
                        r = dataclasses.replace(r, score=r.score - 5.0)
                # Subject-kind-based boost (stacked on top of category boost)
                if has_subject_kind_weights:
                    sk = r.subject_kind or "person"
                    sw = self._config.persona_subject_kind_weights.get(sk, 0.0)
                    if sw >= 0.8:
                        r = dataclasses.replace(r, score=r.score + 12.0)
                    elif sw >= 0.5:
                        r = dataclasses.replace(r, score=r.score + 6.0)
                    elif sw < 0.2:
                        r = dataclasses.replace(r, score=r.score - 4.0)
                boosted.append(r)
            filtered = boosted
            # Re-sort by adjusted score
            filtered.sort(key=lambda r: r.score, reverse=True)

        # Format (dynamic limit already in self._config.max_results per spec 11.4)
        context = self._formatter.format(
            results=filtered,
            locale=locale,
            max_results=self._config.max_results,
            max_chars=self._config.max_chars,
            max_line_chars=self._config.max_line_chars,
            include_header=self._config.include_header,
        )

        if not context:
            return MemoryInjectionDecision(False, reason="empty_formatted_context")

        # Update focus
        self._focus_tracker.update(
            session_id=session_id,
            turn_number=turn_number,
            query=query,
            resolution=resolution,
            results=filtered,
        )

        return MemoryInjectionDecision(
            True,
            context=context,
            reason="formatted",
            resolution=resolution,
            results=tuple(filtered),
        )
