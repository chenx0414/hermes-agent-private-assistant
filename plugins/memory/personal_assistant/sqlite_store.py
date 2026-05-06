"""SQLite-backed profile store with thread-safe access."""

from __future__ import annotations

import json
import logging
import sqlite3
import threading
from contextlib import contextmanager
from datetime import datetime
from pathlib import Path
from typing import TYPE_CHECKING, Any, Generator, Optional

if TYPE_CHECKING:
    from .profile import Fact, FactType, UserProfile

logger = logging.getLogger(__name__)

SCHEMA_VERSION = 2

_SCHEMA = """
CREATE TABLE IF NOT EXISTS profiles (
    user_id           TEXT PRIMARY KEY,
    locale_preference TEXT NOT NULL DEFAULT 'en',
    metadata          TEXT NOT NULL DEFAULT '{}',
    total_turns       INTEGER NOT NULL DEFAULT 0,
    last_updated      TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
    schema_version    INTEGER NOT NULL DEFAULT 2
);

CREATE TABLE IF NOT EXISTS facts (
    id            TEXT PRIMARY KEY,
    user_id       TEXT NOT NULL,
    category      TEXT NOT NULL DEFAULT 'general',
    content_en    TEXT NOT NULL DEFAULT '',
    content_zh    TEXT NOT NULL DEFAULT '',
    tags          TEXT NOT NULL DEFAULT '[]',
    trust_score   REAL NOT NULL DEFAULT 1.0,
    source_turn   INTEGER NOT NULL DEFAULT 0,
    metadata      TEXT NOT NULL DEFAULT '{}',
    is_active     INTEGER NOT NULL DEFAULT 1,
    created_at    TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
    updated_at    TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
    FOREIGN KEY (user_id) REFERENCES profiles(user_id) ON DELETE CASCADE
);

CREATE INDEX IF NOT EXISTS idx_facts_category ON facts(category);
CREATE INDEX IF NOT EXISTS idx_facts_trust ON facts(trust_score DESC);
CREATE INDEX IF NOT EXISTS idx_facts_updated ON facts(updated_at DESC);
CREATE INDEX IF NOT EXISTS idx_facts_is_active ON facts(is_active);
CREATE INDEX IF NOT EXISTS idx_facts_user_active ON facts(user_id, is_active);

CREATE VIRTUAL TABLE IF NOT EXISTS facts_fts USING fts5(
    content_en,
    content_zh,
    tags,
    content='facts',
    content_rowid='rowid'
);

CREATE TRIGGER IF NOT EXISTS facts_fts_insert AFTER INSERT ON facts BEGIN
    INSERT INTO facts_fts(rowid, content_en, content_zh, tags)
    VALUES (new.rowid, new.content_en, new.content_zh, new.tags);
END;

CREATE TRIGGER IF NOT EXISTS facts_fts_delete AFTER DELETE ON facts BEGIN
    INSERT INTO facts_fts(facts_fts, rowid, content_en, content_zh, tags)
    VALUES ('delete', old.rowid, old.content_en, old.content_zh, old.tags);
END;

CREATE TRIGGER IF NOT EXISTS facts_fts_update AFTER UPDATE ON facts BEGIN
    INSERT INTO facts_fts(facts_fts, rowid, content_en, content_zh, tags)
    VALUES ('delete', old.rowid, old.content_en, old.content_zh, old.tags);
    INSERT INTO facts_fts(rowid, content_en, content_zh, tags)
    VALUES (new.rowid, new.content_en, new.content_zh, new.tags);
END;

CREATE TABLE IF NOT EXISTS schema_migrations (
    version      INTEGER PRIMARY KEY,
    applied_at   TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
    description  TEXT NOT NULL
);
"""


class SQLiteStore:
    """Thread-safe SQLite storage for UserProfile.

    Uses WAL mode for better concurrency and RLock for thread safety.
    """

    def __init__(self, storage_path: Path) -> None:
        self._storage_path = Path(storage_path)
        self._storage_path.parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.RLock()
        self._conn: Optional[sqlite3.Connection] = None
        self._dirty = False
        self._init_connection()

    def _init_connection(self) -> None:
        """Initialize SQLite connection with WAL mode and proper settings."""
        with self._lock:
            self._conn = sqlite3.connect(
                str(self._storage_path),
                check_same_thread=False,
                timeout=10.0,
            )
            self._conn.row_factory = sqlite3.Row
            self._conn.execute("PRAGMA journal_mode=WAL")
            self._conn.execute("PRAGMA foreign_keys=ON")
            self._conn.execute("PRAGMA busy_timeout=10000")
            self._init_schema()

    def _init_schema(self) -> None:
        """Initialize database schema."""
        with self._lock:
            if self._conn is None:
                return
            self._conn.executescript(_SCHEMA)
            self._conn.commit()

    @contextmanager
    def _transaction(self) -> Generator[sqlite3.Connection, None, None]:
        """Context manager for database transactions."""
        with self._lock:
            if self._conn is None:
                raise RuntimeError("Connection not initialized")
            try:
                yield self._conn
                self._conn.commit()
            except Exception:
                self._conn.rollback()
                raise

    def load(self) -> "UserProfile":
        """Load profile from SQLite database.

        Returns:
            UserProfile instance, or empty profile if user_id not found.
        """
        with self._lock:
            if self._conn is None:
                return _empty_profile()

            from .profile import Fact, FactType, UserProfile

            row = self._conn.execute(
                "SELECT * FROM profiles WHERE user_id = ?",
                ("default",)
            ).fetchone()

            if row is None:
                return _empty_profile()

            fact_rows = self._conn.execute(
                """
                SELECT * FROM facts
                WHERE user_id = ?
                ORDER BY created_at ASC
                """,
                ("default",)
            ).fetchall()

            facts = [self._row_to_fact(fr) for fr in fact_rows]

            return UserProfile(
                user_id=row["user_id"],
                facts=facts,
                locale_preference=row["locale_preference"],
                metadata=json.loads(row["metadata"]) if row["metadata"] else {},
                total_turns=row["total_turns"],
                last_updated=datetime.fromisoformat(row["last_updated"]),
                _version=row["schema_version"],
            )

    def save(self, profile: "UserProfile") -> None:
        """Save profile to SQLite database atomically."""
        with self._transaction() as conn:
            conn.execute(
                """
                INSERT INTO profiles (user_id, locale_preference, metadata, total_turns, last_updated, schema_version)
                VALUES (?, ?, ?, ?, ?, ?)
                ON CONFLICT(user_id) DO UPDATE SET
                    locale_preference = excluded.locale_preference,
                    metadata = excluded.metadata,
                    total_turns = excluded.total_turns,
                    last_updated = excluded.last_updated,
                    schema_version = excluded.schema_version
                """,
                (
                    profile.user_id,
                    profile.locale_preference,
                    json.dumps(profile.metadata, ensure_ascii=False),
                    profile.total_turns,
                    datetime.now().isoformat(),
                    SCHEMA_VERSION,
                ),
            )

            active_ids = [f.id for f in profile.facts if f.is_active]
            if active_ids:
                placeholders = ",".join("?" * len(active_ids))
                conn.execute(
                    f"DELETE FROM facts WHERE user_id = ? AND id NOT IN ({placeholders})",
                    [profile.user_id, *active_ids],
                )
            else:
                conn.execute("DELETE FROM facts WHERE user_id = ?", (profile.user_id,))

            for fact in profile.facts:
                self._upsert_fact(conn, profile.user_id, fact)

            self._dirty = False
            logger.debug("Profile saved to SQLite: user_id=%s, facts=%d",
                        profile.user_id, len(profile.facts))

    def _upsert_fact(self, conn: sqlite3.Connection, user_id: str, fact: "Fact") -> None:
        """Upsert a single fact."""
        conn.execute(
            """
            INSERT INTO facts (id, user_id, category, content_en, content_zh, tags,
                             trust_score, source_turn, metadata, is_active, created_at, updated_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(id) DO UPDATE SET
                category = excluded.category,
                content_en = excluded.content_en,
                content_zh = excluded.content_zh,
                tags = excluded.tags,
                trust_score = excluded.trust_score,
                source_turn = excluded.source_turn,
                metadata = excluded.metadata,
                is_active = excluded.is_active,
                updated_at = excluded.updated_at
            """,
            (
                fact.id,
                user_id,
                fact.category.value,
                fact.content.get("en", ""),
                fact.content.get("zh", ""),
                json.dumps(fact.tags, ensure_ascii=False),
                fact.trust_score,
                fact.source_turn,
                json.dumps(fact.metadata, ensure_ascii=False),
                1 if fact.is_active else 0,
                fact.created_at.isoformat(),
                fact.updated_at.isoformat(),
            ),
        )

    def _row_to_fact(self, row: sqlite3.Row) -> "Fact":
        """Convert database row to Fact object."""
        from .profile import Fact, FactType

        content = {}
        if row["content_en"]:
            content["en"] = row["content_en"]
        if row["content_zh"]:
            content["zh"] = row["content_zh"]

        return Fact(
            id=row["id"],
            category=FactType(row["category"]),
            content=content,
            tags=json.loads(row["tags"]) if row["tags"] else [],
            trust_score=row["trust_score"],
            source_turn=row["source_turn"],
            created_at=datetime.fromisoformat(row["created_at"]),
            updated_at=datetime.fromisoformat(row["updated_at"]),
            metadata=json.loads(row["metadata"]) if row["metadata"] else {},
            is_active=bool(row["is_active"]),
        )

    def is_dirty(self) -> bool:
        return self._dirty

    def mark_dirty(self) -> None:
        self._dirty = True

    def get_stats(self, user_id: str = "default") -> dict[str, Any]:
        """Get statistics about stored facts."""
        with self._lock:
            if self._conn is None:
                return {"total": 0, "active": 0, "by_category": {}, "avg_trust": 0.0}

            total = self._conn.execute(
                "SELECT COUNT(*) FROM facts WHERE user_id = ?",
                (user_id,)
            ).fetchone()[0]

            active = self._conn.execute(
                "SELECT COUNT(*) FROM facts WHERE user_id = ? AND is_active = 1",
                (user_id,)
            ).fetchone()[0]

            by_category: dict[str, int] = {}
            for row in self._conn.execute(
                """
                SELECT category, COUNT(*) as cnt FROM facts
                WHERE user_id = ? AND is_active = 1
                GROUP BY category
                """,
                (user_id,),
            ).fetchall():
                by_category[row["category"]] = row["cnt"]

            avg_trust_row = self._conn.execute(
                "SELECT AVG(trust_score) FROM facts WHERE user_id = ? AND is_active = 1",
                (user_id,),
            ).fetchone()[0]
            avg_trust = float(avg_trust_row) if avg_trust_row else 0.0

            return {
                "total": total,
                "active": active,
                "by_category": by_category,
                "avg_trust": avg_trust,
            }

    def close(self) -> None:
        """Close the database connection."""
        with self._lock:
            if self._conn:
                self._conn.close()
                self._conn = None

    def __enter__(self) -> "SQLiteStore":
        return self

    def __exit__(self, *_: Any) -> None:
        self.close()


def _empty_profile() -> "UserProfile":
    """Create an empty UserProfile."""
    from .profile import UserProfile
    return UserProfile()
