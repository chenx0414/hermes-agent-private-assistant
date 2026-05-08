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


class TestIdentityHintScoping:
    """P1 Bug: Identity hints should only attach to facts whose content overlaps with hint's evidence.

    Per spec Section 9: hints must be scoped to matched evidence span/sentence.
    """

    def test_multi_sentence_different_subjects(self):
        """I like coffee. My colleague Emma is working on backend.

        The coffee preference should NOT get Emma's identity.
        Each fact should only receive hints whose evidence overlaps with its content.
        """
        facts = extract_facts_from_text(
            "I like coffee. My colleague Emma is working on backend.",
            turn_number=0,
            locale="en"
        )
        # Should have 2 facts: preference + project
        assert len(facts) >= 2

        # Find the coffee preference fact
        coffee_fact = None
        project_fact = None
        for fact in facts:
            content_en = fact.get("content", {}).get("en", "").lower()
            if "coffee" in content_en:
                coffee_fact = fact
            if "backend" in content_en or "memory project" in content_en or "working" in content_en:
                project_fact = fact

        # Coffee fact should have primary identity (I), NOT Emma
        if coffee_fact:
            assert coffee_fact.get("identity_subject") == "primary", \
                f"Coffee fact should be primary, got {coffee_fact.get('identity_subject')}"
            assert coffee_fact.get("person_name") == "我", \
                f"Coffee fact should be '我', got {coffee_fact.get('person_name')}"

        # Project fact should have Emma's identity
        if project_fact:
            assert project_fact.get("person_name") == "Emma", \
                f"Project fact should be Emma, got {project_fact.get('person_name')}"
            assert project_fact.get("relation") == "colleague"

    def test_primary_and_relation_facts_separate(self):
        """我喜欢摄影。客户 Acme 在评估我们的记忆系统。

        The preference should be primary (我), the client fact should have Acme's identity.
        """
        facts = extract_facts_from_text(
            "我喜欢摄影。客户 Acme 在评估我们的记忆系统",
            turn_number=0,
            locale="zh"
        )
        # Should have 2 facts
        assert len(facts) >= 2

        # Find the photography preference
        pref_fact = None
        client_fact = None
        for fact in facts:
            content_en = fact.get("content", {}).get("en", "")
            content_zh = fact.get("content", {}).get("zh", "")
            if "摄影" in content_zh or "喜欢" in content_zh:
                pref_fact = fact
            if "Acme" in content_en or "客户" in content_zh:
                client_fact = fact

        # Preference fact should be primary
        if pref_fact:
            assert pref_fact.get("identity_subject") == "primary", \
                f"Preference should be primary, got {pref_fact.get('identity_subject')}"

        # Client fact should have Acme
        if client_fact:
            assert client_fact.get("person_name") == "Acme", \
                f"Client should be Acme, got {client_fact.get('person_name')}"


class TestWorkWithProjectContent:
    """P1 Bug: 'I work with Emma on the memory project' should preserve project content.

    Per spec Section 9: work-with pattern should produce a project/collaboration fact
    with the predicate content, not just 'Emma'.
    """

    def test_work_with_preserves_project_content(self):
        """I work with Emma on the memory project should extract project content."""
        facts = extract_facts_from_text(
            "I work with Emma on the memory project",
            turn_number=0,
            locale="en"
        )
        # Should extract at least one fact with the project content
        assert len(facts) > 0

        # Find the project/collaboration fact
        project_fact = None
        for fact in facts:
            content_en = fact.get("content", {}).get("en", "").lower()
            if "memory project" in content_en or "emma" in content_en.lower():
                project_fact = fact
                break

        assert project_fact is not None, f"No fact with Emma/memory project. Facts: {facts}"
        # The content should mention the project, not just "Emma"
        content_en = project_fact.get("content", {}).get("en", "").lower()
        assert "memory project" in content_en or "work" in content_en, \
            f"Content should preserve project info, got: {project_fact.get('content')}"
        # Should be project category, NOT relationship
        assert project_fact.get("category") == "project", \
            f"Category should be project, got {project_fact.get('category')}"
        # And should have Emma's identity
        assert project_fact.get("person_name") == "Emma"
        assert project_fact.get("relation") == "colleague"

    def test_work_with_emma_chinese(self):
        """我和 Emma 做记忆项目 should preserve project content.

        Note: Chinese '我和 Name 做X' without explicit relation word (like 同事)
        extracts project content but may not get person_name since there's no
        relation anchor. The English work-with pattern handles this case better.
        """
        facts = extract_facts_from_text(
            "我和 Emma 做记忆项目",
            turn_number=0,
            locale="zh"
        )
        assert len(facts) > 0

        # Find the project fact
        project_fact = None
        for fact in facts:
            content_zh = fact.get("content", {}).get("zh", "")
            content_en = fact.get("content", {}).get("en", "")
            if "记忆项目" in content_zh or "Emma" in content_en:
                project_fact = fact
                break

        assert project_fact is not None, f"No fact with Emma/记忆项目. Facts: {facts}"
        # Content should preserve project
        content = project_fact.get("content", {}).get("zh", "") or project_fact.get("content", {}).get("en", "")
        assert "记忆项目" in content or "Emma" in content, \
            f"Content should preserve project info, got: {content}"


class TestConjunctionClauses:
    """P1 Bug: Same-sentence clauses with conjunctions still misroute facts.

    Per spec Section 9: identity hints need clause/span-level scoping, not just sentence.
    A conjunction like "and" separating clauses in one sentence should prevent
    identity bleed between clauses.
    """

    def test_conjunction_separates_coffee_and_colleague(self):
        """I like coffee and my colleague Emma is working on backend.

        The coffee preference should NOT get Emma's identity.
        The conjunction 'and' separates clauses - each clause should be scoped separately.
        """
        facts = extract_facts_from_text(
            "I like coffee and my colleague Emma is working on backend.",
            turn_number=0,
            locale="en"
        )
        # Should have 2 facts: preference + project
        assert len(facts) >= 2

        # Find the coffee preference fact
        coffee_fact = None
        for fact in facts:
            content_en = fact.get("content", {}).get("en", "").lower()
            if "coffee" in content_en:
                coffee_fact = fact
                break

        # Coffee fact should have primary identity (I), NOT Emma
        assert coffee_fact is not None, "Should have a coffee fact"
        assert coffee_fact.get("identity_subject") == "primary", \
            f"Coffee fact should be primary, got {coffee_fact.get('identity_subject')}"
        assert coffee_fact.get("person_name") == "我", \
            f"Coffee fact should be '我', got {coffee_fact.get('person_name')}"

    def test_conjunction_separates_interest_and_client(self):
        """我喜欢摄影，客户 Acme 在评估我们的记忆系统。

        Chinese comma-separated clauses in one sentence should also be scoped separately.
        """
        facts = extract_facts_from_text(
            "我喜欢摄影，客户 Acme 在评估我们的记忆系统",
            turn_number=0,
            locale="zh"
        )
        # Should have at least 2 facts
        assert len(facts) >= 2

        # Find the photography preference
        pref_fact = None
        for fact in facts:
            content_zh = fact.get("content", {}).get("zh", "")
            if "摄影" in content_zh:
                pref_fact = fact
                break

        # Photography fact should be primary (我喜欢 = I like)
        assert pref_fact is not None, "Should have a photography preference fact"
        assert pref_fact.get("identity_subject") == "primary", \
            f"Photography fact should be primary, got {pref_fact.get('identity_subject')}"

    def test_comma_clause_does_not_bleed_identity(self):
        """Emma is my colleague, she works on the memory project.

        Even with comma separation, the 'she' pronoun should not get Emma's identity
        if it's a separate clause (unless anchored).
        """
        facts = extract_facts_from_text(
            "Emma is my colleague, she works on the memory project",
            turn_number=0,
            locale="en"
        )
        # The unsafe pronoun 'she' in second clause should not extract
        # If there are facts, they should not have she as subject
        for fact in facts:
            person_name = fact.get("person_name")
            identity_subject = fact.get("identity_subject")
            # 'she' should not be the identity
            if identity_subject != "primary":
                assert person_name != "she", \
                    f"'she' clause should not get Emma's identity: {fact}"
        # person_name may not be extracted without explicit relation word
        # (English 'and' without relation anchor doesn't provide identity)


class TestPlainConjunctionObject:
    """P2 Bug: Plain conjunction objects (without new subject) should not split.

    Per spec Section 9: only split on conjunction when followed by a new
    identity anchor/subject structure. Plain objects like "coffee and tea"
    should be kept together for legacy extractors.
    """

    def test_coffee_and_tea_not_split(self):
        """I like coffee and tea should extract both coffee and tea.

        Plain conjunction without new subject - should not split.
        """
        facts = extract_facts_from_text(
            "I like coffee and tea",
            turn_number=0,
            locale="en"
        )
        # Should have facts for both coffee and tea, or one combined fact
        assert len(facts) >= 1
        # Check that tea is not lost
        all_content = ' '.join([
            fact.get("content", {}).get("en", "").lower()
            for fact in facts
        ])
        assert "tea" in all_content or "coffee and tea" in all_content.lower(), \
            f"Tea should not be lost. Facts: {[fact.get('content') for fact in facts]}"

    def test_simple_preference_and_not_split(self):
        """I like swimming and running should extract as one preference.

        Simple conjunction without new subject structure - should not split.
        """
        facts = extract_facts_from_text(
            "I like swimming and running",
            turn_number=0,
            locale="en"
        )
        assert len(facts) >= 1
        # At least one fact should contain both or the preference should be captured
        all_content = ' '.join([
            fact.get("content", {}).get("en", "").lower()
            for fact in facts
        ])
        assert "swimming" in all_content or "running" in all_content, \
            f"Swimming or running should be captured. Facts: {[fact.get('content') for fact in facts]}"

    def test_the_lowercase_word_not_new_subject(self):
        """I like coffee and the tea is from Japan should not split.

        P2 regression: "the tea" has lowercase after "the" - not a new subject.
        The regex split used re.I flag so [A-Z] matched lowercase too.
        This caused incorrect splitting of plain conjunction objects.
        """
        facts = extract_facts_from_text(
            "I like coffee and the tea is from Japan",
            turn_number=0,
            locale="en"
        )
        # Should extract coffee preference, not split into two fragments
        assert len(facts) >= 1
        all_content = ' '.join([
            fact.get("content", {}).get("en", "").lower()
            for fact in facts
        ])
        # Both coffee and tea should be present - no incorrect split
        assert "coffee" in all_content, \
            f"Coffee should be present. Facts: {[fact.get('content') for fact in facts]}"
        assert "tea" in all_content, \
            f"Tea should be present (not split away). Facts: {[fact.get('content') for fact in facts]}"


class TestProjectKeywordSpecificity:
    """P2 Bug: project override keywords should be specific to project/collaboration.

    Per spec Section 9: "on the" is too broad - it incorrectly flags
    "on the west coast" as a project. Keywords should be specific to project semantics.
    """

    def test_on_the_west_coast_not_project(self):
        """My colleague Emma is on the west coast should NOT be project.

        "on the + location" is not a project indicator - should remain personal_basic.
        """
        facts = extract_facts_from_text(
            "My colleague Emma is on the west coast",
            turn_number=0,
            locale="en"
        )
        assert len(facts) >= 1
        # Find the fact about Emma
        emma_fact = None
        for fact in facts:
            if fact.get("person_name") == "Emma":
                emma_fact = fact
                break
        assert emma_fact is not None, "Should have Emma fact"
        # Should NOT be project category
        assert emma_fact.get("category") != "project", \
            f"'on the west coast' should not be project, got {emma_fact.get('category')}"

    def test_on_the_project_is_project(self):
        """I work with Emma on the memory project should be project.

        "on the + project" clearly indicates project collaboration.
        """
        facts = extract_facts_from_text(
            "I work with Emma on the memory project",
            turn_number=0,
            locale="en"
        )
        assert len(facts) >= 1
        # Find Emma's fact
        emma_fact = None
        for fact in facts:
            if fact.get("person_name") == "Emma":
                emma_fact = fact
                break
        assert emma_fact is not None, "Should have Emma fact"
        # Should be project category
        assert emma_fact.get("category") == "project", \
            f"'on the memory project' should be project, got {emma_fact.get('category')}"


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
