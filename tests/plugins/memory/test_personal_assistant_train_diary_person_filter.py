"""Unit tests for diary person noise filtering and scoring."""

from __future__ import annotations

from plugins.memory.personal_assistant.train_diary_filters import (
    DiaryNoiseFilter,
    filter_diary_person_candidates,
)
from plugins.memory.personal_assistant.train_diary_persons import DiaryPersonCandidateScorer
from plugins.memory.personal_assistant.train_models import PersonCandidate


def test_frontmatter_and_navigation_are_not_people():
    noise_filter = DiaryNoiseFilter()

    assert noise_filter.is_person_noise("醒来")
    assert noise_filter.is_person_noise("刚刚")


def test_common_chinese_phrases_are_not_people():
    noise_filter = DiaryNoiseFilter()

    assert noise_filter.is_person_noise("记忆")
    assert noise_filter.is_person_noise("电脑")


def test_relation_words_become_relation_only_candidates():
    scorer = DiaryPersonCandidateScorer()

    decision = scorer.score("leader", "下午和 leader 讨论 Train")

    assert decision.candidate_type == "relation_only"
    assert decision.relation_hint == "leader"


def test_known_social_names_are_person_candidates():
    scorer = DiaryPersonCandidateScorer()

    decision = scorer.score("asai", "晚上和 asai 打瓦")

    assert decision.candidate_type == "explicit_name"
    assert decision.confidence >= 0.7


def test_repeated_nickname_gets_higher_confidence():
    scorer = DiaryPersonCandidateScorer()

    decision = scorer.score("小宝宝", "和小宝宝吃饭")

    assert decision.confidence >= 0.7


def test_tool_names_are_not_people_by_default():
    scorer = DiaryPersonCandidateScorer()

    decision = scorer.score("Claude Code", "让 Claude Code 整理 skills")

    assert decision.candidate_type == "non_person_subject"
    assert decision.confidence == 0.0


def test_lowercase_project_terms_are_filtered_from_diary_people():
    candidates = [
        PersonCandidate(
            raw_reference="hermes",
            normalized_reference="hermes",
            candidate_type="explicit_name",
            resolution_status="new_candidate",
            confidence=0.6,
        ),
        PersonCandidate(
            raw_reference="asai",
            normalized_reference="asai",
            candidate_type="explicit_name",
            resolution_status="new_candidate",
            confidence=0.7,
        ),
    ]

    filtered = filter_diary_person_candidates(candidates, "和 asai 讨论 hermes train 记忆系统")

    assert [candidate.raw_reference for candidate in filtered] == ["asai"]
