"""Identity Resolution for Cross-Session Memory.

This module resolves the subject person for a memory based on user input.

Per spec: Cross-Session Identity Resolution Spec
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from typing import Any


# Keywords that refer to the primary person (the owner themselves)
PRIMARY_PERSON_KEYWORDS = {
    # Chinese
    "我", "我自己", "本人", "用户", "主用户", "owner",
    # English
    "myself", "me", "I", "my", "myself",
}

# Mapping of relationship expressions to relation_type
RELATION_TYPE_MAP = {
    # Romantic partner (singleton)
    "女朋友": "romantic_partner",
    "男朋友": "romantic_partner",
    "伴侣": "romantic_partner",
    "对象": "romantic_partner",
    "老公": "romantic_partner",
    "老婆": "romantic_partner",
    "先生": "romantic_partner",
    "太太": "romantic_partner",
    "partner": "romantic_partner",
    "girlfriend": "romantic_partner",
    "boyfriend": "romantic_partner",
    "wife": "romantic_partner",
    "husband": "romantic_partner",
    # Friend (many)
    "朋友": "friend",
    "好友": "friend",
    "闺蜜": "friend",
    "兄弟": "friend",
    "pal": "friend",
    "friend": "friend",
    "buds": "friend",
    # Family (many)
    "妈妈": "family",
    "爸爸": "family",
    "父亲": "family",
    "母亲": "family",
    "家人": "family",
    "亲戚": "family",
    "family": "family",
    "mom": "family",
    "dad": "family",
    # Colleague (many)
    "同事": "colleague",
    "老板": "colleague",
    "上司": "colleague",
    "领导": "colleague",
    "负责人": "colleague",
    "下属": "colleague",
    "co-worker": "colleague",
    "coworker": "colleague",
    "colleague": "colleague",
    "leader": "colleague",
    "lead": "colleague",
    "manager": "colleague",
    "boss": "colleague",
    # Client (many)
    "客户": "client",
    "client": "client",
    # Mentor (many)
    "导师": "mentor",
    "老师": "mentor",
    "mentor": "mentor",
    # Mentee (many)
    "学生": "mentee",
    "徒弟": "mentee",
    "mentee": "mentee",
    "student": "mentee",
    # Acquaintance (many)
    "认识的人": "acquaintance",
    "网友": "acquaintance",
    "acquaintance": "acquaintance",
}


@dataclass(frozen=True)
class IdentityResolution:
    """Result of resolving subject person identity.

    Attributes:
        owner_user_id: The owner's user ID
        subject_person_id: The resolved subject person's ID (None if needs_clarification or new person)
        related_person_id: Optional related person ID (for relationship memories)
        needs_clarification: Whether we need to ask user for more info
        clarification_prompt: The prompt to show if clarification needed
        relation_type: The relation type if known (e.g., "friend", "colleague")
        person_name: The person's display name if a new person needs to be created
        person_reference: The original reference used (e.g., "女朋友") for lookup
        reason: Human-readable reason for this resolution
        alias_candidates: Ambiguous alias candidates for clarification (list of {id, display_name})
    """

    owner_user_id: int
    subject_person_id: int | None
    related_person_id: int | None
    needs_clarification: bool
    clarification_prompt: str | None
    relation_type: str | None
    person_name: str | None
    person_reference: str | None
    reason: str
    alias_candidates: tuple = ()


class IdentityResolver:
    """Resolves subject person from user input and extracted facts.

    This implements the identity resolution rules from the spec:
    1. Primary person keywords -> use primary person
    2. Known person by reference -> reuse existing person
    3. New person with info -> create after clarification
    4. Unknown -> ask for clarification
    """

    def __init__(self, conn: "Any") -> None:
        self.conn = conn

    def resolve(
        self,
        owner_user_id: int,
        input_text: str,
        extracted_fact: dict | None = None,
    ) -> IdentityResolution:
        """Resolve the subject person for a memory.

        Args:
            owner_user_id: The owner's user ID
            input_text: The original user input text
            extracted_fact: Optional extracted fact with person_name, relation info

        Returns:
            IdentityResolution with the resolved subject person
        """
        # If no fact extracted, assume primary person
        if extracted_fact is None:
            return self._resolve_primary_person(owner_user_id)

        person_name = extracted_fact.get("person_name")
        relation = extracted_fact.get("relation")

        # Check if it's primary person
        if self._is_primary_person_reference(input_text, person_name):
            return self._resolve_primary_person(owner_user_id)

        # If category is relationship but no person_name extracted, ask for clarification
        # This happens when extract_facts_from_text finds a relationship pattern but only
        # puts the person name in content, not person_name field
        category = extracted_fact.get("category")
        if category == "relationship" and not person_name:
            # The learning module extracted a relationship but didn't populate person_name
            # Ask for clarification rather than storing under primary person
            return IdentityResolution(
                owner_user_id=owner_user_id,
                subject_person_id=None,
                related_person_id=None,
                needs_clarification=True,
                clarification_prompt="Who is this relationship with? Please specify the person's name and how they relate to you.",
                relation_type=None,
                person_name=None,
                person_reference=None,
                reason="Relationship fact without person name - needs clarification",
            )

        # Check if it's a known person
        if person_name:
            known_person = self._find_person_by_reference(owner_user_id, person_name)
            if known_person is not None:
                return IdentityResolution(
                    owner_user_id=owner_user_id,
                    subject_person_id=known_person["id"],
                    related_person_id=None,
                    needs_clarification=False,
                    clarification_prompt=None,
                    relation_type=None,
                    person_name=None,
                    person_reference=person_name,
                    reason=f"Reused existing person: {person_name}",
                )

            # person_name was given but _find_person_by_reference returned None.
            # Check if it's an ambiguous alias (not "not found") before treating as new person.
            ambiguous_candidates = self._get_ambiguous_alias_candidates(owner_user_id, person_name)
            if ambiguous_candidates:
                return IdentityResolution(
                    owner_user_id=owner_user_id,
                    subject_person_id=None,
                    related_person_id=None,
                    needs_clarification=True,
                    clarification_prompt=f'"{person_name}" could refer to multiple people. Which one?',
                    relation_type=None,
                    person_name=person_name,
                    person_reference=person_name,
                    reason=f"Ambiguous alias '{person_name}' - needs clarification",
                    alias_candidates=tuple(ambiguous_candidates),
                )

        # New person detected - check if we have enough info
        if person_name and relation:
            relation_type = self._map_relation_type(relation)
            # If relation is not in RELATION_TYPE_MAP, ask for clarification
            if relation_type is None:
                return IdentityResolution(
                    owner_user_id=owner_user_id,
                    subject_person_id=None,
                    related_person_id=None,
                    needs_clarification=True,
                    clarification_prompt=self._build_clarification_prompt(person_name, relation),
                    relation_type=None,
                    person_name=person_name,
                    person_reference=person_name,
                    reason=f"Unmapped relation '{relation}' for {person_name}",
                )
            return IdentityResolution(
                owner_user_id=owner_user_id,
                subject_person_id=None,  # Will be created
                related_person_id=None,
                needs_clarification=False,
                clarification_prompt=None,
                relation_type=relation_type,
                person_name=person_name,
                person_reference=relation,
                reason=f"New person with relation: {person_name} ({relation_type})",
            )

        # New person but missing info
        if person_name:
            return IdentityResolution(
                owner_user_id=owner_user_id,
                subject_person_id=None,
                related_person_id=None,
                needs_clarification=True,
                clarification_prompt=self._build_clarification_prompt(person_name, relation),
                relation_type=None,
                person_name=person_name,
                person_reference=person_name,
                reason=f"New person needs clarification: {person_name}",
            )

        # No person detected, use primary person
        return self._resolve_primary_person(owner_user_id)

    def _is_primary_person_reference(self, input_text: str, person_name: str | None) -> bool:
        """Check if the input refers to the primary person.

        Uses word boundary matching to avoid substring matches like
        '我女朋友' incorrectly matching '我'.
        """
        import re

        text_lower = input_text.lower()

        # If person_name itself is a primary keyword, it's definitely primary person
        if person_name:
            person_lower = person_name.lower()
            for keyword in PRIMARY_PERSON_KEYWORDS:
                if keyword.lower() == person_lower:
                    return True

        # If we have a person_name, check if the text ONLY contains primary person reference
        # "我喜欢摄影" -> primary person (person_name="我")
        # "我女朋友喜欢日料" -> NOT primary person (has another person)
        if person_name:
            # Build pattern that matches ONLY the primary keywords, not substrings
            # Use word boundaries: \b for word boundary
            for keyword in PRIMARY_PERSON_KEYWORDS:
                pattern = r"(?<!\w)" + re.escape(keyword.lower()) + r"(?!\w)"
                if re.search(pattern, text_lower):
                    # Found a primary person keyword - check if there's other content
                    # Remove the keyword and see if there's meaningful content left
                    remaining = re.sub(pattern, "", text_lower).strip()
                    # If only punctuation/whitespace left, it's a pure primary reference
                    if not remaining or remaining in "，。、？！的得地":
                        return True
            return False

        # No person_name provided - check if the ENTIRE text is a primary reference
        for keyword in PRIMARY_PERSON_KEYWORDS:
            pattern = r"(?<!\w)" + re.escape(keyword.lower()) + r"(?!\w)"
            if re.fullmatch(pattern, text_lower):
                return True

        return False

    def _resolve_primary_person(self, owner_user_id: int) -> IdentityResolution:
        """Resolve to the primary person."""
        # Import here to avoid circular dependency
        from .repositories import PersonRepository

        person_repo = PersonRepository(self.conn)
        primary = person_repo.get_primary(owner_user_id)

        if primary is None:
            return IdentityResolution(
                owner_user_id=owner_user_id,
                subject_person_id=None,
                related_person_id=None,
                needs_clarification=True,
                clarification_prompt="Primary person not found. Please provide your name.",
                relation_type=None,
                person_name=None,
                person_reference=None,
                reason="Primary person not found",
            )

        return IdentityResolution(
            owner_user_id=owner_user_id,
            subject_person_id=primary["id"],
            related_person_id=None,
            needs_clarification=False,
            clarification_prompt=None,
            relation_type=None,
            person_name=None,
            person_reference=None,
            reason="Resolved to primary person",
        )

    def _find_person_by_reference(self, owner_user_id: int, reference: str) -> dict | None:
        """Find a person by display_name, nickname, alias, or relation reference.

        Uses person_aliases table and relationship memories to find persons.
        """
        from .repositories import PersonRepository, MemoryStreamRepository
        from .alias_resolver import PersonAliasResolver

        person_repo = PersonRepository(self.conn)
        stream_repo = MemoryStreamRepository(self.conn)

        # First try: exact match on persons table display_name and nickname
        persons = person_repo.list_by_owner(owner_user_id)
        reference_lower = reference.lower()
        for person in persons:
            if person.get("display_name", "").lower() == reference_lower:
                return person
            if person.get("nickname") and person["nickname"].lower() == reference_lower:
                return person

        # Second try: check person_aliases table via AliasResolver
        alias_resolver = PersonAliasResolver(self.conn)
        alias_result = alias_resolver.resolve_reference(owner_user_id, reference, allow_group=False)
        if alias_result.status == "resolved":
            person = person_repo.get_by_id(alias_result.person_id)
            if person is not None:
                return person

        # Third try: relation type lookup (e.g., "女朋友" -> romantic_partner)
        relation_type = self._map_relation_type(reference)
        if relation_type:
            related_persons = stream_repo.find_persons_by_relation(owner_user_id, relation_type)
            if related_persons:
                return related_persons[0]

        return None

    def _get_ambiguous_alias_candidates(
        self, owner_user_id: int, reference: str
    ) -> list[dict]:
        """Check if reference is an ambiguous alias and return candidates.

        Returns list of {id, display_name} if ambiguous, empty list otherwise.
        """
        from .alias_resolver import PersonAliasResolver
        alias_resolver = PersonAliasResolver(self.conn)
        result = alias_resolver.resolve_reference(owner_user_id, reference, allow_group=False)
        if result.status == "ambiguous" and result.candidates:
            return [
                {"id": c.person_id, "display_name": c.display_name}
                for c in result.candidates
            ]
        return []

    def _map_relation_type(self, relation: str) -> str | None:
        """Map a relation expression to a relation_type."""
        return RELATION_TYPE_MAP.get(relation)

    def _build_clarification_prompt(self, person_name: str | None, relation: str | None) -> str:
        """Build a clarification prompt for missing information."""
        if person_name and relation is None:
            return f"我还不知道\"{person_name}\"和你的关系。TA 是朋友、同事、家人，还是其他关系？"
        if person_name is None:
            return "这条信息是关于你本人，还是关于某个具体的人？"
        return f"我可以把 \"{person_name}\" 作为一个独立人物记录下来。怎么称呼 TA？TA 和你的关系是什么？"
