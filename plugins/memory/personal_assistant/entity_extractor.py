"""Entity extraction from memory text (Mem0-inspired).

Extracts named entities (people, organizations, projects, tools, etc.)
from memory text without external NLP dependencies. Uses regex patterns,
known-entity matching, and keyword heuristics.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from enum import Enum

# =============================================================================
# Entity Types
# =============================================================================


class EntityType(str, Enum):
    PERSON = "person"
    ORGANIZATION = "org"
    PROJECT = "project"
    TOOL = "tool"
    LOCATION = "location"
    SKILL = "skill"
    OTHER = "other"


# =============================================================================
# Entity
# =============================================================================


@dataclass(frozen=True)
class Entity:
    """An entity extracted from memory text."""

    name: str  # Normalized entity name (lowercase for matching)
    type: EntityType
    original_text: str  # Original text span as it appears in source
    confidence: float = 1.0

    def __post_init__(self):
        if not 0.0 <= self.confidence <= 1.0:
            raise ValueError(f"confidence must be in [0.0, 1.0], got {self.confidence}")


# =============================================================================
# Extraction Result
# =============================================================================


@dataclass(frozen=True)
class ExtractionResult:
    """Result of entity extraction from text."""

    entities: tuple[Entity, ...] = ()
    text: str = ""
    locale: str = "en"


# =============================================================================
# Known Entity Patterns
# =============================================================================

# Tools, frameworks, and software (common in dev contexts)
_KNOWN_TOOLS: set[str] = {
    "python", "javascript", "typescript", "react", "vue", "angular",
    "django", "flask", "fastapi", "node.js", "nodejs", "express",
    "sqlite", "postgresql", "mysql", "mongodb", "redis",
    "docker", "kubernetes", "git", "github", "gitlab",
    "vscode", "vim", "neovim", "pycharm", "intellij",
    "pytest", "unittest", "jest", "mocha",
    "aws", "gcp", "azure", "vercel", "netlify",
    "linux", "macos", "windows",
    "html", "css", "sass", "tailwind",
    "rust", "go", "golang", "java", "ruby", "php",
    "claude", "chatgpt", "copilot", "cursor",
    "playwright", "selenium", "cypress",
    "webpack", "vite", "esbuild", "babel",
    "prettier", "eslint", "ruff", "black",
}

# Known organizations (tech companies)
_KNOWN_ORGS: set[str] = {
    "google", "microsoft", "apple", "meta", "facebook", "amazon",
    "netflix", "spotify", "twitter", "openai", "anthropic",
    "tencent", "alibaba", "baidu", "bytedance", "huawei",
    "sohu", "sina", "netease", "xiaomi", "meituan", "didi",
}

# Chinese family names (for person detection)
_ZH_FAMILY_NAMES: set[str] = {
    "王", "李", "张", "刘", "陈", "杨", "黄", "赵", "周", "吴",
    "徐", "孙", "马", "胡", "朱", "郭", "何", "罗", "高", "林",
    "郑", "梁", "谢", "宋", "唐", "韩", "曹", "许", "邓", "冯",
    "段", "彭", "苏", "潘", "蔡", "贾", "田", "董", "袁", "于",
    "余", "叶", "蒋", "杜", "丁", "姚", "姜", "崔", "任",
}


# =============================================================================
# Pattern-Based Extractors
# =============================================================================

# English proper name: "Emma Chen", "John Smith"
_RE_EN_NAME = re.compile(
    r'\b([A-Z][a-z]+(?:\s+[A-Z][a-z]+){0,2})'
    r'(?=\s+(?:is|was|works|likes|does|goes|said|told|runs|manages|develops|'
    r'codes|builds|uses|lives|studies|teaches|plays|learns|writes|reads|'
    r'在|是|喜欢|做|说|去|搞|写|用|住|学|教|打|看)\b)'
)

# Chinese name pattern: family name + given name (2-3 chars total)
_RE_ZH_NAME = re.compile(
    r'(?:^|(?<=[，。！？；、的了我他是说]))'
    r'([' + ''.join(_ZH_FAMILY_NAMES) + r'][一-鿿]{1,2})'
    r'(?=\s*(?:是|在|说|喜欢|做|搞|写|用|去|住|学|工作|告诉|开发|管理|负责))'
)

# Organization indicators in Chinese
_RE_ZH_ORG = re.compile(
    r'(?:在|去|于)([一-鿿]{2,8}(?:公司|科技|集团|银行|大学|医院|部门|团队|事业部))'
)

# Organization indicators in English
_RE_EN_ORG = re.compile(
    r'(?:at|works?\s+(?:at|for)|joins?\s+|employed\s+(?:at|by))'
    r'\s+([A-Z][A-Za-z0-9]*(?:\s+[A-Z][A-Za-z0-9]*){0,3})'
)

# Tool references: "using Python", "uses Docker", "built with React"
_RE_TOOL = re.compile(
    r'(?:using|uses?|used|built\s+(?:with|in|using)|written\s+in|'
    r'develop(?:s|ed)?\s+(?:with|in|using)|code(?:s|d)?\s+in|'
    r'runs?\s+on|deploy(?:s|ed)?\s+(?:to|on|with))'
    r'\s+([A-Za-z][A-Za-z0-9.#]*)'
)

# Chinese tool references: "用Python", "使用Docker"
_RE_ZH_TOOL = re.compile(
    r'(?:用|使用|基于|借助)'
    r'([A-Za-z][A-Za-z0-9.#]{1,20}(?:\s*\+{0,2}\s*[A-Za-z][A-Za-z0-9.#]*)*)'
)

# Project names: "the memory project", "project Hermes"
_RE_PROJECT = re.compile(
    r'(?:the\s+)?([A-Z][A-Za-z0-9]*(?:\s+[A-Z][A-Za-z0-9]*){0,3})'
    r'\s+(?:project|repo|repository|app|application|system|'
    r'framework|library|package|module|plugin|service|tool)'
)

# Chinese project name
_RE_ZH_PROJECT = re.compile(
    r'([一-鿿A-Za-z0-9]{2,10})'
    r'(?:项目|仓库|系统|框架|模块|插件|服务|工具|平台)'
)


# =============================================================================
# Main Extraction Function
# =============================================================================


def extract_entities(text: str, locale: str = "auto") -> ExtractionResult:
    """Extract named entities from memory text.

    Args:
        text: The memory text to extract entities from
        locale: "en", "zh", or "auto" (auto-detect from text content)

    Returns:
        ExtractionResult with extracted entities
    """
    if not text or not text.strip():
        return ExtractionResult(text=text or "", locale=locale)

    if locale == "auto":
        locale = _detect_locale(text)

    entities: list[Entity] = []
    text_stripped = text.strip()

    # 1. Pattern-based extraction
    entities.extend(_extract_people(text_stripped, locale))
    entities.extend(_extract_orgs(text_stripped, locale))
    entities.extend(_extract_tools(text_stripped, locale))
    entities.extend(_extract_projects(text_stripped, locale))

    # 2. Known-entity matching
    entities.extend(_match_known_entities(text_stripped))

    # 3. Deduplicate by normalized name
    seen: set[str] = set()
    unique: list[Entity] = []
    for entity in entities:
        if entity.name not in seen:
            seen.add(entity.name)
            unique.append(entity)

    return ExtractionResult(
        entities=tuple(unique),
        text=text_stripped,
        locale=locale,
    )


def _detect_locale(text: str) -> str:
    """Auto-detect locale from text content."""
    zh_chars = sum(1 for c in text if '一' <= c <= '鿿')
    if zh_chars > len(text) * 0.3:
        return "zh"
    return "en"


def _extract_people(text: str, locale: str) -> list[Entity]:
    """Extract person entities from text."""
    entities: list[Entity] = []

    if locale == "zh":
        for match in _RE_ZH_NAME.finditer(text):
            name = match.group(1)
            if len(name) >= 2:
                entities.append(Entity(
                    name=name.lower(),
                    type=EntityType.PERSON,
                    original_text=name,
                    confidence=0.7,
                ))

    # Always try English name patterns (mixed-language text is common)
    for match in _RE_EN_NAME.finditer(text):
        name = match.group(1)
        if len(name) >= 2 and name.lower() not in _KNOWN_TOOLS:
            entities.append(Entity(
                name=name.lower(),
                type=EntityType.PERSON,
                original_text=name,
                confidence=0.8,
            ))

    return entities


def _extract_orgs(text: str, locale: str) -> list[Entity]:
    """Extract organization entities from text."""
    entities: list[Entity] = []

    if locale == "zh":
        for match in _RE_ZH_ORG.finditer(text):
            org_name = match.group(1)
            entities.append(Entity(
                name=org_name.lower(),
                type=EntityType.ORGANIZATION,
                original_text=org_name,
                confidence=0.65,
            ))

    for match in _RE_EN_ORG.finditer(text):
        org_name = match.group(1)
        if len(org_name) >= 2:
            entities.append(Entity(
                name=org_name.lower(),
                type=EntityType.ORGANIZATION,
                original_text=org_name,
                confidence=0.7,
            ))

    return entities


def _extract_tools(text: str, locale: str) -> list[Entity]:
    """Extract tool/software entities from text."""
    entities: list[Entity] = []

    for match in _RE_TOOL.finditer(text):
        tool_name = match.group(1).strip()
        if len(tool_name) >= 2:
            entities.append(Entity(
                name=tool_name.lower(),
                type=EntityType.TOOL,
                original_text=tool_name,
                confidence=0.6,
            ))

    for match in _RE_ZH_TOOL.finditer(text):
        tool_name = match.group(1).strip()
        if len(tool_name) >= 2:
            entities.append(Entity(
                name=tool_name.lower(),
                type=EntityType.TOOL,
                original_text=tool_name,
                confidence=0.6,
            ))

    return entities


def _extract_projects(text: str, locale: str) -> list[Entity]:
    """Extract project entities from text."""
    entities: list[Entity] = []

    if locale == "zh":
        for match in _RE_ZH_PROJECT.finditer(text):
            proj_name = match.group(1)
            if len(proj_name) >= 2:
                entities.append(Entity(
                    name=proj_name.lower(),
                    type=EntityType.PROJECT,
                    original_text=proj_name,
                    confidence=0.55,
                ))

    for match in _RE_PROJECT.finditer(text):
        proj_name = match.group(1)
        if len(proj_name) >= 2:
            entities.append(Entity(
                name=proj_name.lower(),
                type=EntityType.PROJECT,
                original_text=proj_name,
                confidence=0.6,
            ))

    return entities


def _match_known_entities(text: str) -> list[Entity]:
    """Match known tool and organization names in text."""
    entities: list[Entity] = []
    text_lower = text.lower()
    words = set(re.findall(r'\b[a-z][a-z0-9.#]*\b', text_lower))

    for word in words:
        if word in _KNOWN_TOOLS:
            entities.append(Entity(
                name=word,
                type=EntityType.TOOL,
                original_text=word,
                confidence=0.85,
            ))
        elif word in _KNOWN_ORGS:
            entities.append(Entity(
                name=word,
                type=EntityType.ORGANIZATION,
                original_text=word,
                confidence=0.85,
            ))

    # Also check multi-word known tools
    for tool in ["node.js", "fastapi"]:
        if tool in text_lower:
            entities.append(Entity(
                name=tool,
                type=EntityType.TOOL,
                original_text=tool,
                confidence=0.85,
            ))

    return entities
