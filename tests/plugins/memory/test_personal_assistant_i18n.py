"""Comprehensive tests for i18n.py - bilingual string resolution and templates."""

import os
from unittest.mock import patch

import pytest

from plugins.memory.personal_assistant.i18n import (
    SUPPORTED_LOCALES,
    DEFAULT_LOCALE,
    resolve,
    resolve_required,
    auto_detect_locale,
    build_system_prompt,
    _empty_memories,
    get_tool_description,
)


class TestResolve:
    """Tests for resolve() function."""

    def test_exact_match_en(self):
        texts = {"en": "Hello", "zh": "你好"}
        assert resolve(texts, "en") == "Hello"

    def test_exact_match_zh(self):
        texts = {"en": "Hello", "zh": "你好"}
        assert resolve(texts, "zh") == "你好"

    def test_fallback_to_default_en(self):
        texts = {"en": "Hello"}
        assert resolve(texts, "zh") == "Hello"

    def test_fallback_to_first_value(self):
        texts = {"fr": "Bonjour", "de": "Hallo"}
        assert resolve(texts, "zh") == "Bonjour"

    def test_empty_dict_returns_empty_string(self):
        assert resolve({}, "en") == ""

    def test_empty_dict_any_locale(self):
        assert resolve({}, "zh") == ""

    def test_unknown_locale_falls_back(self):
        texts = {"en": "Hello", "ja": "こんにちは"}
        assert resolve(texts, "unknown") == "Hello"

    def test_single_entry_any_locale(self):
        texts = {"zh": "你好"}
        assert resolve(texts, "en") == "你好"


class TestResolveRequired:
    """Tests for resolve_required() function."""

    def test_successful_resolution(self):
        texts = {"en": "Hello", "zh": "你好"}
        assert resolve_required(texts, "zh") == "你好"

    def test_raises_on_empty_result(self):
        with pytest.raises(ValueError, match="No content available"):
            resolve_required({}, "en")

    def test_raises_on_missing_locale_with_empty_dict(self):
        with pytest.raises(ValueError):
            resolve_required({}, "zh")


class TestAutoDetectLocale:
    """Tests for auto_detect_locale() function."""

    @patch.dict(os.environ, {}, clear=True)
    def test_defaults_to_en_when_no_env(self):
        assert auto_detect_locale() == "en"

    @patch.dict(os.environ, {"LANG": "zh_CN.UTF-8"}, clear=True)
    def test_detects_chinese_from_lang(self):
        assert auto_detect_locale() == "zh"

    @patch.dict(os.environ, {"LANG": "zh_TW.UTF-8"}, clear=True)
    def test_detects_zh_tw_as_chinese(self):
        assert auto_detect_locale() == "zh"

    @patch.dict(os.environ, {"LANG": "en_US.UTF-8"}, clear=True)
    def test_detects_english_from_lang(self):
        assert auto_detect_locale() == "en"

    @patch.dict(os.environ, {"LANG": "C"}, clear=True)
    def test_defaults_to_en_for_c_locale(self):
        assert auto_detect_locale() == "en"

    @patch.dict(os.environ, {"LC_ALL": "zh_CN.UTF-8"}, clear=True)
    def test_checks_lc_all(self):
        assert auto_detect_locale() == "zh"

    @patch.dict(os.environ, {"LANGUAGE": "zh_CN:en"}, clear=True)
    def test_checks_language_var(self):
        assert auto_detect_locale() == "zh"

    @patch.dict(os.environ, {"LANG": "", "LC_ALL": "zh_CN.UTF-8"}, clear=True)
    def test_skips_empty_lang_checks_lc_all(self):
        assert auto_detect_locale() == "zh"

    @patch.dict(os.environ, {"LANG": "ja_JP.UTF-8"}, clear=True)
    def test_unknown_lang_defaults_to_en(self):
        assert auto_detect_locale() == "en"


class TestBuildSystemPrompt:
    """Tests for build_system_prompt() function."""

    def test_english_prompt(self):
        prompt = build_system_prompt("en", 5, "Memories here")
        assert "Personal Assistant Memory" in prompt
        assert "5 fact" in prompt
        assert "Memories here" in prompt

    def test_chinese_prompt(self):
        prompt = build_system_prompt("zh", 10, "记忆内容")
        assert "个人助理记忆" in prompt
        assert "10 条" in prompt
        assert "记忆内容" in prompt

    def test_empty_memories_english(self):
        prompt = build_system_prompt("en", 0)
        assert "No memories yet" in prompt

    def test_empty_memories_chinese(self):
        prompt = build_system_prompt("zh", 0)
        assert "暂无记忆" in prompt

    def test_zero_fact_count(self):
        prompt = build_system_prompt("en", 0, "")
        assert "0 fact" in prompt

    def test_unknown_locale_defaults_to_en(self):
        prompt = build_system_prompt("fr", 3, "memories")
        assert "Personal Assistant Memory" in prompt


class TestEmptyMemories:
    """Tests for _empty_memories() helper."""

    def test_english(self):
        result = _empty_memories("en")
        assert "No memories yet" in result

    def test_chinese(self):
        result = _empty_memories("zh")
        assert "暂无记忆" in result

    def test_unknown_locale_defaults_to_en(self):
        result = _empty_memories("fr")
        assert "No memories yet" in result


class TestGetToolDescription:
    """Tests for get_tool_description() function."""

    def test_get_en_description(self):
        desc = get_tool_description("description", "en")
        assert "Store/search" in desc

    def test_get_zh_description(self):
        desc = get_tool_description("description", "zh")
        assert "存储" in desc

    def test_unknown_locale_falls_back_to_en(self):
        desc = get_tool_description("description", "fr")
        assert "Store/search" in desc

    def test_get_action_add_en(self):
        desc = get_tool_description("action_add", "en")
        assert len(desc) > 0

    def test_get_action_add_zh(self):
        desc = get_tool_description("action_add", "zh")
        assert len(desc) > 0

    def test_unknown_key_returns_key(self):
        result = get_tool_description("nonexistent_key", "en")
        assert result == "nonexistent_key"

    def test_unknown_locale_and_key(self):
        result = get_tool_description("param_query", "ja")
        assert "Search query" in result  # Falls back to EN which has this key


class TestConstants:
    """Tests for module constants."""

    def test_supported_locales(self):
        assert "en" in SUPPORTED_LOCALES
        assert "zh" in SUPPORTED_LOCALES

    def test_default_locale(self):
        assert DEFAULT_LOCALE == "en"
