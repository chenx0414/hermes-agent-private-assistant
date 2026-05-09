"""Bilingual (Chinese/English) string resolution."""

from __future__ import annotations

from typing import Callable

SUPPORTED_LOCALES = ("en", "zh")
DEFAULT_LOCALE = "en"


def resolve(texts: dict[str, str], locale: str) -> str:
    """Return the best-available string for the locale.

    Resolution order:
    1. Exact locale match
    2. Default locale (en)
    3. First available value
    4. Empty string
    """
    if locale in texts:
        return texts[locale]
    if DEFAULT_LOCALE in texts:
        return texts[DEFAULT_LOCALE]
    if texts:
        return next(iter(texts.values()))
    return ""


def resolve_required(texts: dict[str, str], locale: str) -> str:
    """Resolve with required content - raises if empty result."""
    result = resolve(texts, locale)
    if not result:
        raise ValueError(f"No content available for locale '{locale}' in {texts}")
    return result


# Locale detector
LocaleDetector = Callable[[], str]


def auto_detect_locale() -> str:
    """Auto-detect locale from environment.

    Checks:
    1. LANG environment variable (e.g., "zh_CN.UTF-8")
    2. LC_ALL environment variable
    3. LANGUAGE environment variable
    """
    import os

    for env_var in ("LANG", "LC_ALL", "LANGUAGE"):
        value = os.environ.get(env_var, "")
        if not value:
            continue
        lower = value.lower()
        if "zh" in lower:
            return "zh"
        if lower.startswith("en"):
            return "en"
    return DEFAULT_LOCALE


# System prompt templates
_SYSTEM_PROMPT_EN = """# Personal Assistant Memory

You have an active memory store containing {fact_count} fact(s) about the user.

## About This Memory

This is a bilingual personal memory system that stores facts about the user in both
English and Chinese. When retrieving memories, prefer the language the user is using.

## Retrieved Memories

{memories}

## Guidelines

- Use stored facts to personalize your responses
- Update memories when you learn new information about the user
- If uncertain about a stored fact, ask for clarification
- Store sensitive information with appropriate trust_score
"""

_SYSTEM_PROMPT_ZH = """# 个人助理记忆

您有一个活跃的记忆库，包含 {fact_count} 条关于您的事实。

## 关于此记忆

这是一个双语个人记忆系统，以中英文存储关于用户的事实。检索记忆时，优先使用用户正在使用的语言。

## 已检索的记忆

{memories}

## 指南

- 使用存储的事实来个性化您的回复
- 当您了解关于用户的新信息时更新记忆
- 如果对存储的事实有疑问，请要求澄清
- 存储敏感信息时设置适当的信任分数
"""


def build_system_prompt(
    locale: str,
    fact_count: int,
    memories: str = "",
) -> str:
    """Build the system prompt block with bilingual support."""
    template = _SYSTEM_PROMPT_ZH if locale == "zh" else _SYSTEM_PROMPT_EN
    return template.format(fact_count=fact_count, memories=memories or _empty_memories(locale))


def _empty_memories(locale: str) -> str:
    if locale == "zh":
        return "(暂无记忆 - 继续与用户对话以了解他们)"
    return "(No memories yet - continue chatting to learn about the user)"


# Tool descriptions
TOOL_DESCRIPTIONS = {
    "en": {
        "name": "personal_assistant",
        "description": (
            "Store/search private personal-assistant memories about the user and people "
            "connected to them. Use this instead of generic memory for person facts, "
            "relationships, preferences, projects, and questions like 'who is X'."
        ),
        "action_add": "Add a new fact about the user",
        "action_search": "Search stored facts",
        "action_list": "List facts by category",
        "action_update": "Update an existing fact",
        "action_remove": "Remove a fact",
        "param_content_en": "Fact content in English",
        "param_content_zh": "Fact content in Chinese",
        "param_category": "Fact category",
        "param_tags": "Tags for organizing facts",
        "param_fact_id": "Fact ID to operate on",
        "param_query": "Search query text",
        "param_locale": "Preferred language (en or zh)",
    },
    "zh": {
        "name": "personal_assistant",
        "description": (
            "存储/检索私人助理记忆：用户本人以及与用户有关的人物、关系、偏好、项目和“某人是谁”类问题。"
            "人物事实和关系事实应优先使用此工具，而不是通用 memory。"
        ),
        "action_add": "添加关于用户的新事实",
        "action_search": "搜索已存储的事实",
        "action_list": "按类别列出事实",
        "action_update": "更新已有事实",
        "action_remove": "删除事实",
        "param_content_en": "英文内容",
        "param_content_zh": "中文内容",
        "param_category": "事实类别",
        "param_tags": "用于组织事实的标签",
        "param_fact_id": "要操作的事实ID",
        "param_query": "搜索查询文本",
        "param_locale": "首选语言 (en 或 zh)",
    },
}


def get_tool_description(key: str, locale: str) -> str:
    """Get a tool description string in the specified locale."""
    locale_data = TOOL_DESCRIPTIONS.get(locale, TOOL_DESCRIPTIONS["en"])
    return locale_data.get(key, key)
