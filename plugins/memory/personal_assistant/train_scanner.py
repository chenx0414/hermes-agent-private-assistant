"""TrainScanner - path scanning and file filtering for batch memory training."""

from __future__ import annotations

from pathlib import Path
from typing import Sequence

from .train_models import DEFAULT_EXCLUDE_PATTERNS, TrainSource


class TrainScanner:

    @staticmethod
    def _get_parser_type(path: Path) -> str:
        ext = path.suffix.lower()
        if ext == ".md":
            return "markdown_diary"
        elif ext == ".txt":
            return "plain_text"
        elif ext in (".json", ".jsonl"):
            return "json_record"
        elif ext in (".yaml", ".yml"):
            return "yaml"
        return "unknown"

    @staticmethod
    def _is_excluded(path: Path, extra_exclude: Sequence[str] = ()) -> bool:
        path_parts = path.parts  # tuple of segments, e.g. (".github", "workflows", "ci.yml")
        for pattern in list(DEFAULT_EXCLUDE_PATTERNS) + list(extra_exclude):
            if pattern.startswith("*."):
                if path.suffix.lower() == pattern[1:]:
                    return True
            elif "/" in pattern:
                # Multi-segment pattern like ".git/objects": all parts must appear consecutively
                pat_parts = tuple(pattern.split("/"))
                pat_len = len(pat_parts)
                for i in range(len(path_parts) - pat_len + 1):
                    if path_parts[i:i + pat_len] == pat_parts:
                        return True
            else:
                # Single-segment directory/file name: match any path segment exactly
                if pattern in path_parts:
                    return True
        return False

    @staticmethod
    def _matches_include(path: Path, include_patterns: Sequence[str]) -> bool:
        if not include_patterns:
            return True
        for pattern in include_patterns:
            if pattern.startswith("*."):
                if path.suffix.lower() == pattern[1:]:
                    return True
            elif pattern in str(path):
                return True
        return False

    @staticmethod
    def scan(
        path: str,
        include_patterns: Sequence[str] = (),
        extra_exclude: Sequence[str] = (),
        max_files: int = 0,
    ) -> list[TrainSource]:
        p = Path(path).expanduser().resolve()
        if not p.exists():
            return []

        files: list[Path] = [p] if p.is_file() else sorted(f for f in p.rglob("*") if f.is_file())

        result: list[TrainSource] = []
        count = 0
        for f in files:
            if TrainScanner._is_excluded(f, extra_exclude):
                continue
            if not TrainScanner._matches_include(f, include_patterns):
                continue
            result.append(TrainSource(
                source_uri=str(f), source_kind="file",
                parser_type=TrainScanner._get_parser_type(f),
            ))
            count += 1
            if max_files > 0 and count >= max_files:
                break
        return result
