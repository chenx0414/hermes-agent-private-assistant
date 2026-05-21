"""Tests for P3 Write Quality Enhancement — Memory Quality Scoring.

Covers:
- MemoryQualityScores dataclass
- MemoryQualityScorer: all five dimensions
- Privacy pattern detection
- Expiry risk with age and keywords
- Flags detection
- Batch scoring
- Dream Cycle phase integration
"""

from __future__ import annotations

import json
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest

_HERMES_ROOT = Path(__file__).parent.parent.parent.parent
sys.path.insert(0, str(_HERMES_ROOT))


# ---------------------------------------------------------------------------
# Dataclass tests
# ---------------------------------------------------------------------------


class TestMemoryQualityScores:
    def test_to_dict(self):
        from plugins.memory.personal_assistant.services.memory_quality import MemoryQualityScores

        mqs = MemoryQualityScores(
            stream_id=1, version_id=2, category_code="preference",
            atomicity=0.8, retrievability=0.7, privacy_risk=0.1,
            expiry_risk=0.3, confidence=0.9, overall=0.75,
            flags=("test_flag",),
        )
        d = mqs.to_dict()
        assert d["stream_id"] == 1
        assert d["atomicity"] == 0.8
        assert d["flags"] == ["test_flag"]
        assert d["overall"] == 0.75

    def test_frozen(self):
        from plugins.memory.personal_assistant.services.memory_quality import MemoryQualityScores

        mqs = MemoryQualityScores(
            stream_id=1, version_id=1, category_code="general",
            atomicity=0.5, retrievability=0.5, privacy_risk=0.0,
            expiry_risk=0.0, confidence=0.5, overall=0.5,
        )
        with pytest.raises(Exception):
            mqs.atomicity = 1.0  # type: ignore


# ---------------------------------------------------------------------------
# Atomicity tests
# ---------------------------------------------------------------------------


class TestAtomicityScoring:
    def _scorer(self):
        from plugins.memory.personal_assistant.services.memory_quality import MemoryQualityScorer
        return MemoryQualityScorer()

    def test_focused_fact_high_atomicity(self):
        scorer = self._scorer()
        score = scorer.score_atomicity("用户喜欢Python编程", {})
        assert score >= 0.7, f"Focused fact should have high atomicity, got {score}"

    def test_long_text_low_atomicity(self):
        scorer = self._scorer()
        long_text = "用户喜欢Python编程和Go语言开发，还喜欢喝咖啡，女朋友叫Emma，在搜狐工作，住在北京朝阳区" * 3
        score = scorer.score_atomicity(long_text, {})
        assert score < 0.7, f"Long text should have lower atomicity, got {score}"

    def test_too_short_text(self):
        scorer = self._scorer()
        score = scorer.score_atomicity("好的", {})
        assert score < 0.7, f"Too short text should have low atomicity, got {score}"


# ---------------------------------------------------------------------------
# Retrievability tests
# ---------------------------------------------------------------------------


class TestRetrievabilityScoring:
    def _scorer(self):
        from plugins.memory.personal_assistant.services.memory_quality import MemoryQualityScorer
        return MemoryQualityScorer()

    def test_with_subject_high_retrievability(self):
        scorer = self._scorer()
        score = scorer.score_retrievability({
            "subject_person_id": 1,
            "title": "Food preference",
            "summary": "Likes Japanese food",
        })
        assert score >= 0.7, f"Memory with subject should have high retrievability, got {score}"

    def test_no_subject_low_retrievability(self):
        scorer = self._scorer()
        score = scorer.score_retrievability({
            "subject_person_id": None,
            "title": "",
            "summary": "",
        })
        assert score <= 0.6, f"Memory with no metadata should have lower retrievability, got {score}"


# ---------------------------------------------------------------------------
# Privacy risk tests
# ---------------------------------------------------------------------------


class TestPrivacyRiskScoring:
    def _scorer(self):
        from plugins.memory.personal_assistant.services.memory_quality import MemoryQualityScorer
        return MemoryQualityScorer()

    def test_email_detected(self):
        scorer = self._scorer()
        score = scorer.score_privacy_risk("联系 test@example.com 获取信息", "general", {})
        assert score > 0.1, f"Email should increase privacy risk, got {score}"

    def test_api_key_detected(self):
        scorer = self._scorer()
        score = scorer.score_privacy_risk("API密钥: sk-cp-abcdefghijklmnopqrstuv", "general", {})
        assert score > 0.1, f"API key should increase privacy risk, got {score}"

    def test_phone_detected(self):
        scorer = self._scorer()
        score = scorer.score_privacy_risk("电话: 138-1234-5678", "general", {})
        assert score > 0.1, f"Phone number should increase privacy risk, got {score}"

    def test_health_category_elevated(self):
        scorer = self._scorer()
        score_health = scorer.score_privacy_risk("用户感冒了", "health", {})
        score_general = scorer.score_privacy_risk("用户感冒了", "general", {})
        assert score_health > score_general, "Health category should have higher privacy baseline"

    def test_normal_fact_low_risk(self):
        scorer = self._scorer()
        score = scorer.score_privacy_risk("用户喜欢喝咖啡", "preference", {})
        assert score < 0.1, f"Normal fact should have low privacy risk, got {score}"


# ---------------------------------------------------------------------------
# Expiry risk tests
# ---------------------------------------------------------------------------


class TestExpiryRiskScoring:
    def _scorer(self):
        from plugins.memory.personal_assistant.services.memory_quality import MemoryQualityScorer
        return MemoryQualityScorer()

    def test_temporary_keyword_increases_risk(self):
        scorer = self._scorer()
        score_temp = scorer.score_expiry_risk({
            "recorded_at": datetime.now(timezone.utc).isoformat(),
            "value_json": {"content": {"zh": "今天暂时需要处理这个任务"}},
        }, "general")
        score_normal = scorer.score_expiry_risk({
            "recorded_at": datetime.now(timezone.utc).isoformat(),
            "value_json": {"content": {"zh": "用户喜欢咖啡"}},
        }, "general")
        assert score_temp > score_normal, f"Temporary keywords should increase expiry risk: temp={score_temp} vs normal={score_normal}"

    def test_old_memory_higher_risk(self):
        scorer = self._scorer()
        old = scorer.score_expiry_risk({
            "recorded_at": (datetime.now(timezone.utc) - timedelta(days=80)).isoformat(),
            "value_json": {},
        }, "preference")
        new = scorer.score_expiry_risk({
            "recorded_at": datetime.now(timezone.utc).isoformat(),
            "value_json": {},
        }, "preference")
        assert old > new, f"Old memory should have higher expiry risk: old={old} vs new={new}"

    def test_durable_keyword_lowers_risk(self):
        scorer = self._scorer()
        score = scorer.score_expiry_risk({
            "recorded_at": datetime.now(timezone.utc).isoformat(),
            "value_json": {"content": {"zh": "用户总是喜欢在早上喝咖啡"}},
        }, "preference")
        assert score < 0.3, f"Durable keywords should keep expiry risk low, got {score}"

    def test_short_ttl_category(self):
        scorer = self._scorer()
        score_temp = scorer.score_expiry_risk({
            "recorded_at": (datetime.now(timezone.utc) - timedelta(days=3)).isoformat(),
            "value_json": {},
        }, "temporary_state")
        score_habit = scorer.score_expiry_risk({
            "recorded_at": (datetime.now(timezone.utc) - timedelta(days=3)).isoformat(),
            "value_json": {},
        }, "habit")
        assert score_temp > score_habit, f"temporary_state should decay faster than habit: {score_temp} vs {score_habit}"


# ---------------------------------------------------------------------------
# Confidence tests
# ---------------------------------------------------------------------------


class TestConfidenceScoring:
    def _scorer(self):
        from plugins.memory.personal_assistant.services.memory_quality import MemoryQualityScorer
        return MemoryQualityScorer()

    def test_high_trust_high_confidence(self):
        scorer = self._scorer()
        score = scorer.score_confidence({
            "trust_score": 1.0,
            "subject_person_id": 1,
            "category_code": "preference",
            "value_json": {"content": {"en": "Likes coffee", "zh": "喜欢咖啡"}},
        })
        assert score >= 0.7, f"High trust should give high confidence, got {score}"

    def test_low_trust_low_confidence(self):
        scorer = self._scorer()
        score = scorer.score_confidence({
            "trust_score": 0.1,
            "subject_person_id": None,
            "category_code": "",
            "value_json": {},
        })
        assert score < 0.7, f"Low trust should give low confidence, got {score}"


# ---------------------------------------------------------------------------
# Flags detection tests
# ---------------------------------------------------------------------------


class TestFlagsDetection:
    def _scorer(self):
        from plugins.memory.personal_assistant.services.memory_quality import MemoryQualityScorer
        return MemoryQualityScorer()

    def test_noise_flag(self):
        scorer = self._scorer()
        flags = scorer._detect_flags("好的", {})
        assert "noise" in flags

    def test_too_short_flag(self):
        scorer = self._scorer()
        flags = scorer._detect_flags("ab", {})
        assert "too_short" in flags

    def test_vague_flag(self):
        scorer = self._scorer()
        flags = scorer._detect_flags("一些东西", {"subject_person_id": None, "title": ""})
        assert "vague" in flags

    def test_clean_memory_no_flags(self):
        scorer = self._scorer()
        flags = scorer._detect_flags("用户喜欢Python编程", {"subject_person_id": 1, "title": "编程偏好"})
        assert len(flags) == 0, f"Clean memory should have no flags, got {flags}"


# ---------------------------------------------------------------------------
# Full scoring tests
# ---------------------------------------------------------------------------


class TestFullScoring:
    def _scorer(self):
        from plugins.memory.personal_assistant.services.memory_quality import MemoryQualityScorer
        return MemoryQualityScorer()

    def test_score_memory_returns_all_dimensions(self):
        scorer = self._scorer()
        result = scorer.score_memory({
            "stream_id": 1, "version_id": 1, "category_code": "preference",
            "title": "咖啡偏好", "summary": "喜欢喝咖啡",
            "value_json": {"content": {"zh": "用户每天早上喝咖啡", "en": "User drinks coffee every morning"}},
            "trust_score": 0.9, "confidence": 0.9,
            "subject_person_id": 1,
            "recorded_at": datetime.now(timezone.utc).isoformat(),
        })
        assert 0.0 <= result.atomicity <= 1.0
        assert 0.0 <= result.retrievability <= 1.0
        assert 0.0 <= result.privacy_risk <= 1.0
        assert 0.0 <= result.expiry_risk <= 1.0
        assert 0.0 <= result.confidence <= 1.0
        assert 0.0 <= result.overall <= 1.0

    def test_high_quality_memory_scores_high(self):
        scorer = self._scorer()
        result = scorer.score_memory({
            "stream_id": 1, "version_id": 1, "category_code": "preference",
            "title": "Programming language preference",
            "summary": "User prefers Python",
            "value_json": {"content": {"en": "User prefers Python for backend development", "zh": "用户偏好Python后端开发"}},
            "trust_score": 1.0, "confidence": 1.0,
            "subject_person_id": 1,
            "recorded_at": datetime.now(timezone.utc).isoformat(),
        })
        assert result.overall >= 0.6, f"High quality memory should score well, got {result.overall}"

    def test_low_quality_memory_scores_low(self):
        scorer = self._scorer()
        result = scorer.score_memory({
            "stream_id": 1, "version_id": 1, "category_code": "general",
            "title": "", "summary": "",
            "value_json": {"content": {"zh": "好的"}},
            "trust_score": 0.1, "recorded_at": (datetime.now(timezone.utc) - timedelta(days=200)).isoformat(),
        })
        # Low trust + noise + no metadata + very old should score lower than a good memory
        good_result = scorer.score_memory({
            "stream_id": 2, "version_id": 2, "category_code": "skill",
            "title": "Python skill", "summary": "Knows Python well",
            "value_json": {"content": {"en": "User is skilled in Python", "zh": "用户精通Python"}},
            "trust_score": 1.0, "subject_person_id": 1,
            "recorded_at": datetime.now(timezone.utc).isoformat(),
        })
        assert result.overall < good_result.overall, \
            f"Low quality memory ({result.overall}) should score below good memory ({good_result.overall})"


# ---------------------------------------------------------------------------
# Batch scoring tests
# ---------------------------------------------------------------------------


class TestBatchScoring:
    def test_score_batch_with_provider(self, tmp_path):
        """Batch score memories from a real provider."""
        from plugins.memory.personal_assistant.provider import PersonalAssistantProvider
        from plugins.memory.personal_assistant.services.memory_quality import MemoryQualityScorer

        storage = str(tmp_path / "profile.db")
        prov = PersonalAssistantProvider(storage_path=storage)
        prov.initialize(session_id="batch-test", hermes_home=str(tmp_path), locale="zh")

        # Add a few memories
        for i, (en, zh, cat) in enumerate([
            ("User likes Python", "用户喜欢Python", "skill"),
            ("User drinks coffee daily", "用户每天喝咖啡", "habit"),
            ("Girlfriend likes sushi", "女朋友喜欢日料", "preference"),
        ]):
            prov.handle_tool_call("memory", {
                "action": "add", "content_en": en, "content_zh": zh, "category_code": cat,
            })

        scorer = MemoryQualityScorer()
        scores = scorer.score_batch(prov._conn, limit=10)
        assert len(scores) >= 3
        for s in scores:
            assert s.overall >= 0.0
            assert s.stream_id > 0

        prov._conn.close()


# ---------------------------------------------------------------------------
# Dream Cycle phase integration tests
# ---------------------------------------------------------------------------


class TestQualityScorePhase:
    def test_run_quality_score_phase(self, tmp_path):
        from plugins.memory.personal_assistant.provider import PersonalAssistantProvider
        from plugins.memory.personal_assistant.services.memory_quality import run_quality_score_phase

        storage = str(tmp_path / "profile.db")
        prov = PersonalAssistantProvider(storage_path=storage)
        prov.initialize(session_id="phase-test", hermes_home=str(tmp_path), locale="zh")

        prov.handle_tool_call("memory", {
            "action": "add", "content_en": "Test fact", "content_zh": "测试事实",
            "category_code": "personal_basic",
        })

        result = run_quality_score_phase(prov._conn, limit=10)
        assert result["scored"] >= 1
        assert "avg_overall" in result
        assert "low_quality_count" in result
        assert "high_risk_count" in result

        prov._conn.close()


# ---------------------------------------------------------------------------
# Privacy patterns correctness tests
# ---------------------------------------------------------------------------


class TestPrivacyPatterns:
    def test_email_regex(self):
        import re
        from plugins.memory.personal_assistant.services.memory_quality import _PRIVACY_PATTERNS
        email_pat = next(p for p, t in _PRIVACY_PATTERNS if t == "email")
        assert re.search(email_pat, "user@example.com")
        assert re.search(email_pat, "test.user+tag@domain.co.uk")
        assert not re.search(email_pat, "notanemail")

    def test_api_key_regex(self):
        import re
        from plugins.memory.personal_assistant.services.memory_quality import _PRIVACY_PATTERNS
        api_pat = next(p for p, t in _PRIVACY_PATTERNS if t == "api_key")
        assert re.search(api_pat, "sk-cp-abcdefghijklmnopqrstuvwxyz")
        assert not re.search(api_pat, "normal_text")

    def test_phone_regex(self):
        import re
        from plugins.memory.personal_assistant.services.memory_quality import _PRIVACY_PATTERNS
        phone_pat = next(p for p, t in _PRIVACY_PATTERNS if t == "phone_number")
        assert re.search(phone_pat, "138-1234-5678")
        assert re.search(phone_pat, "13812345678")


# ---------------------------------------------------------------------------
# Spec document tests
# ---------------------------------------------------------------------------


class TestP3SpecDocument:
    def test_spec_exists(self):
        spec_path = _HERMES_ROOT / "docx" / "spec" / "P3_写入质量强化_spec.md"
        assert spec_path.exists()

    def test_spec_covers_dimensions(self):
        spec_path = _HERMES_ROOT / "docx" / "spec" / "P3_写入质量强化_spec.md"
        content = spec_path.read_text()
        for dim in ["原子性", "可检索性", "隐私风险", "过期风险", "置信度"]:
            assert dim in content, f"Spec missing dimension: {dim}"
