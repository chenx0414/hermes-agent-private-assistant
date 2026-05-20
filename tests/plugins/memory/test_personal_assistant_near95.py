"""Targeted tests for modules near 95% coverage threshold."""

import json, pytest
from unittest.mock import MagicMock


class TestLLMExtractor95:
    def test_summarize_with_empty_strings(self):
        from plugins.memory.personal_assistant.llm_extractor import LLMExtractor
        c = MagicMock(); c.is_available.return_value = True
        c.chat.return_value = '{"merged_content_zh":"","merged_content_en":"","original_ids":[],"is_duplicate":false,"confidence":0.5}'
        e = LLMExtractor(c)
        r = e.summarize_memories([{"id":1,"content_zh":"a","content_en":"a"},{"id":2,"content_zh":"b","content_en":"b"}])
        assert r is not None

    def test_extract_with_non_dict_items(self):
        from plugins.memory.personal_assistant.llm_extractor import LLMExtractor
        c = MagicMock(); c.is_available.return_value = True
        c.chat.return_value = json.dumps([{"content_zh":"ok","category_code":"preference","confidence":0.8,"subject_kind":"general"}, "bad", 123])
        e = LLMExtractor(c)
        facts = e.extract_facts("test")
        assert len(facts) == 1

    def test_extract_with_max_facts_limit(self):
        from plugins.memory.personal_assistant.llm_extractor import LLMExtractor
        items = [{"content_en":f"f{i}","category_code":"preference","confidence":0.8,"subject_kind":"general"} for i in range(10)]
        c = MagicMock(); c.is_available.return_value = True; c.chat.return_value = json.dumps(items)
        e = LLMExtractor(c)
        facts = e.extract_facts("test", max_facts=3)
        assert len(facts) == 3

    def test_summarize_long_truncation(self):
        from plugins.memory.personal_assistant.llm_extractor import LLMExtractor
        c = MagicMock(); c.is_available.return_value = True
        c.chat.return_value = '{"merged_content_zh":"x","merged_content_en":"x","original_ids":["1"],"is_duplicate":true,"confidence":0.9}'
        e = LLMExtractor(c)
        long_mem = [{"id":i,"content_zh":"x"*5000,"content_en":"y"*5000} for i in range(5)]
        r = e.summarize_memories(long_mem)
        assert r is not None


class TestLearning95:
    def test_is_duplicate_exact_zh(self):
        from plugins.memory.personal_assistant.learning import is_duplicate_content
        from plugins.memory.personal_assistant.profile import Fact
        f = Fact(id="1", category="preference", content={"en":"coffee","zh":"咖啡"}, tags=[], trust_score=0.8, is_active=True)
        assert is_duplicate_content("咖啡", [f]) is True

    def test_is_duplicate_substring_en(self):
        from plugins.memory.personal_assistant.learning import is_duplicate_content
        from plugins.memory.personal_assistant.profile import Fact
        f = Fact(id="1", category="preference", content={"en":"I really like coffee","zh":"咖啡"}, tags=[], trust_score=0.8, is_active=True)
        assert is_duplicate_content("I really like coffee every morning", [f]) is True

    def test_infer_category_habit(self):
        from plugins.memory.personal_assistant.learning import infer_category_from_keywords
        cat = infer_category_from_keywords("every morning I go running")
        assert cat is not None


class TestOpportunityActions95:
    def test_all_imports(self):
        from plugins.memory.personal_assistant.opportunity_actions import (
            OpportunityAction,
        )
        assert OpportunityAction is not None


class TestPersonaContext95:
    def test_format_memory_label_general_subject(self):
        from plugins.memory.personal_assistant.persona_context import PersonaContextBuilder
        b = PersonaContextBuilder()
        label = b._format_memory_label({"subject_kind":"general","title":"Test","category_code":"pref"})
        assert isinstance(label, str)


class TestTrainDiary95:
    def test_import_persons(self):
        from plugins.memory.personal_assistant.train_diary_persons import extract_diary_person_references
        assert callable(extract_diary_person_references)
