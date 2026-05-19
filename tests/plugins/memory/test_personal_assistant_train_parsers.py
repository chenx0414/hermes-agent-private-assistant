"""Tests for train_parsers.py - source parsing and evidence extraction."""

from __future__ import annotations

import tempfile
from pathlib import Path

import pytest

from plugins.memory.personal_assistant.train_parsers import (
    JsonRecordParser,
    MarkdownDiaryParser,
    PlainTextParser,
    get_parser,
    parse_source,
    parse_sources,
)


@pytest.fixture
def diary_dir():
    with tempfile.TemporaryDirectory() as tmpdir:
        base = Path(tmpdir)
        (base / "2025-08-01.md").write_text("---\ndate: 2025-08-01\n---\n我最近喜欢日料。\n")
        (base / "entry.md").write_text("# 2026-01-10\n我不太吃日料了，更喜欢火锅。\n")
        (base / "note.md").write_text("今天心情不错。")
        (base / "thoughts.txt").write_text("Thought for the day: be kind.")
        (base / "data.json").write_text('''[
    {"date": "2026-01-15", "content": "Had a great meeting"},
    {"date": "2026-01-16", "content": "Finished the report"}
]''')
        yield base


class TestMarkdownDiaryParser:
    def test_parse_frontmatter_date(self, diary_dir):
        from plugins.memory.personal_assistant.train_models import TrainSource
        parser = MarkdownDiaryParser()
        source = TrainSource(source_uri=str(diary_dir / "2025-08-01.md"), source_kind="file", parser_type="markdown_diary")
        evidence = parser.parse(source)
        assert any("日料" in e.evidence_text for e in evidence)
        assert any(e.occurred_at == "2025-08-01" for e in evidence)

    def test_parse_filename_date_fallback(self, diary_dir):
        from plugins.memory.personal_assistant.train_models import TrainSource
        parser = MarkdownDiaryParser()
        source = TrainSource(source_uri=str(diary_dir / "2025-08-01.md"), source_kind="file", parser_type="markdown_diary",
                             source_time="2025-08-01")
        evidence = parser.parse(source)
        dates = [e.occurred_at for e in evidence]
        assert any(d == "2025-08-01" for d in dates)

    def test_parse_title_date(self, diary_dir):
        from plugins.memory.personal_assistant.train_models import TrainSource
        parser = MarkdownDiaryParser()
        source = TrainSource(source_uri=str(diary_dir / "entry.md"), source_kind="file", parser_type="markdown_diary")
        evidence = parser.parse(source)
        assert any("火锅" in e.evidence_text for e in evidence)

    def test_parse_empty_diary(self, diary_dir):
        from plugins.memory.personal_assistant.train_models import TrainSource
        parser = MarkdownDiaryParser()
        empty_path = diary_dir / "empty.md"
        empty_path.write_text("")
        source = TrainSource(source_uri=str(empty_path), source_kind="file", parser_type="markdown_diary")
        assert parser.parse(source) == []


class TestPlainTextParser:
    def test_parse_text(self, diary_dir):
        from plugins.memory.personal_assistant.train_models import TrainSource
        parser = PlainTextParser()
        source = TrainSource(source_uri=str(diary_dir / "thoughts.txt"), source_kind="file", parser_type="plain_text")
        evidence = parser.parse(source)
        assert len(evidence) >= 1

    def test_parse_empty_text(self, diary_dir):
        from plugins.memory.personal_assistant.train_models import TrainSource
        parser = PlainTextParser()
        empty_path = diary_dir / "empty.txt"
        empty_path.write_text("")
        source = TrainSource(source_uri=str(empty_path), source_kind="file", parser_type="plain_text")
        assert parser.parse(source) == []


class TestJsonRecordParser:
    def test_parse_json_array(self, diary_dir):
        from plugins.memory.personal_assistant.train_models import TrainSource
        parser = JsonRecordParser()
        source = TrainSource(source_uri=str(diary_dir / "data.json"), source_kind="file", parser_type="json_record")
        evidence = parser.parse(source)
        assert len(evidence) >= 2

    def test_parse_single_object(self, diary_dir):
        from plugins.memory.personal_assistant.train_models import TrainSource
        parser = JsonRecordParser()
        p = diary_dir / "single.json"
        p.write_text('{"date": "2026-02-01", "content": "Single entry"}')
        source = TrainSource(source_uri=str(p), source_kind="file", parser_type="json_record")
        evidence = parser.parse(source)
        assert len(evidence) >= 1

    def test_parse_invalid_json(self, diary_dir):
        from plugins.memory.personal_assistant.train_models import TrainSource
        parser = JsonRecordParser()
        p = diary_dir / "bad.json"
        p.write_text("{invalid json}")
        source = TrainSource(source_uri=str(p), source_kind="file", parser_type="json_record")
        assert parser.parse(source) == []


class TestParserDispatch:
    def test_get_parser_markdown(self):
        assert isinstance(get_parser("markdown_diary"), MarkdownDiaryParser)

    def test_get_parser_plain_text(self):
        assert isinstance(get_parser("plain_text"), PlainTextParser)

    def test_get_parser_json(self):
        assert isinstance(get_parser("json_record"), JsonRecordParser)

    def test_get_parser_unknown(self):
        assert get_parser("unknown_type") is None

    def test_parse_source(self, diary_dir):
        from plugins.memory.personal_assistant.train_models import TrainSource
        source = TrainSource(source_uri=str(diary_dir / "2025-08-01.md"), source_kind="file", parser_type="markdown_diary")
        assert len(parse_source(source)) >= 1

    def test_parse_sources_multiple(self, diary_dir):
        from plugins.memory.personal_assistant.train_models import TrainSource
        sources = [
            TrainSource(source_uri=str(diary_dir / "2025-08-01.md"), source_kind="file", parser_type="markdown_diary"),
            TrainSource(source_uri=str(diary_dir / "thoughts.txt"), source_kind="file", parser_type="plain_text"),
        ]
        assert len(parse_sources(sources)) >= 2
