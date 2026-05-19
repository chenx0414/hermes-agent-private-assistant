"""Train extractors - memory candidate extraction from evidence per spec 8.6."""

from __future__ import annotations

import re

from .train_models import EvidenceSpan, MemoryCandidate

_HEALTH = re.compile(r"睡眠|失眠|生病|感冒|发烧|头痛|健康|医院|体检|运动|锻炼|健身")
_HABIT = re.compile(r"每天|经常|习惯|总是|平常|一直|坚持")
_PREFERENCE = re.compile(r"喜欢|爱[好吃]|想吃|想喝|推荐|最[喜好]")
_EMO_POS = re.compile(r"开心|高兴|快乐|兴奋|满足|幸福|欣慰|轻松|愉快")
_EMO_NEG = re.compile(r"难过|伤心|烦躁|烦|焦虑|压力|累|疲惫|生气|愤怒|沮丧|郁闷")
_RELATION = re.compile(r"女朋友|男朋友|朋友|同事|同学|室友|家人|父母|老婆|老公|妻子|丈夫|孩子|leader|老板|客户|manager|mentor|导师")


class DiaryPersonalExtractor:
    _CONFIDENCE = 0.7

    def extract(self, evidence: EvidenceSpan) -> list[MemoryCandidate]:
        text = evidence.evidence_text
        if not text.strip():
            return []
        cands: list[MemoryCandidate] = []
        if _HEALTH.search(text):
            cands.append(MemoryCandidate(category_code="health", content_json={"zh": text}, write_action="create_stream", evidence_text=text, source_uri=evidence.source_uri, occurred_at=evidence.occurred_at, confidence=self._CONFIDENCE))
        if _HABIT.search(text):
            cands.append(MemoryCandidate(category_code="habit", content_json={"zh": text}, write_action="create_stream", evidence_text=text, source_uri=evidence.source_uri, occurred_at=evidence.occurred_at, confidence=0.6))
        if _PREFERENCE.search(text):
            cands.append(MemoryCandidate(category_code="preference", content_json={"zh": text}, write_action="create_stream", evidence_text=text, source_uri=evidence.source_uri, occurred_at=evidence.occurred_at, confidence=self._CONFIDENCE))
        if "我" in text and not cands:
            cands.append(MemoryCandidate(category_code="personal_basic", content_json={"zh": text}, write_action="create_stream", evidence_text=text, source_uri=evidence.source_uri, occurred_at=evidence.occurred_at, confidence=0.5))
        return cands


class DiaryEmotionExtractor:
    def extract(self, evidence: EvidenceSpan) -> list[MemoryCandidate]:
        text = evidence.evidence_text
        if not text.strip():
            return []
        if not _EMO_POS.search(text) and not _EMO_NEG.search(text):
            return []
        s = "positive" if _EMO_POS.search(text) else "negative"
        return [MemoryCandidate(category_code="emotion", content_json={"zh": text, "sentiment": s}, write_action="create_stream", evidence_text=text, source_uri=evidence.source_uri, occurred_at=evidence.occurred_at, temporal_status="one_time_event", confidence=0.7)]


class DiaryRelationshipExtractor:
    def extract(self, evidence: EvidenceSpan) -> list[MemoryCandidate]:
        text = evidence.evidence_text
        if not text.strip() or not _RELATION.search(text):
            return []
        return [MemoryCandidate(category_code="relationship", content_json={"zh": text}, write_action="create_stream", evidence_text=text, source_uri=evidence.source_uri, occurred_at=evidence.occurred_at, temporal_status="one_time_event", confidence=0.7)]


def extract_all(evidence_list: list[EvidenceSpan]) -> list[MemoryCandidate]:
    extractors = [DiaryPersonalExtractor(), DiaryEmotionExtractor(), DiaryRelationshipExtractor()]
    cands: list[MemoryCandidate] = []
    for ev in evidence_list:
        if not ev.evidence_text.strip():
            continue
        for ex in extractors:
            cands.extend(ex.extract(ev))
    return cands
