"""Tests for train_scanner.py - path scanning and file filtering."""

from __future__ import annotations

import tempfile
from pathlib import Path

import pytest

from plugins.memory.personal_assistant.train_models import DEFAULT_EXCLUDE_PATTERNS


@pytest.fixture
def scan_dir():
    with tempfile.TemporaryDirectory() as tmpdir:
        base = Path(tmpdir)
        diary = base / "diary"
        diary.mkdir()
        (diary / "2025-01-01.md").write_text("# 2025-01-01\n今天很开心")
        (diary / "2025-01-02.md").write_text("# 2025-01-02\n今天学习了Python")
        (diary / "note.txt").write_text("Plain text note")
        (diary / "data.json").write_text('{"date": "2025-01-03", "content": "JSON entry"}')
        (diary / "image.png").write_text("fake png")
        (diary / "data.db").write_text("fake db")
        (diary / ".env").write_text("SECRET=value")
        # Excluded dirs
        (base / "node_modules").mkdir()
        (base / "node_modules" / "dep.js").write_text("ignored")
        (base / "__pycache__").mkdir()
        (base / "__pycache__" / "cache.pyc").write_text("ignored")
        (base / ".git").mkdir()
        (base / ".git" / "objects").mkdir()
        (base / "venv").mkdir()
        yield base


class TestTrainScanner:
    def test_scan_diary_files(self, scan_dir):
        from plugins.memory.personal_assistant.train_scanner import TrainScanner
        sources = TrainScanner.scan(str(scan_dir / "diary"))
        uris = [s.source_uri for s in sources]
        assert any("2025-01-01.md" in u for u in uris)
        assert any("2025-01-02.md" in u for u in uris)
        assert any("data.json" in u for u in uris)

    def test_exclude_default_patterns(self, scan_dir):
        from plugins.memory.personal_assistant.train_scanner import TrainScanner
        sources = TrainScanner.scan(str(scan_dir))
        uris = [s.source_uri for s in sources]
        assert not any("node_modules" in u for u in uris)
        assert not any("venv" in u for u in uris)
        assert not any(".git/objects" in u for u in uris)

    def test_exclude_image_and_db(self, scan_dir):
        from plugins.memory.personal_assistant.train_scanner import TrainScanner
        sources = TrainScanner.scan(str(scan_dir))
        uris = [s.source_uri for s in sources]
        assert not any("image.png" in u for u in uris)
        assert not any("data.db" in u for u in uris)

    def test_include_only_md(self, scan_dir):
        from plugins.memory.personal_assistant.train_scanner import TrainScanner
        sources = TrainScanner.scan(str(scan_dir / "diary"), include_patterns=["*.md"])
        assert all(s.source_uri.endswith(".md") for s in sources)
        assert len(sources) >= 2

    def test_max_files_limit(self, scan_dir):
        from plugins.memory.personal_assistant.train_scanner import TrainScanner
        sources = TrainScanner.scan(str(scan_dir / "diary"), max_files=2)
        assert len(sources) == 2

    def test_nonexistent_path(self):
        from plugins.memory.personal_assistant.train_scanner import TrainScanner
        assert TrainScanner.scan("/nonexistent/path") == []

    def test_scan_single_file(self, scan_dir):
        from plugins.memory.personal_assistant.train_scanner import TrainScanner
        sources = TrainScanner.scan(str(scan_dir / "diary" / "2025-01-01.md"))
        assert len(sources) == 1

    def test_source_type_auto_detect(self, scan_dir):
        from plugins.memory.personal_assistant.train_scanner import TrainScanner
        sources = TrainScanner.scan(str(scan_dir / "diary"))
        by_type: dict[str, list[str]] = {}
        for s in sources:
            by_type.setdefault(s.parser_type, []).append(s.source_uri)
        assert any("2025-01-01.md" in u for u in by_type.get("markdown_diary", []))
        assert any("note.txt" in u for u in by_type.get("plain_text", []))
        assert any("data.json" in u for u in by_type.get("json_record", []))
