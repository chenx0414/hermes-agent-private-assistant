"""General Memory Learning - extracts project, tool, environment, and workflow facts.

Per spec: docx/spec/通用记忆系统定位升级_spec.md section Phase 5

High-precision rules for extracting durable general (non-person) memories
about project conventions, tool habits, environment configs, and workflow preferences.
"""

from __future__ import annotations

import re
from typing import NamedTuple

from .category_mapper import fact_type_to_category_code
from .profile import FactType


class GeneralExtractedFact(NamedTuple):
    """A extracted general memory fact with its metadata."""
    content_zh: str
    content_en: str
    category_code: str
    subject_type: str
    subject_key: str
    tags: list[str]
    trust_score: float


# =============================================================================
# High-Precision Extraction Patterns
# =============================================================================

# Pattern: 项目约定 (project conventions)
# "以后 X 都用 Y", "X 要用 Y", "X 必须 Y", "X 约定 Y"
_PROJECT_CONVENTION_PATTERNS = [
    # English patterns
    re.compile(r"(?:after|before|when)\s+(?:committing|pushing|submitting)\s+(?:we|I|you)\s+(?:must|should|have to|need to)\s+(.+?)(?:\.|$)", re.I),
    re.compile(r"(?:we|I)\s+(?:must|should|have to|need to|always)\s+(?:use|run|execute|call)\s+(.+?)(?:\s+before|\s+when|\.|$)", re.I),
    re.compile(r"(?:the\s+)?(?:project|codebase|repo)\s+(?:should|must|needs to)\s+(.+?)(?:\.|$)", re.I),
    re.compile(r"(?:always|never)\s+(?:use|run|do)\s+(.+?)(?:\.|$)", re.I),
    # Chinese patterns
    re.compile(r"以后(.+?)(?:都|要|必须|应该)(?:用|做|先|写|跑|运行|执行|遵守)(.+?)(?:。|$)", re.I),
    re.compile(r"(.+?)(?:必须|应该|要|需要|约定|规定)(?:用|做|先|写|跑|运行|执行|遵守)(.+?)(?:。|$)", re.I),
    re.compile(r"(.+?)(?:用|做|先|写|跑|运行|执行)(.+?)(?:习惯|做法|方法|方式)(?:。|$)", re.I),
    re.compile(r"(?:项目|代码|仓库)(?:约好|约定|规定|要求|必须|应该)(.+?)(?:。|$)", re.I),
]

# Pattern: 工具习惯 (tool habits)
# "我习惯用 X", "我平时用 X", "我用 Y 来 Z"
_TOOL_HABIT_PATTERNS = [
    # English patterns
    re.compile(r"(?:I|we)\s+(?:usually|typically|always|often|习惯)\s+(?:use|run|call|execute)\s+(.+?)(?:\s+for|\s+to|\.|$)", re.I),
    re.compile(r"(?:my|our)\s+(?:usual|typical|default|standard)\s+(?:tool|script|command|way)\s+(?:is|was|would be)\s+(.+?)(?:\.|$)", re.I),
    re.compile(r"(?:I|we)\s+(?:use|run|call)\s+(.+?)\s+(?:to|for|when|in|with)\s+(.+?)(?:\.|$)", re.I),
    # Chinese patterns
    re.compile(r"(?:我|我们)(?:习惯|平时|通常|一般)(?:用|跑|执行|运行|调用)(.+?)(?:来|做|进行|跑|执行)(.+?)(?:。|$)", re.I),
    re.compile(r"(?:我|我们)(?:用|跑|执行|运行|调用)(.+?)(?:来|做|进行)(.+?)(?:。|$)", re.I),
    re.compile(r"(?:我的|我们的)(?:工具|脚本|命令|方式|习惯)(?:是|为|用)(.+?)(?:。|$)", re.I),
]

# Pattern: 环境配置 (environment configs)
# "数据库路径是 X", "X 配置在 Y", "环境变量 X 为 Y"
_ENVIRONMENT_CONFIG_PATTERNS = [
    # English patterns
    re.compile(r"(?:the\s+)?(?:database|db|config|configuration|path|env|environment)\s+(?:is|=|：|:)\s*([^\s]+)", re.I),
    re.compile(r"(?:my|our|the)\s+(?:database|db|config|path|storage)\s+(?:is|=|：|:)\s*([^\s,;]+)", re.I),
    re.compile(r"(?:set|config|configure)\s+(?:the\s+)?(?:database|path|env)\s+(?:to|=|：|:)\s*([^\s,;]+)", re.I),
    # Chinese patterns - "路径为 X", "路径是 X", "= X"
    re.compile(r"(.+?)(?:路径|位置|配置)(?:为|是|=|：|:)\s*([^\s,;]+?)(?:。|$)", re.I),
    re.compile(r"(?:数据库|DB|配置|环境|存储)(?:文件|路径|位置|目录)(?:为|是|=|：|:)\s*([^\s,;]+?)(?:。|$)", re.I),
]

# Pattern: 工作流偏好 (workflow preferences)
# "我习惯先 X 再 Y", "我的流程是 X -> Y", "做事前先 X"
_WORKFLOW_PREFERENCE_PATTERNS = [
    # English patterns
    re.compile(r"(?:I|we)\s+(?:usually|typically|always|习惯)\s+(?:first|先|先做)\s+(.+?)(?:\s+(?:then|再|然后|before|after)|\.|$)", re.I),
    re.compile(r"(?:my|our)\s+(?:workflow|process|procedure|步骤|流程)\s+(?:is|was|是|：|:)\s*(.+?)(?:->|→|to|then|再|然后|\.|$)", re.I),
    re.compile(r"(?:I|we)\s+(?:always|never)\s+(?:first|先|start with)\s+(.+?)(?:\s+(?:then|再|before|after)|\.|$)", re.I),
    re.compile(r"when\s+(?:I|we|you)\s+(?:review|code|do|working on)\s+(?:I|we|you)\s+(?:usually|always|先|先做)\s+(.+?)(?:\.|$)", re.I),
    # Chinese patterns - simple 先 X 再 Y pattern
    re.compile(r"(?:我|我们)(?:习惯|平时|通常|一般)先(.+?)再(.+?)。", re.I),
    re.compile(r"(?:我的|我们的)(?:流程|步骤|习惯|做法)(?:是|为|：|:)?\s*(?:先|首先)(.+?)(?:再|然后|接着)(.+?)。", re.I),
    re.compile(r"(?:review|代码审查|review代码).*?(?:时|的|时候).*?(?:先|首先|要)(.+?)(?:。|$)", re.I),
]


# =============================================================================
# Rejection Patterns - things that are NOT durable memories
# =============================================================================

# Things to reject: trial/error, guessing, thinking content, tool logs
_REJECT_PATTERNS = [
    # Trial/error - "试一下", "试试看", "try it"
    re.compile(r"试\s*(?:一下|试|看)", re.I),
    re.compile(r"try(?:ing)?\s*(?:it|this|that)?(?:\s+first)?(?:\s+again)?", re.I),

    # Thinking content - "thinking 里", "你的 thinking"
    re.compile(r"(?:your|my|the)?\s*(?:thinking|thoughts?|内心独白)", re.I),
    re.compile(r"(?:在|从|你的)\s*thinking", re.I),

    # Tool logs - "测试日志", "下面是", "output:"
    re.compile(r"下面(?:是|给)|下面是|如下|日志如下", re.I),
    re.compile(r"(?:test|debug|error|info|log)\s*(?:output|result|log|日志|输出)", re.I),
    re.compile(r"^\s*(?:```|```json|```bash)", re.I),  # code blocks

    # Imperfect/imprecise actions - "大概", "差不多"
    re.compile(r"大概|差不多|几乎|基本上", re.I),

    # Questions - not statements of fact
    re.compile(r"\?$", re.I),  # trailing question mark

    # Guessing words
    re.compile(r"可能|或许|大概|也许|maybe", re.I),
]


def is_rejected_content(text: str) -> bool:
    """Check if text should be rejected as non-durable memory content.

    Rejects:
    - Trial/error language (试一下, try it)
    - Guessing language (可能, perhaps)
    - Assistant thinking content
    - Tool logs and code blocks
    - Questions (not declarative statements)
    """
    for pattern in _REJECT_PATTERNS:
        if pattern.search(text):
            return True
    return False


def _make_bilingual_content(zh: str, en: str) -> dict:
    """Create a bilingual content dict."""
    return {"zh": zh, "en": en}


def extract_general_facts(text: str, turn_number: int = 0) -> list[GeneralExtractedFact]:
    """Extract general memory facts from text.

    Per spec Phase 5 acceptance inputs:
    - "以后 hermes-agent 提交前都用 scripts/run_tests.sh。" → project_convention
    - "我习惯先写 spec，再 TDD，再提交。" → workflow_preference
    - "私人助理数据库路径为 /Users/xzc/.hermes/plugins/personal_assistant/profile.db。" → environment_config
    - "review 代码时先列 findings。" → workflow_preference

    Returns:
        List of GeneralExtractedFact with category project_convention,
        tool_habit, environment_config, or workflow_preference.
    """
    facts: list[GeneralExtractedFact] = []

    # Check rejection first
    if is_rejected_content(text):
        return facts

    # Extract project conventions
    for pattern in _PROJECT_CONVENTION_PATTERNS:
        for match in pattern.finditer(text):
            if match.groups():
                # Get the last group that has content
                content = None
                for g in reversed(match.groups()):
                    if g and len(g.strip()) > 2:
                        content = g.strip()
                        break
                if not content:
                    content = match.group(0).strip()
                if len(content) > 3 and not is_rejected_content(content):
                    # Derive subject_key from matched text rather than hardcoding hermes-agent
                    subject_key = _derive_project_key(content, text)
                    facts.append(GeneralExtractedFact(
                        content_zh=content,
                        content_en=content,
                        category_code="project_convention",
                        subject_type="project",
                        subject_key=subject_key,
                        tags=["general", "auto", "convention"],
                        trust_score=0.85,
                    ))

    # Extract tool habits
    for pattern in _TOOL_HABIT_PATTERNS:
        for match in pattern.finditer(text):
            if match.groups():
                content = match.group(1).strip() if match.group(1) else match.group(0).strip()
                if len(content) > 2 and not is_rejected_content(content):
                    # Determine tool/script name from content
                    tool_name = _extract_tool_name(content)
                    facts.append(GeneralExtractedFact(
                        content_zh=content,
                        content_en=content,
                        category_code="tool_habit",
                        subject_type="tool",
                        subject_key=tool_name,
                        tags=["general", "auto", "tool"],
                        trust_score=0.8,
                    ))

    # Extract environment configs
    for pattern in _ENVIRONMENT_CONFIG_PATTERNS:
        for match in pattern.finditer(text):
            groups = [g for g in match.groups() if g]
            if groups:
                # For Chinese patterns: key is in first group, value in second
                # For English patterns: value is in first group, key may be missing
                if len(groups) >= 2:
                    key = groups[0].strip() if groups[0] else ""
                    value = groups[1].strip() if groups[1] else ""
                else:
                    key = "config"
                    value = groups[0].strip() if groups[0] else ""

                if key and value and len(key) > 1 and len(value) > 1:
                    if not is_rejected_content(key) and not is_rejected_content(value):
                        # Build subject_key from path/config value
                        subject_key = _extract_path_key(value)
                        facts.append(GeneralExtractedFact(
                            content_zh=f"{key}={value}",
                            content_en=f"{key}={value}",
                            category_code="environment_config",
                            subject_type="environment",
                            subject_key=subject_key,
                            tags=["general", "auto", "config"],
                            trust_score=0.9,
                        ))

    # Extract workflow preferences
    for pattern in _WORKFLOW_PREFERENCE_PATTERNS:
        for match in pattern.finditer(text):
            if match.groups():
                content = match.group(1).strip() if match.group(1) else match.group(0).strip()
                if len(content) > 3 and not is_rejected_content(content):
                    facts.append(GeneralExtractedFact(
                        content_zh=content,
                        content_en=content,
                        category_code="workflow_preference",
                        subject_type="workflow",
                        subject_key="general",
                        tags=["general", "auto", "workflow"],
                        trust_score=0.8,
                    ))

    return facts


def _extract_tool_name(content: str) -> str:
    """Extract a tool/script name from content."""
    # Remove common prefixes
    content = content.strip()

    # Handle Chinese command patterns like "用 X 来 Y"
    if "用" in content or "跑" in content or "执行" in content:
        parts = re.split(r'[\s]+', content)
        for part in parts:
            if "scripts" in part or ".sh" in part or "pnpm" in part or "npm" in part or "python" in part or "node" in part:
                return part.strip()

    # If it looks like a path, extract just the meaningful part
    if "/" in content or "\\" in content:
        parts = re.split(r'[/\\]', content)
        return parts[-1].strip() if parts[-1] else content

    # Return cleaned content
    return content[:50]  # Limit length


def _extract_path_key(value: str) -> str:
    """Extract a meaningful key from a path or config value."""
    # Remove common prefixes
    value = value.strip()

    # Handle path patterns
    if "/" in value or "\\" in value:
        parts = re.split(r'[/\\]', value)
        # Try to find the meaningful part
        for i in range(len(parts) - 1, -1, -1):
            part = parts[i].strip()
            if part and part not in ["~", "$", ".", ".."]:
                # Clean version/suffix
                part = re.sub(r'\.[a-z]+$', '', part)
                if part:
                    return part

    return value[:50]  # Limit length


def _derive_project_key(content: str, full_text: str) -> str:
    """Derive project subject_key from matched text or fallback to 'general'.

    Attempts to extract a meaningful project identifier from the text.
    Falls back to 'general' when no specific project can be determined.
    """
    # Look for project/repo/workspace mentions in the full text
    combined = f"{content} {full_text}"

    # Priority 1: Known project names (exact matches)
    known_projects = ["hermes-agent", "hermes-agent-next"]
    for proj in known_projects:
        if proj in combined.lower():
            return proj

    # Priority 2: "以后/在 X 项目/repo/仓库" pattern
    project_context_pattern = re.compile(
        r"(?:以后|在|到|给|的)([a-zA-Z0-9_-]+)(?:项目|repo|仓库|代码)",
        re.I,
    )
    m = project_context_pattern.search(combined)
    if m:
        key = m.group(1).strip().lower()
        if len(key) >= 2:
            return key

    # Priority 3: Extract from paths or command patterns
    path_match = re.search(r"([a-zA-Z0-9_-]+/)+([a-zA-Z0-9_-]+)", combined)
    if path_match:
        # Get the first meaningful path component (usually the project/repo name)
        first_dir = path_match.group(1).rstrip("/")
        if first_dir and first_dir not in ["~", "$", ".", ".."]:
            return first_dir.lower()

    # Priority 4: Generic alphanumeric identifiers (avoid too short or common words)
    generic_pattern = re.compile(r"\b([a-zA-Z][a-zA-Z0-9_-]{2,18})\b")
    for m in generic_pattern.finditer(combined):
        key = m.group(1).lower()
        # Skip common Chinese words and tool names
        if key not in ["一般", "通常", "这个", "什么", "应该", "必须", "需要", "脚本"]:
            return key

    return "general"

