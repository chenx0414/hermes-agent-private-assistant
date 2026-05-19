"""TrainPersonResolver - person candidate extraction and resolution for Train.

Per spec section 9: must reuse existing persons/aliases and detect ambiguity.
"""

from __future__ import annotations

import re
from typing import Any

from .train_models import EvidenceSpan, PersonCandidate

_CHINESE_NAME_PATTERN = re.compile(r"[一-鿿]{2,4}")
_ENGLISH_NAME_PATTERN = re.compile(r"\b[A-Z][a-z]+(?:\s[A-Z][a-z]+)?\b")
_PRONOUNS = frozenset({"他", "她", "它", "ta", "他/她"})
_RELATION_ONLY = frozenset({
    "同事", "朋友", "女朋友", "男朋友", "leader", "老板", "客户",
    "manager", "mentor", "导师", "同学", "室友", "邻居",
})
_PROJECT_ACTORS = frozenset({"dependabot", "dependabot[bot]", "github-actions", "bot"})
_ORGANIZATIONS = frozenset({
    "搜狐", "阿里巴巴", "腾讯", "百度", "字节跳动",
    "OpenAI", "Google", "Microsoft", "Apple", "Amazon", "Anthropic",
})
_NON_NAME_STOP_WORDS = frozenset({
    "今天天气", "天气不错", "天气预报", "搜索引擎", "人工智能",
    "机器学习", "深度学习", "神经网络", "数据分析",
    "没有问题", "什么情况", "什么意思", "怎么办",
    "不知道", "我觉得", "我认为", "我们可以", "他们",
    "你们", "我们", "咱们", "自己", "个人", "别人",
    "这个", "那个", "什么", "怎么", "为什么",
    "因为", "所以", "但是", "然而", "虽然", "然后",
    "还是", "或者", "如果", "而且", "并且", "不仅",
    "不是", "就是", "而是", "但是", "可以", "应该",
    "可能", "需要", "进行", "通过", "使用", "利用",
    "采用", "具有", "包括", "以及", "等等", "等",
    "目前", "现在", "未来", "过去", "之前", "之后",
    "进行", "提供", "实现", "开发", "设计", "完成",
    "工作", "学习", "生活", "时间", "问题", "结果",
    "开始", "结束", "继续", "保持", "进入", "退出",
    "接口", "服务", "系统", "数据", "配置", "环境",
})


class TrainPersonResolver:
    """Extract and resolve person references from evidence.

    When conn is provided, queries existing persons/person_aliases to:
    - Reuse existing persons (exact display_name/alias match) → resolved
    - Detect ambiguous references → ambiguous
    - Flag unresolved new candidates → new_candidate
    """

    def __init__(self, conn: Any = None) -> None:
        self.conn = conn

    def _classify_reference(self, text: str) -> str:
        stripped = text.strip()
        if stripped.lower() in _PROJECT_ACTORS or "bot]" in stripped.lower():
            return "project_actor"
        if stripped in _PRONOUNS:
            return "pronoun"
        if stripped in _RELATION_ONLY:
            return "relation_only"
        if stripped in _ORGANIZATIONS:
            return "organization"
        if _CHINESE_NAME_PATTERN.fullmatch(stripped):
            return "explicit_name"
        if _ENGLISH_NAME_PATTERN.fullmatch(stripped):
            return "explicit_name"
        return "unknown"

    def _resolve_against_db(self, raw_ref: str, owner_user_id: int) -> tuple[str, int, float, str]:
        """Query existing persons and aliases to resolve a reference.

        Returns (resolution_status, resolved_person_id, confidence, reason).
        """
        if self.conn is None or owner_user_id <= 0:
            return ("new_candidate", 0, 0.0, "")

        ref_lower = raw_ref.lower().strip()

        # Step 1: Check persons.display_name or persons.nickname exact match
        cur = self.conn.execute(
            "SELECT id, display_name, nickname FROM persons WHERE owner_user_id = ? AND (LOWER(display_name) = ? OR LOWER(nickname) = ?)",
            (owner_user_id, ref_lower, ref_lower),
        )
        rows = cur.fetchall()

        if len(rows) == 1:
            return ("resolved", rows[0]["id"], 0.95, f"display_name exact match: {rows[0]['display_name']}")

        # Step 2: Check person_aliases table
        cur = self.conn.execute(
            "SELECT pa.person_id, p.display_name FROM person_aliases pa JOIN persons p ON p.id = pa.person_id WHERE p.owner_user_id = ? AND LOWER(pa.alias) = ?",
            (owner_user_id, ref_lower),
        )
        alias_rows = cur.fetchall()

        if len(alias_rows) == 1:
            return ("resolved", alias_rows[0]["person_id"], 0.9, f"alias exact match: {alias_rows[0]['display_name']}")
        if len(alias_rows) > 1:
            return ("ambiguous", 0, 0.0, f"Multiple persons share this alias")

        # Step 3: Multiple display_name matches → ambiguous
        if len(rows) > 1:
            return ("ambiguous", 0, 0.0, "Multiple persons match this name")

        return ("new_candidate", 0, 0.0, "")

    def extract_references(
        self, evidence: EvidenceSpan, owner_user_id: int = 0,
    ) -> list[PersonCandidate]:
        text = evidence.evidence_text
        candidates: list[PersonCandidate] = []
        seen: set[str] = set()

        for m in _CHINESE_NAME_PATTERN.finditer(text):
            name = m.group(0)
            if name not in seen and name not in _NON_NAME_STOP_WORDS and name not in _ORGANIZATIONS:
                candidates.append((name, "explicit_name"))
                seen.add(name)
        for m in _ENGLISH_NAME_PATTERN.finditer(text):
            name = m.group(0)
            if name not in seen:
                candidates.append((name, "explicit_name"))
                seen.add(name)
        for rel in _RELATION_ONLY:
            if rel in text and rel not in seen:
                candidates.append((rel, "relation_only"))
                seen.add(rel)

        result: list[PersonCandidate] = []
        for raw_ref, _ in candidates:
            ctype = self._classify_reference(raw_ref)

            if ctype in ("pronoun", "project_actor"):
                rs, pid, conf, reason = "skipped", 0, 0.0, ""
            elif ctype == "organization":
                rs, pid, conf, reason = "skipped", 0, 0.0, ""
            elif ctype == "relation_only":
                rs, pid, conf, reason = "skipped", 0, 0.0, ""
            elif ctype == "unknown":
                rs, pid, conf, reason = "insufficient", 0, 0.0, ""
            else:
                rs, pid, conf, reason = self._resolve_against_db(raw_ref, owner_user_id)

            result.append(PersonCandidate(
                raw_reference=raw_ref,
                normalized_reference=raw_ref.lower().strip(),
                candidate_type=ctype,
                resolution_status=rs,
                resolved_person_id=pid,
                confidence=conf,
                decision_reason=reason,
            ))
        return result
