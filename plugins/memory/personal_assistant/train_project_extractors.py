"""Project extractors for Train batch memory training.

Per spec section 10: extracts project conventions, tool habits,
environment configs, decisions, and troubleshooting notes from
project files and git evidence.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Any

from .train_models import EvidenceSpan, MemoryCandidate


# Patterns for project convention extraction
_CONVENTION_PATTERNS = (
    re.compile(
        r"(always|must|should|never|do\s+not|don't|always\s+use|use)\s+"
        r"(.+)",
        re.IGNORECASE,
    ),
    re.compile(
        r"(必须|应该|不要|禁止|建议|推荐|使用|采用)\s*(.+)",
    ),
    re.compile(
        r".*(必须|应该|不要|禁止)\s+(.+)",
    ),
    re.compile(
        r"(before\s+commit|commit\s*前|提交\s*前|提交前|"
        r"run\s+before|running\s+tests?|测试\s*前)\s*[:：]?\s*(.+)",
        re.IGNORECASE,
    ),
    re.compile(
        r"(约定|规则|规范|convention|rule|standard)\s*[:：]\s*(.+)",
        re.IGNORECASE,
    ),
)

_ENV_PATTERNS = (
    re.compile(r"(HERMES_HOME|HERMES_DATA|HOME|PATH)\s*[=:]\s*([^\s;,]+)", re.IGNORECASE),
    re.compile(r"(database\s+path|db\s+path|memory\s+path)\s*[:：]\s*(~?/[^\s,;]+)", re.IGNORECASE),
    re.compile(r"(plugins?\/personal_assistant|profile\.db)\s*[:：]\s*(~?/[^\s,;]+)", re.IGNORECASE),
)

_TOOL_HABIT_PATTERNS = (
    re.compile(r"use\s+([\w\/\.]+)\s+(before|instead\s+of|over|rather\s+than)\s+([\w\/\.]+)", re.IGNORECASE),
    re.compile(r"prefer\s+([\w\/\.]+)\s+(over|instead\s+of|rather\s+than)\s+([\w\/\.]+)", re.IGNORECASE),
    re.compile(r"(rg|ripgrep)\s+(before|instead\s+of|over)\s+(grep|find)", re.IGNORECASE),
    re.compile(r"(pytest|scripts?\/[^\s]+)\s+(for|before|after)\s+(test|commit)", re.IGNORECASE),
)

_DECISION_PATTERNS = (
    re.compile(r"we\s+chose\s+(.+?)\s+(before|over|instead\s+of)\s+(.+)", re.IGNORECASE),
    re.compile(r"we\s+decided\s+(to\s+)?(.+?)\s+(instead|because|since)", re.IGNORECASE),
    re.compile(r"先(.+?)再(.+)", re.IGNORECASE),
    re.compile(r"选择(.+?)作为(.+)", re.IGNORECASE),
    re.compile(r"决定(.+?)用(.+)", re.IGNORECASE),
)

_TROUBLESHOOT_PATTERNS = (
    re.compile(
        r"if\s+(.+?)\s+fails?\s+(because|due\s+to|on|try|run|do)\s+(.+?)(?:\.|$)",
        re.IGNORECASE,
    ),
    re.compile(
        r"如果(.+?)\s+(失败|报错|出错|不存在|缺失)\s*[,，]?\s*(就|请|可以|应该|尝试)?\s*(.+?)(?:\.|$)",
    ),
    re.compile(
        r"when\s+(.+?)\s+(fails?|errors?|missing|not\s+found)\s*[,，]?\s*(try|run|do|use)\s+(.+?)(?:\.|$)",
        re.IGNORECASE,
    ),
)

_CONVENTION_FILES = (
    "AGENTS.md",
    "CONTRIBUTING.md",
    "DEVELOP.md",
    "README.md",
    "docs/conventions.md",
    ".github/CODEOWNERS",
)

_RISK_KEYWORDS = (
    "test",
    "try",
    "experiment",
    "wip",
    "todo",
    "fixme",
    "debug",
    "temp",
    "temporary",
    "实验",
    "尝试",
    "临时",
)

_PROJECT_KEY_PATTERNS = (
    re.compile(r'"name"\s*:\s*"([^"]+)"'),
    re.compile(r"name\s*=\s*['\"]([^'\"]+)['\"]"),
    re.compile(r"^#\s+([\w-]+)\s*$", re.MULTILINE),
)


@dataclass
class ProjectExtractorConfig:
    project_key: str = ""
    project_name: str = ""
    default_subject_kind: str = "project"
    skip_risk_keywords: bool = True
    confidence_base: float = 0.75


class ProjectConventionExtractor:
    def __init__(self, config: ProjectExtractorConfig | None = None):
        self.config = config or ProjectExtractorConfig()

    def extract(self, evidence: EvidenceSpan) -> list[MemoryCandidate]:
        candidates = []
        text = evidence.evidence_text
        is_convention_file = any(f in evidence.source_uri for f in _CONVENTION_FILES)

        for pattern in _CONVENTION_PATTERNS:
            for match in pattern.finditer(text):
                content = match.group(2) if match.lastindex >= 2 else match.group(1)
                if not content or len(content) < 3:
                    continue
                content = content.strip().rstrip(".")
                if self._is_risky_content(content):
                    continue
                candidates.append(MemoryCandidate(
                    category_code="project_convention",
                    content_json={"zh": content, "source": evidence.source_uri},
                    write_action="needs_review",
                    evidence_text=content[:200],
                    source_uri=evidence.source_uri,
                    subject_kind=self.config.default_subject_kind,
                    subject_key=self.config.project_key or "unknown_project",
                    occurred_at=evidence.occurred_at,
                    confidence=self._compute_confidence(content, is_convention_file),
                    temporal_status="current_candidate",
                ))
        return candidates

    def _is_risky_content(self, content: str) -> bool:
        if not self.config.skip_risk_keywords:
            return False
        lower = content.lower()
        # Only skip if the content IS a risk keyword, not just contains it
        # e.g. "test" alone is risky but "run tests.sh" is not
        return content.lower().strip() in _RISK_KEYWORDS or any(
            kw == lower.strip() for kw in _RISK_KEYWORDS
        )

    def _compute_confidence(self, content: str, is_convention_file: bool) -> float:
        confidence = self.config.confidence_base
        if is_convention_file:
            confidence += 0.15
        if any(w in content.lower() for w in ("always", "must", "必须", "应该")):
            confidence += 0.1
        return min(confidence, 0.95)


class ToolHabitExtractor:
    def __init__(self, config: ProjectExtractorConfig | None = None):
        self.config = config or ProjectExtractorConfig()

    def extract(self, evidence: EvidenceSpan) -> list[MemoryCandidate]:
        candidates = []
        for pattern in _TOOL_HABIT_PATTERNS:
            for match in pattern.finditer(evidence.evidence_text):
                groups = [g for g in match.groups() if g]
                if len(groups) < 2:
                    continue
                content = f"{groups[0]} {groups[1]} {groups[2]}".strip()
                if len(content) < 5:
                    continue
                candidates.append(MemoryCandidate(
                    category_code="tool_habit",
                    content_json={"zh": content, "source": evidence.source_uri},
                    write_action="needs_review",
                    evidence_text=content[:200],
                    source_uri=evidence.source_uri,
                    subject_kind=self.config.default_subject_kind,
                    subject_key=self.config.project_key or "unknown_project",
                    occurred_at=evidence.occurred_at,
                    confidence=self.config.confidence_base,
                    temporal_status="current_candidate",
                ))
        return candidates


class EnvironmentConfigExtractor:
    def __init__(self, config: ProjectExtractorConfig | None = None):
        self.config = config or ProjectExtractorConfig()

    def extract(self, evidence: EvidenceSpan) -> list[MemoryCandidate]:
        candidates = []
        for pattern in _ENV_PATTERNS:
            for match in pattern.finditer(evidence.evidence_text):
                key = match.group(1) if match.lastindex >= 1 else ""
                value = match.group(2) if match.lastindex >= 2 else match.group(0)
                if not key or not value:
                    continue
                if self._is_secret(key, value):
                    continue
                content = f"{key} = {value}"
                candidates.append(MemoryCandidate(
                    category_code="environment_config",
                    content_json={"zh": content, "source": evidence.source_uri},
                    write_action="needs_review",
                    evidence_text=content[:200],
                    source_uri=evidence.source_uri,
                    subject_kind=self.config.default_subject_kind,
                    subject_key=self.config.project_key or "unknown_project",
                    occurred_at=evidence.occurred_at,
                    confidence=0.8,
                    temporal_status="current_candidate",
                ))
        return candidates

    def _is_secret(self, key: str, value: str) -> bool:
        secret_keys = (
            "api_key", "apikey", "token", "secret", "password",
            "passwd", "auth", "credential", "private", "key",
        )
        key_lower = key.lower()
        if any(sk in key_lower for sk in secret_keys):
            return True
        if len(value) > 20 and re.match(r"^[\w-]+$", value):
            return True
        return False


class GitDecisionExtractor:
    def __init__(self, config: ProjectExtractorConfig | None = None):
        self.config = config or ProjectExtractorConfig()

    def extract(self, evidence: EvidenceSpan) -> list[MemoryCandidate]:
        candidates = []
        for pattern in _DECISION_PATTERNS:
            for match in pattern.finditer(evidence.evidence_text):
                if match.lastindex and match.lastindex >= 2:
                    content = f"{match.group(1)} vs {match.group(2)}"
                elif match.lastindex:
                    content = match.group(1)
                else:
                    content = match.group(0)
                content = content.strip()
                if len(content) < 5:
                    continue
                candidates.append(MemoryCandidate(
                    category_code="decision",
                    content_json={"zh": content, "source": evidence.source_uri},
                    write_action="needs_review",
                    evidence_text=content[:200],
                    source_uri=evidence.source_uri,
                    subject_kind=self.config.default_subject_kind,
                    subject_key=self.config.project_key or "unknown_project",
                    occurred_at=evidence.occurred_at,
                    confidence=self.config.confidence_base - 0.05,
                    temporal_status="historical_candidate",
                ))
        return candidates


class TroubleshootingExtractor:
    def __init__(self, config: ProjectExtractorConfig | None = None):
        self.config = config or ProjectExtractorConfig()

    def extract(self, evidence: EvidenceSpan) -> list[MemoryCandidate]:
        candidates = []
        for pattern in _TROUBLESHOOT_PATTERNS:
            for match in pattern.finditer(evidence.evidence_text):
                groups = [g for g in match.groups() if g]
                if len(groups) < 2:
                    continue
                content = f"{groups[0]} -> {groups[-1]}"
                if len(content) < 10:
                    continue
                candidates.append(MemoryCandidate(
                    category_code="troubleshooting",
                    content_json={"zh": content, "source": evidence.source_uri},
                    write_action="needs_review",
                    evidence_text=content[:200],
                    source_uri=evidence.source_uri,
                    subject_kind=self.config.default_subject_kind,
                    subject_key=self.config.project_key or "unknown_project",
                    occurred_at=evidence.occurred_at,
                    confidence=self.config.confidence_base,
                    temporal_status="current_candidate",
                ))
        return candidates


def infer_project_key(repo_path: str, cli_key: str = "") -> str:
    if cli_key:
        return cli_key
    if not repo_path:
        return "unknown_project"
    from pathlib import Path
    import re as _re
    p = Path(repo_path)
    name = p.name
    if name:
        return name
    for candidate in (p / "pyproject.toml", p / "package.json", p / "Cargo.toml"):
        if candidate.exists():
            content = candidate.read_text()
            for pat in _PROJECT_KEY_PATTERNS:
                m = pat.search(content)
                if m:
                    return m.group(1)
    return "unknown_project"
