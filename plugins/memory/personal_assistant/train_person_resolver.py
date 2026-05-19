"""TrainPersonResolver - person candidate extraction and resolution for Train.

Per spec section 9: must reuse existing persons/aliases and detect ambiguity.
Uses word-boundary matching for Chinese names (not continuous slice).
"""

from __future__ import annotations

import re
from typing import Any

from .train_models import EvidenceSpan, PersonCandidate

# Chinese name: non-overlapping 2-4 CJK sequences, filtered by stop words
# For sequences >2 chars, also checks shorter substrings to avoid
# extracting phrase fragments as names.
_CJK_RUN = re.compile(r"[一-鿿]{2,}")
_ENGLISH_NAME_PATTERN = re.compile(r"\b[A-Z][a-z]+(?:\s[A-Z][a-z]+)?\b")
_PRONOUNS = frozenset({"他", "她", "它", "ta"})
_RELATION_ONLY = frozenset({
    "同事", "朋友", "女朋友", "男朋友", "leader", "老板", "客户",
    "manager", "mentor", "导师", "同学", "室友", "邻居",
})
_PROJECT_ACTORS = frozenset({"dependabot", "dependabot[bot]", "github-actions", "bot"})
_ORGANIZATIONS = frozenset({
    "搜狐", "阿里巴巴", "腾讯", "百度", "字节跳动",
    "OpenAI", "Google", "Microsoft", "Apple", "Amazon", "Anthropic",
})
# Characters that cannot appear in a 2-4 char Chinese person name.
# Grammatical particles, pronouns, and common function words
# that indicate a CJK sequence is a text fragment, not a name.
_NON_NAME_CHARS = frozenset(
    # Grammatical particles (never in names)
    '的了着过把被让所'
    # Pronouns (never in names)
    '你我他她它'
    # Question/demonstrative characters (never in given names)
    '什这那哪怎么'
    # Common function words (effectively never in 2-4 char name spans)
    '很是'  # 很 (very), 是 (to be)
    '不都'  # 不 (not), 都 (all)
    '还在'  # 还 (still), 在 (at)
    '会更'  # 会 (can), 更 (more)
    '要'    # 要 (want)
)

# Common 2-4 char Chinese phrases that are NOT person names.
_NON_NAME_STOP_WORDS = frozenset({
    "今天", "昨天", "明天", "早上", "晚上", "下午", "上午", "中午",
    "最近", "现在", "目前", "以前", "以后", "之前", "之后",
    "但是", "因此", "所以", "因为", "如果", "虽然", "然而",
    "可以", "应该", "可能", "需要", "必须", "不要", "不用",
    "没有", "有些", "所有", "这些", "那些", "什么", "怎么",
    "为什么", "哪里", "多少", "几个", "很多", "很少",
    "工作", "学习", "生活", "时间", "问题", "结果",
    "开始", "结束", "继续", "进行", "通过", "使用",
    "接口", "服务", "系统", "数据", "配置", "环境",
    "感觉", "觉得", "认为", "知道", "发现", "明白",
    "喜欢", "讨厌", "推荐", "建议", "告诉",
    "开心", "快乐", "高兴", "舒服", "不错", "努力",
    "认真", "简单", "复杂", "正常", "特别", "非常",
    "比较", "相当", "突然", "然后", "总是", "经常",
    "其实", "当然", "确实", "完全", "基本", "大约",
    "看到", "听到", "做到", "想到", "成为", "认为",
    "需要", "想要", "可以", "能够", "应该", "必须",
    "进入", "退出", "打开", "关闭", "开始", "完成",
    "好像", "似乎", "仿佛", "真是", "就是", "但是",
    "还是", "或者", "并且", "而且", "不仅", "除了",
    "包括", "关于", "对于", "按照", "根据", "通过",
    "时候", "地方", "东西", "事情", "情况", "状态",
    "那种", "这种", "每种", "整个", "全部", "部分",
    "之间", "之上", "之下", "之内", "之外", "前后",
    "回家", "出门", "上班", "下班", "吃饭", "睡觉",
    "日料", "火锅", "烧烤", "炸鸡", "奶茶", "咖啡",
    "寿司", "海鲜", "甜点", "外卖", "探店",
    "欢日", "很好", "好吃", "好看", "好多", "很久",
    "摄影", "拍照", "音乐", "电影", "运动", "跑步",
    "旅游", "逛街", "看书", "健身", "画画",
    "一起", "一直", "一边", "一定", "一样", "一般",
    "另外", "立即", "马上", "刚才", "已经",
    "正在", "将要", "准备", "打算", "计划", "决定",
    "终于", "最后", "最终", "主要", "重要", "严重",
    "方面", "对方", "大家", "各位", "本人", "本身",
    "愿意", "希望", "期望",
    "可能", "也许", "大概", "好像", "似乎", "仿佛",
    "来自", "从事", "负责", "担任", "成为", "作为",
    "关于", "对于", "在于", "至于", "出自", "由于", "于是",
    "而且", "并且",
    "公司", "部门", "项目", "代码", "方案", "需求",
    "会议", "邮件", "文档", "报告", "计划", "进度",
    "版本", "发布", "上线", "测试", "部署", "配置",
})


class TrainPersonResolver:
    """Extract and resolve person references from evidence.

    Extracts 2-4 CJK sequences, filters by expanded stop words.
    For 3-4 char sequences that are not in stop words, checks 2-char
    substrings to avoid extracting phrase fragments as names.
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
        if _CJK_RUN.fullmatch(stripped):
            return "explicit_name"
        if _ENGLISH_NAME_PATTERN.fullmatch(stripped):
            return "explicit_name"
        return "unknown"

    def _resolve_against_db(self, raw_ref: str, owner_user_id: int) -> tuple[str, int, float, str]:
        """Query existing persons and aliases for resolution."""
        if self.conn is None or owner_user_id <= 0:
            return ("new_candidate", 0, 0.0, "")

        ref_lower = raw_ref.lower().strip()

        # Step 1: Check persons.display_name or nickname exact match
        cur = self.conn.execute(
            "SELECT id, display_name, nickname FROM persons WHERE owner_user_id = ? AND (LOWER(display_name) = ? OR LOWER(nickname) = ?)",
            (owner_user_id, ref_lower, ref_lower),
        )
        rows = cur.fetchall()
        if len(rows) == 1:
            return ("resolved", rows[0]["id"], 0.95, f"display_name: {rows[0]['display_name']}")

        # Step 2: Check person_aliases table
        cur = self.conn.execute(
            "SELECT pa.person_id, p.display_name FROM person_aliases pa JOIN persons p ON p.id = pa.person_id WHERE p.owner_user_id = ? AND LOWER(pa.alias) = ?",
            (owner_user_id, ref_lower),
        )
        alias_rows = cur.fetchall()
        if len(alias_rows) == 1:
            return ("resolved", alias_rows[0]["person_id"], 0.9, f"alias: {alias_rows[0]['display_name']}")
        if len(alias_rows) > 1:
            return ("ambiguous", 0, 0.0, "Multiple persons share this alias")
        if len(rows) > 1:
            return ("ambiguous", 0, 0.0, "Multiple persons match this name")

        return ("new_candidate", 0, 0.0, "")

    def extract_references(self, evidence: EvidenceSpan, owner_user_id: int = 0) -> list[PersonCandidate]:
        text = evidence.evidence_text
        result: list[PersonCandidate] = []
        seen: set[str] = set()

        # Chinese name extraction using CJK run prefix approach
        # For each continuous CJK run, try progressively shorter prefixes (4, 3, 2 chars)
        # For 3+ char names from a longer run, verify that adding the next character
        # doesn't create a stop-word substring (prevents truncation false positives)
        for run_match in _CJK_RUN.finditer(text):
            run = run_match.group(0)
            extracted = False
            for end in range(min(4, len(run)), 1, -1):
                name = run[:end]
                if name in seen or name in _NON_NAME_STOP_WORDS or name in _ORGANIZATIONS:
                    continue
                if any(c in _NON_NAME_CHARS for c in name):
                    continue
                # Reject if any 2-char substring is a known stop word
                if any(name[i:i+2] in _NON_NAME_STOP_WORDS for i in range(len(name) - 1)):
                    continue
                # For prefixes shorter than the full run, check that extending by 1 char
                # doesn't introduce a stop-word substring (prevents "小王喜" from "小王喜欢")
                if len(run) > len(name):
                    next_char = run[len(name)]
                    extended = name + next_char
                    if any(extended[i:i+2] in _NON_NAME_STOP_WORDS for i in range(len(extended) - 1)):
                        continue

                ctype = self._classify_reference(name)
                if ctype == "unknown" and name not in _NON_NAME_STOP_WORDS:
                    ctype = "explicit_name"

                if ctype in ("pronoun", "project_actor", "organization", "relation_only"):
                    continue

                rs, pid, conf, reason = self._resolve_against_db(name, owner_user_id)
                result.append(PersonCandidate(
                    raw_reference=name,
                    normalized_reference=name.lower().strip(),
                    candidate_type=ctype,
                    resolution_status=rs,
                    resolved_person_id=pid,
                    confidence=conf,
                    decision_reason=reason,
                ))
                seen.add(name)
                extracted = True
                break
            if extracted:
                continue

        # English names
        for m in _ENGLISH_NAME_PATTERN.finditer(text):
            name = m.group(0)
            if name in seen:
                continue
            ctype = self._classify_reference(name)
            if ctype == "explicit_name":
                rs, pid, conf, reason = self._resolve_against_db(name, owner_user_id)
            elif ctype in ("pronoun", "project_actor", "organization"):
                rs, pid, conf, reason = "skipped", 0, 0.0, ""
            else:
                rs, pid, conf, reason = "insufficient", 0, 0.0, ""
            result.append(PersonCandidate(
                raw_reference=name,
                normalized_reference=name.lower().strip(),
                candidate_type=ctype,
                resolution_status=rs,
                resolved_person_id=pid,
                confidence=conf,
                decision_reason=reason,
            ))
            seen.add(name)

        return result