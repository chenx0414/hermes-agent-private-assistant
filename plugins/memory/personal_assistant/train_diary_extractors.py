"""High-value diary memory extractors for Train ingestion."""

from __future__ import annotations

import re

from .train_models import EvidenceSpan, MemoryCandidate

_GAME_PATTERN = re.compile(r"(?:玩|打|开黑).{0,12}(瓦|lol|LOL|英雄联盟|无畏契约)", re.I)
_MODEL_TOOL_PATTERN = re.compile(r"(deepseek|minimax|Claude Code|claude code|GPT|OpenAI|Gemini|Codex)", re.I)
_PROJECT_PATTERN = re.compile(r"(Hermes|hermes-agent|Train|harness|记忆系统|私人助理|memory)", re.I)
_SOCIAL_PATTERN = re.compile(r"(?:和|跟|与).{1,24}(?:一起|聊天|讨论|玩|吃饭)|(?:leader|同事|朋友|舍友|室友).{0,16}(?:聊|讨论|帮|安排)", re.I)
_EMOTION_STATE_PATTERN = re.compile(r"焦虑|烦躁|疲惫|很累|累|难过|伤心|压力|开心|兴奋|放松")


class DiaryHighValueExtractor:
    """Extract durable diary facts that help later retrieval.

    The output is intentionally sparse and high precision. Private emotional
    details are left to the legacy emotion extractor plus diary review policy.
    """

    def extract(self, evidence: EvidenceSpan) -> list[MemoryCandidate]:
        text = evidence.evidence_text.strip()
        if not text:
            return []

        candidates: list[MemoryCandidate] = []
        if _GAME_PATTERN.search(text):
            candidates.append(_candidate(
                evidence,
                "interest",
                text,
                tags=["diary", "activity", "game"],
                confidence=0.82,
            ))

        if _MODEL_TOOL_PATTERN.search(text):
            candidates.append(_candidate(
                evidence,
                "tool_habit",
                text,
                tags=["diary", "tool", "model"],
                confidence=0.82,
                subject_kind="tool",
                subject_key="ai_model",
            ))

        if _PROJECT_PATTERN.search(text):
            candidates.append(_candidate(
                evidence,
                "project",
                text,
                tags=["diary", "project"],
                confidence=0.84,
                subject_kind="project",
                subject_key=_project_key(text),
            ))

        if _EMOTION_STATE_PATTERN.search(text):
            candidates.append(_candidate(
                evidence,
                "emotion",
                text,
                tags=["diary", "state_summary"],
                confidence=0.76,
            ))

        if _SOCIAL_PATTERN.search(text):
            candidates.append(_candidate(
                evidence,
                "relationship",
                text,
                tags=["diary", "social"],
                confidence=0.65,
                temporal_status="one_time_event",
                write_action="needs_review",
            ))

        return candidates


def _candidate(
    evidence: EvidenceSpan,
    category_code: str,
    text: str,
    *,
    tags: list[str],
    confidence: float,
    subject_kind: str = "",
    subject_key: str = "",
    temporal_status: str = "current_candidate",
    write_action: str = "create_stream",
) -> MemoryCandidate:
    return MemoryCandidate(
        category_code=category_code,
        content_json={"zh": text},
        write_action=write_action,
        evidence_text=text,
        source_uri=evidence.source_uri,
        tags_json=tags,
        occurred_at=evidence.occurred_at,
        confidence=confidence,
        temporal_status=temporal_status,
        subject_kind=subject_kind,
        subject_key=subject_key,
    )


def _project_key(text: str) -> str:
    lowered = text.lower()
    if "hermes" in lowered:
        return "hermes-agent"
    if "harness" in lowered:
        return "harness"
    if "train" in text:
        return "train"
    return "diary_project"
