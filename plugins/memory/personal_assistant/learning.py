"""Learning module - extracts facts from conversation context."""

from __future__ import annotations

import re
from typing import Optional

from .category_mapper import fact_type_to_category_code
from .learning_identity import (
    extract_identity_hints,
    attach_identity_hint,
)
from .profile import Fact, FactType


# Patterns for explicit preference statements
_PREFERENCE_PATTERNS = [
    (re.compile(r"I (?:really |very |absolutely )?like\s+(.+?)(?:\.|$)", re.I), "preference"),
    (re.compile(r"I (?:don't|do not|dislike|hate)\s+(.+?)(?:\.|$)", re.I), "preference"),
    (re.compile(r"I (?:prefer|preference|preferring)\s+(.+?)(?:\.|$)", re.I), "preference"),
    (re.compile(r"My (?:favorite|favourite)\s+is\s+(.+?)(?:\.|$)", re.I), "preference"),
    (re.compile(r"I enjoy\s+(.+?)(?:\.|$)", re.I), "preference"),
    (re.compile(r"I love\s+(.+?)(?:\.|$)", re.I), "preference"),
    (re.compile(r"我不(.+?)(?:。|$)", re.I), "preference"),
    (re.compile(r"我喜欢(.+?)(?:。|$)", re.I), "preference"),
    (re.compile(r"我偏好(.+?)(?:。|$)", re.I), "preference"),
    (re.compile(r"我比较喜欢(.+?)(?:。|$)", re.I), "preference"),
]

# Patterns for project/task mentions
_PROJECT_PATTERNS = [
    (re.compile(r"(?:working on|working on a|building|building a|developing|creating)\s+(.+?)(?:\.|$)", re.I), "project"),
    (re.compile(r"(?:project|task|todo)\s*[:\-]?\s*(.+?)(?:\.|$)", re.I), "project"),
    (re.compile(r"(?:implementing|implement|debugging|testing)\s+(.+?)(?:\.|$)", re.I), "project"),
    (re.compile(r"在做(.+?)(?:项目|任务)(?:。|$)", re.I), "project"),
    (re.compile(r"开发(.+?)(?:。|$)", re.I), "project"),
]

# Patterns for health mentions
_HEALTH_PATTERNS = [
    (re.compile(r"(?:I've|I have|I'm having|having)\s+(?:a\s+)?(.+?)(?:headache|pain|ache|flu|cold|fever)", re.I), "health"),
    (re.compile(r"(?:feel|feeling)\s+(?:sick|tired|exhausted|drained|sore)", re.I), "health"),
    (re.compile(r"(?:my|My)\s+(?:head|back|stomach|leg|arm|hand|foot)\s+(?:hurts|is\s+sore)", re.I), "health"),
    (re.compile(r"头疼|头痛|发烧|感冒|不舒服|疲劳|累", re.I), "health"),
]

# Patterns for habit/repeated behavior
_HABIT_PATTERNS = [
    (re.compile(r"(?:usually|typically|always|often|every\s+(?:morning|day|week))\s+(.+?)(?:\.|$)", re.I), "habit"),
    (re.compile(r"(?:I go|I run|I walk|I swim|I exercise)\s+(?:\w+\s+){1,5}(?:in the|morning|evening|at\s+\d)", re.I), "habit"),
    (re.compile(r"每天|每周|早上|晚上|经常|习惯", re.I), "habit"),
]

# Patterns for skill/experience statements
_SKILL_PATTERNS = [
    (re.compile(r"(?:I have\s+)?(?:\d+\s+(?:years?|months?)\s+of\s+)?(?:experience|exp)\s+(?:in|with|as)\s+(.+?)(?:\s+and|\.|$)", re.I), "skill"),
    (re.compile(r"(?:I'm|I am)\s+(?:a\s+)?(?:senior|junior|lead|expert|proficient)\s+(?:.+?\s+)?(?:developer|engineer|designer|manager)", re.I), "skill"),
    (re.compile(r"(?:skilled|experienced|proficient)\s+in\s+(.+?)(?:\.|$)", re.I), "skill"),
    (re.compile(r"(?:certified|accredited)\s+(?:in|as)\s+(.+?)(?:\.|$)", re.I), "skill"),
    (re.compile(r"我有(.+?)(?:经验|开发|设计|管理)(?:。|$)", re.I), "skill"),
    (re.compile(r"(.+?)开发经验(.+?年|.+?月)", re.I), "skill"),
]

# Patterns for contact info
_CONTACT_PATTERNS = [
    (re.compile(r"(?:my\s+)?(?:email|e-mail)\s+is\s+([^\s@]+@[^\s@]+\.[^\s@]+)", re.I), "contact"),
    (re.compile(r"(?:my\s+)?phone\s+(?:number\s+)?is\s+([\d\-\(\)\+\s]{7,})", re.I), "contact"),
    (re.compile(r"(?:my\s+)?(?:wechat|微信|whatsapp|telegram)\s+is\s+([^\s,;]+)", re.I), "contact"),
    (re.compile(r"(?:my\s+)?(?:github|gitlab|bitbucket)\s+is\s+([^\s,;]+)", re.I), "contact"),
    (re.compile(r"我的邮箱是([^\s@]+@[^\s@]+\.[^\s@]+)", re.I), "contact"),
    (re.compile(r"我的电话是([\d\-\(\)\+\s]{7,})", re.I), "contact"),
]

# Patterns for goals and plans
_GOAL_PATTERNS = [
    (re.compile(r"(?:I'm|I am)\s+(?:planning|going|thinking)\s+to\s+(.+?)(?:\.|$)", re.I), "goal"),
    (re.compile(r"(?:my\s+)?(?:goal|target|objective)\s+is\s+(?:to\s+)?(.+?)(?:\.|$)", re.I), "goal"),
    (re.compile(r"(?:I|I'm)\s+(?:want|wish|hope)\s+to\s+(.+?)(?:\.|$)", re.I), "goal"),
    (re.compile(r"(?:in\s+)?(?:the\s+)?(?:future|soon|later)\s+I\s+want\s+to\s+(.+?)(?:\.|$)", re.I), "goal"),
    (re.compile(r"我打算(.+?)(?:。|$)", re.I), "goal"),
    (re.compile(r"我的目标是(.+?)(?:。|$)", re.I), "goal"),
    (re.compile(r"我想(.+?)(?:。|$)", re.I), "goal"),
]

# Patterns for relationships
_RELATIONSHIP_PATTERNS = [
    (re.compile(r"(?:I work with|working with|collaborate with)\s+([A-Z][a-z]+)(?:\s+on|\s+in|\s+as|\s+at|,|\.|$)", re.I), "relationship"),
    (re.compile(r"(?:my|the)\s+(?:wife|husband|son|daughter|father|mother|brother|sister|manager|coach|mentor|partner)\s+is\s+([A-Z][a-z]+)", re.I), "relationship"),
    (re.compile(r"(?:I'm|I am)\s+(?:married|engaged|partnered)\s+to\s+([A-Z][a-z]+)", re.I), "relationship"),
    (re.compile(r"(?:my|the)\s+(?:boss|colleague|team lead|teammate)\s+is\s+([A-Z][a-z]+)", re.I), "relationship"),
]

# Keywords for category inference
_CATEGORY_KEYWORDS = {
    FactType.PROJECT: ["project", "api", "building", "developing", "implementing", "coding", "bug", "feature", "release", "sprint", "任务", "项目", "开发", "代码"],
    FactType.HEALTH: ["headache", "pain", "tired", "sick", "doctor", "medicine", "sleep", "head", "头疼", "健康", "医生"],
    FactType.HABIT: ["morning", "every day", "usually", "routine", "habit", "exercise", "run", "gym", "每天", "习惯", "早上"],
    FactType.PREFERENCE: ["like", "prefer", "favorite", "love", "enjoy", "讨厌", "喜欢", "偏好"],
    FactType.SKILL: ["skill", "experience", "know", "expert", "proficient", "certified", "技能", "经验"],
    FactType.GOAL: ["goal", "target", "achieve", "learn", "plan", "want to", "打算", "目标", "计划"],
}


def _extract_facts_from_sentence(
    sentence: str,
    turn_number: int = 0,
    locale: str = "en",
) -> list[dict]:
    """Extract facts from a single sentence.

    Returns list of dicts with keys: content, category, tags, trust_score, source_turn
    """
    from .learning_identity import (
        extract_identity_hints,
        attach_identity_hint,
        is_unsafe_pronoun_only,
        infer_category_for_identity,
    )

    facts = []
    sentence_lower = sentence.lower()

    # Check explicit patterns first
    for pattern, category in _PREFERENCE_PATTERNS:
        for match in pattern.finditer(sentence):
            content = match.group(1).strip()
            if len(content) > 2:
                facts.append({
                    "content": _make_bilingual_content(content, locale),
                    "category": fact_type_to_category_code(FactType.PREFERENCE),
                    "tags": ["extracted", "explicit"],
                    "trust_score": 0.9,
                    "source_turn": turn_number,
                })

    for pattern, category in _PROJECT_PATTERNS:
        for match in pattern.finditer(sentence):
            content = match.group(1).strip()
            if len(content) > 2:
                facts.append({
                    "content": _make_bilingual_content(content, locale),
                    "category": fact_type_to_category_code(FactType.PROJECT),
                    "tags": ["extracted", "explicit"],
                    "trust_score": 0.8,
                    "source_turn": turn_number,
                })

    for pattern, category in _HEALTH_PATTERNS:
        for match in pattern.finditer(sentence):
            facts.append({
                "content": _make_bilingual_content(sentence[match.start():match.end()], locale),
                "category": fact_type_to_category_code(FactType.HEALTH),
                "tags": ["extracted", "health"],
                "trust_score": 0.7,
                "source_turn": turn_number,
            })

    for pattern, category in _SKILL_PATTERNS:
        for match in pattern.finditer(sentence):
            content = match.group(1).strip() if match.groups() else match.group(0).strip()
            if len(content) > 2:
                facts.append({
                    "content": _make_bilingual_content(content, locale),
                    "category": fact_type_to_category_code(FactType.SKILL),
                    "tags": ["extracted", "explicit"],
                    "trust_score": 0.8,
                    "source_turn": turn_number,
                })

    for pattern, category in _CONTACT_PATTERNS:
        for match in pattern.finditer(sentence):
            content = match.group(1).strip() if match.groups() else match.group(0).strip()
            if len(content) > 2:
                facts.append({
                    "content": _make_bilingual_content(content, locale),
                    "category": fact_type_to_category_code(FactType.CONTACT),
                    "tags": ["extracted", "explicit"],
                    "trust_score": 0.9,
                    "source_turn": turn_number,
                })

    for pattern, category in _GOAL_PATTERNS:
        for match in pattern.finditer(sentence):
            content = match.group(1).strip() if match.groups() else match.group(0).strip()
            if len(content) > 2:
                facts.append({
                    "content": _make_bilingual_content(content, locale),
                    "category": fact_type_to_category_code(FactType.GOAL),
                    "tags": ["extracted", "explicit"],
                    "trust_score": 0.7,
                    "source_turn": turn_number,
                })

    for pattern, category in _RELATIONSHIP_PATTERNS:
        for match in pattern.finditer(sentence):
            content = match.group(1).strip() if match.groups() else match.group(0).strip()
            if len(content) > 2:
                facts.append({
                    "content": _make_bilingual_content(content, locale),
                    "category": fact_type_to_category_code(FactType.RELATIONSHIP),
                    "tags": ["extracted", "explicit"],
                    "trust_score": 0.7,
                    "source_turn": turn_number,
                })

    # Extract identity hints for this sentence
    hints = extract_identity_hints(sentence, turn_number, locale)

    # If unsafe pronoun only and no facts, return empty
    if not hints and not facts:
        if is_unsafe_pronoun_only(sentence.strip(), locale):
            return []

    # Infer category from keywords if no explicit pattern matched
    if not facts:
        inferred = infer_category_from_keywords(sentence_lower)
        if inferred:
            facts.append({
                "content": _make_bilingual_content(sentence.strip(), locale),
                "category": fact_type_to_category_code(inferred),
                "tags": ["inferred"],
                "trust_score": 0.5,
                "source_turn": turn_number,
            })

    # If we have hints but no facts, create a fact from the hint
    if not facts and hints:
        hint = hints[0]
        category = infer_category_for_identity(hint.evidence_text, locale)
        facts.append({
            "content": _make_bilingual_content(hint.evidence_text, locale),
            "category": category,
            "tags": ["extracted", "identity:auto"],
            "trust_score": 0.75,
            "source_turn": turn_number,
        })

    # Attach identity hints to facts (identity-aware extraction)
    # Per spec Section 9: extract identity hints and attach to facts
    if facts and hints:
        for hint in hints:
            for fact in facts:
                fact = attach_identity_hint(fact, hint, turn_number)

    return facts


def extract_facts_from_text(
    text: str,
    turn_number: int = 0,
    locale: str = "en",
) -> list[dict]:
    """Extract facts from conversation text.

    Returns list of dicts with keys: content, category, tags, trust_score, source_turn

    Per spec Section 9: Process per-sentence to ensure proper identity scoping.
    """
    text_stripped = text.strip()
    if not text_stripped:
        return []

    # Early unsafe pronoun guard
    from .learning_identity import is_unsafe_pronoun_only
    if is_unsafe_pronoun_only(text_stripped, locale):
        return []

    # Split into sentences for proper scoping
    # Also split by conjunctions (and, but, Chinese comma ，) to separate clauses
    if locale == "zh":
        # Split by sentence-ending punctuation
        sentences = re.split(r'([。！？])', text_stripped)
        clause_list = []
        for i in range(0, len(sentences) - 1, 2):
            if sentences[i].strip():
                clause = sentences[i] + sentences[i + 1]
                # Split by Chinese comma within the clause
                sub_clauses = re.split(r'，\s*', clause)
                clause_list.extend([s.strip() for s in sub_clauses if s.strip()])
        if sentences[-1].strip():
            # Handle text without sentence-ending punctuation - split by comma
            final_text = sentences[-1].strip()
            if final_text and '，' in final_text:
                sub_clauses = re.split(r'，\s*', final_text)
                clause_list.extend([s.strip() for s in sub_clauses if s.strip()])
            else:
                clause_list.append(final_text)
        sentence_list = clause_list
    else:
        # Split by sentence-ending punctuation first
        sentences = re.split(r'(?<=[.!?])\s+', text_stripped)
        clause_list = []
        for sentence in sentences:
            sentence = sentence.strip()
            if not sentence:
                continue
            # Only split on conjunction if followed by a new identity anchor
            # Identity anchors: "my colleague/friend/...", "I ", "he ", "she ", "they "
            # Note: "the + Name" is intentionally excluded - with re.I flag, [A-Z]
            # matches lowercase too, so "the tea" would incorrectly split.
            # Non-anchor cases like "coffee and tea" should not split.
            sub_clauses = re.split(
                r'\s+(and|but)\s+(?=(?:my\s+(?:colleague|friend|client|mentor|teammate|boss|girlfriend|boyfriend|wife|husband|partner)|I\s+|he\s+|she\s+|they\s+))',
                sentence,
                flags=re.I
            )
            # Only keep non-delimiter parts (groups 0, 2, 4, ...)
            for i, part in enumerate(sub_clauses):
                if i % 2 == 0 and part.strip():
                    clause_list.append(part.strip())
        sentence_list = clause_list

    # Process each sentence and combine
    all_facts = []
    for sentence in sentence_list:
        sentence = sentence.strip()
        if sentence:
            sentence_facts = _extract_facts_from_sentence(sentence, turn_number, locale)
            all_facts.extend(sentence_facts)

    return all_facts


def _make_bilingual_content(text: str, locale: str) -> dict[str, str]:
    """Create bilingual content dict."""
    return {"en": text, "zh": text}


def infer_category_from_keywords(text: str) -> Optional[FactType]:
    """Infer category from keyword matching."""
    scores: dict[FactType, float] = {}

    for category, keywords in _CATEGORY_KEYWORDS.items():
        score = sum(1 for kw in keywords if kw.lower() in text)
        if score > 0:
            scores[category] = score / len(keywords)

    if not scores:
        return None

    return max(scores, key=scores.get)


def is_duplicate_content(new_content: str, existing_facts: list[Fact], threshold: float = 0.8) -> bool:
    """Check if content is similar to an existing fact (simple substring + keyword matching)."""
    new_lower = new_content.lower()

    for fact in existing_facts:
        if not fact.is_active:
            continue

        existing_en = fact.content.get("en", "").lower()
        existing_zh = fact.content.get("zh", "").lower()

        # Exact match
        if new_lower == existing_en or new_lower == existing_zh:
            return True

        # Substring match
        if len(new_lower) > 5 and (new_lower in existing_en or existing_en in new_lower):
            return True

        # Keyword overlap - only for longer content with very high overlap (>90%)
        new_words = set(re.findall(r'\w+', new_lower))
        existing_words = set(re.findall(r'\w+', existing_en + existing_zh))
        overlap = len(new_words & existing_words)
        # Only flag as duplicate if 90%+ word overlap AND content is reasonably long
        if len(new_words) >= 5 and overlap / max(len(new_words), 1) > 0.9:
            return True

    return False


def extract_facts_with_llm(
    text: str,
    turn_number: int = 0,
    locale: str = "en",
    *,
    llm_extractor: Any | None = None,
) -> list[dict]:
    """Extract facts using LLM with regex fallback.

    Tries LLM extraction first if available. Falls back to
    regex-based extraction on failure or if LLM is not configured.

    Args:
        text: Conversation text to extract from.
        turn_number: Current turn number.
        locale: User locale.
        llm_extractor: Optional LLMExtractor instance.

    Returns:
        List of fact dicts in provider format.
    """
    facts: list[dict] = []

    # Try LLM extraction first
    if llm_extractor is not None and llm_extractor.is_available():
        try:
            llm_facts = llm_extractor.extract_facts(text, locale=locale)
            for lf in llm_facts:
                content_zh = lf.get("content_zh", "")
                content_en = lf.get("content_en", "")
                if not content_zh and not content_en:
                    continue

                facts.append({
                    "content": {
                        "en": content_en or content_zh,
                        "zh": content_zh or content_en,
                    },
                    "category": lf.get("category_code", "personal_basic"),
                    "tags": ["extracted", "llm"],
                    "trust_score": lf.get("confidence", 0.5),
                    "source_turn": turn_number,
                })
        except Exception as e:
            import logging
            logging.getLogger(__name__).warning(
                "LLM extraction failed, falling back to regex: %s", e
            )

    # Fall back to regex extraction if LLM produced nothing
    if not facts:
        facts = extract_facts_from_text(text, turn_number, locale)

    return facts
