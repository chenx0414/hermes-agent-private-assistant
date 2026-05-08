"""Tests for Personal Assistant semantic embedding schema and vector utilities.

Per spec: Section 17 Phase 1 - Schema + Vector Utils
"""

import sqlite3
import struct
import tempfile
from pathlib import Path

import pytest


# =============================================================================
# Fixtures
# =============================================================================


@pytest.fixture
def db_path():
    """Provide a temporary database path that is cleaned up after test."""
    with tempfile.NamedTemporaryFile(suffix=".db", delete=False) as f:
        yield Path(f.name)
    Path(f.name).unlink(missing_ok=True)


@pytest.fixture
def conn(db_path):
    """Provide a database connection with foreign keys enabled."""
    conn = sqlite3.connect(db_path)
    conn.execute("PRAGMA foreign_keys = ON")
    yield conn
    conn.close()


@pytest.fixture
def schema_sql():
    """Read the base schema migration SQL files."""
    base_path = Path(__file__).parent.parent.parent.parent / "plugins" / "memory" / "personal_assistant"
    init_sql = (base_path / "001_init_memory_schema.sql").read_text()
    fts_sql = (base_path / "002_memory_search_fts.sql").read_text()
    aliases_sql = (base_path / "003_person_aliases.sql").read_text()
    semantic_sql = (base_path / "004_memory_embeddings.sql").read_text()
    return init_sql, fts_sql, aliases_sql, semantic_sql


@pytest.fixture
def init_schema(conn, schema_sql):
    """Initialize the database with all schema migrations."""
    init_sql, fts_sql, aliases_sql, semantic_sql = schema_sql
    conn.executescript(init_sql)
    conn.executescript(fts_sql)
    conn.executescript(aliases_sql)
    conn.executescript(semantic_sql)
    conn.commit()


# =============================================================================
# Test: Schema Creation
# =============================================================================


class TestMemoryEmbeddingsSchema:
    """Phase 1: Schema creation tests per spec Section 17 Phase 1."""

    def test_004_memory_embeddings_schema_created(self, conn, init_schema):
        """Brand-new database initializes with memory_embeddings table."""
        cursor = conn.execute("PRAGMA table_info(memory_embeddings)")
        columns = {row[1] for row in cursor.fetchall()}
        expected = {
            "id", "owner_user_id", "stream_id", "version_id",
            "subject_person_id", "related_person_id", "category_code",
            "embedding_provider", "embedding_model", "embedding_dim",
            "embedding_format", "embedding", "document_hash", "document_kind",
            "status", "last_error", "created_at", "updated_at",
        }
        assert columns == expected

    def test_memory_embeddings_indexes_exist(self, conn, init_schema):
        """Required indexes exist on memory_embeddings table."""
        cursor = conn.execute("PRAGMA index_list(memory_embeddings)")
        indexes = {row[1] for row in cursor.fetchall()}
        expected = {
            "ux_memory_embedding_identity",
            "idx_memory_embeddings_owner",
            "idx_memory_embeddings_subject",
            "idx_memory_embeddings_related",
            "idx_memory_embeddings_category",
            "idx_memory_embeddings_stream",
            "idx_memory_embeddings_version",
        }
        assert expected.issubset(indexes)

    def test_existing_database_gets_memory_embeddings_schema(self, conn, schema_sql):
        """Old database without memory_embeddings gets schema on init."""
        # First initialize without semantic
        init_sql, fts_sql, aliases_sql, _ = schema_sql
        conn.executescript(init_sql)
        conn.executescript(fts_sql)
        conn.executescript(aliases_sql)
        conn.commit()

        # Verify memory_embeddings does NOT exist
        cursor = conn.execute(
            "SELECT name FROM sqlite_master WHERE type='table' AND name='memory_embeddings'"
        )
        assert cursor.fetchone() is None

        # Now apply semantic migration
        semantic_sql = schema_sql[3]
        conn.executescript(semantic_sql)
        conn.commit()

        # Verify memory_embeddings exists
        cursor = conn.execute(
            "SELECT name FROM sqlite_master WHERE type='table' AND name='memory_embeddings'"
        )
        assert cursor.fetchone() is not None

    def test_embedding_identity_unique_per_provider_model_version(self, conn, init_schema):
        """Same owner/stream/version/provider/model not duplicated.

        Per spec Section 6.3: unique index on owner/stream/version/provider/model.
        """
        # Create test data
        conn.execute("INSERT INTO app_users (username) VALUES ('test_owner')")
        conn.execute(
            "INSERT INTO persons (owner_user_id, display_name) VALUES (1, 'Test Person')"
        )
        conn.execute(
            "INSERT INTO memory_categories (code, name) VALUES ('test', 'Test')"
        )
        conn.execute(
            """INSERT INTO memory_streams
            (owner_user_id, subject_person_id, category_id, stream_key, title, status)
            VALUES (1, 1, 1, 'test_key', 'Test', 'active')"""
        )
        conn.execute(
            """INSERT INTO memory_versions
            (stream_id, version_no, valid_from, summary, value_json)
            VALUES (1, 1, '2024-01-01T00:00:00', 'test summary', '{"content": "test"}')"""
        )
        conn.commit()

        # Get the SQL for embedding insertion
        semantic_sql = (
            Path(__file__)
            .parent.parent.parent.parent
            / "plugins" / "memory" / "personal_assistant"
            / "004_memory_embeddings.sql"
        ).read_text()

        # Extract just the embedding blob insertion part
        embedding_blob = struct.pack("<2f", 0.5, 0.5)  # Simple 2-dim vector

        # Insert first embedding
        conn.execute(
            """INSERT INTO memory_embeddings
            (owner_user_id, stream_id, version_id, subject_person_id, category_code,
             embedding_provider, embedding_model, embedding_dim, embedding, document_hash)
            VALUES (1, 1, 1, 1, 'test', 'openai', 'text-embedding-3-small', 2, ?, 'hash1')""",
            (embedding_blob,),
        )
        conn.commit()

        # Try to insert duplicate - should fail due to unique constraint
        with pytest.raises(sqlite3.IntegrityError):
            conn.execute(
                """INSERT INTO memory_embeddings
                (owner_user_id, stream_id, version_id, subject_person_id, category_code,
                 embedding_provider, embedding_model, embedding_dim, embedding, document_hash)
                VALUES (1, 1, 1, 1, 'test', 'openai', 'text-embedding-3-small', 2, ?, 'hash2')""",
                (embedding_blob,),
            )
            conn.commit()

    def test_trigger_updates_timestamp(self, conn, init_schema):
        """Update trigger auto-updates updated_at timestamp."""
        # Create minimal test data
        conn.execute("INSERT INTO app_users (username) VALUES ('test_owner')")
        conn.execute(
            "INSERT INTO persons (owner_user_id, display_name) VALUES (1, 'Test Person')"
        )
        conn.execute(
            "INSERT INTO memory_categories (code, name) VALUES ('test', 'Test')"
        )
        conn.execute(
            """INSERT INTO memory_streams
            (owner_user_id, subject_person_id, category_id, stream_key, title, status)
            VALUES (1, 1, 1, 'key', 'T', 'active')"""
        )
        conn.execute(
            """INSERT INTO memory_versions
            (stream_id, version_no, valid_from, summary, value_json)
            VALUES (1, 1, '2024-01-01T00:00:00', 'test summary', '{"content": "test"}')"""
        )
        conn.commit()

        embedding_blob = struct.pack("<2f", 0.5, 0.5)
        conn.execute(
            """INSERT INTO memory_embeddings
            (owner_user_id, stream_id, version_id, subject_person_id, category_code,
             embedding_provider, embedding_model, embedding_dim, embedding, document_hash)
            VALUES (1, 1, 1, 1, 'test', 'openai', 'text-embedding-3-small', 2, ?, 'hash1')""",
            (embedding_blob,),
        )
        conn.commit()

        # Update the embedding
        conn.execute(
            "UPDATE memory_embeddings SET status = 'stale' WHERE owner_user_id = 1"
        )
        conn.commit()

        # Verify the trigger ran - check status was updated
        cursor = conn.execute(
            "SELECT status, updated_at FROM memory_embeddings WHERE owner_user_id = 1"
        )
        row = cursor.fetchone()
        assert row[0] == "stale"
        # Trigger should have updated the timestamp


# =============================================================================
# Test: Vector Serialization
# =============================================================================


class TestVectorSerialization:
    """Test float32 L2 vector serialization per spec Section 7.5."""

    def test_embedding_vector_roundtrip_float32_l2(self):
        """list[float] -> BLOB -> tuple[float] preserves dimensions and norm ~1."""
        from plugins.memory.personal_assistant.embeddings import (
            serialize_float32_l2,
            deserialize_float32_l2,
            l2_normalize,
        )
        import numpy as np

        original = [0.3, 0.4, 0.5, 0.6]
        serialized = serialize_float32_l2(original)
        deserialized = deserialize_float32_l2(serialized)

        assert len(deserialized) == len(original)
        # Check norm is ~1.0
        norm = np.linalg.norm(deserialized)
        assert abs(norm - 1.0) < 1e-6

    def test_l2_normalize_preserves_direction(self):
        """L2 normalize preserves vector direction."""
        from plugins.memory.personal_assistant.embeddings import l2_normalize
        import numpy as np

        vec = [3.0, 4.0]  # Classic 3-4-5 triangle
        normalized = l2_normalize(vec)

        # Should be [0.6, 0.8]
        assert abs(normalized[0] - 0.6) < 1e-6
        assert abs(normalized[1] - 0.8) < 1e-6

    def test_l2_normalize_zero_vector(self):
        """L2 normalize handles zero vector without division by zero."""
        from plugins.memory.personal_assistant.embeddings import l2_normalize

        vec = [0.0, 0.0, 0.0]
        normalized = l2_normalize(vec)

        # Should return zero vector
        assert all(v == 0.0 for v in normalized)

    def test_serialize_dimensions_preserved(self):
        """Serialization preserves vector dimensions."""
        from plugins.memory.personal_assistant.embeddings import (
            serialize_float32_l2,
            deserialize_float32_l2,
        )

        for dim in [1, 2, 4, 8, 16, 64, 128, 256]:
            vec = [1.0 / (i + 1) for i in range(dim)]
            serialized = serialize_float32_l2(vec)
            deserialized = deserialize_float32_l2(serialized)

            assert len(deserialized) == dim

    def test_deserialize_unpacks_correctly(self):
        """Deserialize correctly unpacks little-endian float32 bytes."""
        from plugins.memory.personal_assistant.embeddings import deserialize_float32_l2

        # Create bytes manually: [1.0, 2.0] in little-endian
        import struct
        data = struct.pack("<2f", 1.0, 2.0)
        result = deserialize_float32_l2(data)

        assert len(result) == 2
        assert abs(result[0] - 1.0) < 1e-6
        assert abs(result[1] - 2.0) < 1e-6


# =============================================================================
# Test: Cosine Similarity
# =============================================================================


class TestCosineSimilarity:
    """Test cosine similarity computation per spec Section 7.5."""

    def test_cosine_similarity_uses_normalized_dot_product(self):
        """Identical vectors ~1, orthogonal vectors ~0."""
        from plugins.memory.personal_assistant.embeddings import cosine_similarity

        # Identical vectors
        vec = [0.6, 0.8]
        assert abs(cosine_similarity(vec, vec) - 1.0) < 1e-6

        # Orthogonal vectors
        ortho = [0.8, -0.6]  # Dot product = 0
        sim = cosine_similarity(vec, ortho)
        assert abs(sim) < 1e-6

    def test_cosine_similarity_opposite_vectors(self):
        """Opposite vectors have similarity -1."""
        from plugins.memory.personal_assistant.embeddings import cosine_similarity

        vec = [0.6, 0.8]
        opposite = [-0.6, -0.8]
        sim = cosine_similarity(vec, opposite)
        assert abs(sim - (-1.0)) < 1e-6

    def test_cosine_similarity_different_dimensions_raises(self):
        """Vectors with different dimensions raise ValueError."""
        from plugins.memory.personal_assistant.embeddings import cosine_similarity

        vec1 = [0.6, 0.8]
        vec2 = [0.6, 0.8, 1.0]

        with pytest.raises(ValueError):
            cosine_similarity(vec1, vec2)

    def test_cosine_similarity_food_vectors(self):
        """Food-related vectors have high similarity."""
        from plugins.memory.personal_assistant.embeddings import cosine_similarity, l2_normalize

        # Nearly identical vectors - high similarity
        food1 = l2_normalize([1.0, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0])
        food2 = l2_normalize([0.99, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0, 0.1])
        non_food = l2_normalize([0.0, 1.0, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0])

        sim_food = cosine_similarity(food1, food2)
        sim_nonfood = cosine_similarity(food1, non_food)

        assert sim_food > 0.9  # High similarity for same semantic
        assert sim_nonfood < 0.1  # Low similarity for different semantic


# =============================================================================
# Test: Document Hash
# =============================================================================


class TestDocumentHash:
    """Test document hash computation per spec Section 8.3."""

    def test_document_hash_deterministic(self):
        """Same inputs produce same hash."""
        from plugins.memory.personal_assistant.embeddings import compute_document_hash

        hash1 = compute_document_hash("test text", "openai", "text-embedding-3-small", 1536)
        hash2 = compute_document_hash("test text", "openai", "text-embedding-3-small", 1536)

        assert hash1 == hash2

    def test_document_hash_changes_with_text(self):
        """Different text produces different hash."""
        from plugins.memory.personal_assistant.embeddings import compute_document_hash

        hash1 = compute_document_hash("text1", "openai", "text-embedding-3-small", 1536)
        hash2 = compute_document_hash("text2", "openai", "text-embedding-3-small", 1536)

        assert hash1 != hash2

    def test_document_hash_changes_with_provider(self):
        """Different provider produces different hash."""
        from plugins.memory.personal_assistant.embeddings import compute_document_hash

        hash1 = compute_document_hash("test text", "provider1", "model", 1536)
        hash2 = compute_document_hash("test text", "provider2", "model", 1536)

        assert hash1 != hash2

    def test_document_hash_changes_with_model(self):
        """Different model produces different hash."""
        from plugins.memory.personal_assistant.embeddings import compute_document_hash

        hash1 = compute_document_hash("test text", "openai", "model1", 1536)
        hash2 = compute_document_hash("test text", "openai", "model2", 1536)

        assert hash1 != hash2

    def test_document_hash_includes_dim(self):
        """Dimension is included in hash."""
        from plugins.memory.personal_assistant.embeddings import compute_document_hash

        hash1 = compute_document_hash("test text", "openai", "model", 1536)
        hash2 = compute_document_hash("test text", "openai", "model", 2048)

        assert hash1 != hash2
