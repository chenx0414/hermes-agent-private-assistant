"""Subject Resolution for General Memory Subjects.

This module resolves the subject (project, tool, environment, workflow, etc.)
for a general memory based on user input and extracted facts.

Per spec: 通用记忆系统定位升级_spec.md section 8.1.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import TYPE_CHECKING

from .general_taxonomy import (
    CATEGORY_TO_SUBJECT_TYPE,
    SUBJECT_TYPES,
    build_stream_key,
    detect_query_intent,
    detect_subject_type_from_text,
    is_generic_request,
    normalize_subject_key,
)
from .subject_repositories import MemorySubjectAliasRepository, MemorySubjectRepository

if TYPE_CHECKING:
    from typing import Any


# Patterns for detecting subject types from text
PROJECT_PATTERNS = (
    r"repo|repository|项目|仓库|hermes-agent|这个 repo|当前项目",
    r"git@|github\.com|gitlab\.com",
)

TOOL_PATTERNS = (
    r"脚本|script|command|命令|run_tests|测试命令",
    r"\.sh$|\.py$|\.js$",
    r"scripts?/|/scripts?/",
)

ENVIRONMENT_PATTERNS = (
    r"环境|environment|path|路径|配置|config",
    r"HERMES_HOME|\.hermes/|profile\.db",
    r"数据库|db ",
)

WORKFLOW_PATTERNS = (
    r"工作流|workflow|流程|TDD|tdd|先写 spec",
    r"review|代码审查|提交|commit",
)

RESOURCE_PATTERNS = (
    r"文档|docs?|readme|spec|链接|url",
    r"参考|reference",
)


def _extract_alias_candidate_phrases(text: str) -> list[str]:
    """Extract phrases for alias matching, handling CJK+ASCII concatenation.

    Chinese queries often write project names with CJK chars concatenated to ASCII:
    - "这个repo" (这个 + repo) should match alias "这个repo"
    - "hermes-agent项目" should match alias "hermes-agent"
    This extracts these concatenated segments as candidate phrases.
    """
    phrases: list[str] = []
    # Pattern: CJK chars followed by ASCII alphanumeric (like "这个repo")
    # Extract both the concatenated form and the separated form
    cjk_ascii_pattern = re.compile(r"([一-鿿]+[a-zA-Z0-9_-]+|[a-zA-Z0-9_-]+[一-鿿]+)")
    for m in cjk_ascii_pattern.finditer(text):
        full = m.group(1)
        # Split CJK and ASCII parts
        cjk_part = ""
        ascii_part = ""
        for char in full:
            if "一" <= char <= "鿿":
                cjk_part += char
            else:
                ascii_part += char
        # Add full concatenated
        phrases.append(full)
        # Add CJK part alone
        if cjk_part:
            phrases.append(cjk_part)
        # Add ASCII part alone
        if ascii_part:
            phrases.append(ascii_part)
    return phrases


def _subject_to_candidate(subject_record: dict) -> dict:
    """Convert a subject record to a candidate dict for clarification."""
    return {
        "memory_subject_id": subject_record.get("memory_subject_id"),
        "subject_type": subject_record.get("subject_type"),
        "subject_key": subject_record.get("subject_key"),
        "display_name": subject_record.get("display_name"),
    }


@dataclass(frozen=True)
class MemorySubjectResolution:
    """Result of resolving a general memory subject.

    Attributes:
        subject_kind: The resolved subject type (project, tool, environment, etc.)
        memory_subject_id: The memory_subject ID if found/created
        subject_type: The subject_type (same as subject_kind for non-person)
        subject_key: The normalized subject key
        display_name: Human-readable display name
        aliases: Tuple of known aliases
        category_code: The category code this subject is being used with
        stream_key_hint: Generated stream key for this subject
        confidence: Confidence score 0-1
        needs_clarification: True if ambiguous or needs more info
        clarification_prompt: Prompt if clarification needed
        reasons: Tuple of reasons for this resolution
    """

    subject_kind: str
    memory_subject_id: int | None
    subject_type: str | None
    subject_key: str | None
    display_name: str | None
    aliases: tuple[str, ...]
    category_code: str | None
    stream_key_hint: str | None
    confidence: float
    needs_clarification: bool = False
    clarification_prompt: str | None = None
    candidates: tuple[dict, ...] = ()
    reasons: tuple[str, ...] = ()


class MemorySubjectResolver:
    """Resolves general memory subjects from user input.

    Per spec section 8.1, resolution priority:
    1. Explicit subject_type / subject_name / subject_key parameters
    2. Current workspace/repo path context
    3. Query中的 repo/project/tool/path/env var
    4. subject_aliases exact match
    5. Category intent inference
    6. Fallback: primary person or general
    """

    def __init__(self, conn: "Any") -> None:
        self.conn = conn
        self._subject_repo = MemorySubjectRepository(conn)
        self._alias_repo = MemorySubjectAliasRepository(conn)

    def resolve_for_write(
        self,
        owner_user_id: int,
        input_text: str,
        extracted_fact: dict | None = None,
    ) -> MemorySubjectResolution:
        """Resolve subject for writing a new general memory.

        Args:
            owner_user_id: The owner's user ID
            input_text: The original user input text
            extracted_fact: Optional extracted fact with subject_type, subject_name, etc.

        Returns:
            MemorySubjectResolution with resolved subject info
        """
        reasons: list[str] = []
        category_code = None
        subject_type = None
        subject_key = None
        display_name = None

        # Extract from fact if available
        if extracted_fact:
            subject_type = extracted_fact.get("subject_type")
            subject_key = extracted_fact.get("subject_key")
            subject_name = extracted_fact.get("subject_name")
            if subject_name and not display_name:
                display_name = subject_name
            category_code = extracted_fact.get("category") or extracted_fact.get("category_code")

        # Detect subject type from input text
        if not subject_type:
            detected = self._detect_subject_type(input_text)
            if detected:
                subject_type = detected
                reasons.append(f"Detected subject_type from text: {subject_type}")

        # Detect or normalize subject key
        if not subject_key and subject_type:
            detected_key = self._detect_subject_key(input_text, subject_type)
            if detected_key:
                subject_key = normalize_subject_key(detected_key)
                if not display_name:
                    display_name = detected_key
                reasons.append(f"Detected subject_key from text: {subject_key}")

        # If we have a category code, map to subject type
        if category_code and not subject_type:
            mapped = CATEGORY_TO_SUBJECT_TYPE.get(category_code)
            if mapped:
                subject_type = mapped
                reasons.append(f"Inferred subject_type from category: {category_code} -> {subject_type}")

        # Try to find existing subject
        memory_subject_id = None
        aliases: list[str] = []
        confidence = 0.5

        if subject_type and subject_key:
            existing = self._subject_repo.find_by_key(owner_user_id, subject_type, subject_key)
            if existing:
                memory_subject_id = existing["id"]
                display_name = existing["display_name"]
                confidence = existing["confidence"]
                # Get aliases
                alias_records = self._alias_repo.list_aliases(owner_user_id, memory_subject_id)
                aliases = tuple(a["alias"] for a in alias_records)
                reasons.append(f"Found existing subject: {subject_key}")

        # Check for "这个 repo" / "当前项目" patterns
        if self._is_current_project_reference(input_text):
            detected_key = self._detect_current_project_key(input_text)
            if detected_key:
                key_norm = normalize_subject_key(detected_key)
                # Try to find or create current project
                if subject_type is None:
                    subject_type = "project"
                existing = self._subject_repo.find_by_key(owner_user_id, subject_type, key_norm)
                if existing:
                    memory_subject_id = existing["id"]
                    display_name = existing["display_name"]
                    confidence = existing["confidence"]
                    aliases = tuple(a["alias"] for a in self._alias_repo.list_aliases(owner_user_id, memory_subject_id))
                    reasons.append(f"Resolved current project: {key_norm}")
                else:
                    # Don't auto-create, just set the key hint
                    subject_key = key_norm
                    if not display_name:
                        display_name = detected_key
                    confidence = 0.3
                    reasons.append(f"Detected current project but not yet created: {key_norm}")

        # Generate stream key hint
        stream_key_hint = None
        if subject_type:
            stream_key_hint = build_stream_key(
                subject_kind=subject_type,
                subject_key=subject_key,
                category_code=category_code or "general",
            )

        # Build resolution
        return MemorySubjectResolution(
            subject_kind=subject_type or "general",
            memory_subject_id=memory_subject_id,
            subject_type=subject_type,
            subject_key=subject_key,
            display_name=display_name,
            aliases=tuple(aliases),
            category_code=category_code,
            stream_key_hint=stream_key_hint,
            confidence=confidence,
            reasons=tuple(reasons),
        )

    def resolve_for_query(
        self,
        owner_user_id: int,
        query: str,
        explicit_subject_type: str | None = None,
        explicit_subject_name: str | None = None,
        workspace_path: str | None = None,
    ) -> MemorySubjectResolution:
        """Resolve subject for querying memories.

        Args:
            owner_user_id: The owner's user ID
            query: The user query string
            explicit_subject_type: If provided, force this subject type
            explicit_subject_name: If provided, use this subject name

        Returns:
            MemorySubjectResolution with resolved subject info
        """
        reasons: list[str] = []
        subject_type = explicit_subject_type
        subject_key = None
        display_name = explicit_subject_name

        # Check if this is a generic request (should not inject)
        if is_generic_request(query):
            return MemorySubjectResolution(
                subject_kind="general",
                memory_subject_id=None,
                subject_type=None,
                subject_key=None,
                display_name=None,
                aliases=(),
                category_code=None,
                stream_key_hint=None,
                confidence=0.0,
                reasons=("Generic request - no memory injection",),
            )

        # Detect query intent
        intents = detect_query_intent(query)
        if intents:
            reasons.append(f"Detected intents: {intents}")

        # If explicit subject given, use it
        if explicit_subject_name:
            detected = self._detect_subject_type(explicit_subject_name)
            if detected:
                subject_type = detected
            key = normalize_subject_key(explicit_subject_name)
            existing = self._subject_repo.find_by_key(owner_user_id, subject_type, key) if subject_type else None
            if existing:
                aliases = tuple(a["alias"] for a in self._alias_repo.list_aliases(owner_user_id, existing["id"]))
                return MemorySubjectResolution(
                    subject_kind=subject_type,
                    memory_subject_id=existing["id"],
                    subject_type=subject_type,
                    subject_key=key,
                    display_name=existing["display_name"],
                    aliases=aliases,
                    category_code=None,
                    stream_key_hint=build_stream_key(subject_type, key, ""),
                    confidence=existing["confidence"],
                    reasons=("Explicit subject found",),
                )

        # Try to resolve aliases
        if not subject_type:
            # Extract candidate phrases: whitespace tokens AND CJK-concatenated segments
            # This handles both "这个 repo" (spaced) and "这个repo" (concatenated)
            candidate_phrases = _extract_alias_candidate_phrases(query)
            # Try longer phrases first, then fall back to individual words
            words = query.split()
            candidate_phrases_set: set[str] = set()
            # Add whitespace-based phrases
            for length in range(len(words), 0, -1):
                for i in range(len(words) - length + 1):
                    phrase = " ".join(words[i:i + length])
                    candidate_phrases_set.add(phrase)
            # Add CJK-aware phrases
            for phrase in candidate_phrases:
                candidate_phrases_set.add(phrase)

            for phrase in sorted(candidate_phrases_set, key=len, reverse=True):
                resolved = self._alias_repo.resolve(owner_user_id, phrase)
                if resolved:
                    # Handle ambiguous aliases
                    if len(resolved) > 1:
                        # Multiple subjects match this alias - detect ambiguity
                        reasons.append(f"Ambiguous alias '{phrase}': {len(resolved)} subjects match")
                        return MemorySubjectResolution(
                            subject_kind="general",
                            memory_subject_id=None,
                            subject_type=None,
                            subject_key=None,
                            display_name=None,
                            aliases=(),
                            category_code=None,
                            stream_key_hint=None,
                            confidence=0.0,
                            needs_clarification=True,
                            clarification_prompt=f"Which project? Multiple matches: {', '.join(r['subject_key'] for r in resolved)}",
                            candidates=[
                                _subject_to_candidate(r) for r in resolved
                            ],
                            reasons=tuple(reasons),
                        )
                    # Found an alias
                    rec = resolved[0]
                    memory_subject_id = rec["memory_subject_id"]
                    subject_type = rec["subject_type"]
                    subject_key = rec["subject_key"]
                    display_name = rec["display_name"]
                    aliases = tuple(a["alias"] for a in self._alias_repo.list_aliases(owner_user_id, memory_subject_id))
                    confidence = rec["confidence"]
                    reasons.append(f"Resolved alias '{phrase}' to {subject_key}")
                    return MemorySubjectResolution(
                        subject_kind=subject_type,
                        memory_subject_id=memory_subject_id,
                        subject_type=subject_type,
                        subject_key=subject_key,
                        display_name=display_name,
                        aliases=aliases,
                        category_code=None,
                        stream_key_hint=build_stream_key(subject_type, subject_key, ""),
                        confidence=confidence,
                        needs_clarification=False,
                        reasons=tuple(reasons),
                    )

        # Check for "这个 repo" / "当前项目" patterns with workspace_path context
        if self._is_current_project_reference(query):
            detected_key = self._detect_current_project_key(query, workspace_path)
            if detected_key:
                key_norm = normalize_subject_key(detected_key)
                if subject_type is None:
                    subject_type = "project"
                existing = self._subject_repo.find_by_key(owner_user_id, subject_type, key_norm)
                if existing:
                    memory_subject_id = existing["id"]
                    display_name = existing.get("display_name", display_name)
                    aliases = tuple(a["alias"] for a in self._alias_repo.list_aliases(owner_user_id, memory_subject_id))
                    confidence = existing.get("confidence", 0.8)
                    reasons.append(f"Resolved current project from workspace: {key_norm}")
                    return MemorySubjectResolution(
                        subject_kind=subject_type,
                        memory_subject_id=memory_subject_id,
                        subject_type=subject_type,
                        subject_key=existing["subject_key"],
                        display_name=existing["display_name"],
                        aliases=aliases,
                        category_code=None,
                        stream_key_hint=build_stream_key(subject_type, existing["subject_key"], ""),
                        confidence=confidence,
                        reasons=tuple(reasons),
                    )

        # Detect from patterns
        if not subject_type:
            detected = self._detect_subject_type(query)
            if detected:
                subject_type = detected
                reasons.append(f"Detected subject_type from query: {subject_type}")

        if not subject_key and subject_type:
            detected_key = self._detect_subject_key(query, subject_type)
            if detected_key:
                subject_key = normalize_subject_key(detected_key)
                reasons.append(f"Detected subject_key from query: {subject_key}")

        # Build resolution
        return MemorySubjectResolution(
            subject_kind=subject_type or "general",
            memory_subject_id=None,
            subject_type=subject_type,
            subject_key=subject_key,
            display_name=display_name,
            aliases=(),
            category_code=None,
            stream_key_hint=build_stream_key(subject_type or "general", subject_key, "") if subject_type else None,
            confidence=0.4 if subject_type else 0.0,
            needs_clarification=False,
            reasons=tuple(reasons),
        )

    def _detect_subject_type(self, text: str) -> str | None:
        """Detect subject type from text content."""
        text_lower = text.lower()

        if any(re.search(p, text_lower) for p in PROJECT_PATTERNS):
            return "project"
        if any(re.search(p, text_lower) for p in TOOL_PATTERNS):
            return "tool"
        if any(re.search(p, text_lower) for p in ENVIRONMENT_PATTERNS):
            return "environment"
        if any(re.search(p, text_lower) for p in WORKFLOW_PATTERNS):
            return "workflow"
        if any(re.search(p, text_lower) for p in RESOURCE_PATTERNS):
            return "resource"

        # Try taxonomy detection
        return detect_subject_type_from_text(text)

    def _detect_subject_key(self, text: str, subject_type: str) -> str | None:
        """Detect subject key from text based on type."""
        text_lower = text.lower()

        # Common patterns for different types
        if subject_type == "project":
            # Look for project-like identifiers
            patterns = [
                r"hermes-agent",
                r"github\.com[/:][^/]+/([^/\s]+)",
                r"当前 (?:repo|项目|仓库)",
            ]
            for pattern in patterns:
                match = re.search(pattern, text_lower)
                if match:
                    return match.group(1) if match.groups() else match.group(0)

        elif subject_type == "tool":
            # Look for tool/script paths
            match = re.search(r"(scripts?/[^/\s]+|\S+\.(?:sh|py|js))", text_lower)
            if match:
                return match.group(1)

        elif subject_type == "environment":
            # Look for env var or path patterns
            match = re.search(r"(HERMES_HOME|[^/\s]+\.db|[^/\s]+/[^/\s]+)", text_lower)
            if match:
                return match.group(1)

        elif subject_type == "workflow":
            # Workflow doesn't usually have a key
            return "hermes.collaboration"

        return None

    def _is_current_project_reference(self, text: str) -> bool:
        """Check if text references current project/repo."""
        text_lower = text.lower()
        current_patterns = (
            "这个 repo", "当前 repo", "当前项目", "这个项目",
            "this repo", "current project", "current repo",
        )
        return any(p in text_lower for p in current_patterns)

    def _detect_current_project_key(self, text: str, workspace_path: str | None = None) -> str | None:
        """Detect the project key for current project references.

        Priority:
        1. workspace_path last component (if provided)
        2. Text mention of "hermes"
        """
        # Use workspace_path to derive project name
        if workspace_path:
            path = workspace_path.rstrip("/").rstrip("\\")
            parts = [p for p in path.replace("\\", "/").split("/") if p]
            if parts:
                project_name = parts[-1]
                if project_name and project_name not in (".", "..", "~"):
                    return project_name

        text_lower = text.lower()
        if "hermes" in text_lower:
            return "hermes-agent"
        return None

    def get_or_create_subject(
        self,
        owner_user_id: int,
        subject_type: str,
        subject_key: str,
        display_name: str,
        *,
        metadata: dict | None = None,
    ) -> tuple[dict, bool]:
        """Get or create a memory subject.

        Args:
            owner_user_id: The owner's user ID
            subject_type: Subject type
            subject_key: Normalized subject key
            display_name: Display name
            metadata: Optional metadata dict

        Returns:
            Tuple of (subject record, created: bool)
        """
        import json

        # Check if exists
        existing = self._subject_repo.find_by_key(owner_user_id, subject_type, subject_key)
        if existing:
            return existing, False

        # Create
        metadata_json = json.dumps(metadata) if metadata else None
        subject = self._subject_repo.create(
            owner_user_id=owner_user_id,
            subject_type=subject_type,
            subject_key=subject_key,
            display_name=display_name,
            metadata_json=metadata_json,
        )
        return subject, True

    def add_alias(
        self,
        owner_user_id: int,
        memory_subject_id: int,
        alias: str,
        alias_type: str = "inferred",
        confidence: float = 1.0,
    ) -> dict:
        """Add an alias to a subject.

        Args:
            owner_user_id: The owner's user ID
            memory_subject_id: The subject ID
            alias: The alias text
            alias_type: Type of alias
            confidence: Confidence score

        Returns:
            The created alias record
        """
        return self._alias_repo.get_or_create(
            owner_user_id=owner_user_id,
            memory_subject_id=memory_subject_id,
            alias=alias,
            alias_type=alias_type,
            confidence=confidence,
        )
