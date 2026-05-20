"""Content-addressable memory deduplication (Claude-Mem inspired).

Provides SHA256 content hashing for O(1) exact dedup before running
the more expensive Jaccard similarity check.
"""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass
from typing import Any


@dataclass(frozen=True)
class ContentHash:
    """SHA256 content hash for a memory version."""

    hash: str
    algorithm: str = "sha256"


def compute_content_hash(
    content_en: str,
    content_zh: str = "",
    category: str = "",
    person_id: str | None = None,
    subject_id: str | None = None,
) -> ContentHash:
    """Compute a deterministic SHA256 hash for memory content.

    The hash includes all content fields (case-folded and stripped)
    so that identical content across different writes produces the
    same hash. This enables O(1) exact dedup before the O(n*m)
    Jaccard similarity check.

    Args:
        content_en: English content
        content_zh: Chinese content (optional)
        category: Memory category code
        person_id: Associated person ID (optional)
        subject_id: Associated subject ID (optional)

    Returns:
        ContentHash with SHA256 hex digest
    """
    data = {
        "content_en": content_en.strip().lower(),
        "content_zh": content_zh.strip(),
        "category": category,
        "person_id": person_id or "",
        "subject_id": subject_id or "",
    }
    canonical = json.dumps(data, sort_keys=True, ensure_ascii=False)
    digest = hashlib.sha256(canonical.encode("utf-8")).hexdigest()
    return ContentHash(hash=digest, algorithm="sha256")


def check_hash_exists(conn: Any, content_hash: str) -> str | None:
    """Check if a content hash already exists in memory_versions.

    Args:
        conn: SQLite database connection
        content_hash: The SHA256 hex digest to look up

    Returns:
        The stream_id of an existing matching version, or None if not found.
    """
    if not content_hash:
        return None

    cursor = conn.execute(
        "SELECT stream_id FROM memory_versions "
        "WHERE content_hash = ? AND content_hash != '' "
        "ORDER BY created_at DESC LIMIT 1",
        (content_hash,),
    )
    row = cursor.fetchone()
    return row[0] if row else None
