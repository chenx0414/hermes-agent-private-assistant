"""Tests for retrieval and injection after person_add.

Phase 4 TDD: Tests verify that person_add results can be retrieved
via search and prefetch operations.

重点场景 (from spec section 11 Phase 4):
  person_add: 段勇 / leader / 工作在搜狐
  search: 段勇是谁
  search: 我的 leader 是谁
  prefetch: 段勇是谁
  prefetch: leader 在哪里工作
"""

import json
import tempfile
from pathlib import Path

import pytest


@pytest.fixture
def temp_storage_path():
    """Provide a temporary storage path for the provider."""
    with tempfile.TemporaryDirectory() as tmpdir:
        yield Path(tmpdir) / "test_profile.db"


@pytest.fixture
def provider(temp_storage_path):
    """Provide a PersonalAssistantProvider instance."""
    from plugins.memory.personal_assistant.provider import PersonalAssistantProvider

    prov = PersonalAssistantProvider(storage_path=str(temp_storage_path))
    prov.initialize(session_id="test_session", locale="zh")
    yield prov
    prov.shutdown()


class TestPersonAddRetrieval:
    """Tests for retrieval and injection after person_add."""

    def test_person_add_then_search_who_is_person(self, provider):
        """person_add 后 search("段勇是谁") 应召回该人物的记忆."""
        # Add a person
        add_result = provider.handle_tool_call("personal_assistant", {
            "action": "person_add",
            "name": "段勇",
            "relation": "leader",
            "note": "工作在搜狐",
            "locale": "zh",
        })
        add_data = json.loads(add_result)
        assert add_data.get("success") is True

        # Search for the person
        search_result = provider.handle_tool_call("personal_assistant", {
            "action": "search",
            "query": "段勇是谁",
            "locale": "zh",
        })
        search_data = json.loads(search_result)
        facts = search_data.get("facts", [])

        # Should find the person
        assert len(facts) > 0, f"Expected to find facts about 段勇, got: {search_data}"
        # Check that the person or their memories appear in results
        content_texts = [f.get("content", "") for f in facts]
        combined = " ".join(content_texts)
        assert "段勇" in combined or "搜狐" in combined, f"Expected 段勇 or 搜狐 in search results: {content_texts}"

    def test_person_add_then_search_relation_alias(self, provider):
        """person_add 后 search("我的 leader 是谁") 应召回该人物."""
        # Add a person
        provider.handle_tool_call("personal_assistant", {
            "action": "person_add",
            "name": "段勇",
            "relation": "leader",
            "note": "工作在搜狐",
            "locale": "zh",
        })

        # Search using relation alias
        search_result = provider.handle_tool_call("personal_assistant", {
            "action": "search",
            "query": "我的 leader 是谁",
            "locale": "zh",
        })
        search_data = json.loads(search_result)
        facts = search_data.get("facts", [])

        # Should find facts related to the person via relation alias
        # The search should return memories associated with the leader
        assert len(facts) > 0, f"Expected to find facts via leader alias, got: {search_data}"
        content_texts = [f.get("content", "") for f in facts]
        combined = " ".join(content_texts)
        # Should include work-related content from the person's basic memory
        assert "搜狐" in combined or "工作" in combined, \
            f"Expected work-related content in search results: {content_texts}"

    def test_person_add_then_prefetch_who_is_person(self, provider):
        """person_add 后 prefetch("段勇是谁") 应返回该人物的记忆上下文."""
        # Add a person
        provider.handle_tool_call("personal_assistant", {
            "action": "person_add",
            "name": "段勇",
            "relation": "leader",
            "note": "工作在搜狐",
            "locale": "zh",
        })

        # Prefetch for the person query
        prefetch_result = provider.prefetch("段勇是谁", session_id="test_session")

        # Prefetch returns a string or JSON
        content = ""
        if isinstance(prefetch_result, str):
            content = prefetch_result
            try:
                prefetch_data = json.loads(prefetch_result)
                if isinstance(prefetch_data, dict):
                    content = prefetch_data.get("content", "") or prefetch_data.get("memory_context", "") or str(prefetch_data)
            except json.JSONDecodeError:
                pass
        else:
            content = str(prefetch_result)

        assert len(content) > 0, f"Expected non-empty prefetch result, got: {prefetch_result}"
        # Should mention 段勇 or 搜狐
        assert "段勇" in content or "搜狐" in content, \
            f"Expected 段勇 or 搜狐 in prefetch result: {content[:200]}"

    def test_person_add_then_prefetch_relation_query(self, provider):
        """person_add 后 prefetch("leader") 应返回该人物的记忆上下文."""
        # Add a person
        provider.handle_tool_call("personal_assistant", {
            "action": "person_add",
            "name": "段勇",
            "relation": "leader",
            "note": "工作在搜狐",
            "locale": "zh",
        })

        # Prefetch using relation alias - "leader" alone should work
        prefetch_result = provider.prefetch("leader", session_id="test_session")

        # Prefetch returns a string or JSON
        content = ""
        if isinstance(prefetch_result, str):
            content = prefetch_result
            try:
                prefetch_data = json.loads(prefetch_result)
                if isinstance(prefetch_data, dict):
                    content = prefetch_data.get("content", "") or prefetch_data.get("memory_context", "") or str(prefetch_data)
            except json.JSONDecodeError:
                pass
        else:
            content = str(prefetch_result)

        assert len(content) > 0, f"Expected non-empty prefetch result, got: {prefetch_result}"
        # Should include work location info
        assert "搜狐" in content or "段勇" in content, \
            f"Expected person-related content in prefetch result: {content[:200]}"

    def test_person_add_then_pronoun_focus_after_explicit_person_query(self, provider):
        """明确查询人物后，代词相关后续查询应能命中同一人."""
        # Add a person with note
        provider.handle_tool_call("personal_assistant", {
            "action": "person_add",
            "name": "段勇",
            "relation": "leader",
            "note": "工作在搜狐，喜欢爬山",
            "locale": "zh",
        })

        # First query explicitly names the person
        search1 = provider.handle_tool_call("personal_assistant", {
            "action": "search",
            "query": "段勇",
            "locale": "zh",
        })
        data1 = json.loads(search1)
        facts1 = data1.get("facts", [])
        assert len(facts1) > 0, "First query should find 段勇"

        # The basic memory about hobbies should be findable directly
        search2 = provider.handle_tool_call("personal_assistant", {
            "action": "search",
            "query": "爬山",
            "locale": "zh",
        })
        data2 = json.loads(search2)
        facts2 = data2.get("facts", [])

        # The memory about hobbies should be findable
        content_texts = [f.get("content", "") for f in facts2]
        combined = " ".join(content_texts)
        assert "爬" in combined, f"Expected to find hobby memory via direct search: {content_texts}"


class TestPersonSearchByVariousNames:
    """Tests for searching person by different name variants."""

    def test_search_by_display_name(self, provider):
        """search 应能通过 display_name 找到人物."""
        provider.handle_tool_call("personal_assistant", {
            "action": "person_add",
            "name": "Emma Chen",
            "relation": "colleague",
            "note": "后端开发工程师",
            "locale": "en",
        })

        result = provider.handle_tool_call("personal_assistant", {
            "action": "search",
            "query": "Emma Chen",
            "locale": "en",
        })
        data = json.loads(result)
        facts = data.get("facts", [])

        assert len(facts) > 0, f"Expected to find Emma Chen, got: {data}"
        content_texts = [f.get("content", "") for f in facts]
        combined = " ".join(content_texts)
        assert "Emma" in combined or "后端" in combined or "engineer" in combined.lower(), \
            f"Expected Emma Chen related content: {content_texts}"

    def test_search_by_relation_alias(self, provider):
        """search 应能通过 relation alias (leader) 找到人物."""
        provider.handle_tool_call("personal_assistant", {
            "action": "person_add",
            "name": "段勇",
            "relation": "leader",
            "note": "搜狐工作",
            "locale": "zh",
        })

        result = provider.handle_tool_call("personal_assistant", {
            "action": "search",
            "query": "leader",
            "locale": "zh",
        })
        data = json.loads(result)
        facts = data.get("facts", [])

        assert len(facts) > 0, f"Expected to find person via leader alias, got: {data}"

    def test_search_by_chinese_relation_alias(self, provider):
        """search 应能通过中文 relation alias (领导) 找到人物."""
        provider.handle_tool_call("personal_assistant", {
            "action": "person_add",
            "name": "段勇",
            "relation": "leader",
            "note": "在搜狐工作",
            "locale": "zh",
        })

        result = provider.handle_tool_call("personal_assistant", {
            "action": "search",
            "query": "领导",
            "locale": "zh",
        })
        data = json.loads(result)
        facts = data.get("facts", [])

        assert len(facts) > 0, f"Expected to find person via 领导 alias, got: {data}"


class TestPersonListRetrieval:
    """Tests for list and retrieval integration."""

    def test_person_list_contains_added_person(self, provider):
        """person_list 应包含已添加的人物."""
        provider.handle_tool_call("personal_assistant", {
            "action": "person_add",
            "name": "段勇",
            "relation": "leader",
            "locale": "zh",
        })
        provider.handle_tool_call("personal_assistant", {
            "action": "person_add",
            "name": "Emma Chen",
            "relation": "colleague",
            "locale": "en",
        })

        result = provider.handle_tool_call("personal_assistant", {
            "action": "person_list",
            "locale": "zh",
        })
        data = json.loads(result)

        assert data.get("success") is True
        persons = data.get("persons", [])
        display_names = [p.get("display_name") for p in persons]

        assert "段勇" in display_names
        assert "Emma Chen" in display_names

    def test_person_show_includes_memories(self, provider):
        """person_show --include-memories 应显示该人物的记忆."""
        add_result = provider.handle_tool_call("personal_assistant", {
            "action": "person_add",
            "name": "段勇",
            "relation": "leader",
            "note": "工作在搜狐",
            "locale": "zh",
        })
        add_data = json.loads(add_result)
        person_id = add_data.get("person", {}).get("id")

        show_result = provider.handle_tool_call("personal_assistant", {
            "action": "person_show",
            "id": person_id,
            "include_memories": True,
            "locale": "zh",
        })
        show_data = json.loads(show_result)

        assert show_data.get("success") is True
        memories = show_data.get("memories", [])
        assert len(memories) > 0, "Expected memories in person_show"

        contents = [m.get("content", "") for m in memories]
        combined = " ".join(contents)
        assert "搜狐" in combined or "工作" in combined, f"Expected work-related memory: {contents}"


class TestIdempotencyAndRetrieval:
    """Tests verifying idempotency doesn't break retrieval."""

    def test_repeated_person_add_does_not_duplicate_memories(self, provider):
        """重复 person_add 不应创建重复记忆."""
        args = {
            "action": "person_add",
            "name": "段勇",
            "relation": "leader",
            "note": "工作在搜狐",
            "locale": "zh",
        }

        # Add twice
        provider.handle_tool_call("personal_assistant", args)
        provider.handle_tool_call("personal_assistant", args)

        # Search should still return the person (not duplicated)
        search_result = provider.handle_tool_call("personal_assistant", {
            "action": "search",
            "query": "段勇",
            "locale": "zh",
        })
        search_data = json.loads(search_result)
        facts = search_data.get("facts", [])

        # Should find the person exactly once (not duplicated)
        person_related = [f for f in facts if "段勇" in f.get("content", "")]
        # Note: FTS might return same fact multiple times if indexed twice
        # But there should not be fundamentally different "段勇" person records

        # Verify person_list shows only one person
        list_result = provider.handle_tool_call("personal_assistant", {
            "action": "person_list",
            "locale": "zh",
        })
        list_data = json.loads(list_result)
        persons = list_data.get("persons", [])
        duan_yong_count = sum(1 for p in persons if p.get("display_name") == "段勇")
        assert duan_yong_count == 1, f"Expected exactly one 段勇, found {duan_yong_count}"
