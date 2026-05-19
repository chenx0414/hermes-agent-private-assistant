"""TrainPersonResolver - person candidate extraction and resolution for Train."""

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
# Common Chinese phrases that look like names but aren't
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

    def extract_references(self, evidence: EvidenceSpan) -> list[PersonCandidate]:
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
            if ctype in ("pronoun", "relation_only", "project_actor", "organization"):
                rs = "skipped"
            elif ctype == "unknown":
                rs = "insufficient"
            else:
                rs = "new_candidate"
            result.append(PersonCandidate(
                raw_reference=raw_ref, normalized_reference=raw_ref.lower().strip(),
                candidate_type=ctype, resolution_status=rs,
            ))
        return result
