"""Parsers for converting source files into evidence spans per spec section 8.4."""

from __future__ import annotations

import hashlib
import json
import re
from datetime import datetime
from pathlib import Path
from typing import Any

from .train_models import EvidenceSpan, TrainSource

_DATE_PATTERN = re.compile(r"(\d{4}-\d{2}-\d{2})")
_FRONTMATTER_DATE_PATTERN = re.compile(r"^date:\s*(\d{4}-\d{2}-\d{2})", re.MULTILINE)


def _detect_date_from_text(text: str) -> str:
    m = _FRONTMATTER_DATE_PATTERN.search(text)
    if m:
        return m.group(1)
    for line in text.splitlines()[:5]:
        m = _DATE_PATTERN.search(line)
        if m:
            return m.group(1)
    return ""


def _detect_date_from_source(source: TrainSource) -> str:
    if source.source_time:
        return source.source_time
    m = _DATE_PATTERN.search(source.source_uri)
    if m:
        return m.group(1)
    return ""


class MarkdownDiaryParser:
    """Parses markdown diary files into evidence spans.

    Date inference priority per spec 8.4:
    frontmatter > filename > title > source_time
    """

    def parse(self, source: TrainSource) -> list[EvidenceSpan]:
        path = Path(source.source_uri)
        if not path.exists():
            return []
        text = path.read_text(encoding="utf-8", errors="replace")
        if not text.strip():
            return []
        occurred_at = _detect_date_from_text(text) or _detect_date_from_source(source)
        observed_at = datetime.now().isoformat()
        evidence: list[EvidenceSpan] = []
        for line in text.splitlines():
            stripped = line.strip()
            if not stripped or stripped.startswith("---"):
                continue
            if stripped.startswith("date:") or stripped.startswith("title:"):
                continue
            evidence.append(EvidenceSpan(
                evidence_text=stripped,
                source_uri=source.source_uri,
                occurred_at=occurred_at,
                observed_at=observed_at,
                locator_json={"path": source.source_uri},
            ))
        return evidence


class PlainTextParser:
    """Parses plain text files into evidence spans."""

    def parse(self, source: TrainSource) -> list[EvidenceSpan]:
        path = Path(source.source_uri)
        if not path.exists():
            return []
        text = path.read_text(encoding="utf-8", errors="replace")
        if not text.strip():
            return []
        observed_at = datetime.now().isoformat()
        evidence: list[EvidenceSpan] = []
        for line in text.splitlines():
            stripped = line.strip()
            if not stripped:
                continue
            evidence.append(EvidenceSpan(
                evidence_text=stripped, source_uri=source.source_uri,
                observed_at=observed_at, locator_json={"path": source.source_uri},
            ))
        return evidence


class JsonRecordParser:
    """Parses JSON/JSONL files into evidence spans."""

    def parse(self, source: TrainSource) -> list[EvidenceSpan]:
        path = Path(source.source_uri)
        if not path.exists():
            return []
        try:
            data = json.loads(path.read_text(encoding="utf-8", errors="replace"))
        except (json.JSONDecodeError, ValueError):
            return []
        if not isinstance(data, list):
            data = [data]
        observed_at = datetime.now().isoformat()
        evidence: list[EvidenceSpan] = []
        for record in data:
            if not isinstance(record, dict):
                continue
            text = json.dumps(record, ensure_ascii=False)
            occurred_at = str(record.get("date", record.get("occurred_at", "")))
            evidence.append(EvidenceSpan(
                evidence_text=text, source_uri=source.source_uri,
                occurred_at=occurred_at, observed_at=observed_at,
                locator_json={"path": source.source_uri},
            ))
        return evidence


def get_parser(parser_type: str) -> Any:
    mapping: dict[str, Any] = {
        "markdown_diary": MarkdownDiaryParser(),
        "plain_text": PlainTextParser(),
        "json_record": JsonRecordParser(),
    }
    return mapping.get(parser_type)


def parse_source(source: TrainSource) -> list[EvidenceSpan]:
    parser = get_parser(source.parser_type)
    return [] if parser is None else parser.parse(source)


def parse_sources(sources: list[TrainSource]) -> list[EvidenceSpan]:
    result: list[EvidenceSpan] = []
    for source in sources:
        result.extend(parse_source(source))
    return result
