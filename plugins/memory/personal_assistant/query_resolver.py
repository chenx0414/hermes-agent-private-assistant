"""Query Resolution for Structured Memory Stream Retrieval.

This module resolves user queries into structured memory search requests.

Per spec: docx/spec/结构化记忆流检索_spec.md section 6.1
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Literal

if TYPE_CHECKING:
    from typing import Any
    from .alias_resolver import AliasCandidate

from .identity_resolver import RELATION_TYPE_MAP
from .general_taxonomy import is_generic_request, CATEGORY_TO_SUBJECT_TYPE


# =============================================================================
# Data Types
# =============================================================================


MemorySearchMode = Literal[
    "current",
    "person_overview",
    "relationship",
    "history",
]

MemorySearchScope = Literal[
    "auto",
    "primary",
    "all",
    "person",
]


@dataclass(frozen=True)
class MemoryQueryResolution:
    """Result of resolving a user query for memory search.

    Attributes:
        original_query: The unmodified user query
        normalized_query: Lowercase normalized query text
        mode: Search mode (current, person_overview, relationship, history)
        scope: Search scope (auto, primary, all, person)
        subject_person_id: Resolved subject person ID (None if unknown/new)
        related_person_id: Resolved related person ID (for relationship queries)
        person_reference: The reference text used to find the person
        relation_type: The relation type if applicable (e.g., "friend", "family")
        category_code: Inferred or explicit category code
        query_terms: Extracted search terms for text matching
        include_history: Whether to include stream version history
        reasons: Explanation of key resolution decisions
        needs_clarification: True if alias is ambiguous and needs user clarification
        clarification_prompt: Prompt to show user when clarification is needed
        subject_person_ids: Multiple person IDs for group resolution (e.g., all colleagues)
        subject_kind: Subject type for general memories (project, tool, environment, etc.)
        memory_subject_id: Resolved general memory subject ID (for general memory queries)
        subject_key: Normalized subject key for general memories
    """

    original_query: str
    normalized_query: str
    mode: MemorySearchMode
    scope: MemorySearchScope
    subject_person_id: int | None
    related_person_id: int | None
    person_reference: str | None
    relation_type: str | None
    category_code: str | None
    category_is_explicit: bool = False  # True if category was explicitly provided, not inferred
    query_terms: tuple[str, ...] = field(default_factory=tuple)
    include_history: bool = False
    reasons: tuple[str, ...] = field(default_factory=tuple)
    needs_clarification: bool = False
    clarification_prompt: str | None = None
    subject_person_ids: tuple[int, ...] = field(default_factory=tuple)
    candidates: tuple["AliasCandidate", ...] = field(default_factory=tuple)
    # General subject fields
    subject_kind: str | None = None
    memory_subject_id: int | None = None
    subject_key: str | None = None


# =============================================================================
# Keyword Sets
# =============================================================================


# Keywords that indicate primary person (owner)
_PRIMARY_PERSON_KEYWORDS = {
    "我", "我自己", "本人", "myself", "me", "i", "my",
}

# Keywords that trigger person_overview mode
_PERSON_OVERVIEW_KEYWORDS = {
    "是谁", "介绍一下", "介绍", "什么人", "who is", "tell me about",
}

# Keywords that trigger relationship mode
_RELATIONSHIP_KEYWORDS = {
    "关系", "我和", "和我", "relationship", "relation",
}

# Keywords that trigger history mode
_HISTORY_KEYWORDS = {
    "以前", "之前", "变化", "历史", "怎么变", "timeline",
    "history", "changed", "before",
}

# Category inference keywords (soft boost)
_CATEGORY_KEYWORDS = {
    "interest": {"喜欢", "偏好", "爱吃", "想吃", "日料", "咖啡", "火锅", "like", "prefer", "favorite", "food"},
    "project": {"项目", "正在做", "计划", "开发", "project", "build", "working on"},
    "habit": {"习惯", "每天", "经常", "作息", "habit", "routine", "usually"},
    "goal": {"目标", "想要", "打算", "希望", "goal", "want", "plan"},
    "health": {"健康", "睡眠", "运动", "身体", "health", "sleep", "workout"},
    "emotion": {"情绪", "心情", "焦虑", "压力", "疲惫", "难过", "emotion", "mood", "anxious"},
    "career": {"职业", "工作", "岗位", "技能", "career", "job", "skill"},
    "tool_habit": {"工具", "模型", "命令", "脚本", "deepseek", "minimax", "claude code", "tool", "model", "command"},
    "personal_basic": {"生日", "名字", "住址", "基本", "name", "birthday", "profile"},
}


# =============================================================================
# Memory Query Resolver
# =============================================================================


class MemoryQueryResolver:
    """Resolves user query text into structured memory search parameters.

    Implements the resolution rules per spec section 7:
    1. Person resolution: explicit > display_name > nickname > relation type > primary
    2. Mode resolution: based on keyword detection
    3. Category inference: keyword-based soft boost
    """

    def __init__(self, conn: "Any", alias_resolver: Any = None) -> None:
        self.conn = conn
        self._alias_resolver = alias_resolver

    def resolve(
        self,
        owner_user_id: int,
        query: str,
        *,
        scope: str = "auto",
        category_code: str | None = None,
        person_name: str | None = None,
        include_history: bool | None = None,
        workspace_path: str | None = None,
    ) -> MemoryQueryResolution:
        """Resolve a user query into structured search parameters.

        Args:
            owner_user_id: The owner's user ID
            query: The user query text
            scope: Search scope hint (auto, primary, all, person)
            category_code: Explicit category code (overrides inference)
            person_name: Explicit person name (highest priority)
            include_history: Explicit history flag

        Returns:
            MemoryQueryResolution with all resolved parameters
        """
        from .repositories import PersonRepository, MemoryStreamRepository

        normalized = query.lower().strip()
        person_repo = PersonRepository(self.conn)
        stream_repo = MemoryStreamRepository(self.conn)
        reasons: list[str] = []
        query_terms: list[str] = []

        # Step 1: Determine search mode
        mode: MemorySearchMode = "current"
        if self._contains_keywords(normalized, _PERSON_OVERVIEW_KEYWORDS):
            mode = "person_overview"
            reasons.append("person_overview keyword detected")
        elif self._contains_keywords(normalized, _RELATIONSHIP_KEYWORDS):
            mode = "relationship"
            reasons.append("relationship keyword detected")

        # History check (can combine with other modes)
        resolved_include_history = bool(include_history)
        if self._contains_keywords(normalized, _HISTORY_KEYWORDS):
            resolved_include_history = True
            mode = "history" if mode == "current" else mode
            reasons.append("history keyword detected")

        # Step 2: Resolve person
        # Priority: explicit person_name > relation keyword > primary pronoun
        resolved_subject_id: int | None = None
        resolved_related_id: int | None = None
        resolved_person_ref: str | None = None
        resolved_relation_type: str | None = None
        resolved_scope: MemorySearchScope = "auto"

        # Apply explicit scope parameter: this constrains resolution
        # scope='primary' means only primary person; scope='all' means no restriction
        if scope == "primary":
            primary = person_repo.get_primary(owner_user_id)
            if primary:
                resolved_subject_id = primary["id"]
                resolved_scope = "primary"
                reasons.append(f"scope=primary resolved to primary person")
        elif scope == "all":
            # Explicit scope=all: no subject narrowing, return all persons
            resolved_scope = "all"
            reasons.append(f"scope=all - no subject restriction")
        elif scope == "person":
            resolved_scope = "person"

        # Helper to find person by reference, falling back to relation lookup
        # Sets clarification_needed, subject_person_ids, and candidates when alias resolution is ambiguous/group
        def _find_person(ref: str, allow_group: bool = False) -> dict | None:
            # Try alias_resolver first if available (per spec section 10.1)
            if self._alias_resolver is not None:
                alias_res = self._alias_resolver.resolve_reference(
                    owner_user_id, ref, allow_group=allow_group
                )
                if alias_res.status == "resolved":
                    found = person_repo.get_by_id(alias_res.person_id)
                    if found:
                        return found
                elif alias_res.status == "ambiguous":
                    nonlocal needs_clarification, clarification_prompt, candidates
                    needs_clarification = True
                    clarification_prompt = alias_res.clarification_prompt
                    candidates = alias_res.candidates
                    reasons.append(f"alias '{ref}' is ambiguous")
                    return None
                elif alias_res.status == "group":
                    # Multiple persons matched (e.g., "同事")
                    nonlocal subject_person_ids
                    subject_person_ids = list(dict.fromkeys(alias_res.person_ids))
                    reasons.append(f"alias '{ref}' resolved to group ({len(subject_person_ids)} persons)")
                    return None
                # alias_res.status == "not_found": fall through to legacy lookup

            # Try exact match first
            found = person_repo.find_by_reference(owner_user_id, ref)
            if found:
                return found
            # Try relation type lookup: "女朋友" -> romantic_partner -> find by relation
            rel_type = self._map_relation_type(ref)
            if rel_type:
                persons = stream_repo.find_persons_by_relation(owner_user_id, rel_type)
                if persons:
                    return persons[0]
            return None

        # For tracking ambiguous/group alias resolution
        needs_clarification = False
        clarification_prompt: str | None = None
        subject_person_ids: list[int] = []
        candidates: list = []

        # Only resolve non-primary person if scope != 'primary'
        if resolved_subject_id is None and scope != "primary":
            # Explicit person_name takes highest priority (works for all modes)
            if person_name:
                resolved_person_ref = person_name
                found = _find_person(person_name, allow_group=False)
                if found:
                    resolved_subject_id = found["id"]
                    reasons.append(f"explicit person_name '{person_name}' matched")
                    resolved_scope = "person"

        # Check for relation keywords in query (e.g., "女朋友", "同事")
        # In relationship mode: this becomes the related person, not subject
        # In other modes: this becomes the subject person
        if resolved_subject_id is None:
            rel_ref, rel_type = self._find_relation_reference(normalized, query)
            if rel_ref:
                resolved_person_ref = rel_ref  # Keep original casing
                resolved_relation_type = rel_type
                # For relation keywords like "同事", allow_group=True to get all colleagues
                found = _find_person(rel_ref, allow_group=True)
                if found:
                    if mode == "relationship":
                        # Relation keyword -> related person in relationship mode
                        resolved_related_id = found["id"]
                        reasons.append(f"related person '{rel_ref}' resolved via {rel_type}")
                    else:
                        # Relation keyword -> subject person in other modes
                        resolved_subject_id = found["id"]
                        reasons.append(f"relation reference '{rel_ref}' resolved via {rel_type}")
                        resolved_scope = "person"
                elif subject_person_ids:
                    # group resolution happened in _find_person
                    pass  # handled after

        # Check for explicit person name references in query
        if resolved_subject_id is None:
            name_ref = self._extract_name_reference(normalized, query)
            if name_ref:
                resolved_person_ref = name_ref  # Set even if person not found
                found = _find_person(name_ref, allow_group=False)
                if found:
                    resolved_subject_id = found["id"]
                    subject_person_ids.clear()  # Clear group ids now that specific person found
                    reasons.append(f"name reference '{name_ref}' resolved")
                    resolved_scope = "person"

        # Handle relationship mode: ensure subject is primary person
        if mode == "relationship" and resolved_subject_id is None:
            primary = person_repo.get_primary(owner_user_id)
            if primary:
                resolved_subject_id = primary["id"]
                reasons.append("subject set to primary person for relationship query")

        # Primary pronoun fallback (only if no relation keyword was found and scope != 'all')
        if resolved_subject_id is None and not subject_person_ids and resolved_scope != "all":
            if self._contains_keywords(normalized, _PRIMARY_PERSON_KEYWORDS):
                primary = person_repo.get_primary(owner_user_id)
                if primary:
                    resolved_subject_id = primary["id"]
                    resolved_scope = "primary"
                    reasons.append("primary pronoun resolved to primary person")

        # Step 3: Resolve category
        resolved_category = category_code
        if resolved_category is None:
            resolved_category = self._infer_category(normalized)
            if resolved_category:
                reasons.append(f"category inferred: {resolved_category}")

        # Step 4: Build query terms for text matching
        query_terms = self._extract_query_terms(query)

        # Step 5: Resolve general subject (project, tool, environment, etc.)
        resolved_subject_kind: str | None = None
        resolved_memory_subject_id: int | None = None
        resolved_subject_key: str | None = None

        # Only attempt general subject resolution if:
        # - No person subject was resolved
        # - Query is not a generic request
        # - Query contains general subject indicators or has extended category
        if (
            resolved_subject_id is None
            and not subject_person_ids
            and not is_generic_request(query)
        ):
            from .subject_resolver import MemorySubjectResolver

            subject_resolver = MemorySubjectResolver(self.conn)
            subject_resolution = subject_resolver.resolve_for_query(
                owner_user_id=owner_user_id,
                query=query,
                explicit_subject_type=category_code and CATEGORY_TO_SUBJECT_TYPE.get(category_code),
                workspace_path=workspace_path,
            )

            if subject_resolution and subject_resolution.memory_subject_id is not None:
                resolved_subject_kind = subject_resolution.subject_kind
                resolved_memory_subject_id = subject_resolution.memory_subject_id
                resolved_subject_key = subject_resolution.subject_key
                reasons.append(f"general subject resolved: {subject_resolution.subject_kind}/{subject_resolution.subject_key}")
            elif subject_resolution and subject_resolution.needs_clarification:
                needs_clarification = True
                clarification_prompt = subject_resolution.clarification_prompt
                candidates = list(subject_resolution.candidates)
                reasons.append(f"general subject ambiguous: {len(candidates)} candidates")

        return MemoryQueryResolution(
            original_query=query,
            normalized_query=normalized,
            mode=mode,
            scope=resolved_scope,
            subject_person_id=resolved_subject_id,
            related_person_id=resolved_related_id,
            person_reference=resolved_person_ref,
            relation_type=resolved_relation_type,
            category_code=resolved_category,
            category_is_explicit=category_code is not None,
            query_terms=tuple(query_terms),
            include_history=resolved_include_history,
            reasons=tuple(reasons),
            needs_clarification=needs_clarification,
            clarification_prompt=clarification_prompt,
            subject_person_ids=tuple(subject_person_ids),
            candidates=tuple(candidates),
            subject_kind=resolved_subject_kind,
            memory_subject_id=resolved_memory_subject_id,
            subject_key=resolved_subject_key,
        )

    def _contains_keywords(self, text: str, keywords: set[str]) -> bool:
        """Check if text contains any of the keywords.

        Uses word-boundary matching for all ASCII/English keywords to avoid
        substring matches like 'me' in 'Emma' or 'i' in 'sushi'.
        Chinese keywords use substring matching (safe because they don't span ASCII words).
        """
        for kw in keywords:
            if kw.lower().isascii():
                # English keyword: use ASCII-only boundaries. Python \b treats
                # adjacent CJK letters as word chars, so "我的leader是谁" would
                # otherwise fail to match "leader".
                pattern = r'(?<![A-Za-z0-9_])' + re.escape(kw.lower()) + r'(?![A-Za-z0-9_])'
                if re.search(pattern, text):
                    return True
            elif kw.lower() in text:
                # Chinese keyword: substring match is safe
                return True
        return False

    def _find_relation_reference(
        self, normalized: str, original: str
    ) -> tuple[str | None, str | None]:
        """Find relation reference (e.g., "女朋友", "同事") in query.

        Uses word-boundary matching for English keywords to avoid substring matches
        (e.g., 'partner' in 'romantic_partner'). Chinese keywords use substring matching
        which is safe because CJK characters don't span ASCII word boundaries.

        Returns tuple of (original_reference_text, relation_type) or (None, None).
        """
        for relation_expr, rel_type in RELATION_TYPE_MAP.items():
            if relation_expr.lower().isascii():
                # English keyword: use ASCII-only boundaries so mixed CJK/English
                # queries like "我的leader是谁" still match.
                pattern = r'(?<![A-Za-z0-9_])' + re.escape(relation_expr.lower()) + r'(?![A-Za-z0-9_])'
                if re.search(pattern, normalized):
                    return (relation_expr, rel_type)
            else:
                # Chinese keyword: substring match is safe for CJK
                if relation_expr in original or relation_expr.lower() in normalized:
                    return (relation_expr, rel_type)
        return (None, None)

    def _extract_name_reference(self, normalized: str, original: str) -> str | None:
        """Extract person name references that are not relation keywords or primary pronouns.

        For English text, strips possessive ('s) and punctuation, then uses word-boundary
        skip matching. For Chinese text, extracts 2-4 character substrings that aren't skip words.
        Returns the name as it appears in the original query (preserving case).
        """
        import re

        original = self._strip_person_overview_affixes(original)
        normalized = original.lower().strip()

        # All keywords to skip: relation types, primary pronouns, common query words
        skip_lower: set[str] = set()
        for kw in RELATION_TYPE_MAP.keys():
            skip_lower.add(kw.lower())
        for kw in _PRIMARY_PERSON_KEYWORDS:
            skip_lower.add(kw.lower())
        skip_lower |= {"喜欢", "什么", "how", "what", "的", "是", "怎么样", "叫", "名字",
                        "谁", "是谁", "介绍", "介绍一下", "情况", "的情况",
                        "does", "do", "is", "are", "was", "were", "been", "have", "has", "had",
                        "who", "tell", "about", "please"}

        # For English words: look for words not in skip set
        words = original.split()
        for word in words:
            # Strip punctuation including possessive 's, then trailing apostrophe
            clean = word.strip("，。、？！的得地.,!?")
            # Normalize smart apostrophe (U+2019) to ASCII apostrophe before stripping
            clean = clean.replace("’", "'")
            if clean.endswith("'s") or clean.endswith("'S"):
                clean = clean[:-2]
            elif clean.endswith("'"):
                clean = clean[:-1]

            if not clean or len(clean) < 2:
                continue

            # Exact skip match (after possessive normalization)
            if clean.lower() in skip_lower:
                continue

            # Skip check: for ASCII content use word-boundary; for non-ASCII (Chinese)
            # use substring match (original behavior, still correct for Chinese)
            clean_lower = clean.lower()
            is_skip = False
            for kw in skip_lower:
                if clean_lower.isascii():
                    # ASCII word: use word-boundary regex to avoid 'me' in 'Emma'
                    pattern = r"(?<!\w)" + re.escape(kw) + r"(?!\w)"
                    if re.search(pattern, clean_lower):
                        is_skip = True
                        break
                else:
                    # Non-ASCII (Chinese): substring check is correct
                    if len(kw) >= 2 and kw in clean_lower:
                        is_skip = True
                        break
            if is_skip:
                continue

            # Looks like a valid name candidate
            return clean

        # For Chinese text: extract 2-4 char substrings that aren't skip words
        chinese_pattern = re.compile(r"[一-鿿]{2,4}?")  # non-greedy
        for match in chinese_pattern.finditer(original):
            candidate = match.group()
            if candidate.lower() in skip_lower:
                continue
            # Check if any skip word is a substring
            is_valid = True
            for kw in skip_lower:
                if len(kw) >= 2 and kw in candidate.lower():
                    is_valid = False
                    break
            if is_valid:
                return candidate

        return None

    def _strip_person_overview_affixes(self, text: str) -> str:
        """Strip person-overview question wrappers before name extraction.

        Examples:
        - 段勇是谁 -> 段勇
        - 谁是段勇 -> 段勇
        - 介绍一下段勇 -> 段勇
        - who is Emma -> Emma
        - tell me about Emma -> Emma
        """
        cleaned = text.strip()
        cleaned = re.sub(r"^[\s，。！？?]*(谁是|介绍一下|介绍)\s*", "", cleaned)
        cleaned = re.sub(
            r"^\s*(who\s+is|tell\s+me\s+about|tell\s+me\s+who\s+is)\s+",
            "",
            cleaned,
            flags=re.I,
        )
        cleaned = re.sub(
            r"\s*(是谁|是什么人|什么人|的情况|情况)[\s，。！？?]*$",
            "",
            cleaned,
        )
        return cleaned.strip() or text.strip()

    def _map_relation_type(self, relation: str) -> str | None:
        """Map a relation expression to a relation_type."""
        return RELATION_TYPE_MAP.get(relation)

    def _infer_category(self, text: str) -> str | None:
        """Infer category code from query keywords (soft boost)."""
        text_lower = text.lower()
        scores: dict[str, int] = {}

        for cat, keywords in _CATEGORY_KEYWORDS.items():
            score = 0
            for kw in keywords:
                if kw.lower() in text_lower:
                    score += 1
            if score > 0:
                scores[cat] = score

        if not scores:
            return None

        # Return category with highest score
        return max(scores, key=scores.get)  # type: ignore

    def _extract_query_terms(self, query: str) -> list[str]:
        """Extract search terms for text matching.

        For English: lowercase, split by whitespace/punctuation, filter short.
        For Chinese: extract meaningful keywords.
        """
        terms: list[str] = []

        # Simple extraction: remove common punctuation and split
        cleaned = re.sub(r"[^\w\s一-鿿]", " ", query)
        words = cleaned.split()

        for word in words:
            word_lower = word.lower()
            # Filter very short English words
            if len(word_lower) >= 2 or re.search(r"[一-鿿]", word):
                terms.append(word_lower)

        return terms
