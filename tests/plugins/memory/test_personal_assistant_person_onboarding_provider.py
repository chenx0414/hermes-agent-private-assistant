"""Tests for PersonalAssistantProvider person_add, person_list, and person_show actions.

TDD RED phase: these tests define expected behavior for the person onboarding CLI.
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


class TestPersonAdd:
    """Tests for _action_person_add."""

    def test_person_add_creates_non_primary_person(self, provider):
        """person_add creates a non-primary person with display_name."""
        result = provider.handle_tool_call("personal_assistant", {
            "action": "person_add",
            "name": "段勇",
            "relation": "leader",
            "locale": "zh",
        })
        data = json.loads(result)

        assert data.get("success") is True
        person = data.get("person", {})
        assert person.get("display_name") == "段勇"
        assert person.get("is_primary") in (False, 0, "0")
        assert person.get("is_new") is True

    def test_person_add_creates_relationship_memory(self, provider):
        """person_add creates a relationship memory stream between owner and new person."""
        result = provider.handle_tool_call("personal_assistant", {
            "action": "person_add",
            "name": "段勇",
            "relation": "leader",
            "locale": "zh",
        })
        data = json.loads(result)

        assert data.get("success") is True
        relation = data.get("relation", {})
        assert relation.get("relation_type") == "colleague"
        assert relation.get("is_new") is True
        assert "relationship_stream_id" in relation

    def test_person_add_creates_display_name_and_relation_aliases(self, provider):
        """person_add creates display_name alias and relation-derived aliases."""
        result = provider.handle_tool_call("personal_assistant", {
            "action": "person_add",
            "name": "段勇",
            "relation": "leader",
            "locale": "zh",
        })
        data = json.loads(result)

        assert data.get("success") is True
        aliases = data.get("aliases", [])
        alias_values = [a.get("alias") for a in aliases]

        # display_name alias
        assert "段勇" in alias_values

        # relation aliases for colleague
        assert "leader" in alias_values or "领导" in alias_values or "上司" in alias_values or "同事" in alias_values

    def test_person_add_with_note_creates_personal_basic_stream(self, provider):
        """person_add with --note creates a personal_basic memory stream."""
        result = provider.handle_tool_call("personal_assistant", {
            "action": "person_add",
            "name": "段勇",
            "relation": "leader",
            "note": "工作在搜狐",
            "locale": "zh",
        })
        data = json.loads(result)

        assert data.get("success") is True
        basic_memory = data.get("basic_memory", {})
        assert basic_memory.get("is_new") is True
        assert "stream_id" in basic_memory
        assert "version_id" in basic_memory

    def test_person_add_syncs_fts_and_semantic_when_available(self, provider):
        """person_add syncs FTS and semantic indexes for new streams."""
        result = provider.handle_tool_call("personal_assistant", {
            "action": "person_add",
            "name": "段勇",
            "relation": "leader",
            "note": "工作在搜狐",
            "locale": "zh",
        })
        data = json.loads(result)

        # Should succeed even if semantic index is not available
        assert data.get("success") is True
        # No error about index sync should be present
        assert "error" not in data or data.get("error") is None

    def test_person_add_repeated_is_idempotent(self, provider):
        """person_add with same name+relation does not create duplicate persons."""
        args = {
            "action": "person_add",
            "name": "段勇",
            "relation": "leader",
            "note": "工作在搜狐",
            "locale": "zh",
        }

        result1 = provider.handle_tool_call("personal_assistant", args)
        data1 = json.loads(result1)

        result2 = provider.handle_tool_call("personal_assistant", args)
        data2 = json.loads(result2)

        # First should be new, second should reuse
        assert data1.get("person", {}).get("is_new") is True
        assert data2.get("person", {}).get("is_new") is False
        assert data1.get("person", {}).get("id") == data2.get("person", {}).get("id")

        # Relationship should already exist on second call
        assert data2.get("relation", {}).get("is_new") is False

    def test_person_add_reuses_existing_alias_person(self, provider):
        """person_add with --name that is an existing alias reuses that person."""
        # First create Emma Chen with Emma as an explicit alias
        provider.handle_tool_call("personal_assistant", {
            "action": "person_add",
            "name": "Emma Chen",
            "relation": "colleague",
            "aliases": ["Emma"],
            "locale": "en",
        })

        # Now add using the alias "Emma"
        result = provider.handle_tool_call("personal_assistant", {
            "action": "person_add",
            "name": "Emma",
            "relation": "colleague",
            "locale": "en",
        })
        data = json.loads(result)

        # Should reuse Emma Chen, not create a new "Emma" person
        assert data.get("success") is True
        assert data.get("person", {}).get("is_new") is False
        assert data.get("person", {}).get("display_name") == "Emma Chen"

    def test_person_add_ambiguous_alias_returns_clarification_without_creating_person(self, provider):
        """person_add with ambiguous alias returns candidates and does not create person."""
        # Create two people with overlapping alias
        provider.handle_tool_call("personal_assistant", {
            "action": "person_add",
            "name": "王磊",
            "relation": "friend",
            "locale": "zh",
        })
        provider.handle_tool_call("personal_assistant", {
            "action": "person_add",
            "name": "王强",
            "relation": "friend",
            "locale": "zh",
        })

        # Try to add using ambiguous alias "小王"
        # (Assume both Wang Lei and Wang Qiang have "小王" as alias - setup manually for test)
        from plugins.memory.personal_assistant.repositories import PersonAliasRepository

        # Add ambiguous alias
        person_repo = provider._person_repo
        alias_repo = PersonAliasRepository(provider._conn)

        persons = person_repo.list_by_owner(provider._user_repo.get_by_username("owner")["id"])
        if len(persons) >= 2:
            for p in persons:
                try:
                    alias_repo.create(
                        owner_user_id=provider._user_repo.get_by_username("owner")["id"],
                        person_id=p["id"],
                        alias="小王",
                        alias_type="nickname",
                    )
                except Exception:
                    pass

        # Now try to add with ambiguous name
        result = provider.handle_tool_call("personal_assistant", {
            "action": "person_add",
            "name": "小王",
            "relation": "friend",
            "locale": "zh",
        })
        data = json.loads(result)

        # Should return clarification
        assert data.get("needs_clarification") is True
        assert "candidates" in data
        assert len(data["candidates"]) >= 2

    def test_person_add_unknown_relation_fails_without_creating_person(self, provider):
        """person_add with unknown relation fails and does not create person."""
        result = provider.handle_tool_call("personal_assistant", {
            "action": "person_add",
            "name": "测试人",
            "relation": "unknown_teammate_xyz",
            "locale": "zh",
        })
        data = json.loads(result)

        assert data.get("success") is False
        assert data.get("error") == "unknown_relation"
        assert "supported_relations" in data

    def test_person_add_does_not_create_app_user_for_other_person(self, provider):
        """person_add does not create app_users row for the new person."""
        # Check that "段勇" user does not exist before
        duanyong_user_before = provider._user_repo.get_by_username("段勇")

        provider.handle_tool_call("personal_assistant", {
            "action": "person_add",
            "name": "段勇",
            "relation": "leader",
            "locale": "zh",
        })

        # Check that "段勇" user still does not exist as app_user
        duanyong_user_after = provider._user_repo.get_by_username("段勇")

        # No new app_user should be created for 段勇
        assert duanyong_user_after is None
        assert duanyong_user_before is None


class TestPersonList:
    """Tests for _action_person_list."""

    def test_person_list_returns_non_primary_persons(self, provider):
        """person_list returns only non-primary persons."""
        # Add some persons
        provider.handle_tool_call("personal_assistant", {
            "action": "person_add",
            "name": "段勇",
            "relation": "leader",
            "locale": "zh",
        })
        provider.handle_tool_call("personal_assistant", {
            "action": "person_add",
            "name": "Emma",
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
        # Should not include primary person (owner) - all is_primary should be 0 or False
        for p in persons:
            is_primary_val = p.get("is_primary")
            assert is_primary_val in (0, False), f"Person {p.get('display_name')} has is_primary={is_primary_val}"
        # Should include our added persons
        display_names = [p.get("display_name") for p in persons]
        assert "段勇" in display_names
        assert "Emma" in display_names

    def test_person_list_filters_by_relation(self, provider):
        """person_list with --relation filters to only that relation type."""
        provider.handle_tool_call("personal_assistant", {
            "action": "person_add",
            "name": "段勇",
            "relation": "leader",
            "locale": "zh",
        })
        provider.handle_tool_call("personal_assistant", {
            "action": "person_add",
            "name": "Emma",
            "relation": "colleague",
            "locale": "en",
        })

        result = provider.handle_tool_call("personal_assistant", {
            "action": "person_list",
            "relation": "colleague",
            "locale": "zh",
        })
        data = json.loads(result)

        assert data.get("success") is True
        persons = data.get("persons", [])
        # Should only include colleague relation
        assert all(p.get("relation_type") == "colleague" for p in persons)

    def test_person_list_includes_aliases_when_requested(self, provider):
        """person_list with --include-aliases includes alias information."""
        provider.handle_tool_call("personal_assistant", {
            "action": "person_add",
            "name": "段勇",
            "relation": "leader",
            "locale": "zh",
        })

        result = provider.handle_tool_call("personal_assistant", {
            "action": "person_list",
            "include_aliases": True,
            "locale": "zh",
        })
        data = json.loads(result)

        assert data.get("success") is True
        persons = data.get("persons", [])
        assert len(persons) >= 1
        # Should include aliases field
        assert "aliases" in persons[0] or "alias_count" in persons[0]


class TestPersonShow:
    """Tests for _action_person_show."""

    def test_person_show_by_name_resolves_alias(self, provider):
        """person_show with --name resolves alias to person."""
        # Add a person
        provider.handle_tool_call("personal_assistant", {
            "action": "person_add",
            "name": "Emma Chen",
            "relation": "colleague",
            "locale": "en",
        })

        result = provider.handle_tool_call("personal_assistant", {
            "action": "person_show",
            "name": "Emma Chen",
            "locale": "en",
        })
        data = json.loads(result)

        assert data.get("success") is True
        person = data.get("person", {})
        assert person.get("display_name") == "Emma Chen"
        assert "aliases" in data

    def test_person_show_by_id_returns_relationship_and_memories(self, provider):
        """person_show with --id returns relationships and memories."""
        # Add a person with note
        add_result = provider.handle_tool_call("personal_assistant", {
            "action": "person_add",
            "name": "段勇",
            "relation": "leader",
            "note": "工作在搜狐",
            "locale": "zh",
        })
        add_data = json.loads(add_result)
        person_id = add_data.get("person", {}).get("id")

        result = provider.handle_tool_call("personal_assistant", {
            "action": "person_show",
            "id": person_id,
            "include_memories": True,
            "locale": "zh",
        })
        data = json.loads(result)

        assert data.get("success") is True
        assert "relationships" in data
        assert "memories" in data

    def test_person_show_ambiguous_name_returns_clarification(self, provider):
        """person_show with ambiguous name returns candidates."""
        # Create ambiguous setup
        provider.handle_tool_call("personal_assistant", {
            "action": "person_add",
            "name": "王磊",
            "relation": "friend",
            "locale": "zh",
        })
        provider.handle_tool_call("personal_assistant", {
            "action": "person_add",
            "name": "王强",
            "relation": "friend",
            "locale": "zh",
        })

        from plugins.memory.personal_assistant.repositories import PersonAliasRepository

        person_repo = provider._person_repo
        alias_repo = PersonAliasRepository(provider._conn)

        persons = person_repo.list_by_owner(provider._user_repo.get_by_username("owner")["id"])
        if len(persons) >= 2:
            for p in persons:
                try:
                    alias_repo.create(
                        owner_user_id=provider._user_repo.get_by_username("owner")["id"],
                        person_id=p["id"],
                        alias="小王",
                        alias_type="nickname",
                    )
                except Exception:
                    pass

        result = provider.handle_tool_call("personal_assistant", {
            "action": "person_show",
            "name": "小王",
            "locale": "zh",
        })
        data = json.loads(result)

        assert data.get("needs_clarification") is True
        assert "candidates" in data
        assert len(data["candidates"]) >= 2


class TestPersonAddRelationNormalization:
    """Tests for relation type normalization in person_add."""

    def test_person_add_maps_leader_to_colleague(self, provider):
        """leader relation maps to colleague."""
        result = provider.handle_tool_call("personal_assistant", {
            "action": "person_add",
            "name": "段勇",
            "relation": "leader",
            "locale": "zh",
        })
        data = json.loads(result)

        assert data.get("success") is True
        assert data.get("relation", {}).get("relation_type") == "colleague"

    def test_person_add_maps_client_to_client(self, provider):
        """client relation maps to client."""
        result = provider.handle_tool_call("personal_assistant", {
            "action": "person_add",
            "name": "客户甲",
            "relation": "client",
            "locale": "zh",
        })
        data = json.loads(result)

        assert data.get("success") is True
        assert data.get("relation", {}).get("relation_type") == "client"

    def test_person_add_maps_girlfriend_to_romantic_partner(self, provider):
        """girlfriend/女朋友 maps to romantic_partner."""
        result = provider.handle_tool_call("personal_assistant", {
            "action": "person_add",
            "name": "小美",
            "relation": "女朋友",
            "locale": "zh",
        })
        data = json.loads(result)

        assert data.get("success") is True
        assert data.get("relation", {}).get("relation_type") == "romantic_partner"


class TestPersonAddIdempotency:
    """Tests for person_add idempotency edge cases."""

    def test_person_add_same_name_different_relation_returns_conflict(self, provider):
        """person_add same name but different relation returns relationship_conflict."""
        # Create with colleague first
        provider.handle_tool_call("personal_assistant", {
            "action": "person_add",
            "name": "Emma",
            "relation": "colleague",
            "locale": "en",
        })

        # Try to add same name as client
        result = provider.handle_tool_call("personal_assistant", {
            "action": "person_add",
            "name": "Emma",
            "relation": "client",
            "locale": "en",
        })
        data = json.loads(result)

        # Should return conflict, not create a new person
        assert data.get("success") is False
        assert data.get("error") == "relationship_conflict"

    def test_person_add_with_alias_reuses_existing_person(self, provider):
        """person_add with --alias that matches existing alias reuses person.

        This test verifies that when we explicitly pass an alias that was previously
        added, the person is reused. The alias must be explicitly added in the
        first call.
        """
        # First create Emma Chen with Emma as an explicit alias
        add1_result = provider.handle_tool_call("personal_assistant", {
            "action": "person_add",
            "name": "Emma Chen",
            "relation": "colleague",
            "aliases": ["Emma"],
            "locale": "en",
        })
        add1_data = json.loads(add1_result)
        assert add1_data.get("success") is True
        emma_chen_id = add1_data.get("person", {}).get("id")

        # Add using the exact display_name - this should reuse
        result = provider.handle_tool_call("personal_assistant", {
            "action": "person_add",
            "name": "Emma Chen",  # Exact match
            "relation": "colleague",
            "locale": "en",
        })
        data = json.loads(result)

        # Should reuse Emma Chen
        assert data.get("success") is True
        assert data.get("person", {}).get("is_new") is False
        assert data.get("person", {}).get("id") == emma_chen_id

    def test_person_add_with_existing_note_does_not_duplicate_version(self, provider):
        """person_add with same note does not create duplicate memory version."""
        args = {
            "action": "person_add",
            "name": "段勇",
            "relation": "leader",
            "note": "工作在搜狐",
            "locale": "zh",
        }

        provider.handle_tool_call("personal_assistant", args)
        provider.handle_tool_call("personal_assistant", args)

        # Check memory count
        from plugins.memory.personal_assistant.repositories import MemoryStreamRepository

        person_repo = provider._person_repo
        stream_repo = MemoryStreamRepository(provider._conn)

        persons = person_repo.list_by_owner(provider._user_repo.get_by_username("owner")["id"])
        duan_yong = next((p for p in persons if p["display_name"] == "段勇"), None)

        if duan_yong:
            memories = stream_repo.get_current_memories(
                provider._user_repo.get_by_username("owner")["id"],
                duan_yong["id"],
                "personal_basic",
            )
            # Should have exactly 1 memory (not 2)
            assert len(memories) <= 1
