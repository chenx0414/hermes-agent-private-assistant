"""High-precision diary person reference extraction."""

from __future__ import annotations

import re
from dataclasses import dataclass

from .train_models import EvidenceSpan, PersonCandidate

_NAMED_RELATION_PATTERNS = (
    re.compile(r"(?P<name>[\u4e00-\u9fff]{2,4})\s*是我的\s*(?P<relation>leader|老板|同事|朋友|客户|导师|舍友|室友)", re.I),
    re.compile(r"(?P<name>[A-Za-z][A-Za-z0-9_-]{1,32})\s*是我的\s*(?P<relation>leader|老板|同事|朋友|客户|导师|舍友|室友)", re.I),
    re.compile(r"(?:和|跟|与)\s*(?P<name>[\u4e00-\u9fff]{2,4}|[A-Za-z][A-Za-z0-9_-]{1,32})\s*(?:一起|聊天|讨论|玩|吃饭)", re.I),
)
_RELATION_ONLY_PATTERN = re.compile(r"\b(leader|sr)\b|(?<!\w)(舍友|室友|同事|朋友|客户|老板|导师)(?!\w)", re.I)
_LOWER_ALIAS_PATTERN = re.compile(r"\b(asai|sr)\b", re.I)
_NICKNAME_PATTERN = re.compile(r"(小宝宝|锅锅|迪克龙|体育生)")
_NON_PERSON_REFERENCE = frozenset({
    "claude",
    "claude code",
    "codex",
    "deepseek",
    "gemini",
    "gpt",
    "harness",
    "hermes",
    "hermes-agent",
    "memory",
    "minimax",
    "openai",
    "pareto code router",
    "skills",
    "train",
})


@dataclass(frozen=True)
class DiaryPersonDecision:
    raw_reference: str
    candidate_type: str
    resolution_status: str
    confidence: float
    relation_hint: str
    reason: str


class DiaryPersonCandidateScorer:
    """High-precision scorer for diary person references."""

    def score(self, raw_reference: str, evidence_text: str) -> DiaryPersonDecision:
        ref = raw_reference.strip()
        relation_hint = ""
        candidate_type = "explicit_name"
        confidence = 0.45
        reason = "weak_diary_reference"

        if ref.lower() in _NON_PERSON_REFERENCE:
            candidate_type = "non_person_subject"
            confidence = 0.0
            reason = "known_tool_or_project_reference"
        elif ref.lower() in {"leader", "sr"} or ref in {"舍友", "室友", "同事", "朋友", "客户", "老板", "导师"}:
            candidate_type = "relation_only"
            relation_hint = ref
            confidence = 0.55
            reason = "relation_only_diary_reference"
        elif ref in {"小宝宝", "锅锅", "迪克龙", "体育生"}:
            confidence = 0.72
            reason = "nickname_diary_reference"
        elif re.search(rf"(?:和|跟|与)\s*{re.escape(ref)}\s*(?:一起|聊天|讨论|玩|打|吃饭)", evidence_text, re.I):
            confidence = 0.74
            reason = "social_action_context"
        elif re.search(rf"{re.escape(ref)}\s*是我的\s*(?:leader|老板|同事|朋友|客户|导师|舍友|室友)", evidence_text, re.I):
            confidence = 0.8
            reason = "named_relation_context"

        return DiaryPersonDecision(
            raw_reference=ref,
            candidate_type=candidate_type,
            resolution_status="new_candidate",
            confidence=confidence,
            relation_hint=relation_hint,
            reason=reason,
        )


def extract_diary_person_references(evidence: EvidenceSpan, owner_user_id: int = 0) -> list[PersonCandidate]:
    """Extract diary-specific person references that generic CJK rules miss."""
    del owner_user_id
    text = evidence.evidence_text
    result: list[PersonCandidate] = []
    seen: set[str] = set()

    def add(
        raw: str,
        *,
        candidate_type: str = "explicit_name",
        relation_hint: str = "",
        confidence: float = 0.65,
    ) -> None:
        ref = raw.strip()
        if not ref or ref in seen:
            return
        result.append(PersonCandidate(
            raw_reference=ref,
            normalized_reference=ref.lower(),
            relation_hint=relation_hint,
            candidate_type=candidate_type,
            resolution_status="new_candidate",
            confidence=confidence,
            decision_reason="diary_high_precision_reference",
        ))
        seen.add(ref)

    for pattern in _NAMED_RELATION_PATTERNS:
        for match in pattern.finditer(text):
            add(match.group("name"), relation_hint=match.groupdict().get("relation", ""), confidence=0.78)

    for match in _LOWER_ALIAS_PATTERN.finditer(text):
        add(match.group(1), confidence=0.7)

    for match in _NICKNAME_PATTERN.finditer(text):
        add(match.group(1), confidence=0.72)

    for match in _RELATION_ONLY_PATTERN.finditer(text):
        rel = next(g for g in match.groups() if g)
        add(rel, candidate_type="relation_only", relation_hint=rel, confidence=0.55)

    return result
