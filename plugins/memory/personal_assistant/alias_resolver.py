"""Alias Resolution for Person and Relation Aliases.

This module resolves natural language references to person_id using the
person_aliases table, with fallback to persons table.

Per spec: docx/spec/人物别名与关系别名解析_spec.md section 9.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Literal

if TYPE_CHECKING:
    from .repositories import PersonAliasRepository


# =============================================================================
# Constants
# =============================================================================


# Extended relation alias map (per spec section 8.1)
# Maps natural language relation expressions to relation_type
RELATION_ALIAS_MAP: dict[str, str] = {
    # Romantic partner - singleton
    "女朋友": "romantic_partner",
    "男朋友": "romantic_partner",
    "伴侣": "romantic_partner",
    "对象": "romantic_partner",
    "老婆": "romantic_partner",
    "老公": "romantic_partner",
    "先生": "romantic_partner",
    "太太": "romantic_partner",
    "partner": "romantic_partner",
    "girlfriend": "romantic_partner",
    "boyfriend": "romantic_partner",
    "wife": "romantic_partner",
    "husband": "romantic_partner",
    # Friend - many
    "朋友": "friend",
    "好友": "friend",
    "闺蜜": "friend",
    "friend": "friend",
    # Colleague - many
    "同事": "colleague",
    "同僚": "colleague",
    "队友": "colleague",
    "领导": "colleague",
    "负责人": "colleague",
    "colleague": "colleague",
    "coworker": "colleague",
    "co-worker": "colleague",
    "leader": "colleague",
    "lead": "colleague",
    "老板": "colleague",
    "上司": "colleague",
    "manager": "colleague",
    "boss": "colleague",
    # Client - many
    "客户": "client",
    "client": "client",
    # Family - many
    "妈妈": "family",
    "爸爸": "family",
    "母亲": "family",
    "父亲": "family",
    "家人": "family",
    "family": "family",
    # Mentor - many
    "导师": "mentor",
    "老师": "mentor",
    "mentor": "mentor",
    # Mentee - many
    "学生": "mentee",
    "徒弟": "mentee",
    "student": "mentee",
}

# Relation cardinality (per spec section 8.2)
# singleton: one unique person for this relation type
# many: multiple possible persons for this relation type
RELATION_CARDINALITY: dict[str, Literal["singleton", "many"]] = {
    "romantic_partner": "singleton",
    "mentor": "many",
    "mentee": "many",
    "family": "many",
    "friend": "many",
    "colleague": "many",
    "client": "many",
    "acquaintance": "many",
}

# Romantic partner aliases to auto-create for singleton relations (per spec section 11.2)
ROMANTIC_PARTNER_ALIASES = ["对象", "伴侣", "partner"]


# =============================================================================
# Data Types
# =============================================================================


AliasResolutionStatus = Literal[
    "resolved", "not_found", "ambiguous", "group"
]


@dataclass(frozen=True)
class AliasCandidate:
    """A single alias candidate result."""
    person_id: int
    display_name: str
    alias_id: int | None
    alias: str
    alias_norm: str
    alias_type: str
    relation_type: str | None
    confidence: float
    reason: str


@dataclass(frozen=True)
class AliasResolution:
    """Result of resolving an alias reference.

    Attributes:
        status: resolved / not_found / ambiguous / group
        person_id: Single person ID (set when status=resolved)
        person_ids: Multiple person IDs (set when status=group)
        alias: Original alias text used
        alias_norm: Normalized alias used for matching
        relation_type: relation_type if this was a relation alias
        candidates: All candidates found (for clarification)
        needs_clarification: True if ambiguous or group but allow_group=False
        clarification_prompt: Prompt string if needs_clarification
        reason: Human-readable explanation
    """
    status: AliasResolutionStatus
    person_id: int | None = None
    person_ids: tuple[int, ...] = field(default_factory=tuple)
    alias: str | None = None
    alias_norm: str | None = None
    relation_type: str | None = None
    candidates: tuple[AliasCandidate, ...] = field(default_factory=tuple)
    needs_clarification: bool = False
    clarification_prompt: str | None = None
    reason: str = ""


# =============================================================================
# Person Alias Resolver
# =============================================================================


class PersonAliasResolver:
    """Resolves natural language references to person_id using aliases."""

    def __init__(self, conn: "Any") -> None:
        self.conn = conn
        from .repositories import PersonAliasRepository, PersonRepository

        self._alias_repo: PersonAliasRepository = PersonAliasRepository(conn)
        self._person_repo: PersonRepository = PersonRepository(conn)

    def resolve_reference(
        self,
        owner_user_id: int,
        reference: str,
        *,
        allow_group: bool = False,
    ) -> AliasResolution:
        """Resolve a natural language reference to a person or group.

        Per spec section 10.1 resolution order:
        1. Normalize reference
        2. primary person exact aliases
        3. active person_aliases exact alias_norm
        4. persons.display_name exact
        5. persons.nickname exact
        6. relation alias map
        7. relationship memory relation_type fallback
        8. not_found

        Args:
            owner_user_id: The owner to scope the lookup
            reference: The natural language reference string
            allow_group: If True, many-relation with multiple candidates returns
                        status="group" instead of "ambiguous"

        Returns:
            AliasResolution with status and person_id(s)
        """
        from .repositories import normalize_alias

        if not reference or not reference.strip():
            return AliasResolution(status="not_found", reason="empty reference")

        alias_norm = normalize_alias(reference)

        # Step 1: Check primary person exact alias (skip for now - handled at provider level)

        # Step 2: Active person_aliases exact match
        alias_matches = self._alias_repo.find_by_alias(
            owner_user_id, reference, active_only=True
        )
        if alias_matches:
            return self._resolve_from_alias_matches(
                owner_user_id, alias_norm, alias_matches, reference, allow_group
            )

        # Step 3/4: persons.display_name or nickname exact match (case-insensitive)
        # find_by_reference checks both fields
        person_match = self._person_repo.find_by_reference(owner_user_id, alias_norm)
        if person_match is not None:
            return AliasResolution(
                status="resolved",
                person_id=person_match["id"],
                alias=reference,
                alias_norm=alias_norm,
                reason="matched persons.display_name or nickname",
            )

        # Step 5: Relation alias map
        relation_result = self._resolve_relation_alias(
            owner_user_id, alias_norm, reference, allow_group
        )
        if relation_result is not None:
            return relation_result

        # Step 6: Not found
        return AliasResolution(
            status="not_found",
            alias=reference,
            alias_norm=alias_norm,
            reason="no alias or person match found",
        )

    def _resolve_from_alias_matches(
        self,
        owner_user_id: int,
        alias_norm: str,
        alias_matches: list[dict],
        original_reference: str,
        allow_group: bool = False,
    ) -> AliasResolution:
        """Handle resolution when alias_matches are found."""
        # Build candidates
        candidates: list[AliasCandidate] = []
        for m in alias_matches:
            candidates.append(
                AliasCandidate(
                    person_id=m["person_id"],
                    display_name="",  # Will be filled below
                    alias_id=m["id"],
                    alias=m["alias"],
                    alias_norm=m["alias_norm"],
                    alias_type=m["alias_type"],
                    relation_type=m.get("relation_type"),
                    confidence=m.get("confidence", 1.0),
                    reason=f"matched alias {m['alias_type']}",
                )
            )
            # Fetch display name for each candidate
            person = self._person_repo.get_by_id(m["person_id"])
            if person:
                # Replace display_name in candidate
                candidates[-1] = AliasCandidate(
                    person_id=candidates[-1].person_id,
                    display_name=person["display_name"],
                    alias_id=candidates[-1].alias_id,
                    alias=candidates[-1].alias,
                    alias_norm=candidates[-1].alias_norm,
                    alias_type=candidates[-1].alias_type,
                    relation_type=candidates[-1].relation_type,
                    confidence=candidates[-1].confidence,
                    reason=candidates[-1].reason,
                )

        # Deduplicate by person_id (same person may have multiple alias types)
        unique_persons: dict[int, AliasCandidate] = {}
        for c in candidates:
            if c.person_id not in unique_persons:
                unique_persons[c.person_id] = c

        if len(unique_persons) == 1:
            c = next(iter(unique_persons.values()))
            return AliasResolution(
                status="resolved",
                person_id=c.person_id,
                alias=original_reference,
                alias_norm=alias_norm,
                relation_type=c.relation_type,
                candidates=tuple(unique_persons.values()),
                reason="unique alias match",
            )

        # Multiple persons for this alias -> ambiguous or group
        all_candidates = tuple(unique_persons.values())

        # Check if all share the same many relation_type -> group
        relation_types = {c.relation_type for c in all_candidates if c.relation_type}
        if (
            allow_group
            and len(relation_types) == 1
            and RELATION_CARDINALITY.get(next(iter(relation_types))) == "many"
        ):
            if len(all_candidates) > 1:
                return AliasResolution(
                    status="group",
                    person_ids=tuple(c.person_id for c in all_candidates),
                    alias=original_reference,
                    alias_norm=alias_norm,
                    relation_type=next(iter(relation_types)),
                    candidates=all_candidates,
                    reason="many-relation group",
                )

        # Otherwise ambiguous
        prompt = self._build_clarification_prompt(
            original_reference, all_candidates
        )
        return AliasResolution(
            status="ambiguous",
            person_ids=tuple(c.person_id for c in all_candidates),
            alias=original_reference,
            alias_norm=alias_norm,
            candidates=all_candidates,
            needs_clarification=True,
            clarification_prompt=prompt,
            reason="multiple persons match alias",
        )

    def _resolve_relation_alias(
        self,
        owner_user_id: int,
        alias_norm: str,
        original_reference: str,
        allow_group: bool,
    ) -> AliasResolution | None:
        """Try to resolve as a relation alias.

        Returns None if not a relation alias, otherwise the resolution.
        """
        # Check if this reference maps to a known relation_type
        relation_type = RELATION_ALIAS_MAP.get(alias_norm)
        if relation_type is None:
            return None

        # Find all aliases with this relation_type
        matches = self._alias_repo.list_by_relation_type(
            owner_user_id, relation_type, active_only=True
        )
        if not matches:
            return None

        # Get display names for all matches
        candidates: list[AliasCandidate] = []
        for m in matches:
            person = self._person_repo.get_by_id(m["person_id"])
            display_name = person["display_name"] if person else ""
            candidates.append(
                AliasCandidate(
                    person_id=m["person_id"],
                    display_name=display_name,
                    alias_id=m["id"],
                    alias=m["alias"],
                    alias_norm=m["alias_norm"],
                    alias_type=m["alias_type"],
                    relation_type=m.get("relation_type"),
                    confidence=m.get("confidence", 1.0),
                    reason=f"matched relation alias {relation_type}",
                )
            )

        if len(candidates) == 1:
            return AliasResolution(
                status="resolved",
                person_id=candidates[0].person_id,
                alias=original_reference,
                alias_norm=alias_norm,
                relation_type=relation_type,
                candidates=tuple(candidates),
                reason=f"unique relation alias match for {relation_type}",
            )

        # Multiple candidates for this relation
        cardinality = RELATION_CARDINALITY.get(relation_type, "many")
        if cardinality == "singleton":
            # Singleton relation should have only one person
            # Multiple matches = something wrong, treat as ambiguous
            prompt = self._build_clarification_prompt(original_reference, candidates)
            return AliasResolution(
                status="ambiguous",
                person_ids=tuple(c.person_id for c in candidates),
                alias=original_reference,
                alias_norm=alias_norm,
                relation_type=relation_type,
                candidates=tuple(candidates),
                needs_clarification=True,
                clarification_prompt=prompt,
                reason="singleton relation has multiple persons",
            )
        else:
            # Many relation - group or ambiguous based on allow_group
            if allow_group:
                return AliasResolution(
                    status="group",
                    person_ids=tuple(c.person_id for c in candidates),
                    alias=original_reference,
                    alias_norm=alias_norm,
                    relation_type=relation_type,
                    candidates=tuple(candidates),
                    reason=f"many-relation group for {relation_type}",
                )
            else:
                prompt = self._build_clarification_prompt(original_reference, candidates)
                return AliasResolution(
                    status="ambiguous",
                    person_ids=tuple(c.person_id for c in candidates),
                    alias=original_reference,
                    alias_norm=alias_norm,
                    relation_type=relation_type,
                    candidates=tuple(candidates),
                    needs_clarification=True,
                    clarification_prompt=prompt,
                    reason="many-relation requires clarification without allow_group",
                )

    def _build_clarification_prompt(
        self, alias_reference: str, candidates: list[AliasCandidate]
    ) -> str:
        """Build a human-readable clarification prompt."""
        person_names = [c.display_name for c in candidates]
        if len(person_names) == 2:
            names_str = f"{person_names[0]} and {person_names[1]}"
        else:
            names_str = ", ".join(person_names[:-1]) + f", and {person_names[-1]}"
        return f'"{alias_reference}" could refer to {names_str}. Which one?'

    def ensure_default_aliases_for_person(
        self,
        owner_user_id: int,
        person_id: int,
        *,
        display_name: str,
        nickname: str | None = None,
        relation_type: str | None = None,
        relation_alias: str | None = None,
        source_type: str = "system",
        source_ref: str | None = None,
    ) -> list[dict]:
        """Ensure default aliases exist for a person.

        Per spec section 11.2: creates display_name, nickname, and relation aliases.

        Args:
            owner_user_id: The owner to scope aliases
            person_id: The person to create aliases for
            display_name: The person's display_name (creates display_name alias)
            nickname: The person's nickname (creates nickname alias if provided)
            relation_type: If provided, creates relation aliases for this type
            relation_alias: The user's original relation expression
            source_type: Source of the alias (system/manual/learning/relationship)
            source_ref: Reference to the source (e.g., stream_id)

        Returns:
            List of created alias records
        """
        created: list[dict] = []

        # 1. Display name alias
        a = self._alias_repo.get_or_create(
            owner_user_id=owner_user_id,
            person_id=person_id,
            alias=display_name,
            alias_type="display_name",
            source_type=source_type,
            source_ref=source_ref,
        )
        created.append(a)

        # 2. Nickname alias if provided
        if nickname:
            a = self._alias_repo.get_or_create(
                owner_user_id=owner_user_id,
                person_id=person_id,
                alias=nickname,
                alias_type="nickname",
                source_type=source_type,
                source_ref=source_ref,
            )
            created.append(a)

        # 3. Relation aliases if relation_type provided
        if relation_type:
            relation_aliases = self.ensure_relation_aliases(
                owner_user_id=owner_user_id,
                person_id=person_id,
                relation_type=relation_type,
                relation_alias=relation_alias,
                source_type=source_type,
                source_ref=source_ref,
            )
            created.extend(relation_aliases)

        return created

    def ensure_relation_aliases(
        self,
        owner_user_id: int,
        person_id: int,
        relation_type: str,
        *,
        relation_alias: str | None = None,
        source_type: str = "relationship",
        source_ref: str | None = None,
    ) -> list[dict]:
        """Ensure relation aliases exist for a person and relation type.

        Per spec section 11.3: creates relation aliases from the relation_alias_map
        plus the user's original expression.

        For romantic_partner (singleton), also creates neutral aliases:
        对象, 伴侣, partner

        Args:
            owner_user_id: The owner to scope aliases
            person_id: The person to create aliases for
            relation_type: The canonical relation type
            relation_alias: The user's original relation expression
            source_type: Source of the alias
            source_ref: Reference to the source

        Returns:
            List of created alias records
        """
        created: list[dict] = []
        seen_alias_norms: set[str] = set()

        # Collect all relation alias texts to create
        alias_texts: list[str] = []

        # Add from RELATION_ALIAS_MAP for this relation_type
        for text, rtype in RELATION_ALIAS_MAP.items():
            if rtype == relation_type:
                alias_texts.append(text)

        # Deduplicate
        alias_texts = list(set(alias_texts))

        for alias_text in alias_texts:
            if alias_text in seen_alias_norms:
                continue
            seen_alias_norms.add(alias_text)
            a = self._alias_repo.get_or_create(
                owner_user_id=owner_user_id,
                person_id=person_id,
                alias=alias_text,
                alias_type="relation",
                relation_type=relation_type,
                source_type=source_type,
                source_ref=source_ref,
            )
            created.append(a)

        # Add user's original relation_alias if different
        if relation_alias:
            from .repositories import normalize_alias

            norm = normalize_alias(relation_alias)
            if norm not in seen_alias_norms:
                a = self._alias_repo.get_or_create(
                    owner_user_id=owner_user_id,
                    person_id=person_id,
                    alias=relation_alias,
                    alias_type="relation",
                    relation_type=relation_type,
                    source_type=source_type,
                    source_ref=source_ref,
                )
                created.append(a)

        # For romantic_partner singleton, also create neutral aliases
        if relation_type == "romantic_partner":
            for neutral_alias in ROMANTIC_PARTNER_ALIASES:
                if normalize_alias(neutral_alias) not in seen_alias_norms:
                    a = self._alias_repo.get_or_create(
                        owner_user_id=owner_user_id,
                        person_id=person_id,
                        alias=neutral_alias,
                        alias_type="relation",
                        relation_type=relation_type,
                        source_type="system",
                        source_ref=None,
                    )
                    created.append(a)

        return created
