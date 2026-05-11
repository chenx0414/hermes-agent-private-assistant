"""General Memory Taxonomy for Non-Person Subjects.

This module defines subject types, category codes, and stream_key generation
for the general memory system per 通用记忆系统定位升级_spec.md section 8.3.

Subject types:
    - person: Human beings (handled by persons table)
    - project: Software projects, repositories
    - tool: Scripts, commands, utilities
    - environment: Runtime environments, configurations
    - workflow: Process preferences, collaboration styles
    - resource: Files, URLs, documentation
    - organization: Companies, teams, groups
    - concept: Abstract ideas, patterns
    - general: Uncategorized or multi-type subjects

Category codes (extended from FactType):
    - project_convention: Stable project rules and conventions
    - tool_habit: Preferred commands and operational habits
    - environment_config: Paths, configuration, runtime details
    - workflow_preference: User's preferred ways of working
    - decision: Confirmed design decisions and rationale
    - troubleshooting: Known errors and fix steps
    - resource: Important files, docs, URLs
    - implementation_note: Durable technical notes
"""

from __future__ import annotations

from typing import Literal

# =============================================================================
# Subject Types
# =============================================================================

SUBJECT_TYPES = {
    "person",
    "project",
    "tool",
    "environment",
    "workflow",
    "resource",
    "organization",
    "concept",
    "general",
}  # noqa: RUF012

SUBJECT_TYPE_DESCRIPTION: dict[str, str] = {
    "person": "Human beings (handled by persons table)",
    "project": "Software projects, repositories, codebases",
    "tool": "Scripts, commands, utilities, CLIs",
    "environment": "Runtime environments, configurations, paths",
    "workflow": "Process preferences, collaboration styles, habits",
    "resource": "Files, URLs, documentation, references",
    "organization": "Companies, teams, groups, projects",
    "concept": "Abstract ideas, patterns, methodologies",
    "general": "Uncategorized or multi-type subjects",
}

# Person subject type - uses existing persons table
PERSON_SUBJECT_TYPE = "person"

# =============================================================================
# General Category Codes (Extended from FactType)
# =============================================================================

GENERAL_CATEGORY_CODES = {
    "project_convention",
    "tool_habit",
    "environment_config",
    "workflow_preference",
    "decision",
    "troubleshooting",
    "resource",
    "implementation_note",
}  # noqa: RUF012

CATEGORY_CODE_DESCRIPTION: dict[str, str] = {
    "project_convention": "Stable rules and conventions for a project or repository",
    "tool_habit": "Preferred commands, tools, and operational habits",
    "environment_config": "Local paths, configuration, runtime and profile details",
    "workflow_preference": "User-preferred ways of working with Hermes or coding agents",
    "decision": "Durable decisions and rationale",
    "troubleshooting": "Known errors, fixes, recovery steps, and debugging notes",
    "resource": "Important files, docs, URLs, commands, and references",
    "implementation_note": "Durable technical notes about implementation state",
}

# Category code to subject type mapping (what type of subject this category belongs to)
CATEGORY_TO_SUBJECT_TYPE: dict[str, str] = {
    "project_convention": "project",
    "tool_habit": "tool",
    "environment_config": "environment",
    "workflow_preference": "workflow",
    "decision": "concept",
    "troubleshooting": "concept",
    "resource": "resource",
    "implementation_note": "concept",
}

# =============================================================================
# Stream Key Generation
# =============================================================================

STREAM_KEY_PREFIX = {
    "person": "",
    "project": "project",
    "tool": "tool",
    "environment": "environment",
    "workflow": "workflow",
    "resource": "resource",
    "organization": "org",
    "concept": "concept",
    "general": "general",
}


def build_stream_key(
    subject_kind: str,
    subject_key: str | None,
    category_code: str,
    content: str | None = None,
) -> str:
    """Build a stream key that includes subject information.

    Per spec section 6.4, the stream_key encodes subject info to avoid
    collisions between different subject types.

    Format:
        - person: "category.code" (e.g., "interest.food")
        - project: "project:key:category.code" (e.g., "project:hermes-agent:convention.test_runner")
        - tool: "tool:key:category.code" (e.g., "tool:scripts/run_tests.sh:habit.default")
        - environment: "environment:key:category.code"
        - workflow: "workflow:key:category.code"
        - resource: "resource:key:category.code"
        - concept: "concept:key:category.code"
        - general: "general:key:category.code"

    Args:
        subject_kind: The subject type (project, tool, environment, etc.)
        subject_key: The normalized subject key (e.g., hermes-agent)
        category_code: The memory category code (e.g., project_convention)
        content: Optional content for additional differentiation

    Returns:
        A stream key string with subject encoded
    """
    prefix = STREAM_KEY_PREFIX.get(subject_kind, "general")

    if subject_kind == "person":
        # Person memories don't encode subject in key
        return category_code

    # Non-person subjects encode type:key:category
    if subject_key:
        if prefix:
            return f"{prefix}:{subject_key}:{category_code}"
        return f"{subject_key}:{category_code}"

    # Fallback without subject key
    if prefix:
        return f"{prefix}:{category_code}"
    return category_code


def parse_stream_key(stream_key: str) -> dict:
    """Parse a stream key to extract subject info.

    Args:
        stream_key: The stream key to parse

    Returns:
        Dict with subject_kind, subject_key, category_code
    """
    parts = stream_key.split(":")

    if len(parts) < 2:
        # Person memory or simple key
        return {
            "subject_kind": "person",
            "subject_key": None,
            "category_code": parts[0] if parts else "",
        }

    # Check if first part is a known prefix
    prefix = parts[0]
    prefix_to_kind = {v: k for k, v in STREAM_KEY_PREFIX.items()}

    if prefix in prefix_to_kind:
        subject_kind = prefix_to_kind[prefix]
        # parts = [prefix, subject_key, category_code, ...]
        if len(parts) >= 3:
            return {
                "subject_kind": subject_kind,
                "subject_key": parts[1],
                "category_code": ":".join(parts[2:]),
            }
        elif len(parts) == 2:
            return {
                "subject_kind": subject_kind,
                "subject_key": parts[1],
                "category_code": "",
            }

    # No recognized prefix - could be project:key format
    if len(parts) >= 2:
        # Try to detect if it's an encoded key
        return {
            "subject_kind": "general",
            "subject_key": parts[0],
            "category_code": ":".join(parts[1:]),
        }

    return {
        "subject_kind": "person",
        "subject_key": None,
        "category_code": stream_key,
    }


# =============================================================================
# Subject Alias Normalization
# =============================================================================

# Alias normalization for general subjects (similar to person aliases)
# These patterns indicate subject types based on content
SUBJECT_INDICATORS: dict[str, tuple[str, ...]] = {
    "project": (
        "repo", "repository", "project", "项目", "仓库",
        "这个 repo", "当前 repo", "当前项目",
        "github", "gitlab", "本地项目",
    ),
    "tool": (
        "脚本", "命令", "command", "script", "tool",
        "scripts/", "/scripts", "run_tests", "测试命令",
        ".sh", ".py", ".js", "命令行",
    ),
    "environment": (
        "环境", "配置", "config", "path", "路径",
        "profile", "环境变量", "env", "HERMES_HOME",
        "数据库", "db", "profile.db",
    ),
    "workflow": (
        "工作流", "流程", "workflow", "process",
        "tDD", "TDD", "先写 spec", "先写测试",
        "review", "代码审查", "提交", "commit",
    ),
    "resource": (
        "文档", "docs", "文档", "readme", "spec",
        "链接", "url", "reference", "参考",
    ),
    "organization": (
        "公司", "团队", "org", "organization",
        "组", "部门", "team",
    ),
    "concept": (
        "设计", "方案", "decision", "决策",
        "架构", "pattern", "模式",
    ),
}


def detect_subject_type_from_text(text: str) -> str | None:
    """Detect subject type from text content.

    Looks for indicators that suggest a particular subject type.

    Args:
        text: Text to analyze

    Returns:
        Detected subject type or None if unclear
    """
    text_lower = text.lower()

    for subject_type, indicators in SUBJECT_INDICATORS.items():
        for indicator in indicators:
            if indicator.lower() in text_lower:
                return subject_type

    return None


# =============================================================================
# Subject Key Normalization
# =============================================================================

def normalize_subject_key(key: str) -> str:
    """Normalize a subject key for stable identity.

    Rules:
    - Lowercase
    - Remove leading/trailing whitespace
    - Replace whitespace with underscore for non-path keys
    - Keep path-like keys intact (scripts/run_tests.sh)
    - Keep hyphens in project/tool names (hermes-agent)

    Args:
        key: The subject key to normalize

    Returns:
        Normalized key string
    """
    import re

    key = key.strip().lower()

    # Keep path-like structures intact
    if "/" in key or "\\" in key:
        # Normalize path separators
        key = key.replace("\\", "/")
        # Remove leading ./ or .\\
        if key.startswith("./") or key.startswith(".\\"):
            key = key[2:]
        return key

    # For non-path keys, replace whitespace with underscore, keep hyphens
    key = re.sub(r"\s+", "_", key)

    return key


# =============================================================================
# Write Safety Rules
# =============================================================================

# Patterns that should NEVER be written as general memories
# Per spec section 10.2
REJECTED_PATTERNS: tuple[str, ...] = (
    "我正在想",
    "你刚才推理",
    "你的 thinking",
    "可能是",
    "也许",
    "暂时",
    "先试试",
    "当前输出",
    "下面是测试日志",
    "thinking",
    "reasoning",
    "i think",
    "i believe",
    "probably",
    "maybe",
    "perhaps",
    "possibly",
)


def is_durable_general_memory_candidate(
    text: str,
    category_code: str | None = None,
    tags: list[str] | None = None,
    is_assistant_content: bool = False,
) -> bool:
    """Check if text is a durable general memory candidate.

    Per spec section 10.2, general memories must be durable facts,
    not AI thinking, guesses, or noise.

    Args:
        text: The text to check
        category_code: Optional category code hint
        tags: Optional tags list
        is_assistant_content: True if this is assistant-generated content

    Returns:
        True if the text is a good memory candidate
    """
    # NEVER save assistant content as memory
    if is_assistant_content:
        return False

    # Check for rejected patterns
    text_lower = text.lower()
    for pattern in REJECTED_PATTERNS:
        if pattern.lower() in text_lower:
            return False

    # Check tags for indicators of non-durable content
    if tags:
        rejected_tags = {"thinking", "reasoning", "guess", "speculation", "assistant"}
        if any(tag.lower() in rejected_tags for tag in tags):
            return False

    # High-confidence categories are generally durable
    if category_code in GENERAL_CATEGORY_CODES:
        return True

    return True


# =============================================================================
# Intent Detection for Query Routing
# =============================================================================

QUERY_INTENT_KEYWORDS: dict[str, tuple[str, ...]] = {
    "person_query": (
        "是谁", "who is", "who's", "什么人",
        "认识谁", "了解谁",
    ),
    "project_query": (
        "项目", "repo", "repository", "项目约定",
        "这个 repo", "当前项目", "怎么跑测试",
        "提交前", "convention", "规则",
    ),
    "tool_query": (
        "命令", "command", "怎么用", "工具",
        "脚本", "script", "运行", "execute",
    ),
    "environment_query": (
        "环境", "配置", "path", "路径", "在哪",
        "数据库", "db", "profile",
    ),
    "workflow_query": (
        "工作流", "流程", "workflow", "怎么做",
        "一般怎么", "习惯", "偏好",
    ),
    "decision_query": (
        "为什么", "原因", "决定", "decision",
        " rationale", "当初",
    ),
    "troubleshooting_query": (
        "问题", "报错", "错误", "fix", "修复",
        "怎么解决", "workaround",
    ),
}


def detect_query_intent(query: str) -> set[str]:
    """Detect query intent from natural language.

    Args:
        query: The user query string

    Returns:
        Set of detected intent types
    """
    intents: set[str] = set()
    query_lower = query.lower()

    for intent, keywords in QUERY_INTENT_KEYWORDS.items():
        for keyword in keywords:
            if keyword.lower() in query_lower:
                intents.add(intent)
                break

    return intents


def is_generic_request(query: str) -> bool:
    """Check if query is a generic request that shouldn't trigger memory injection.

    Per spec section 4.6, generic requests like "帮我写个脚本" should not inject.

    Args:
        query: The user query

    Returns:
        True if this is a generic request
    """
    generic_patterns = (
        "帮我写",
        "帮我做",
        "你能帮我",
        "how are you",
        "what is the weather",
        "今天天气",
        "随便",
        "随便写",
    )

    query_lower = query.lower()
    for pattern in generic_patterns:
        if pattern.lower() in query_lower:
            return True

    return False
