"""Diary-specific filters for Train ingestion.

Diary text is informal and often contains short Chinese verb/object fragments
that look like names to generic CJK extraction. Keep this layer conservative:
only preserve person candidates with an explicit relation/name signal or a
known alias-like surface, and route uncertain memories to review.
"""

from __future__ import annotations

import re
from dataclasses import replace

from .train_models import MemoryCandidate, PersonCandidate


DIARY_PERSON_NOISE = frozenset({
    "醒来",
    "累累嘟",
    "刚刚",
    "刚刚讨论",
    "整理",
    "记忆",
    "相关",
    "讨论",
    "电脑",
    "吃完饭啦",
    "每天限时",
    "第二天醒",
    "也有点疲",
    "今天醒来",
    "继续推进",
    "真实验收",
})

DIARY_ALLOWED_REFERENCES = frozenset({
    "leader",
    "sr",
    "asai",
    "小宝宝",
    "锅锅",
    "迪克龙",
    "体育生",
    "舍友",
    "室友",
})

DIARY_NON_PERSON_REFERENCES = frozenset({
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

_CJK_NAME = re.compile(r"^[\u4e00-\u9fff]{2,4}$")
_ASCII_ALIAS = re.compile(r"^[A-Za-z][A-Za-z0-9_-]{1,32}$")
_EXPLICIT_RELATION_TEXT = re.compile(
    r"(?:我的|我|和|跟|与).{0,8}(?:leader|sr|同事|朋友|舍友|室友|客户|老板|导师|女朋友|男朋友)"
    r"|(?:leader|sr|同事|朋友|舍友|室友|客户|老板|导师|女朋友|男朋友).{0,8}(?:是|叫|为)",
    re.I,
)
_EXPLICIT_NAMED_RELATION = re.compile(
    r"(?:[\u4e00-\u9fff]{2,4}|[A-Za-z][A-Za-z0-9_-]{1,32})\s*是我的\s*"
    r"(?:leader|老板|同事|朋友|客户|导师|舍友|室友|女朋友|男朋友)",
    re.I,
)
_LOW_VALUE_PERSON_CHARS = frozenset("今明昨很有点正在继续相关讨论整理记忆电脑真实验收吃完饭啦")

_THINKING_OR_LOG = re.compile(r"thinking|内心独白|工具日志|日志|traceback|debug|测试输出", re.I)
_PRIVATE_REVIEW = re.compile(r"焦虑|烦躁|疲惫|很累|累|难过|伤心|压力|情绪|睡眠|失眠|健康|生病|头疼|头痛")
_SOCIAL_REVIEW = re.compile(
    r"(?:和|跟|与)\s*(?:[\u4e00-\u9fff]{2,4}|[A-Za-z][A-Za-z0-9_-]{1,32}).{0,20}(?:一起|聊|讨论|玩|吃饭)"
    r"|(?:leader|同事|朋友|舍友|室友|客户|老板|导师)",
    re.I,
)


class DiaryNoiseFilter:
    """Deterministic diary noise filter required by the diary Train spec."""

    def is_person_noise(self, text: str, *, context: str = "") -> bool:
        raw = text.strip()
        if not raw:
            return True
        if raw in DIARY_PERSON_NOISE:
            return True
        if raw.lower() in DIARY_NON_PERSON_REFERENCES:
            return True
        if raw.lower() in DIARY_ALLOWED_REFERENCES:
            return False
        if _CJK_NAME.fullmatch(raw) and any(ch in _LOW_VALUE_PERSON_CHARS for ch in raw):
            return True
        if context and _EXPLICIT_RELATION_TEXT.search(context):
            return False
        return False

    def is_memory_noise(self, text: str, *, category_code: str = "") -> bool:
        del category_code
        stripped = text.strip()
        return not stripped or _THINKING_OR_LOG.search(stripped) is not None

    def is_sensitive_diary_event(self, text: str) -> bool:
        return _PRIVATE_REVIEW.search(text) is not None or _SOCIAL_REVIEW.search(text) is not None


def filter_diary_person_candidates(
    candidates: list[PersonCandidate],
    evidence_text: str,
) -> list[PersonCandidate]:
    """Return diary person candidates worth persisting for review/apply.

    This intentionally filters more aggressively than the generic resolver.
    Generic resolver output is still useful for already-known persons, but
    new diary candidates require a relation/name signal or known alias-like
    surface to avoid polluting `persons` with verbs and noun fragments.
    """
    filtered: list[PersonCandidate] = []
    seen: set[str] = set()
    for cand in candidates:
        raw = cand.raw_reference.strip()
        raw_lower = raw.lower()
        if not raw or raw in seen:
            continue
        if raw in DIARY_PERSON_NOISE:
            continue
        if raw_lower in DIARY_NON_PERSON_REFERENCES:
            continue
        if cand.resolution_status == "resolved":
            filtered.append(cand)
            seen.add(raw)
            continue
        if raw_lower in DIARY_ALLOWED_REFERENCES:
            filtered.append(cand)
            seen.add(raw)
            continue
        if _ASCII_ALIAS.fullmatch(raw) and raw[0].islower() and _has_direct_social_signal(raw, evidence_text):
            filtered.append(cand)
            seen.add(raw)
            continue
        if _CJK_NAME.fullmatch(raw):
            if any(ch in _LOW_VALUE_PERSON_CHARS for ch in raw):
                continue
            if _EXPLICIT_RELATION_TEXT.search(evidence_text) or raw.startswith(("小", "老", "阿")):
                filtered.append(cand)
                seen.add(raw)
    return filtered


def _has_direct_social_signal(raw_reference: str, evidence_text: str) -> bool:
    escaped = re.escape(raw_reference)
    return re.search(
        rf"(?:和|跟|与)\s*{escaped}\s*(?:一起|聊天|讨论|玩|打|吃饭)"
        rf"|{escaped}\s*(?:说|聊|讨论|帮|安排|一起)",
        evidence_text,
        re.I,
    ) is not None


def apply_diary_candidate_policy(candidate: MemoryCandidate) -> MemoryCandidate:
    """Apply conservative diary-mode write policy to a memory candidate."""
    text = candidate.evidence_text or _candidate_text(candidate)
    if _THINKING_OR_LOG.search(text):
        return replace(
            candidate,
            write_action="reject_thinking",
            confidence=0.0,
            risk_flags_json=tuple([*candidate.risk_flags_json, "thinking_or_log"]),
        )

    if candidate.category_code == "personal_basic" and _EXPLICIT_NAMED_RELATION.search(text):
        return replace(candidate, write_action="create_stream", confidence=max(candidate.confidence, 0.74))

    if candidate.category_code != "relationship" and _SOCIAL_REVIEW.search(text):
        return replace(
            candidate,
            write_action="needs_review",
            confidence=min(candidate.confidence, 0.49),
            risk_flags_json=tuple([*candidate.risk_flags_json, "social_context_requires_review"]),
        )

    if candidate.category_code == "emotion" and "state_summary" in candidate.tags_json:
        return candidate

    if candidate.category_code == "relationship" and _EXPLICIT_NAMED_RELATION.search(text):
        return replace(candidate, write_action="create_stream", confidence=max(candidate.confidence, 0.74))

    if candidate.category_code in {"relationship", "health", "emotion", "personal_basic"}:
        flags = list(candidate.risk_flags_json)
        if candidate.category_code in {"relationship", "personal_basic"}:
            flags.append("unresolved_diary_context")
        if _PRIVATE_REVIEW.search(text):
            flags.append("private_diary_state")
        return replace(
            candidate,
            write_action="needs_review",
            confidence=min(candidate.confidence, 0.49),
            risk_flags_json=tuple(dict.fromkeys(flags)),
        )

    if candidate.category_code == "interest" and candidate.confidence >= 0.7:
        return candidate

    if candidate.confidence < 0.72:
        return replace(candidate, write_action="needs_review")

    return candidate


def _candidate_text(candidate: MemoryCandidate) -> str:
    content = candidate.content_json
    if not isinstance(content, dict):
        return str(content)
    values: list[str] = []
    for value in content.values():
        if isinstance(value, str):
            values.append(value)
    return " ".join(values)
