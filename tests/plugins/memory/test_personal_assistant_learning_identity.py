"""Tests for learning_identity module - identity-aware fact extraction.

RED phase tests per spec Section 14 Phase 1.
These tests define the expected behavior for identity-aware extraction.
"""

import pytest

from plugins.memory.personal_assistant.learning import extract_facts_from_text


class TestPrimaryPersonExtraction:
    """Primary person (owner) fact extraction - spec Section 9.1."""

    def test_primary_explicit_zh(self):
        """我喜欢摄影 should extract as primary person."""
        facts = extract_facts_from_text(
            "我喜欢摄影",
            turn_number=0,
            locale="zh"
        )
        assert len(facts) > 0
        fact = facts[0]
        # person_name should be "我" for primary person
        assert fact.get("person_name") == "我"
        # identity_subject should indicate primary
        assert fact.get("identity_subject") == "primary"
        # category should be interest
        assert fact.get("category") == "interest"

    def test_primary_explicit_en(self):
        """I like photography should extract as primary person."""
        facts = extract_facts_from_text(
            "I like photography",
            turn_number=0,
            locale="en"
        )
        assert len(facts) > 0
        fact = facts[0]
        assert fact.get("person_name") == "我"
        assert fact.get("identity_subject") == "primary"
        assert fact.get("category") == "interest"

    def test_primary_im_en(self):
        """I am building Hermes Agent should extract as primary."""
        facts = extract_facts_from_text(
            "I am building Hermes Agent",
            turn_number=0,
            locale="en"
        )
        assert len(facts) > 0
        fact = facts[0]
        assert fact.get("identity_subject") == "primary"
        assert fact.get("category") == "project"

    def test_primary_goal_en(self):
        """My goal is to improve memory retrieval should extract as primary."""
        facts = extract_facts_from_text(
            "My goal is to improve memory retrieval",
            turn_number=0,
            locale="en"
        )
        assert len(facts) > 0
        fact = facts[0]
        assert fact.get("identity_subject") == "primary"
        assert fact.get("category") == "goal"


class TestRelationNameExtraction:
    """Chinese relation + name fact extraction - spec Section 9.2."""

    def test_singleton_relation_no_explicit_name(self):
        """我女朋友喜欢日料 should extract person_name=女朋友, relation=女朋友."""
        facts = extract_facts_from_text(
            "我女朋友喜欢日料",
            turn_number=0,
            locale="zh"
        )
        assert len(facts) > 0
        fact = facts[0]
        assert fact.get("person_name") == "女朋友"
        assert fact.get("relation") == "女朋友"
        assert fact.get("identity_subject") == "other_person"
        assert fact.get("category") == "interest"

    def test_singleton_relation_no_explicit_name_no_prefix(self):
        """女朋友喜欢日料 should still extract correctly."""
        facts = extract_facts_from_text(
            "女朋友喜欢日料",
            turn_number=0,
            locale="zh"
        )
        assert len(facts) > 0
        fact = facts[0]
        assert fact.get("person_name") == "女朋友"
        assert fact.get("relation") == "女朋友"
        assert fact.get("identity_subject") == "other_person"

    def test_colleague_with_english_name(self):
        """我同事 Emma 在做后端 should extract person_name=Emma, relation=同事."""
        facts = extract_facts_from_text(
            "我同事 Emma 在做后端",
            turn_number=0,
            locale="zh"
        )
        assert len(facts) > 0
        fact = facts[0]
        assert fact.get("person_name") == "Emma"
        assert fact.get("relation") == "同事"
        assert fact.get("identity_subject") == "other_person"
        assert fact.get("category") == "project"

    def test_colleague_with_chinese_name(self):
        """我朋友小王最近换工作了 should extract person_name=小王, relation=朋友."""
        facts = extract_facts_from_text(
            "我朋友小王最近换工作了",
            turn_number=0,
            locale="zh"
        )
        assert len(facts) > 0
        fact = facts[0]
        assert fact.get("person_name") == "小王"
        assert fact.get("relation") == "朋友"
        assert fact.get("identity_subject") == "other_person"
        assert fact.get("category") == "career"

    def test_client_with_org_name(self):
        """客户 Acme 在评估我们的记忆系统 should extract person_name=Acme, relation=客户."""
        facts = extract_facts_from_text(
            "客户 Acme 在评估我们的记忆系统",
            turn_number=0,
            locale="zh"
        )
        assert len(facts) > 0
        fact = facts[0]
        assert fact.get("person_name") == "Acme"
        assert fact.get("relation") == "客户"
        assert fact.get("identity_subject") == "other_person"
        assert fact.get("category") == "project"

    def test_no_person_without_explicit_name(self):
        """同事在做后端 should NOT extract as it has no explicit person name."""
        facts = extract_facts_from_text(
            "同事在做后端",
            turn_number=0,
            locale="zh"
        )
        # Should either return empty or have no person_name
        if len(facts) > 0:
            fact = facts[0]
            # group-level sentence without concrete person should not be written as person memory
            assert fact.get("person_name") is None or fact.get("person_name") == ""


class TestEnglishRelationNameExtraction:
    """English relation + name fact extraction - spec Section 9.3."""

    def test_my_girlfriend_fact(self):
        """My girlfriend likes sushi should extract person_name, relation."""
        facts = extract_facts_from_text(
            "My girlfriend likes sushi",
            turn_number=0,
            locale="en"
        )
        assert len(facts) > 0
        fact = facts[0]
        assert fact.get("person_name") is not None
        assert fact.get("relation") == "girlfriend"
        assert fact.get("identity_subject") == "other_person"

    def test_my_colleague_emma(self):
        """My colleague Emma is working on backend should extract."""
        facts = extract_facts_from_text(
            "My colleague Emma is working on backend",
            turn_number=0,
            locale="en"
        )
        assert len(facts) > 0
        fact = facts[0]
        assert fact.get("person_name") == "Emma"
        assert fact.get("relation") == "colleague"
        assert fact.get("identity_subject") == "other_person"
        assert fact.get("category") == "project"

    def test_client_english(self):
        """Client Acme is evaluating our memory system should extract."""
        facts = extract_facts_from_text(
            "Client Acme is evaluating our memory system",
            turn_number=0,
            locale="en"
        )
        assert len(facts) > 0
        fact = facts[0]
        assert fact.get("person_name") == "Acme"
        assert fact.get("relation") == "client"
        assert fact.get("identity_subject") == "other_person"
        assert fact.get("category") == "project"

    def test_i_work_with_emma(self):
        """I work with Emma on the memory project should extract."""
        facts = extract_facts_from_text(
            "I work with Emma on the memory project",
            turn_number=0,
            locale="en"
        )
        assert len(facts) > 0
        fact = facts[0]
        assert fact.get("person_name") == "Emma"
        assert fact.get("identity_subject") == "other_person"

    def test_emma_is_my_colleague(self):
        """Emma is my colleague should extract."""
        facts = extract_facts_from_text(
            "Emma is my colleague",
            turn_number=0,
            locale="en"
        )
        assert len(facts) > 0
        fact = facts[0]
        assert fact.get("person_name") == "Emma"
        assert fact.get("relation") == "colleague"


class TestRelationshipEdgeExtraction:
    """Relationship edge fact extraction - spec Section 9.4."""

    def test_relationship_edge_zh(self):
        """我和 Emma 是同事 should extract as relationship."""
        facts = extract_facts_from_text(
            "我和 Emma 是同事",
            turn_number=0,
            locale="zh"
        )
        assert len(facts) > 0
        fact = facts[0]
        assert fact.get("person_name") == "Emma"
        assert fact.get("relation") == "同事"
        assert fact.get("identity_subject") == "relationship_edge"
        assert fact.get("category") == "relationship"

    def test_relationship_edge_emma_colleague(self):
        """Emma 是我的同事 should extract."""
        facts = extract_facts_from_text(
            "Emma 是我的同事",
            turn_number=0,
            locale="zh"
        )
        assert len(facts) > 0
        fact = facts[0]
        assert fact.get("person_name") == "Emma"
        assert fact.get("relation") == "同事"
        assert fact.get("identity_subject") == "relationship_edge"
        assert fact.get("category") == "relationship"

    def test_relationship_edge_client(self):
        """Acme 是我的客户 should extract."""
        facts = extract_facts_from_text(
            "Acme 是我的客户",
            turn_number=0,
            locale="zh"
        )
        assert len(facts) > 0
        fact = facts[0]
        assert fact.get("person_name") == "Acme"
        assert fact.get("relation") == "客户"
        assert fact.get("identity_subject") == "relationship_edge"
        assert fact.get("category") == "relationship"


class TestUnsafePronounExtraction:
    """Unsafe pronoun handling - spec Section 9.6."""

    def test_she_pronoun_unsafe(self):
        """她喜欢咖啡 should NOT extract or should mark as unsafe."""
        facts = extract_facts_from_text(
            "她喜欢咖啡",
            turn_number=0,
            locale="zh"
        )
        # Should return empty list for unsafe pronoun
        assert len(facts) == 0

    def test_he_pronoun_unsafe(self):
        """他最近换工作了 should NOT extract."""
        facts = extract_facts_from_text(
            "他最近换工作了",
            turn_number=0,
            locale="zh"
        )
        assert len(facts) == 0

    def test_ta_pronoun_unsafe(self):
        """TA 在做后端 should NOT extract."""
        facts = extract_facts_from_text(
            "TA 在做后端",
            turn_number=0,
            locale="zh"
        )
        assert len(facts) == 0

    def test_she_english_unsafe(self):
        """she likes sushi should NOT extract."""
        facts = extract_facts_from_text(
            "she likes sushi",
            turn_number=0,
            locale="en"
        )
        assert len(facts) == 0

    def test_he_english_unsafe(self):
        """he changed jobs should NOT extract."""
        facts = extract_facts_from_text(
            "he changed jobs",
            turn_number=0,
            locale="en"
        )
        assert len(facts) == 0

    def test_pronoun_with_anchor_may_extract(self):
        """我女朋友她喜欢日料 (with anchor) may extract."""
        facts = extract_facts_from_text(
            "我女朋友她喜欢日料",
            turn_number=0,
            locale="zh"
        )
        # With anchor, it may extract
        if len(facts) > 0:
            fact = facts[0]
            assert fact.get("person_name") == "女朋友"
            assert fact.get("relation") == "女朋友"


class TestExtractionRuleMetadata:
    """Extraction rule metadata - spec Section 6."""

    def test_facts_contain_extraction_rule(self):
        """Extracted facts should contain extraction_rule field."""
        facts = extract_facts_from_text(
            "我女朋友喜欢日料",
            turn_number=0,
            locale="zh"
        )
        if len(facts) > 0:
            fact = facts[0]
            assert "extraction_rule" in fact
            assert fact.get("extraction_rule") is not None

    def test_facts_contain_identity_confidence(self):
        """Extracted facts should contain identity_confidence field."""
        facts = extract_facts_from_text(
            "我女朋友喜欢日料",
            turn_number=0,
            locale="zh"
        )
        if len(facts) > 0:
            fact = facts[0]
            assert "identity_confidence" in fact
            assert isinstance(fact.get("identity_confidence"), float)
            assert 0.0 <= fact.get("identity_confidence") <= 1.0

    def test_facts_contain_evidence_text(self):
        """Extracted facts should contain evidence_text field."""
        facts = extract_facts_from_text(
            "我女朋友喜欢日料",
            turn_number=0,
            locale="zh"
        )
        if len(facts) > 0:
            fact = facts[0]
            assert "evidence_text" in fact
            assert fact.get("evidence_text") is not None


class TestBackwardCompatibility:
    """Backward compatibility - spec Section 6.2."""

    def test_basic_fields_still_present(self):
        """Basic fields should still be present for backward compatibility."""
        facts = extract_facts_from_text(
            "I like coffee",
            turn_number=0,
            locale="en"
        )
        if len(facts) > 0:
            fact = facts[0]
            # Old fields must still exist
            assert "content" in fact
            assert "category" in fact
            assert "tags" in fact
            assert "trust_score" in fact
            assert "source_turn" in fact

    def test_old_tests_still_pass(self):
        """Original test cases should still pass."""
        facts = extract_facts_from_text(
            "I really like photography",
            turn_number=0,
            locale="en"
        )
        assert len(facts) > 0
        assert facts[0]["category"] == "interest"
        assert isinstance(facts[0]["content"], dict)
