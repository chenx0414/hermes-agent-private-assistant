"""Semantic index repository for memory embeddings.

Per spec: Section 9 - Semantic Index Repository
"""

from __future__ import annotations

import json
import logging
from dataclasses import dataclass
from typing import Any, Protocol

from .embeddings import (
    EmbeddingConfig,
    EmbeddingProvider,
    EmbeddingResult,
    build_embedding_provider,
    compute_document_hash,
    cosine_similarity,
    deserialize_float32_l2,
    serialize_float32_l2,
)

logger = logging.getLogger(__name__)


# =============================================================================
# Semantic Document
# =============================================================================


@dataclass(frozen=True)
class SemanticDocument:
    """Embedding document for a memory.

    Per spec Section 8.1
    """

    owner_user_id: int
    stream_id: int
    version_id: int
    subject_person_id: int
    related_person_id: int | None
    category_code: str
    text: str
    document_hash: str
    sensitivity: str


# =============================================================================
# Document Builder
# =============================================================================


class DocumentBuilder:
    """Builds SemanticDocument from current memory rows.

    Per spec Section 8: Document must use current version's value_json.content,
    not stale stream.title.
    """

    def __init__(
        self,
        provider: str = "fake",
        model: str = "fake-model",
        dim: int | None = None,
        include_private: bool = False,
    ) -> None:
        self.provider = provider
        self.model = model
        self.dim = dim
        self.include_private = include_private

    def build_document_from_current_row(self, row: dict[str, Any]) -> SemanticDocument | None:
        """Build embedding document from a current_memory_versions row.

        Per spec Section 8.2: text sources are:
        - subject display_name, nickname, active aliases
        - related display_name, nickname, active aliases
        - category code and display name
        - value_json.content
        - value_json.tags
        - value_json.relation_type, value_json.status

        Per spec Section 8.2: forbidden sources are:
        - stream.title (stale)
        - stream.description (stale)

        Args:
            row: A row from current_memory_versions view

        Returns:
            SemanticDocument or None if the stream should be skipped (e.g., private)
        """
        # Check sensitivity
        sensitivity = row.get("sensitivity", "normal")
        if sensitivity == "private" and not self.include_private:
            return None

        # Parse value_json
        value_json = row.get("value_json", {})
        if isinstance(value_json, str):
            try:
                value_json = json.loads(value_json)
            except json.JSONDecodeError:
                value_json = {}

        # Extract content - may be a dict with en/zh keys or a plain string
        content_raw = value_json.get("content", "")
        if isinstance(content_raw, dict):
            # Extract and concatenate all text from bilingual content dict
            parts = []
            for lang in ("en", "zh"):
                val = content_raw.get(lang)
                if val and isinstance(val, str):
                    parts.append(val)
            content = " ".join(parts)
        else:
            content = str(content_raw) if content_raw else ""

        tags = value_json.get("tags", [])
        relation_type = value_json.get("relation_type", "")
        status = value_json.get("status", "")

        # Build text from subject info
        subject_parts = []
        if row.get("subject_display_name"):
            subject_parts.append(row["subject_display_name"])
        if row.get("subject_nickname"):
            subject_parts.append(row["subject_nickname"])
        if row.get("subject_aliases"):
            # Aliases are comma-separated
            for alias in row["subject_aliases"].split(","):
                alias = alias.strip()
                if alias:
                    subject_parts.append(alias)

        # Build text from related info
        related_parts = []
        if row.get("related_display_name"):
            related_parts.append(row["related_display_name"])
        if row.get("related_nickname"):
            related_parts.append(row["related_nickname"])
        if row.get("related_aliases"):
            for alias in row["related_aliases"].split(","):
                alias = alias.strip()
                if alias:
                    related_parts.append(alias)

        # Build category text
        category_parts = []
        if row.get("category_code"):
            category_parts.append(row["category_code"])
        if row.get("category_name"):
            category_parts.append(row["category_name"])

        # Combine all text parts
        text_parts = []

        if subject_parts:
            text_parts.append("subject: " + ", ".join(subject_parts))
        if related_parts:
            text_parts.append("related: " + ", ".join(related_parts))
        if category_parts:
            text_parts.append("category: " + ", ".join(category_parts))
        if content:
            text_parts.append("content: " + content)
        if tags:
            text_parts.append("tags: " + ", ".join(tags))
        if relation_type:
            text_parts.append("relation: " + relation_type)
        if status:
            text_parts.append("status: " + status)

        text = " ".join(text_parts)

        # Compute document hash
        document_hash = compute_document_hash(text, self.provider, self.model, self.dim)

        return SemanticDocument(
            owner_user_id=row["owner_user_id"],
            stream_id=row["stream_id"],
            version_id=row["version_id"],
            subject_person_id=row["subject_person_id"],
            related_person_id=row.get("related_person_id"),
            category_code=row.get("category_code", ""),
            text=text,
            document_hash=document_hash,
            sensitivity=sensitivity,
        )


# =============================================================================
# Semantic Index Repository
# =============================================================================


class MemoryEmbeddingIndexRepository:
    """Repository for memory embeddings.

    Per spec Section 9: Handles upsert/delete/search of memory embeddings.
    """

    def __init__(
        self,
        conn: Any,
        embedding_provider: EmbeddingProvider,
        config: EmbeddingConfig,
    ) -> None:
        self._conn = conn
        self._provider = embedding_provider
        self._config = config
        self._doc_builder = DocumentBuilder(
            provider=embedding_provider.name,
            model=embedding_provider.model,
            dim=config.dim,
            include_private=config.include_private,
        )

    def ensure_schema(self) -> bool:
        """Create memory_embeddings schema if needed.

        Per spec Section 9.1

        Returns:
            True if schema is available
        """
        # Check if the semantic migration has been run
        cursor = self._conn.execute(
            "SELECT name FROM sqlite_master WHERE type='table' AND name='memory_embeddings'"
        )
        if cursor.fetchone() is None:
            # Try to run the migration
            from pathlib import Path

            semantic_sql_path = Path(__file__).parent / "004_memory_embeddings.sql"
            if semantic_sql_path.exists():
                self._conn.executescript(semantic_sql_path.read_text())
                self._conn.commit()
                return True
            return False
        return True

    def is_available(self) -> bool:
        """True when semantic config is enabled and embedding_provider is available."""
        return self._config.enabled and self._provider.is_available()

    def upsert_current_stream(self, stream_id: int) -> bool:
        """Embed current version for one stream, if needed.

        Per spec Section 9.3

        Returns:
            True if successful, False otherwise
        """
        if not self.is_available():
            return False

        try:
            # Get current row for this stream
            # Note: person_aliases is joined differently - use GROUP_CONCAT for aliases
            cursor = self._conn.execute(
                """
                SELECT cmv.*, p.display_name as subject_display_name,
                       p.nickname as subject_nickname,
                       rp.display_name as related_display_name,
                       rp.nickname as related_nickname,
                       mc.code as category_code,
                       mc.name as category_name,
                       ms.sensitivity,
                       (SELECT GROUP_CONCAT(alias, ',') FROM person_aliases
                        WHERE person_id = cmv.subject_person_id AND is_active = 1
                        AND alias_type IN ('nickname', 'mention', 'manual')) as subject_aliases,
                       (SELECT GROUP_CONCAT(alias, ',') FROM person_aliases
                        WHERE person_id = cmv.related_person_id AND is_active = 1
                        AND alias_type IN ('nickname', 'mention', 'manual')) as related_aliases
                FROM current_memory_versions cmv
                JOIN persons p ON p.id = cmv.subject_person_id
                LEFT JOIN persons rp ON rp.id = cmv.related_person_id
                LEFT JOIN memory_categories mc ON mc.id = cmv.category_id
                LEFT JOIN memory_streams ms ON ms.id = cmv.stream_id
                WHERE cmv.stream_id = ?
                """,
                (stream_id,),
            )
            row = cursor.fetchone()

            if row is None:
                # Stream doesn't exist or has no current version - delete embeddings
                self.delete_stream(stream_id)
                return True

            # Convert row to dict
            row_dict = dict(row)

            # Handle deleted streams
            if row_dict.get("stream_status") == "deleted" or row_dict.get("operation") == "delete":
                self.delete_stream(stream_id)
                return True

            # Build document
            doc = self._doc_builder.build_document_from_current_row(row_dict)
            if doc is None:
                # Private stream, delete embeddings
                self.delete_stream(stream_id)
                return True

            # Check if embedding already exists and is fresh
            cursor = self._conn.execute(
                """
                SELECT id, document_hash, embedding, embedding_dim
                FROM memory_embeddings
                WHERE stream_id = ?
                  AND version_id = ?
                  AND embedding_provider = ?
                  AND embedding_model = ?
                  AND status = 'active'
                """,
                (stream_id, doc.version_id, self._provider.name, self._provider.model),
            )
            existing = cursor.fetchone()

            if existing and existing["document_hash"] == doc.document_hash:
                # Same document, skip embedding
                return True

            # Get embedding for the document
            embedding_results = self._provider.embed_texts([doc.text])
            if not embedding_results:
                # Provider failed
                self._set_error_status(stream_id, doc.version_id, "Provider returned no results")
                return False

            result = embedding_results[0]
            embedding_blob = serialize_float32_l2(result.vector)

            if existing:
                # Update existing
                self._conn.execute(
                    """
                    UPDATE memory_embeddings
                    SET embedding = ?,
                        embedding_dim = ?,
                        document_hash = ?,
                        status = 'active',
                        last_error = NULL,
                        updated_at = datetime('now')
                    WHERE id = ?
                    """,
                    (embedding_blob, result.dim, doc.document_hash, existing["id"]),
                )
            else:
                # Insert new
                self._conn.execute(
                    """
                    INSERT INTO memory_embeddings
                    (owner_user_id, stream_id, version_id, subject_person_id,
                     related_person_id, category_code, embedding_provider,
                     embedding_model, embedding_dim, embedding, document_hash,
                     document_kind, status)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'current_memory', 'active')
                    """,
                    (
                        doc.owner_user_id,
                        doc.stream_id,
                        doc.version_id,
                        doc.subject_person_id,
                        doc.related_person_id,
                        doc.category_code,
                        self._provider.name,
                        self._provider.model,
                        result.dim,
                        embedding_blob,
                        doc.document_hash,
                    ),
                )

            # Delete old version embeddings for this stream
            self._conn.execute(
                """
                DELETE FROM memory_embeddings
                WHERE stream_id = ?
                  AND version_id != ?
                  AND embedding_provider = ?
                  AND embedding_model = ?
                """,
                (stream_id, doc.version_id, self._provider.name, self._provider.model),
            )

            self._conn.commit()
            return True

        except Exception as e:
            logger.debug("Failed to upsert semantic embedding for stream %s: %s", stream_id, e)
            return False

    def delete_stream(self, stream_id: int) -> None:
        """Delete all embeddings for a stream.

        Per spec Section 9.3
        """
        try:
            self._conn.execute(
                """
                DELETE FROM memory_embeddings
                WHERE stream_id = ?
                  AND embedding_provider = ?
                  AND embedding_model = ?
                """,
                (stream_id, self._provider.name, self._provider.model),
            )
            self._conn.commit()
        except Exception as e:
            logger.debug("Failed to delete semantic embeddings for stream %s: %s", stream_id, e)

    def _set_error_status(self, stream_id: int, version_id: int, error: str) -> None:
        """Mark embedding as error status."""
        try:
            self._conn.execute(
                """
                UPDATE memory_embeddings
                SET status = 'error', last_error = ?
                WHERE stream_id = ? AND version_id = ?
                  AND embedding_provider = ? AND embedding_model = ?
                """,
                (error[:200], stream_id, version_id, self._provider.name, self._provider.model),
            )
            self._conn.commit()
        except Exception:
            pass

    def search(
        self,
        owner_user_id: int,
        query: str,
        *,
        subject_person_id: int | None = None,
        related_person_id: int | None = None,
        category_code: str | None = None,
        stream_id: int | None = None,
        limit: int = 50,
        min_similarity: float | None = None,
        timeout_seconds: float | None = None,
    ) -> list[dict[str, Any]]:
        """Search for current memory rows plus semantic_score.

        Per spec Section 9.4

        Returns:
            List of current_memory_versions rows with additional semantic_score
        """
        if not self.is_available():
            return []

        min_sim = min_similarity or self._config.min_similarity
        max_scan = self._config.max_scan

        try:
            # Get query embedding
            results = self._provider.embed_texts([query], timeout_seconds=timeout_seconds)
            if not results:
                return []

            query_vector = results[0].vector

            # Build SQL to get candidate embeddings
            # Must join current_memory_versions to ensure only current memories
            sql_parts = [
                """
                SELECT cmv.*, e.embedding, e.embedding_dim, e.document_hash,
                       e.subject_person_id, e.related_person_id, e.category_code
                FROM memory_embeddings e
                JOIN current_memory_versions cmv
                  ON cmv.stream_id = e.stream_id
                 AND cmv.version_id = e.version_id
                WHERE e.owner_user_id = ?
                  AND e.embedding_provider = ?
                  AND e.embedding_model = ?
                  AND e.status = 'active'
                  AND cmv.stream_status = 'active'
                """
            ]
            params: list[Any] = [owner_user_id, self._provider.name, self._provider.model]

            if subject_person_id is not None:
                sql_parts.append("AND e.subject_person_id = ?")
                params.append(subject_person_id)

            if related_person_id is not None:
                sql_parts.append("AND e.related_person_id = ?")
                params.append(related_person_id)

            if category_code is not None:
                sql_parts.append("AND e.category_code = ?")
                params.append(category_code)

            if stream_id is not None:
                sql_parts.append("AND e.stream_id = ?")
                params.append(stream_id)

            sql_parts.append("LIMIT ?")
            params.append(max_scan)

            cursor = self._conn.execute(" ".join(sql_parts), params)
            rows = cursor.fetchall()

            # Compute cosine similarity for each candidate
            scored_results = []
            for row in rows:
                embedding_blob = row["embedding"]
                embedding_vector = deserialize_float32_l2(embedding_blob)

                try:
                    sim = cosine_similarity(query_vector, embedding_vector)
                except ValueError:
                    # Dimension mismatch
                    continue

                if sim >= min_sim:
                    row_dict = dict(row)
                    # Remove embedding blob from result
                    del row_dict["embedding"]
                    row_dict["semantic_score"] = sim
                    scored_results.append((sim, row_dict))

            # Sort by similarity descending
            scored_results.sort(key=lambda x: x[0], reverse=True)

            # Return top results
            return [row for _, row in scored_results[:limit]]

        except Exception as e:
            logger.debug("Semantic search failed: %s", e)
            return []

    def find_missing_or_stale_current(
        self,
        owner_user_id: int | None = None,
        *,
        limit: int = 100,
    ) -> list[SemanticDocument]:
        """Find current memories without fresh embeddings.

        Per spec Section 9.2

        Returns:
            List of SemanticDocument for memories needing embedding
        """
        try:
            sql_parts = [
                """
                SELECT cmv.*, p.display_name as subject_display_name,
                       p.nickname as subject_nickname,
                       rp.display_name as related_display_name,
                       rp.nickname as related_nickname,
                       mc.code as category_code,
                       mc.name as category_name,
                       ms.sensitivity,
                       (SELECT GROUP_CONCAT(alias, ',') FROM person_aliases
                        WHERE person_id = cmv.subject_person_id AND is_active = 1
                        AND alias_type IN ('nickname', 'mention', 'manual')) as subject_aliases,
                       (SELECT GROUP_CONCAT(alias, ',') FROM person_aliases
                        WHERE person_id = cmv.related_person_id AND is_active = 1
                        AND alias_type IN ('nickname', 'mention', 'manual')) as related_aliases
                FROM current_memory_versions cmv
                JOIN persons p ON p.id = cmv.subject_person_id
                LEFT JOIN persons rp ON rp.id = cmv.related_person_id
                LEFT JOIN memory_categories mc ON mc.id = cmv.category_id
                LEFT JOIN memory_streams ms ON ms.id = cmv.stream_id
                WHERE cmv.stream_status = 'active'
                  AND NOT EXISTS (
                      SELECT 1 FROM memory_embeddings e
                      WHERE e.stream_id = cmv.stream_id
                        AND e.version_id = cmv.version_id
                        AND e.embedding_provider = ?
                        AND e.embedding_model = ?
                        AND e.status = 'active'
                  )
                """
            ]
            params: list[Any] = [self._provider.name, self._provider.model]

            if owner_user_id is not None:
                sql_parts.append("AND cmv.owner_user_id = ?")
                params.append(owner_user_id)

            sql_parts.append("LIMIT ?")
            params.append(limit)

            cursor = self._conn.execute(" ".join(sql_parts), params)
            rows = cursor.fetchall()

            docs = []
            for row in rows:
                row_dict = dict(row)
                doc = self._doc_builder.build_document_from_current_row(row_dict)
                if doc is not None:
                    docs.append(doc)

            return docs

        except Exception as e:
            logger.debug("Failed to find missing/stale embeddings: %s", e)
            return []

    def rebuild_all(self, owner_user_id: int | None = None) -> int:
        """Rebuild embeddings for current memories.

        Per spec Section 9.2

        Returns:
            Number of embeddings created
        """
        if not self.is_available():
            return 0

        count = 0
        for doc in self.find_missing_or_stale_current(owner_user_id, limit=1000):
            if self._embed_document(doc):
                count += 1

        return count

    def _embed_document(self, doc: SemanticDocument) -> bool:
        """Embed a single document.

        Returns:
            True if successful
        """
        try:
            results = self._provider.embed_texts([doc.text])
            if not results:
                return False

            result = results[0]
            embedding_blob = serialize_float32_l2(result.vector)

            self._conn.execute(
                """
                INSERT OR REPLACE INTO memory_embeddings
                (owner_user_id, stream_id, version_id, subject_person_id,
                 related_person_id, category_code, embedding_provider,
                 embedding_model, embedding_dim, embedding, document_hash,
                 document_kind, status)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'current_memory', 'active')
                """,
                (
                    doc.owner_user_id,
                    doc.stream_id,
                    doc.version_id,
                    doc.subject_person_id,
                    doc.related_person_id,
                    doc.category_code,
                    self._provider.name,
                    self._provider.model,
                    result.dim,
                    embedding_blob,
                    doc.document_hash,
                ),
            )
            self._conn.commit()
            return True

        except Exception as e:
            logger.debug("Failed to embed document: %s", e)
            return False

    def get_stats(self) -> dict[str, int]:
        """Get embedding statistics.

        Returns:
            Dict with embedding_count, stale_count, error_count
        """
        if not self.is_available():
            return {"embedding_count": 0, "stale_count": 0, "error_count": 0}

        try:
            cursor = self._conn.execute(
                """
                SELECT status, COUNT(*) as cnt
                FROM memory_embeddings
                WHERE embedding_provider = ? AND embedding_model = ?
                GROUP BY status
                """,
                (self._provider.name, self._provider.model),
            )
            rows = cursor.fetchall()

            stats = {"embedding_count": 0, "stale_count": 0, "error_count": 0}
            for row in rows:
                status = row["status"]
                cnt = row["cnt"]
                if status == "active":
                    stats["embedding_count"] = cnt
                elif status == "stale":
                    stats["stale_count"] = cnt
                elif status == "error":
                    stats["error_count"] = cnt

            return stats

        except Exception:
            return {"embedding_count": 0, "stale_count": 0, "error_count": 0}
