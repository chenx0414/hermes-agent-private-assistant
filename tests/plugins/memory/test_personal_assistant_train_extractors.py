"""Tests for train_extractors.py - memory candidate extraction from evidence."""

from __future__ import annotations

from plugins.memory.personal_assistant.train_extractors import (
    DiaryEmotionExtractor,
    DiaryPersonalExtractor,
    DiaryRelationshipExtractor,
    extract_all,
)
from plugins.memory.personal_assistant.train_models import EvidenceSpan


class TestDiaryPersonalExtractor:
    def test_extract_personal_basic(self):
        ex = DiaryPersonalExtractor()
        ev = EvidenceSpan(evidence_text="我喜欢吃日料", source_uri="/tmp/diary.md", occurred_at="2025-08-01")
        cands = ex.extract(ev)
        codes = {c.category_code for c in cands}
        assert codes & {"personal_basic", "interest", "preference"}

    def test_extract_habit(self):
        ex = DiaryPersonalExtractor()
        ev = EvidenceSpan(evidence_text="我每天早上跑步", source_uri="/tmp/diary.md")
        cands = ex.extract(ev)
        assert any(c.category_code in ("habit", "personal_basic") for c in cands)

    def test_extract_health(self):
        ex = DiaryPersonalExtractor()
        ev = EvidenceSpan(evidence_text="最近睡眠不好", source_uri="/tmp/diary.md")
        cands = ex.extract(ev)
        assert any(c.category_code == "health" for c in cands)

    def test_extract_empty(self):
        ex = DiaryPersonalExtractor()
        assert ex.extract(EvidenceSpan(evidence_text="", source_uri="/tmp/diary.md")) == []


class TestDiaryEmotionExtractor:
    def test_extract_positive_emotion(self):
        ex = DiaryEmotionExtractor()
        ev = EvidenceSpan(evidence_text="今天很开心，项目终于上线了", source_uri="/tmp/diary.md")
        assert any(c.category_code == "emotion" for c in ex.extract(ev))

    def test_extract_negative_emotion(self):
        ex = DiaryEmotionExtractor()
        ev = EvidenceSpan(evidence_text="今天很烦，不想见任何人", source_uri="/tmp/diary.md")
        assert any(c.category_code == "emotion" for c in ex.extract(ev))

    def test_no_emotion(self):
        ex = DiaryEmotionExtractor()
        ev = EvidenceSpan(evidence_text="今天天气不错", source_uri="/tmp/diary.md")
        assert all(c.category_code != "emotion" for c in ex.extract(ev))


class TestDiaryRelationshipExtractor:
    def test_extract_relationship(self):
        ex = DiaryRelationshipExtractor()
        ev = EvidenceSpan(evidence_text="今天和女朋友吵架了", source_uri="/tmp/diary.md")
        assert any(c.category_code == "relationship" for c in ex.extract(ev))

    def test_extract_colleague(self):
        ex = DiaryRelationshipExtractor()
        ev = EvidenceSpan(evidence_text="和同事聊了项目进展", source_uri="/tmp/diary.md")
        assert any(c.category_code == "relationship" for c in ex.extract(ev))

    def test_no_match(self):
        ex = DiaryRelationshipExtractor()
        assert ex.extract(EvidenceSpan(evidence_text="今天做饭", source_uri="/tmp/diary.md")) == []


class TestExtractAll:
    def test_combines_multiple(self):
        ev = EvidenceSpan(evidence_text="今天很开心，和女朋友吃了日料", source_uri="/tmp/diary.md")
        cands = extract_all([ev])
        codes = {c.category_code for c in cands}
        assert len(codes & {"emotion", "relationship", "interest", "preference", "personal_basic"}) >= 2

    def test_empty(self):
        assert extract_all([]) == []

    def test_empty_text_skipped(self):
        assert extract_all([EvidenceSpan(evidence_text="", source_uri="/tmp/diary.md")]) == []
