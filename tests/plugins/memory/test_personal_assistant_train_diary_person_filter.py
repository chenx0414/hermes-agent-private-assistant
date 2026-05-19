"""Unit tests for diary person noise filtering and scoring."""

from __future__ import annotations

from plugins.memory.personal_assistant.train_diary_filters import DiaryNoiseFilter
from plugins.memory.personal_assistant.train_diary_persons import DiaryPersonCandidateScorer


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
