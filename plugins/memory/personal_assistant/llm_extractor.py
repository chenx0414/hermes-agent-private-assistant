"""LLM-powered semantic memory extraction.

Uses an LLMClient to extract structured memory facts from conversation text,
with fallback to the existing regex-based extractor.
"""

from __future__ import annotations

import json
import logging
import re
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from .llm_client import LLMClient

logger = logging.getLogger(__name__)

# Prompt for extracting memory facts from conversation
EXTRACTION_SYSTEM_PROMPT = """You are a memory extraction assistant. Your job is to extract structured facts about the user from conversation text.

## Rules
1. Extract facts that reveal user preferences, habits, relationships, projects, health, skills, or personal information.
2. Each fact must have a category: preference, habit, relationship, project, health, skill, personal_basic, emotion, schedule, intent, life_event, communication, interest.
3. Assign a confidence score (0.0-1.0) based on how clearly the fact is stated.
4. Determine the subject kind: "person" (about a specific person), "general" (about the user or general info).
5. When the user says something in Chinese, output content_zh. When English, output content_en. Provide both if mixed.
6. Include the exact evidence text that supports each fact.
7. Do NOT extract obvious or trivial information. Focus on meaningful, durable facts.
8. Output ONLY valid JSON array. No markdown, no explanations.

## Output Format
[
  {
    "content_zh": "中文内容 (omit if not applicable)",
    "content_en": "English content (omit if not applicable)",
    "category_code": "preference",
    "confidence": 0.85,
    "subject_kind": "general",
    "evidence_text": "exact quote from conversation"
  }
]"""

SUMMARY_SYSTEM_PROMPT = """You are a memory summarization assistant. Merge related memories into a concise, temporally-aware summary.

## Rules
1. Combine facts that refer to the same topic or event.
2. Preserve key details from each original memory.
3. Add temporal context if available (when this happened/changed).
4. Output ONLY valid JSON. No markdown, no explanations.

## Output Format
{
  "merged_content_zh": "合并后的中文内容",
  "merged_content_en": "Merged English content",
  "original_ids": ["id1", "id2"],
  "is_duplicate": true,
  "confidence": 0.9
}"""


def _parse_json_response(text: str) -> Any:
    """Parse JSON from LLM response, handling markdown code blocks."""
    if not text:
        return None

    # Try direct parse first
    try:
        return json.loads(text)
    except json.JSONDecodeError:
        pass

    # Try extracting from markdown code blocks
    json_match = re.search(r'```(?:json)?\s*\n?(.*?)\n?```', text, re.DOTALL)
    if json_match:
        try:
            return json.loads(json_match.group(1))
        except json.JSONDecodeError:
            pass

    # Try finding JSON array or object boundaries
    for pattern in [r'\[.*\]', r'\{.*\}']:
        match = re.search(pattern, text, re.DOTALL)
        if match:
            try:
                return json.loads(match.group(0))
            except json.JSONDecodeError:
                continue

    return None


class LLMExtractor:
    """Extracts memory facts from conversation using an LLM."""

    def __init__(self, client: "LLMClient") -> None:  # LLMClient
        self._client = client

    def is_available(self) -> bool:
        return self._client is not None and self._client.is_available()

    def extract_facts(
        self,
        conversation_text: str,
        *,
        locale: str = "zh",
        max_facts: int = 10,
    ) -> list[dict[str, Any]]:
        """Extract structured memory facts from conversation text.

        Args:
            conversation_text: The conversation text to extract from.
            locale: User's locale for language preference.
            max_facts: Maximum number of facts to extract.

        Returns:
            List of fact dicts with content_zh, content_en, category_code,
            confidence, subject_kind, evidence_text.
        """
        if not self.is_available():
            logger.debug("LLM extractor not available, skipping")
            return []

        # Truncate long conversations to fit context
        text = conversation_text
        if len(text) > 8000:
            text = text[:8000] + "\n... (truncated)"

        locale_hint = "Chinese (zh)" if locale == "zh" else "English (en)"
        user_message = (
            f"User locale: {locale_hint}\n"
            f"Extract up to {max_facts} facts from this conversation:\n\n"
            f"{text}"
        )

        try:
            response = self._client.chat(
                system_prompt=EXTRACTION_SYSTEM_PROMPT,
                user_message=user_message,
                temperature=0.3,
                max_tokens=2048,
            )
        except Exception as e:
            logger.warning("LLM extraction failed: %s", e)
            return []

        parsed = _parse_json_response(response)
        if not isinstance(parsed, list):
            logger.debug("LLM extraction returned non-list: %s", type(parsed))
            return []

        # Validate and normalize
        facts = []
        for item in parsed:
            if not isinstance(item, dict):
                continue
            fact = _normalize_fact(item)
            if fact:
                facts.append(fact)

        return facts[:max_facts]

    def summarize_memories(
        self,
        memories: list[dict[str, Any]],
        *,
        locale: str = "zh",
    ) -> dict[str, Any] | None:
        """Summarize and merge related memories.

        Args:
            memories: List of memory dicts with content_zh, content_en, id.
            locale: User's locale.

        Returns:
            Merged summary dict or None on failure.
        """
        if not self.is_available() or len(memories) < 2:
            return None

        memory_text = "\n".join(
            f"[{m.get('id', i)}] ZH: {m.get('content_zh', '')} | EN: {m.get('content_en', '')}"
            for i, m in enumerate(memories)
        )

        if len(memory_text) > 6000:
            memory_text = memory_text[:6000] + "\n... (truncated)"

        try:
            response = self._client.chat(
                system_prompt=SUMMARY_SYSTEM_PROMPT,
                user_message=f"Merge these related memories:\n\n{memory_text}",
                temperature=0.2,
                max_tokens=1024,
            )
        except Exception as e:
            logger.warning("LLM summarization failed: %s", e)
            return None

        return _parse_json_response(response)


def _normalize_fact(raw: dict[str, Any]) -> dict[str, Any] | None:
    """Normalize and validate a fact dict from LLM output."""
    content_zh = str(raw.get("content_zh", "") or "").strip()
    content_en = str(raw.get("content_en", "") or "").strip()

    if not content_zh and not content_en:
        return None

    category = str(raw.get("category_code", "") or "").strip().lower()
    valid_categories = {
        "preference", "habit", "relationship", "project", "health",
        "skill", "personal_basic", "emotion", "schedule", "intent",
        "life_event", "communication", "interest",
    }
    if category not in valid_categories:
        category = "personal_basic"

    try:
        confidence = float(raw.get("confidence", 0.5))
        confidence = max(0.0, min(1.0, confidence))
    except (ValueError, TypeError):
        confidence = 0.5

    subject_kind = str(raw.get("subject_kind", "") or "general").strip().lower()
    if subject_kind not in ("person", "general"):
        subject_kind = "general"

    evidence = str(raw.get("evidence_text", "") or "").strip()

    return {
        "content_zh": content_zh,
        "content_en": content_en,
        "category_code": category,
        "confidence": confidence,
        "subject_kind": subject_kind,
        "evidence_text": evidence,
        "source": "llm",
    }
