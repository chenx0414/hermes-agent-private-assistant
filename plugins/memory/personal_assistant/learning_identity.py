"""Learning Identity Module - Identity-aware fact extraction.

Per spec: 自动记忆增强_spec.md Section 7

This module extracts identity hints from natural language text:
- person_name
- relation (natural language expression)
- identity_subject (primary | other_person | relationship_edge | unknown)
- confidence
- evidence_text
- extraction_rule

Core principle (spec Section 4.2):
    learning.py does NOT create persons or aliases.
    It only returns fact candidates; resolution is done by provider.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Literal

# =============================================================================
# Type Definitions
# =============================================================================

IdentitySubject = Literal[
    "primary",
    "other_person",
    "relationship_edge",
    "unknown",
]


@dataclass(frozen=True)
class IdentityHint:
    """Hint about who a fact belongs to.

    Attributes:
        subject: The identity subject type
        person_name: The person name (or None)
        relation: The relation expression (e.g., "女朋友", "colleague")
        confidence: Extraction confidence (0.0 to 1.0)
        evidence_text: The text snippet that triggered extraction
        rule_name: The name of the rule that triggered extraction
    """
    subject: IdentitySubject
    person_name: str | None
    relation: str | None
    confidence: float
    evidence_text: str
    rule_name: str


# =============================================================================
# Relation Expression Maps (mirrors IdentityResolver.RELATION_TYPE_MAP)
# =============================================================================

# Singleton relations - only ONE such person allowed (e.g., one girlfriend)
_SINGLETON_RELATIONS: set[str] = {
    # Chinese
    "女朋友", "男朋友", "伴侣", "对象", "老公", "老婆", "先生", "太太",
    # English
    "girlfriend", "boyfriend", "partner", "wife", "husband",
}

# Many relations - multiple people allowed
_MANY_RELATIONS: set[str] = {
    # Friend
    "朋友", "好友", "闺蜜", "兄弟", "pal", "friend", "buds",
    # Family
    "妈妈", "爸爸", "父亲", "母亲", "家人", "亲戚", "family", "mom", "dad",
    # Colleague
    "同事", "老板", "上司", "下属", "co-worker", "coworker", "colleague", "boss",
    # Client
    "客户", "client",
    # Mentor
    "导师", "老师", "mentor",
    # Mentee
    "学生", "徒弟", "mentee", "student",
    # Acquaintance
    "认识的人", "网友", "acquaintance",
}


def _get_relation_cardinality(relation: str) -> str:
    """Get cardinality of a relation (singleton vs many)."""
    if relation in _SINGLETON_RELATIONS:
        return "singleton"
    return "many"


# =============================================================================
# English Name Pattern
# =============================================================================

# Matches English names like "Emma", "Emma Chen", "John"
_EN_NAME_PATTERN = re.compile(
    r'\b([A-Z][a-z]+(?:\s+[A-Z][a-z]+)?)\b',
    re.UNICODE
)

# Words that should NOT be considered names at start of sentence
_EN_INVALID_START_WORDS: set[str] = {
    "I", "My", "What", "The", "This", "That", "He", "She", "It",
    "We", "They", "You", "A", "An", "Is", "Are", "Was", "Were",
    "I'm", "I've", "I'd", "I'll", "He's", "She's", "It's",
    "We're", "They're", "You've", "We've", "They've",
    "I'd", "He'd", "She'd", "We'd", "They'd",
    "I'm", "I'd", "I'll", "He'd", "He'd", "She'd", "We'd", "They'd",
    "There", "Here", "Where", "When", "How", "Why", "Which", "Who",
}


def _is_valid_english_name(name: str) -> bool:
    """Check if a string looks like a valid personal name."""
    if not name:
        return False
    # Must not be in invalid words
    if name in _EN_INVALID_START_WORDS:
        return False
    # Must start with capital letter
    if not name[0].isupper():
        return False
    # Should mostly contain letters and spaces
    if not re.match(r'^[A-Z][a-z]+(?:\s+[A-Z][a-z]+)?$', name):
        return False
    return True


# =============================================================================
# Unsafe Pronoun Patterns
# =============================================================================

_UNSAFE_PRONOUN_PATTERNS_ZH = [
    re.compile(r'^她[^们]'),      # 她喜欢... (but not 她们)
    re.compile(r'^他[^们]'),      # 他在... (but not 他们)
    re.compile(r'^TA[^们]'),      # TA 在... (but not TAs)
    re.compile(r'^它'),           # 它...
]

_UNSAFE_PRONOUN_PATTERNS_EN = [
    re.compile(r'^she\s', re.I),
    re.compile(r'^he\s', re.I),
    re.compile(r'^they\s', re.I),
    re.compile(r'^it\s', re.I),
]


def is_unsafe_pronoun_only(text: str, locale: str = "en") -> bool:
    """Check if text only contains unsafe pronouns without anchor.

    Per spec Section 9.6:
        她喜欢咖啡 -> unsafe
        我女朋友她喜欢日料 -> safe (has anchor)

    Returns:
        True if unsafe pronoun only (should NOT extract)
    """
    text_stripped = text.strip()

    if locale == "zh":
        for pattern in _UNSAFE_PRONOUN_PATTERNS_ZH:
            if pattern.match(text_stripped):
                # Check if there's an anchor (我女朋友她)
                # If "她" appears after a name/relation, it's anchored
                if re.search(r'[一-鿿]+她', text_stripped):
                    return False  # Has anchor, safe
                return True
    else:
        for pattern in _UNSAFE_PRONOUN_PATTERNS_EN:
            if pattern.match(text_stripped):
                # Check for anchor pattern like "my girlfriend, she"
                # Only comma-preceded "she" counts as anchored
                if re.search(r',\s+she\s', text_stripped, re.I):
                    return False  # Has anchor
                return True

    return False


# =============================================================================
# Primary Person Extraction
# =============================================================================

# Chinese primary patterns - MUST NOT match relation phrases like "我女朋友", "我的客户"
# Only match explicit self-statements followed by verbs/predicates
_ZH_PRIMARY_PATTERNS = [
    # 我喜欢... / 我在... / 我做... / 我是...
    re.compile(r'^我(?:喜欢|爱|在|做|是|要|想|会|能|有|觉得|认为|发现|知道|想|打算|计划|准备)(.+?)(?:。|$)', re.UNICODE),
    # 我自己...
    re.compile(r'^我自己(?:喜欢|爱|在|做|是|要|想|会|能|有)(.+?)(?:。|$)', re.UNICODE),
    # 我的目标是...
    re.compile(r'^我的目标(?:是|在于)(.+?)(?:。|$)', re.UNICODE),
    # 我正在...
    re.compile(r'^我正在(.+?)(?:。|$)', re.UNICODE),
]

# English primary patterns
_PRIMARY_PATTERNS_EN = [
    re.compile(r'^(I\s+(?:like|love|am|was|have|do|will|can|want|need|prefer|enjoy|hate|think|believe|know|feel)\s+)', re.I),
    re.compile(r'^(my\s+(?:goal|objective|plan|purpose|aim|intention|target)\s+is\s+)', re.I),
    re.compile(r'^(myself\s+)', re.I),
]


def extract_primary_hint(text: str, locale: str = "en") -> IdentityHint | None:
    """Extract primary person (owner) hint.

    Per spec Section 9.1:
        我喜欢摄影 -> person_name="我", identity_subject="primary"
        I like photography -> person_name="我", identity_subject="primary"

    Note: "我女朋友" is NOT primary - it's handled by relation rules.
    """
    text_stripped = text.strip()

    if locale == "zh":
        for pattern in _ZH_PRIMARY_PATTERNS:
            match = pattern.match(text_stripped)
            if match:
                # Verify it's not a relation phrase
                relation_words = ["女朋友", "男朋友", "朋友", "同事", "客户", "导师", "老师", "老公", "老婆", "伴侣", "对象", "家人", "亲戚"]
                for rw in relation_words:
                    if text_stripped.startswith(f"我{rw}") or text_stripped.startswith(f"我的{rw}"):
                        return None  # It's a relation phrase, not primary
                return IdentityHint(
                    subject="primary",
                    person_name="我",
                    relation=None,
                    confidence=0.88,
                    evidence_text=text_stripped,
                    rule_name="zh_primary_subject",
                )
    else:
        for pattern in _PRIMARY_PATTERNS_EN:
            match = pattern.match(text_stripped)
            if match:
                return IdentityHint(
                    subject="primary",
                    person_name="我",
                    relation=None,
                    confidence=0.88,
                    evidence_text=text_stripped,
                    rule_name="en_primary_subject",
                )

    return None


# =============================================================================
# Relation + Name Fact Extraction
# =============================================================================

# Chinese relation patterns with name extraction
# Pattern: (我|我的)?{relation}\s*{name?}{predicate}
_ZH_RELATION_PATTERNS = [
    # 我的女朋友喜欢日料 / 女朋友喜欢日料
    (re.compile(r'(?:我(?:的)?)?(女朋友|男朋友|伴侣|对象|老公|老婆)(?:喜欢|爱)', re.UNICODE), "女朋友", "interest"),
    (re.compile(r'(?:我(?:的)?)?(女朋友|男朋友|伴侣|对象)([^喜欢爱]+)', re.UNICODE), None, None),
    # 我的朋友小王 / 我朋友小王 / 朋友小王 (with optional space before name)
    (re.compile(r'(?:我(?:的)?)?(朋友|好友|闺蜜|兄弟)\s*([A-Za-z一-鿿]{2,4})', re.UNICODE), "朋友", None),
    # 我的同事Emma / 我同事Emma / 同事Emma (with optional space before name)
    (re.compile(r'(?:我(?:的)?)?(同事|同事们|老板|上司)\s*([A-Za-z一-鿿]{2,20})', re.UNICODE), "同事", None),
    # 我的客户Acme / 客户Acme (with optional space before name)
    (re.compile(r'(?:我(?:的)?)?(客户|client)\s*([A-Za-z一-鿿]{2,20})', re.UNICODE), "客户", "project"),
    # 我的导师 / 老师 (with optional space before name)
    (re.compile(r'(?:我(?:的)?)?(导师|老师|mentor)\s*([A-Za-z一-鿿]{2,20})', re.UNICODE), "导师", None),
]

# More general pattern for 中文名 extraction
_ZH_NAME_PATTERN = re.compile(r'^([A-Za-z一-鿿]{2,4})', re.UNICODE)


def _extract_zh_relation_and_name(text: str) -> tuple[str | None, str | None, str | None]:
    """Extract relation, name, and predicate from Chinese relation+name sentence.

    Returns:
        (person_name, relation, predicate) or (None, None, None)
    """
    # All singleton and many relations
    all_relations = _SINGLETON_RELATIONS | _MANY_RELATIONS

    # Chinese name pattern: 2-4 Chinese characters for typical Chinese names
    chinese_name_pattern = re.compile(r'^[一-鿿]{2,4}$')
    # English name pattern: capitalized words
    english_name_pattern = re.compile(r'^[A-Z][a-z]+(?:\s+[A-Z][a-z]+)?$')

    def looks_like_name(s: str) -> bool:
        if not s or len(s) < 2:
            return False
        if english_name_pattern.match(s):
            return True
        # Chinese name should be 2-4 chars and contain no common verb/action words
        if 2 <= len(s) <= 4 and chinese_name_pattern.match(s):
            # Exclude strings containing common verb/action phrases
            verb_chars = set('喜欢爱在做开发工作换入职离升')
            for c in s:
                if c in verb_chars:
                    return False
            return True
        return False

    # Try to find relation phrase at the start of text
    # Pattern: (我|我的)?{relation}
    relation_start_pattern = re.compile(
        r'^(我(?:的)?)?(' + '|'.join(re.escape(r) for r in sorted(all_relations, key=len, reverse=True)) + r')',
        re.UNICODE
    )

    match = relation_start_pattern.match(text)
    if match:
        prefix = match.group(1)  # "我" or "我的" or None
        relation = match.group(2)  # e.g., "女朋友"

        remaining = text[match.end():].strip()

        # If nothing after relation, this might be an incomplete sentence
        if not remaining:
            return None, None, None

        # Check if remaining starts with a name (English or Chinese)
        # Try to extract a name from the remaining text
        name_match = re.match(r'^([A-Z][a-z]+(?:\s+[A-Z][a-z]+)?)', remaining)
        if name_match:
            # Found explicit English name like "Emma"
            person_name = name_match.group(1)
            return person_name, relation, None

        # Try Chinese name - try shorter matches first (2 chars, then 3, then 4)
        # This prevents greedily matching too many characters
        for name_len in [2, 3, 4]:
            cn_name_match = re.match(rf'^([一-鿿]{{{name_len}}})', remaining)
            if cn_name_match:
                person_name = cn_name_match.group(1)
                if looks_like_name(person_name):
                    return person_name, relation, None

        # No explicit name found after relation
        # For singleton relations, the relation itself is the person
        if relation in _SINGLETON_RELATIONS:
            return relation, relation, None

        # For many relations without explicit name, don't extract
        return None, None, None

    return None, None, None


# English relation + name patterns
# Note: Use word boundaries and explicit uppercase to avoid case-insensitive issues
_EN_RELATION_PATTERNS = [
    # my girlfriend Emma, my colleague John, my friend Wang
    (re.compile(r'my\s+(girlfriend|boyfriend|partner|wife|husband)\s+([A-Z][a-z]+(?:\s+[A-Z][a-z]+)?)\b', re.I), None),
    (re.compile(r'my\s+(friend|buddy|buds|pal)\s+([A-Z][a-z]+(?:\s+[A-Z][a-z]+)?)\b', re.I), "friend"),
    (re.compile(r'my\s+(colleague|coworker|co-worker|boss|teammate)\s+([A-Z][a-z]+(?:\s+[A-Z][a-z]+)?)\b', re.I), "colleague"),
    (re.compile(r'my\s+(client|customer)\s+([A-Z][a-z]+(?:\s+[A-Z][a-z]+)?)\b', re.I), "client"),
    (re.compile(r'my\s+(mentor|teacher|coach)\s+([A-Z][a-z]+(?:\s+[A-Z][a-z]+)?)\b', re.I), "mentor"),
    (re.compile(r'my\s+(mentee|student|apprentice)\s+([A-Z][a-z]+(?:\s+[A-Z][a-z]+)?)\b', re.I), "mentee"),
    # Client Acme is evaluating... / Client Acme is my friend
    (re.compile(r'(?:Client|Customer)\s+([A-Z][a-z]+(?:\s+[A-Z][a-z]+)?)\s+is\s+(?:my\s+)?\S+', re.I), "client"),
]

# Pattern: I work with Emma on...
_EN_WORK_WITH_PATTERN = re.compile(
    r'I\s+work\s+with\s+([A-Z][a-z]+(?:\s+[A-Z][a-z]+)?)\s+(?:on|in|as|at)',
    re.I
)

# Pattern: Emma is my colleague / Emma is my friend
_EN_IS_MY_PATTERN = re.compile(
    r'\b([A-Z][a-z]+(?:\s+[A-Z][a-z]+)?)\s+is\s+my\s+(girlfriend|boyfriend|friend|colleague|client|mentor|mentee|partner)\b',
    re.I
)


def _extract_en_relation_and_name(text: str) -> tuple[str | None, str | None, str | None]:
    """Extract name and relation from English relation+name sentence.

    Returns:
        (person_name, relation, predicate) or (None, None, None)
    """
    # Try "my {relation} {Name}" pattern first (explicit name after relation)
    for pattern, default_relation in _EN_RELATION_PATTERNS:
        match = pattern.search(text)
        if match:
            groups = match.groups()
            # For patterns with 2 groups: (relation, name)
            # For patterns with 1 group and default_relation is set: (name,) - use default_relation as relation
            if len(groups) == 1 and default_relation is not None:
                # Client/Customer pattern: single capture is the name
                name = groups[0]
                relation = default_relation
            elif len(groups) >= 2:
                relation = groups[0]
                name = groups[1]
            else:
                continue
            # Validate name - must start with uppercase and not contain spaces followed by lowercase
            if name and _is_valid_english_name(name):
                return name, relation.lower(), None
            # If validation fails but we found a relation, try to extract just the first word as name
            if name:
                first_word = name.split()[0] if name.split() else None
                if first_word and _is_valid_english_name(first_word):
                    return first_word, relation.lower(), None

    # Try "I work with {Name}" pattern
    match = _EN_WORK_WITH_PATTERN.search(text)
    if match:
        name = match.group(1)
        if _is_valid_english_name(name):
            # Could be colleague by default
            return name, "colleague", None

    # Try "{Name} is my {relation}" pattern
    match = _EN_IS_MY_PATTERN.search(text)
    if match:
        name = match.group(1)
        relation = match.group(2)
        if _is_valid_english_name(name):
            return name, relation.lower(), None

    # Handle singleton relation without explicit name (e.g., "My girlfriend likes sushi")
    # For singleton relations, use the relation itself as person_name
    singleton_relations = {"girlfriend", "boyfriend", "partner", "wife", "husband"}
    for rel in singleton_relations:
        pattern = re.compile(rf'my\s+{rel}\b', re.I)
        if pattern.search(text):
            return rel, rel, None

    return None, None, None


def extract_relation_name_hint(text: str, locale: str = "en") -> IdentityHint | None:
    """Extract relation + name hint.

    Per spec Section 9.2 (Chinese) and 9.3 (English):

        我女朋友喜欢日料
          -> person_name="女朋友", relation="女朋友"

        我同事 Emma 在做后端
          -> person_name="Emma", relation="同事"

        My colleague Emma is working on backend
          -> person_name="Emma", relation="colleague"
    """
    text_stripped = text.strip()

    if locale == "zh":
        person_name, relation, _ = _extract_zh_relation_and_name(text_stripped)
        if person_name and relation:
            # Check cardinality
            cardinality = _get_relation_cardinality(relation)

            # For singleton relations without explicit name, person_name = relation
            if person_name == relation and cardinality == "singleton":
                return IdentityHint(
                    subject="other_person",
                    person_name=person_name,
                    relation=relation,
                    confidence=0.80,
                    evidence_text=text_stripped,
                    rule_name="zh_singleton_relation",
                )
            elif person_name and relation:
                return IdentityHint(
                    subject="other_person",
                    person_name=person_name,
                    relation=relation,
                    confidence=0.85,
                    evidence_text=text_stripped,
                    rule_name="zh_relation_name_fact",
                )
    else:
        person_name, relation, _ = _extract_en_relation_and_name(text_stripped)
        if person_name and relation:
            return IdentityHint(
                subject="other_person",
                person_name=person_name,
                relation=relation,
                confidence=0.85,
                evidence_text=text_stripped,
                rule_name="en_my_relation_name",
            )

    return None


# =============================================================================
# Relationship Edge Extraction
# =============================================================================

# Chinese relationship edge patterns
_ZH_RELATIONSHIP_EDGE_PATTERNS = [
    # 我和 Emma 是同事
    re.compile(r'我和\s*([A-Za-z一-鿿]{2,20})\s*(?:是|的)?\s*(同事|朋友|女朋友|男朋友|客户|导师|老师|mentor|colleague|friend|client)', re.UNICODE),
    # Emma 是我的同事
    re.compile(r'([A-Za-z一-鿿]{2,20})\s*是我的\s*(同事|朋友|女朋友|男朋友|客户|导师|老师|mentor|colleague|friend|client)', re.UNICODE),
]

# English relationship edge patterns
_EN_RELATIONSHIP_EDGE_PATTERNS = [
    # I am married to Emma, I am partner with Emma
    (re.compile(r'I\s+am\s+(married|engaged|partnered)\s+to\s+([A-Z][a-z]+(?:\s+[A-Z][a-z]+)?)', re.I), "name_is_last"),
    # Emma is my colleague, Acme is my client
    (re.compile(r'([A-Z][a-z]+(?:\s+[A-Z][a-z]+)?)\s+is\s+my\s+(colleague|friend|client|mentor|mentee|partner|girlfriend|boyfriend)', re.I), "name_is_first"),
]


def extract_relationship_edge_hint(text: str, locale: str = "en") -> IdentityHint | None:
    """Extract relationship edge hint.

    Per spec Section 9.4:

        我和 Emma 是同事 -> category="relationship", person_name="Emma"
        Emma 是我的同事 -> category="relationship", person_name="Emma"
        I am married to Emma -> category="relationship", person_name="Emma"
    """
    text_stripped = text.strip()

    if locale == "zh":
        for pattern in _ZH_RELATIONSHIP_EDGE_PATTERNS:
            match = pattern.search(text_stripped)
            if match:
                groups = match.groups()
                name = groups[0]
                relation = groups[1]
                return IdentityHint(
                    subject="relationship_edge",
                    person_name=name,
                    relation=relation,
                    confidence=0.85,
                    evidence_text=text_stripped,
                    rule_name="zh_relationship_edge",
                )
    else:
        for pattern, group_order in _EN_RELATIONSHIP_EDGE_PATTERNS:
            match = pattern.search(text_stripped)
            if match:
                groups = match.groups()
                if group_order == "name_is_last":
                    name = groups[-1]
                    relation = groups[0]
                else:  # name_is_first
                    name = groups[0]
                    relation = groups[1]
                # Normalize relation
                relation = relation.lower()
                return IdentityHint(
                    subject="relationship_edge",
                    person_name=name,
                    relation=relation,
                    confidence=0.85,
                    evidence_text=text_stripped,
                    rule_name="en_relationship_edge",
                )

    return None


# =============================================================================
# Category Inference (mirrors learning.py keywords)
# =============================================================================

_IDENTITY_CATEGORY_KEYWORDS = {
    "interest": ["喜欢", "爱", "爱好", "love", "like", "enjoy", "prefer"],
    "project": ["项目", "开发", "在做", "评估", "实现", "构建", "working", "building", "developing", "evaluating", "implementing", "project"],
    "career": ["工作", "换工作", "入职", "离职", "升职", "job", "career"],
    "habit": ["每天", "经常", "习惯", "usually", "often", "habit", "routine"],
    "goal": ["目标", "计划", "打算", "goal", "plan", "target", "objective"],
    "health": ["健康", "头疼", "疲劳", "health", "headache", "tired"],
    "relationship": ["同事", "朋友", "女朋友", "男朋友", "客户", "导师", "老师", "mentor", "colleague", "friend", "client", "married", "engaged", "partner"],
}


def infer_category_for_identity(text: str, locale: str = "en") -> str:
    """Infer category based on keywords.

    Returns category code or "personal_basic" as default.
    """
    text_lower = text.lower()
    scores: dict[str, float] = {}

    for category, keywords in _IDENTITY_CATEGORY_KEYWORDS.items():
        score = sum(1 for kw in keywords if kw.lower() in text_lower)
        if score > 0:
            scores[category] = score / len(keywords)

    if not scores:
        return "personal_basic"

    return max(scores, key=scores.get)


# =============================================================================
# Main Extraction Function
# =============================================================================

def _create_hint_with_sentence(hint: IdentityHint, sentence: str) -> IdentityHint:
    """Create a new hint with updated evidence_text (since IdentityHint is frozen)."""
    return IdentityHint(
        subject=hint.subject,
        person_name=hint.person_name,
        relation=hint.relation,
        confidence=hint.confidence,
        evidence_text=sentence,
        rule_name=hint.rule_name,
    )


def extract_identity_hints(
    text: str,
    turn_number: int = 0,
    locale: str = "en",
) -> list[IdentityHint]:
    """Extract all identity hints from text.

    Per spec Section 9:
        This function checks rules in a specific order:
        1. unsafe pronoun guard
        2. relationship edge patterns
        3. relation + person fact patterns
        4. primary explicit patterns
        5. existing category patterns (handled by learning.py)

    For multi-sentence text, hints are extracted per-sentence to ensure proper scoping.
    Each hint's evidence_text contains only the sentence it was extracted from.

    Returns:
        List of IdentityHint objects (may be empty)
    """
    hints: list[IdentityHint] = []
    text_stripped = text.strip()

    if not text_stripped:
        return hints

    # Split into sentences for proper scoping
    # English: split on .!? followed by space
    # Chinese: split on 。！？ followed by anything
    if locale == "zh":
        sentences = re.split(r'([。！？])', text_stripped)
        # Recombine sentence + punctuation
        sentence_list = []
        for i in range(0, len(sentences) - 1, 2):
            if sentences[i].strip():
                sentence_list.append(sentences[i] + sentences[i + 1])
        if sentences[-1].strip():
            sentence_list.append(sentences[-1])
    else:
        # English: split on sentence-ending punctuation
        sentence_list = re.split(r'(?<=[.!?])\s+', text_stripped)

    # Process each sentence for hints
    for sentence in sentence_list:
        sentence = sentence.strip()
        if not sentence:
            continue

        # 1. Unsafe pronoun guard (returns empty list for unsafe)
        if is_unsafe_pronoun_only(sentence, locale):
            continue

        # 2. Relationship edge patterns (highest priority for relation facts)
        edge_hint = extract_relationship_edge_hint(sentence, locale)
        if edge_hint:
            hints.append(_create_hint_with_sentence(edge_hint, sentence))
            continue

        # 3. Relation + name fact patterns
        relation_hint = extract_relation_name_hint(sentence, locale)
        if relation_hint:
            hints.append(_create_hint_with_sentence(relation_hint, sentence))
            continue

        # 4. Primary explicit patterns
        primary_hint = extract_primary_hint(sentence, locale)
        if primary_hint:
            hints.append(_create_hint_with_sentence(primary_hint, sentence))
            continue

    return hints


def _is_bare_name_content(content: str) -> bool:
    """Check if content is just a bare name without descriptive content.

    Returns True if content looks like just a person's name (short, capitalized).
    """
    if not content:
        return True
    # Strip whitespace
    content = content.strip()
    # If it's short (2-20 chars) and looks like a name (starts with capital, rest lowercase)
    # and no spaces or very short, it's likely a bare name
    if 2 <= len(content) <= 20 and content[0].isupper():
        # Check if it's primarily alphabetic with spaces (names)
        if re.match(r'^[A-Z][a-z]+(?:\s+[A-Z][a-z]+)?$', content):
            return True
    return False


def _content_overlaps_evidence(fact_content: str, evidence_text: str) -> bool:
    """Check if fact content overlaps with hint's evidence text.

    Per spec Section 9: hints must be scoped to matched evidence span/sentence.
    A fact should only receive a hint if its content appears within the hint's evidence.
    """
    if not fact_content or not evidence_text:
        return False

    # Normalize for comparison
    fact_lower = fact_content.lower()
    evidence_lower = evidence_text.lower()

    # Check if fact content appears in evidence
    return fact_lower in evidence_lower


def attach_identity_hint(
    fact: dict,
    hint: IdentityHint,
    turn_number: int = 0,
) -> dict:
    """Attach identity hint to an existing fact dict.

    Per spec Section 6 - New fields for extract_facts_from_text:

        person_name
        relation
        identity_subject ("primary" | "other_person" | "relationship_edge" | "unknown")
        identity_confidence (float)
        evidence_text
        extraction_rule

    Per spec Section 9: hints must be scoped to matched evidence span/sentence.
    A fact should only receive a hint if its content overlaps with the hint's evidence.
    """
    # Scope check: only attach hint if fact content overlaps with hint's evidence
    fact_content = fact.get("content", {}).get("en", "") or fact.get("content", {}).get("zh", "")
    if not _content_overlaps_evidence(fact_content, hint.evidence_text):
        # Fact content doesn't overlap with hint's evidence - don't attach this hint
        return fact

    # If fact has bare name content but hint has full evidence, upgrade the content
    # This handles work-with patterns that extract just the name but hint has full text
    if _is_bare_name_content(fact_content) and len(hint.evidence_text) > len(fact_content):
        # Update content to use hint's full evidence text
        fact["content"] = {"en": hint.evidence_text, "zh": hint.evidence_text}

    # Infer category from text if not already set
    if "category" not in fact or fact.get("category") == "personal_basic":
        content_text = fact.get("content", {}).get("en", "") or fact.get("content", {}).get("zh", "")
        inferred = infer_category_for_identity(content_text)
        if inferred:
            fact["category"] = inferred

    # Override category to "project" for work-with patterns that contain project keywords
    # Per spec: "I work with Emma on the memory project" should be a project fact, not relationship
    # Only match clear project collaboration indicators - not generic "on the"
    if hint.rule_name == "en_work_with_pattern" or hint.rule_name == "en_my_relation_name":
        content_text = fact.get("content", {}).get("en", "") or fact.get("content", {}).get("zh", "")
        content_lower = content_text.lower()
        # Only override to project if content has clear project indicators
        # Include "on the" when followed by development contexts (not locations)
        project_indicators = [
            "project", "working on", "working with", "developing",
            "building", "implementing", "evaluating",
            "on the memory", "on the backend", "on the frontend", "on the system",
            "on the api", "on the database", "on the app", "on the application"
        ]
        if any(indicator in content_lower for indicator in project_indicators):
            fact["category"] = "project"

    # Attach identity fields
    fact["person_name"] = hint.person_name
    fact["relation"] = hint.relation
    fact["identity_subject"] = hint.subject
    fact["identity_confidence"] = hint.confidence
    fact["evidence_text"] = hint.evidence_text
    fact["extraction_rule"] = hint.rule_name

    # Update tags
    if "tags" not in fact:
        fact["tags"] = []
    fact["tags"] = fact["tags"] + [f"identity:{hint.subject}"]

    # Adjust trust_score based on identity_confidence if identity is involved
    if hint.subject != "primary" and "trust_score" in fact:
        # Boost trust if we have high identity confidence
        adjusted_score = fact["trust_score"] * (0.5 + 0.5 * hint.confidence)
        fact["trust_score"] = round(adjusted_score, 2)

    return fact
