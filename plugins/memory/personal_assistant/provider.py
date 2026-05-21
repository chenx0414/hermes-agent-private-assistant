"""PersonalAssistantProvider - MemoryProvider implementation with bilingual support."""

from __future__ import annotations

import json
import logging
import threading
from dataclasses import asdict, is_dataclass
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any, Optional

from agent.memory_provider import MemoryProvider
from .i18n import (
    DEFAULT_LOCALE,
    build_system_prompt,
    get_tool_description,
    resolve,
    auto_detect_locale,
)
from .learning import extract_facts_from_text, extract_facts_with_llm, is_duplicate_content, infer_category_from_keywords
from .learning_general import extract_general_facts
from .profile import Fact, FactType, UserProfile
from .repositories import (
    AppUserRepository,
    PersonRepository,
    MemoryCategoryRepository,
    MemoryStreamRepository,
    MemoryVersionRepository,
)
from .identity_resolver import IdentityResolver
from .category_mapper import fact_type_to_category_code, category_code_to_fact_type, normalize_category
from .subject_resolver import MemorySubjectResolver
from .general_taxonomy import GENERAL_CATEGORY_CODES, CATEGORY_TO_SUBJECT_TYPE
from .personas import get_builtin_profile, list_builtin_persona_keys, merge_profile
from .persona_repository import PersonaRepository
from .persona_context import PersonaContextBuilder

logger = logging.getLogger(__name__)

# Stable default owner username for cross-session identity resolution
# Per spec: Cross-Session Identity Resolution Spec
# Must NOT use session_id, conversation_id, thread_id, etc.
DEFAULT_OWNER_USERNAME = "owner"


def _diagnostic_dataclass_to_dict(value: Any) -> dict[str, Any] | None:
    """Safely serialize a dataclass for diagnostic output."""
    if value is None:
        return None
    if is_dataclass(value):
        return asdict(value)
    if isinstance(value, dict):
        return dict(value)
    return {"value": str(value)}


def _diagnostic_result_to_dict(result: Any) -> dict[str, Any]:
    """Serialize a MemorySearchResult without exposing raw internals."""
    return {
        "stream_id": getattr(result, "stream_id", None),
        "version_id": getattr(result, "version_id", None),
        "subject": getattr(result, "subject_display_name", None),
        "subject_kind": getattr(result, "subject_kind", None),
        "subject_key": getattr(result, "subject_key", None),
        "category_code": getattr(result, "category_code", None),
        "title": getattr(result, "title", ""),
        "summary": getattr(result, "summary", ""),
        "score": getattr(result, "score", 0),
        "match_reasons": list(getattr(result, "match_reasons", ()) or ()),
        "semantic_score": getattr(result, "semantic_score", None),
    }


class PersonalAssistantProvider(MemoryProvider):
    """Bilingual personal assistant memory provider.

    Features:
    - Stores facts about the user in Chinese and English
    - Auto-detects locale from environment
    - Provides proactive memory retrieval via prefetch
    - Offers tool-based CRUD operations
    """

    name = "personal_assistant"

    def __init__(self, storage_path: Optional[str] = None, _storage_path: Optional[str] = None):
        self._storage_path = storage_path or _storage_path
        self._conn: Optional[Any] = None  # SQLite connection for repositories
        self._user_repo: Optional[AppUserRepository] = None
        self._person_repo: Optional[PersonRepository] = None
        self._category_repo: Optional[MemoryCategoryRepository] = None
        self._stream_repo: Optional[MemoryStreamRepository] = None
        self._version_repo: Optional[MemoryVersionRepository] = None
        self._identity_resolver: Optional[IdentityResolver] = None
        self._alias_resolver: Any = None  # PersonAliasResolver
        self._lock = threading.RLock()
        self._initialized = False
        self._locale = DEFAULT_LOCALE
        self._turn_count = 0
        self._session_id: str = ""
        # FTS search index
        self._search_index: Any = None
        self._search_index_available: bool = False
        # Semantic embedding index
        self._semantic_index: Any = None
        self._semantic_index_available: bool = False
        # Dynamic memory injection
        self._injection_manager: Any = None
        # Persona system
        self._persona_repo: Optional[PersonaRepository] = None
        self._persona_context_builder: Optional[PersonaContextBuilder] = None
        self._persona_enabled: bool = True
        # LLM-powered extraction
        self._llm_extractor: Any = None
        # Conversation log (ground truth archive)
        self._conv_log_enabled: bool = False

    @property
    def name(self) -> str:
        return "personal_assistant"

    def get_profile(self) -> Optional[UserProfile]:
        """DEPRECATED: Returns None. Use repositories directly."""
        return None

    def is_available(self) -> bool:
        """Always available - no external dependencies."""
        return True

    def initialize(self, session_id: str, **kwargs) -> None:
        """Initialize the provider with repositories."""
        with self._lock:
            if self._initialized:
                return

            hermes_home = Path(kwargs.get("hermes_home", Path.home() / ".hermes"))
            storage_dir = hermes_home / "plugins" / "personal_assistant"

            if self._storage_path:
                storage_path = Path(self._storage_path)
            else:
                storage_path = storage_dir / "profile.db"

            storage_dir.mkdir(parents=True, exist_ok=True)
            self._session_id = session_id

            # Initialize repositories
            self._init_repositories(storage_path)

            # Per spec: Cross-Session Identity Resolution
            # Initialize owner and primary person at startup to ensure they exist
            self._get_or_create_user("placeholder")  # Uses DEFAULT_OWNER_USERNAME internally
            self._get_or_create_primary_person("placeholder")  # Uses DEFAULT_OWNER_USERNAME internally

            # Auto-set default persona if none configured (spec section 15)
            if self._persona_enabled and self._persona_repo is not None:
                try:
                    owner_id = self._get_default_user_id()
                    default = self._persona_repo.get_default_persona(owner_id)
                    if default is None:
                        self._persona_repo.set_default_persona(owner_id, "life_manager")
                        logger.info("Auto-set default persona to life_manager")
                except Exception as e:
                    logger.debug("Could not set default persona: %s", e)

            # Locale: explicit kwarg > profile preference > auto-detect
            if "locale" in kwargs:
                self._locale = kwargs["locale"]
            else:
                self._locale = auto_detect_locale()

            # Initialize LLM extractor (non-fatal if unavailable)
            try:
                from .llm_client import create_llm_client
                from .llm_extractor import LLMExtractor
                llm_client = create_llm_client()
                if llm_client is not None:
                    self._llm_extractor = LLMExtractor(llm_client)
                    logger.info("LLM extractor initialized")
                else:
                    logger.debug("No LLM provider configured, using regex-only extraction")
            except Exception as e:
                logger.debug("LLM extractor not available: %s", e)
                self._llm_extractor = None

            self._initialized = True
            logger.info(
                "PersonalAssistantProvider initialized at %s (locale: %s)",
                storage_path,
                self._locale,
            )

    def _init_repositories(self, storage_path: Path) -> None:
        """Initialize database connection and repositories."""
        import sqlite3

        # Connect to database (create if not exists)
        self._conn = sqlite3.connect(str(storage_path), check_same_thread=False)
        self._conn.row_factory = sqlite3.Row

        # Run migrations to ensure schema exists
        self._run_migrations()

        # Initialize repositories
        self._user_repo = AppUserRepository(self._conn)
        self._person_repo = PersonRepository(self._conn)
        self._category_repo = MemoryCategoryRepository(self._conn)
        self._stream_repo = MemoryStreamRepository(self._conn)
        self._version_repo = MemoryVersionRepository(self._conn)

        # Initialize identity resolver
        self._identity_resolver = IdentityResolver(self._conn)

        # Initialize general subject resolver
        self._subject_resolver = MemorySubjectResolver(self._conn)

        # Initialize alias resolver
        from .alias_resolver import PersonAliasResolver
        self._alias_resolver = PersonAliasResolver(self._conn)

        # Initialize query resolver and retriever for structured retrieval
        from .query_resolver import MemoryQueryResolver
        from .retriever import MemoryRetriever
        self._query_resolver = MemoryQueryResolver(self._conn, self._alias_resolver)
        self._retriever = MemoryRetriever(self._conn)

        # Initialize FTS search index
        from .search_index import MemorySearchIndexRepository
        self._search_index = MemorySearchIndexRepository(self._conn)
        self._search_index_available = self._search_index.ensure_schema()
        if self._search_index_available:
            self._maybe_rebuild_search_index()

        # Initialize semantic embedding index
        self._init_semantic_index()

        # Initialize dynamic memory injection manager
        from .injection import MemoryInjectionManager, MemoryInjectionConfig
        self._injection_manager = MemoryInjectionManager(
            conn=self._conn,
            query_resolver=self._query_resolver,
            retriever=self._retriever,
            user_repo=self._user_repo,
            config=MemoryInjectionConfig(),
        )

        # Initialize persona system
        self._init_persona_system()

        # Initialize conversation log (ground truth archive)
        self._init_conversation_log()

        # Initialize opportunity system (degraded mode if fails per spec section 13.1)
        self._init_opportunity_system()

        # Initialize train system repositories
        self._init_train_repositories()

    def _init_opportunity_system(self) -> None:
        """Initialize opportunity engine, repository, and detectors.

        Per spec section 13.1: failure should not block provider initialization.
        """
        try:
            from .opportunity_repository import OpportunityRepository
            from .opportunities import OpportunityEngine, OpportunityFormatter
            from .capabilities import CapabilityRegistry
            from .opportunity_detectors import (
                CapabilityGapDetector,
                HabitAutomationDetector,
                ForgottenIntentDetector,
                ProgressCheckDetector,
            )

            # Initialize repository
            self._opportunity_repo = OpportunityRepository(self._conn)

            # Initialize capability registry
            self._capability_registry = CapabilityRegistry()

            # Initialize detectors
            detectors = [
                CapabilityGapDetector(),
                HabitAutomationDetector(),
                ForgottenIntentDetector(),
                ProgressCheckDetector(),
            ]

            # Initialize engine
            self._opportunity_engine = OpportunityEngine(
                detectors=detectors,
                repository=self._opportunity_repo,
                formatter=OpportunityFormatter(),
            )

            # Run opportunity schema migration
            self._ensure_opportunity_schema()

            # Initialize action system
            self._init_opportunity_action_system()

            logger.info("Opportunity system initialized")
        except Exception as e:
            logger.warning(f"Opportunity system initialization failed (degraded mode): {e}")
            self._opportunity_engine = None
            self._opportunity_repo = None
            self._capability_registry = None
            self._action_repo = None
            self._action_planner = None
            self._action_executor = None

    def _init_opportunity_action_system(self) -> None:
        """Initialize opportunity action system.

        Per spec section 6.1: initializes action repository, planner,
        adapter registry, and executor. Failure should not block
        provider initialization.
        """
        try:
            from .opportunity_action_repository import OpportunityActionRepository
            from .opportunity_action_planner import OpportunityActionPlanner
            from .opportunity_action_adapters import (
                HermesAutomationAdapter,
                OpportunityActionAdapterRegistry,
            )
            from .opportunity_action_executor import OpportunityActionExecutor

            # Ensure action schema exists
            self._ensure_opportunity_action_schema()

            # Initialize repository
            self._action_repo = OpportunityActionRepository(self._conn)

            # Initialize planner
            self._action_planner = OpportunityActionPlanner()

            # Build adapter registry (spec section 7.3)
            adapter_registry = OpportunityActionAdapterRegistry()

            # Register HermesAutomationAdapter when cron is available
            hermes_adapter = HermesAutomationAdapter()
            if hermes_adapter.is_available():
                adapter_registry.register(hermes_adapter)
                logger.info("HermesAutomationAdapter registered (cron available)")
            else:
                logger.info("HermesAutomationAdapter not registered (cron not available)")

            # Register adapter capabilities into capability registry (spec section 7.5)
            if self._capability_registry is not None:
                self._capability_registry.register_adapter_capabilities(
                    adapter_registry._adapters.values()
                )

            # Initialize executor with adapter registry
            self._action_executor = OpportunityActionExecutor(
                adapter_registry=adapter_registry,
            )

            logger.info("Opportunity action system initialized")
        except Exception as e:
            logger.warning(f"Opportunity action system initialization failed: {e}")
            self._action_repo = None
            self._action_planner = None
            self._action_executor = None

    def _init_train_repositories(self) -> None:
        """Initialize train system repositories."""
        from .train_repository import (
            TrainCandidateDecisionRepository,
            TrainEvidenceRepository,
            TrainGitCommitRepository,
            TrainImportRepository,
            TrainMemoryCandidateRepository,
            TrainPersonCandidateRepository,
            TrainRunRepository,
            TrainSourceRepository,
        )
        self._train_run_repo = TrainRunRepository(self._conn)
        self._train_source_repo = TrainSourceRepository(self._conn)
        self._train_evidence_repo = TrainEvidenceRepository(self._conn)
        self._train_person_candidate_repo = TrainPersonCandidateRepository(self._conn)
        self._train_memory_candidate_repo = TrainMemoryCandidateRepository(self._conn)
        self._train_import_repo = TrainImportRepository(self._conn)
        self._train_decision_repo = TrainCandidateDecisionRepository(self._conn)
        self._train_git_commit_repo = TrainGitCommitRepository(self._conn)

    def _init_persona_system(self) -> None:
        """Initialize persona system with schema and builtins.

        Per spec section 16.1: persona schema failure degrades gracefully.
        """
        try:
            self._persona_repo = PersonaRepository(self._conn)

            # Ensure schema exists
            schema_ok = self._persona_repo.ensure_schema()
            if not schema_ok:
                logger.warning("Persona schema init failed, persona disabled")
                self._persona_enabled = False
                return

            # Seed builtin personas (idempotent)
            seeded = self._persona_repo.seed_builtin_personas()
            if seeded > 0:
                logger.info("Seeded %d builtin personas", seeded)

            self._persona_context_builder = PersonaContextBuilder()
            self._persona_enabled = True
            logger.info("Persona system initialized")
        except Exception as e:
            logger.warning("Persona system init failed (degraded): %s", e)
            self._persona_repo = None
            self._persona_context_builder = None
            self._persona_enabled = False

    def _init_conversation_log(self) -> None:
        """Initialize conversation log schema (non-fatal)."""
        try:
            from pathlib import Path
            schema_path = Path(__file__).parent / "012_conversation_logs.sql"
            if schema_path.exists():
                with open(schema_path) as f:
                    self._conn.executescript(f.read())
                self._conn.commit()
                self._conv_log_enabled = True
                logger.debug("Conversation log schema initialized")
        except Exception as e:
            logger.debug("Conversation log schema init failed: %s", e)
            self._conv_log_enabled = False

    def _log_conversation_turn(
        self,
        role: str,
        content: str,
        *,
        turn_number: int = 0,
        tool_name: str | None = None,
        tool_call_id: str | None = None,
        metadata: dict | None = None,
    ) -> None:
        """Store a raw conversation message in the log."""
        if not self._conv_log_enabled:
            return
        try:
            import json
            self._conn.execute(
                """INSERT INTO conversation_logs
                   (session_id, turn_number, role, content, tool_name, tool_call_id, metadata_json)
                   VALUES (?, ?, ?, ?, ?, ?, ?)""",
                (
                    self._session_id,
                    turn_number,
                    role,
                    content[:8000] if content else "",
                    tool_name,
                    tool_call_id,
                    json.dumps(metadata or {}, ensure_ascii=False),
                ),
            )
            self._conn.commit()
        except Exception as e:
            logger.debug("Failed to log conversation turn: %s", e)

    def _get_recent_context(self, limit: int = 5) -> str:
        """Get recent conversation context for session-start injection.

        Returns formatted string of recent memories/summaries.
        """
        if not self._conv_log_enabled:
            return ""
        try:
            cursor = self._conn.execute(
                """SELECT role, content, created_at FROM conversation_logs
                   WHERE session_id = ?
                   ORDER BY turn_number DESC, id DESC
                   LIMIT ?""",
                (self._session_id, limit * 2),
            )
            rows = cursor.fetchall()
            if not rows:
                return ""

            parts = ["<recent-context>"]
            parts.append("Recent conversation highlights:")
            for row in reversed(rows):
                role = row["role"] or "unknown"
                content = (row["content"] or "")[:200]
                if content.strip():
                    parts.append(f"- [{role}] {content}")
            parts.append("</recent-context>")
            return "\n".join(parts)
        except Exception:
            return ""

    def _ensure_opportunity_action_schema(self) -> None:
        """Ensure memory_opportunity_actions table exists.

        Runs 008_memory_opportunity_actions.sql migration.
        """
        cursor = self._conn.execute(
            "SELECT name FROM sqlite_master WHERE type='table' AND name='memory_opportunity_actions'"
        )
        if cursor.fetchone() is None:
            schema_path = Path(__file__).parent / "008_memory_opportunity_actions.sql"
            if schema_path.exists():
                with open(schema_path) as f:
                    schema_sql = f.read()
                self._conn.executescript(schema_sql)
                self._conn.commit()

    def _ensure_opportunity_schema(self) -> None:
        """Ensure memory_opportunities table exists.

        Runs 007_memory_opportunities.sql migration.
        """
        cursor = self._conn.execute(
            "SELECT name FROM sqlite_master WHERE type='table' AND name='memory_opportunities'"
        )
        if cursor.fetchone() is None:
            schema_path = Path(__file__).parent / "007_memory_opportunities.sql"
            if schema_path.exists():
                with open(schema_path) as f:
                    schema_sql = f.read()
                self._conn.executescript(schema_sql)
                self._conn.commit()

    def _run_migrations(self) -> None:
        """Run schema migrations if needed.

        For existing databases, also ensures the unique constraint on app_users.username
        exists (added in later migrations).
        """
        # Check if memory_streams table exists
        cursor = self._conn.execute(
            "SELECT name FROM sqlite_master WHERE type='table' AND name='memory_streams'"
        )
        if cursor.fetchone() is None:
            # Need to run migration - read and execute schema
            schema_path = Path(__file__).parent / "001_init_memory_schema.sql"
            if schema_path.exists():
                with open(schema_path) as f:
                    schema_sql = f.read()
                self._conn.executescript(schema_sql)
                self._conn.commit()
        else:
            # Existing database - ensure unique index on app_users.username exists
            # This handles databases created before the UNIQUE constraint was added
            self._ensure_owner_username_unique()

        # Ensure FTS search index schema if available
        self._ensure_search_index_schema()

        # Ensure person_aliases table exists (added in 003_person_aliases.sql)
        self._ensure_person_aliases_schema()

        # Ensure general memory subjects schema (added in 005_general_memory_subjects.sql)
        self._ensure_general_memory_subjects_schema()

        # Ensure train batch memory tables (added in 010_memory_train.sql)
        self._ensure_train_schema()

    def _ensure_train_schema(self) -> None:
        """Ensure train batch memory system tables exist (010_memory_train.sql + 011_memory_train_review.sql)."""
        cursor = self._conn.execute(
            "SELECT name FROM sqlite_master WHERE type='table' AND name='memory_train_runs'"
        )
        if cursor.fetchone() is None:
            for sql_file in ("010_memory_train.sql", "011_memory_train_review.sql"):
                schema_path = Path(__file__).parent / sql_file
                if schema_path.exists():
                    with open(schema_path) as f:
                        self._conn.executescript(f.read())
            self._conn.commit()
        else:
            # 010 already applied; ensure 011 tables exist
            for sql_file in ("011_memory_train_review.sql",):
                schema_path = Path(__file__).parent / sql_file
                if schema_path.exists():
                    with open(schema_path) as f:
                        self._conn.executescript(f.read())
                    self._conn.commit()

        # Add audit columns for candidate review tracking (idempotent)
        for col_def in (
            "ALTER TABLE memory_train_memory_candidates ADD COLUMN edited_content_json TEXT",
            "ALTER TABLE memory_train_memory_candidates ADD COLUMN edited_category_code TEXT",
            "ALTER TABLE memory_train_memory_candidates ADD COLUMN reviewed_at TEXT",
            "ALTER TABLE memory_train_memory_candidates ADD COLUMN reviewed_by TEXT",
        ):
            try:
                self._conn.execute(col_def)
            except Exception:
                pass  # Column may already exist
        self._conn.commit()

    def _ensure_general_memory_subjects_schema(self) -> None:
        """Ensure memory_subjects, memory_subject_aliases tables and new memory_streams columns exist.

        This migration adds:
        - memory_subjects table for non-person subjects
        - memory_subject_aliases table for subject aliases
        - subject_kind column on memory_streams (defaults to 'person')
        - memory_subject_id column on memory_streams (nullable FK)
        - context_json column on memory_streams
        - new indexes for general subject queries
        """
        # Ensure memory_subjects table exists
        cursor = self._conn.execute(
            "SELECT name FROM sqlite_master WHERE type='table' AND name='memory_subjects'"
        )
        subjects_table_existed = cursor.fetchone() is not None

        if not subjects_table_existed:
            schema_path = Path(__file__).parent / "005_general_memory_subjects.sql"
            if schema_path.exists():
                with open(schema_path) as f:
                    schema_sql = f.read()
                self._conn.executescript(schema_sql)
                self._conn.commit()

        # Always ensure memory_streams columns exist (works for both fresh install and existing)
        self._ensure_memory_streams_general_columns()

        # Ensure memory_subject_aliases table exists
        cursor = self._conn.execute(
            "SELECT name FROM sqlite_master WHERE type='table' AND name='memory_subject_aliases'"
        )
        if cursor.fetchone() is None:
            schema_path = Path(__file__).parent / "005_general_memory_subjects.sql"
            if schema_path.exists():
                with open(schema_path) as f:
                    schema_sql = f.read()
                self._conn.executescript(schema_sql)
                self._conn.commit()

        # Ensure new indexes exist
        self._ensure_general_memory_indexes()

        # Update current_memory_versions view to include new columns
        self._ensure_general_memory_view_columns()

    def _ensure_memory_streams_general_columns(self) -> None:
        """Ensure memory_streams has new columns for general subjects.

        Adds subject_kind, memory_subject_id, context_json columns if they don't exist.
        """
        # Get existing columns
        cursor = self._conn.execute("PRAGMA table_info(memory_streams)")
        existing_columns = {row[1] for row in cursor.fetchall()}

        # Add subject_kind if not exists
        if "subject_kind" not in existing_columns:
            self._conn.execute(
                "ALTER TABLE memory_streams ADD COLUMN subject_kind TEXT NOT NULL DEFAULT 'person'"
            )

        # Add memory_subject_id if not exists
        if "memory_subject_id" not in existing_columns:
            self._conn.execute(
                "ALTER TABLE memory_streams ADD COLUMN memory_subject_id INTEGER"
            )

        # Add context_json if not exists
        if "context_json" not in existing_columns:
            self._conn.execute(
                "ALTER TABLE memory_streams ADD COLUMN context_json TEXT NOT NULL DEFAULT '{}'"
            )

        self._conn.commit()

    def _ensure_general_memory_indexes(self) -> None:
        """Ensure indexes for general subject queries exist."""
        # Get existing indexes
        cursor = self._conn.execute(
            "SELECT name FROM sqlite_master WHERE type='index' AND tbl_name='memory_streams'"
        )
        existing_indexes = {row[0] for row in cursor.fetchall()}

        # Create indexes if they don't exist
        if not any("subject_kind" in idx for idx in existing_indexes):
            self._conn.execute(
                "CREATE INDEX IF NOT EXISTS idx_memory_streams_subject_kind "
                "ON memory_streams(owner_user_id, subject_kind, status)"
            )

        if not any("memory_subject" in idx for idx in existing_indexes):
            self._conn.execute(
                "CREATE INDEX IF NOT EXISTS idx_memory_streams_memory_subject "
                "ON memory_streams(owner_user_id, memory_subject_id, status)"
            )

        self._conn.commit()

    def _ensure_general_memory_view_columns(self) -> None:
        """Update current_memory_versions view to include memory_subject_id and subject_kind.

        SQLite doesn't support ALTER VIEW, so we drop and recreate with new columns.
        This is safe to run multiple times.
        """
        # Check if view needs updating (doesn't have both new columns)
        cursor = self._conn.execute("PRAGMA table_info(current_memory_versions)")
        existing_columns = {row[1] for row in cursor.fetchall()}

        if "memory_subject_id" not in existing_columns or "subject_key" not in existing_columns:
            # Drop and recreate view with new columns
            self._conn.execute("DROP VIEW IF EXISTS current_memory_versions")
            self._conn.execute("""
                CREATE VIEW IF NOT EXISTS current_memory_versions AS
                SELECT
                    s.id AS stream_id,
                    s.owner_user_id,
                    s.subject_person_id,
                    s.related_person_id,
                    s.category_id,
                    s.stream_key,
                    s.title,
                    s.description,
                    s.status AS stream_status,
                    s.importance,
                    s.sensitivity,
                    s.memory_subject_id,
                    s.subject_kind,
                    ms.subject_key,
                    v.id AS version_id,
                    v.version_no,
                    v.valid_from,
                    v.valid_to,
                    v.recorded_at,
                    v.observed_at,
                    v.operation,
                    v.summary,
                    v.value_json,
                    v.confidence,
                    v.source_type,
                    v.source_ref
                FROM memory_streams s
                JOIN memory_versions v ON v.stream_id = s.id
                LEFT JOIN memory_subjects ms ON ms.id = s.memory_subject_id
                WHERE
                    s.status = 'active'
                    AND v.valid_to IS NULL
                    AND v.operation != 'delete'
            """)
            self._conn.commit()

    def _ensure_person_aliases_schema(self) -> None:
        """Ensure the person_aliases table exists."""
        cursor = self._conn.execute(
            "SELECT name FROM sqlite_master WHERE type='table' AND name='person_aliases'"
        )
        if cursor.fetchone() is None:
            schema_path = Path(__file__).parent / "003_person_aliases.sql"
            if schema_path.exists():
                with open(schema_path) as f:
                    schema_sql = f.read()
                self._conn.executescript(schema_sql)
                self._conn.commit()

    def _ensure_owner_username_unique(self) -> None:
        """Ensure UNIQUE constraint/index exists on app_users.username.

        For databases that existed before the UNIQUE constraint was added to the schema,
        this creates the unique index if it doesn't exist.

        Uses a new index name (ux_app_users_username) to avoid the case where an
        old non-unique idx_app_users_username exists and blocks CREATE UNIQUE INDEX
        IF NOT EXISTS from doing anything.
        """
        cursor = self._conn.execute(
            "PRAGMA index_list(app_users)"
        )
        indexes = cursor.fetchall()
        has_unique_index = any(
            row[2] == 1 and 'username' in str(row[1])  # row[2] is the unique flag
            for row in indexes
        )

        if has_unique_index:
            return

        # Check if there's already duplicate data
        cursor = self._conn.execute(
            """
            SELECT username, COUNT(*) as cnt
            FROM app_users
            GROUP BY username
            HAVING COUNT(*) > 1
            """
        )
        duplicates = cursor.fetchall()

        if duplicates:
            logger.warning(
                "Duplicate owner usernames found: %s. Manual cleanup required.",
                duplicates
            )
            return

        # Check if old non-unique index exists (blocks unique index with same name)
        cursor = self._conn.execute(
            "PRAGMA index_info(idx_app_users_username)"
        )
        old_index_exists = cursor.fetchone() is not None

        if old_index_exists:
            # Drop the old non-unique index first, then create unique one with new name
            self._conn.execute("DROP INDEX idx_app_users_username")
            self._conn.commit()

        # Create unique index with new name (ux_ = unique index)
        self._conn.execute(
            "CREATE UNIQUE INDEX ux_app_users_username ON app_users(username)"
        )
        self._conn.commit()

    def _ensure_search_index_schema(self) -> None:
        """Ensure FTS search index schema exists if FTS5 is available.

        Per spec section 14.3: runs the 002 migration if FTS5 is available.
        Sets _search_index_available to False if FTS5 is not available.
        """
        if self._search_index is None:
            from .search_index import MemorySearchIndexRepository
            self._search_index = MemorySearchIndexRepository(self._conn)

        if not self._search_index.is_available():
            self._search_index_available = False
            logger.warning(
                "FTS5 is not available in this SQLite build; "
                "memory search will use structured fallback."
            )
            return

        # Check if FTS table already exists
        cursor = self._conn.execute(
            "SELECT name FROM sqlite_master WHERE type='table' AND name='memory_search_fts'"
        )
        if cursor.fetchone() is not None:
            self._search_index_available = True
            return

        # Run the FTS migration
        fts_sql_path = Path(__file__).parent / "002_memory_search_fts.sql"
        if fts_sql_path.exists():
            self._conn.executescript(fts_sql_path.read_text())
            self._conn.commit()
            self._search_index_available = True
        else:
            self._search_index_available = False

    def _maybe_rebuild_search_index(self) -> None:
        """Rebuild FTS index if it is empty but current_memory_versions has data.

        Per spec section 10.2: only rebuild if FTS is empty and data exists.
        This handles cases where FTS index was never populated.
        """
        if not self._search_index_available or self._search_index is None:
            return

        # Check if FTS is empty
        cursor = self._conn.execute("SELECT COUNT(*) FROM memory_search_fts")
        fts_count = cursor.fetchone()[0]

        if fts_count > 0:
            return

        # Check if current_memory_versions has data
        cursor = self._conn.execute("SELECT COUNT(*) FROM current_memory_versions")
        current_count = cursor.fetchone()[0]

        if current_count > 0:
            # FTS is empty but memories exist - rebuild
            user = self._user_repo.get_by_username(DEFAULT_OWNER_USERNAME)
            if user:
                self._search_index.rebuild_all(user["id"])

    def _init_semantic_index(self) -> None:
        """Initialize semantic embedding index.

        Per spec Section 9: initializes MemoryEmbeddingIndexRepository with
        config from environment/settings and builds provider.
        """
        from .embeddings import EmbeddingConfig, build_embedding_provider
        from .semantic_index import MemoryEmbeddingIndexRepository

        # Build config from environment or use defaults
        import os
        enabled = os.environ.get("HERMES_EMBEDDING_ENABLED", "true").lower() == "true"
        provider_name = os.environ.get("HERMES_EMBEDDING_PROVIDER", "fake")
        model = os.environ.get("HERMES_EMBEDDING_MODEL", "fake-model")
        base_url = os.environ.get("HERMES_EMBEDDING_BASE_URL", "")
        api_key_env = os.environ.get("HERMES_EMBEDDING_API_KEY_ENV", "")

        config = EmbeddingConfig(
            enabled=enabled,
            provider=provider_name,
            model=model,
            base_url=base_url,
            api_key_env=api_key_env,
        )

        # Build provider
        provider = build_embedding_provider(config)

        # Create repository
        self._semantic_index = MemoryEmbeddingIndexRepository(
            self._conn, provider, config
        )
        self._semantic_index_available = self._semantic_index.is_available()

        if self._semantic_index_available:
            # Ensure schema exists
            self._semantic_index.ensure_schema()
            # Maybe rebuild if needed
            self._maybe_rebuild_semantic_index()

    def _maybe_rebuild_semantic_index(self) -> None:
        """Rebuild semantic index if it is empty but current_memory_versions has data.

        Per spec Section 9.2: only rebuild if embeddings are missing and data exists.
        Respects rebuild_on_startup config.
        """
        if not self._semantic_index_available or self._semantic_index is None:
            return

        # Check rebuild_on_startup config
        config = self._semantic_index._config
        if not config.rebuild_on_startup:
            return

        # Check if semantic index is empty
        user = self._user_repo.get_by_username(DEFAULT_OWNER_USERNAME)
        if not user:
            return

        stats = self._semantic_index.get_stats()
        if stats["embedding_count"] > 0:
            return

        # Check if current_memory_versions has data
        cursor = self._conn.execute("SELECT COUNT(*) FROM current_memory_versions")
        current_count = cursor.fetchone()[0]

        if current_count > 0:
            # Semantic index is empty but memories exist - rebuild
            self._semantic_index.rebuild_all(user["id"])

    def _sync_fts_for_stream(self, stream_id: int) -> None:
        """Sync a stream's current version to FTS index.

        Per spec section 10.3: upsert after write. Silently ignores
        failures so FTS issues don't affect memory writes.
        """
        if not self._search_index_available or self._search_index is None:
            return
        try:
            self._search_index.upsert_current_stream(stream_id)
        except Exception as e:
            logger.warning("FTS upsert failed for stream %s: %s", stream_id, e)

    def _delete_fts_for_stream(self, stream_id: int) -> None:
        """Delete a stream's FTS rows.

        Per spec section 10.6. Silently ignores failures.
        """
        if not self._search_index_available or self._search_index is None:
            return
        try:
            self._search_index.delete_stream(stream_id)
        except Exception as e:
            logger.warning("FTS delete failed for stream %s: %s", stream_id, e)

    def _sync_semantic_for_stream(self, stream_id: int) -> None:
        """Sync a stream's current version to semantic embedding index.

        Per spec Section 9.3: upsert after write. Silently ignores
        failures so semantic index issues don't affect memory writes.
        """
        if not self._semantic_index_available or self._semantic_index is None:
            return
        try:
            self._semantic_index.upsert_current_stream(stream_id)
        except Exception as e:
            logger.warning("Semantic upsert failed for stream %s: %s", stream_id, e)

    def _delete_semantic_for_stream(self, stream_id: int) -> None:
        """Delete a stream's semantic embedding.

        Per spec Section 9.3. Silently ignores failures.
        """
        if not self._semantic_index_available or self._semantic_index is None:
            return
        try:
            self._semantic_index.delete_stream(stream_id)
        except Exception as e:
            logger.warning("Semantic delete failed for stream %s: %s", stream_id, e)

    def _get_or_create_user(self, user_id: str) -> dict:
        """Get or create an app user.

        Uses stable DEFAULT_OWNER_USERNAME instead of session_id to ensure
        cross-session identity resolution. Per spec rule: app_users.username
        must NOT be session_id/conversation_id/thread_id.
        """
        return self._user_repo.get_or_create(
            username=DEFAULT_OWNER_USERNAME,
            display_name="Owner",
        )

    def _get_or_create_primary_person(self, user_id: str) -> dict:
        """Get or create the primary person for a user."""
        user = self._get_or_create_user(user_id)
        person = self._person_repo.get_primary(user["id"])
        if person is None:
            person = self._person_repo.create(
                owner_user_id=user["id"],
                display_name=user.get("display_name", user_id),
                is_primary=True,
            )
        return person

    def _get_category_id(self, category_code: str) -> int:
        """Get category ID by category code."""
        category = self._category_repo.get_by_code(category_code)
        if category is None:
            # Default to personal_basic
            category = self._category_repo.get_by_code("personal_basic")
        return category["id"]

    def _get_or_create_stream(
        self,
        person_id: int,
        category_code: str,
        title: str,
    ) -> dict:
        """Get or create a memory stream for a person and category."""
        category_id = self._get_category_id(category_code)

        # Check if stream exists for this person and category
        streams = self._stream_repo.get_current_memories(
            owner_user_id=self._get_user_id_for_person(person_id),
            subject_person_id=person_id,
            category_code=category_code,
        )
        if streams:
            # Normalize stream_id to id for consistency with create() return value
            stream = streams[0]
            if "stream_id" in stream and "id" not in stream:
                stream["id"] = stream["stream_id"]
            return stream

        # Create new stream
        return self._stream_repo.create(
            owner_user_id=self._get_user_id_for_person(person_id),
            subject_person_id=person_id,
            category_id=category_id,
            stream_key=f"{person_id}_{category_code}",
            title=title,
            value_json={},
            summary=title,
        )

    def _get_user_id_for_person(self, person_id: int) -> int:
        """Get the user ID for a person."""
        person = self._person_repo.get_by_id(person_id)
        return person["owner_user_id"] if person else 1

    def _check_content_dedup(self, stream_id: int, new_content: dict) -> dict | None:
        """Check if new content duplicates an existing version in the stream.

        Returns a dict with version_id if duplicate found, or None.
        Uses SHA256 content hash (O(1)) first, then Jaccard similarity.
        """
        try:
            # Phase 3: Content-addressable dedup first (Claude-Mem inspired)
            content_en = (new_content.get("en") or "").lower()
            content_zh = (new_content.get("zh") or "").lower()
            if content_en or content_zh:
                from plugins.memory.personal_assistant.content_hash import (
                    compute_content_hash,
                    check_hash_exists,
                )
                content_hash = compute_content_hash(
                    content_en=content_en,
                    content_zh=content_zh,
                )
                existing_stream_id = check_hash_exists(self._conn, content_hash.hash)
                if existing_stream_id:
                    # Exact match found - O(1) dedup
                    return {"version_id": existing_stream_id, "similarity": 1.0, "method": "content_hash"}

            # Fallback: Jaccard word-set similarity
            versions = self._version_repo.get_by_stream(stream_id, limit=10)
            if not versions:
                return None

            new_en = content_en
            new_zh = content_zh
            new_words = set(new_en.split()) | set(new_zh)

            if len(new_words) < 2:
                return None

            for version in versions:
                value_json = version.get("value_json")
                if isinstance(value_json, str):
                    import json
                    try:
                        value_json = json.loads(value_json)
                    except json.JSONDecodeError:
                        continue

                if not isinstance(value_json, dict):
                    continue

                existing_content = value_json.get("content", {})
                existing_en = (existing_content.get("en") or "").lower()
                existing_zh = (existing_content.get("zh") or "").lower()
                existing_words = set(existing_en.split()) | set(existing_zh)

                if not existing_words:
                    continue

                intersection = len(new_words & existing_words)
                union = len(new_words | existing_words)
                similarity = intersection / union if union > 0 else 0

                # High similarity = duplicate
                if similarity > 0.7:
                    return {"version_id": version["id"], "similarity": similarity}

                # Substring containment
                if new_en and (new_en in existing_en or existing_en in new_en):
                    return {"version_id": version["id"], "similarity": 1.0}
                if new_zh and (new_zh in existing_zh or existing_zh in new_zh):
                    return {"version_id": version["id"], "similarity": 1.0}

        except Exception as e:
            logger.debug("Content dedup check failed: %s", e)

        return None

    def _save_fact_via_repositories(
        self,
        content: dict,
        category_code: str,
        tags: list,
        trust_score: float,
        source_turn: int,
        user_id: str,
        input_text: str = "",
        extracted_fact: dict | None = None,
        is_general_memory: bool = False,
        workspace_path: str | None = None,
    ) -> dict:
        """Save a fact using repositories with identity resolution.

        Returns:
            dict with 'success', 'fact_id' or 'needs_clarification', 'clarification_prompt'
        """
        # Get owner
        user = self._get_or_create_user(user_id)

        if is_general_memory:
            # Route to general memory flow via MemorySubjectResolver
            return self._save_general_memory(
                user=user,
                content=content,
                category_code=category_code,
                tags=tags,
                trust_score=trust_score,
                source_turn=source_turn,
                input_text=input_text,
                extracted_fact=extracted_fact,
                workspace_path=workspace_path,
            )

        # Person memory flow (existing logic)
        # Resolve subject person via IdentityResolver
        resolution = self._identity_resolver.resolve(
            owner_user_id=user["id"],
            input_text=input_text,
            extracted_fact=extracted_fact,
        )

        # Handle clarification needed
        if resolution.needs_clarification:
            return {
                "success": False,
                "needs_clarification": True,
                "clarification_prompt": resolution.clarification_prompt,
                "candidates": resolution.alias_candidates,
            }

        # Determine subject_person_id
        subject_person_id = resolution.subject_person_id

        # If no subject_person_id but we have person_name and relation_type, create new person
        relation_alias = extracted_fact.get("relation") if extracted_fact else None
        if subject_person_id is None and resolution.person_name and resolution.relation_type:
            new_person = self._create_related_person(
                owner_user_id=user["id"],
                display_name=resolution.person_name,
                relation_type=resolution.relation_type,
                relation_alias=relation_alias,
            )
            subject_person_id = new_person["id"]

            # Ensure relationship memory is created
            primary_person = self._get_or_create_primary_person(user_id)
            self._ensure_relationship_memory(
                owner_user_id=user["id"],
                primary_person_id=primary_person["id"],
                related_person_id=subject_person_id,
                relation_type=resolution.relation_type,
                relation_alias=relation_alias,
            )

        # Fallback to primary person if still no subject
        if subject_person_id is None:
            primary_person = self._get_or_create_primary_person(user_id)
            subject_person_id = primary_person["id"]

        # Get or create stream
        title = content.get(self._locale) or content.get("zh") or content.get("en") or ""
        stream = self._get_or_create_stream(subject_person_id, category_code, title)

        # Check for content-level duplicate in existing stream
        dedup_result = self._check_content_dedup(stream["id"], content)
        if dedup_result:
            # Add as updated version of existing stream
            value_json = {
                "content": content,
                "tags": tags,
                "trust_score": trust_score,
                "source_turn": source_turn,
                "dedup_source_version_id": dedup_result["version_id"],
                "is_dedup_update": True,
            }

            # Phase 3: Extract entities
            content_en = content.get("en", "")
            content_zh = content.get("zh", "")
            if content_en or content_zh:
                try:
                    from plugins.memory.personal_assistant.entity_extractor import extract_entities
                    extraction = extract_entities(content_en + " " + content_zh, locale="auto")
                    if extraction.entities:
                        value_json["_entities"] = [
                            {"name": e.name, "type": e.type.value, "original": e.original_text, "confidence": e.confidence}
                            for e in extraction.entities
                        ]
                except Exception:
                    pass
                try:
                    from plugins.memory.personal_assistant.content_hash import compute_content_hash
                    value_json["content_hash"] = compute_content_hash(
                        content_en=content_en.lower(), content_zh=content_zh.lower()
                    ).hash
                except Exception:
                    pass

            version = self._version_repo.add(
                stream_id=stream["id"],
                operation="update",
                value_json=value_json,
                summary=title,
                confidence=trust_score,
                source_type="dedup_merge",
                observed_at=datetime.now().isoformat(),
            )

            self._sync_fts_for_stream(stream["id"])
            self._sync_semantic_for_stream(stream["id"])

            return {
                "success": True,
                "fact_id": str(version["id"]),
                "stream_id": stream["id"],
                "dedup": True,
                "dedup_source_version_id": dedup_result["version_id"],
            }

        # Prepare value_json for new stream version
        value_json = {
            "content": content,
            "tags": tags,
            "trust_score": trust_score,
            "source_turn": source_turn,
        }

        # Phase 3: Extract entities from content (Mem0-inspired)
        content_en = content.get("en", "")
        content_zh = content.get("zh", "")
        if content_en or content_zh:
            try:
                from plugins.memory.personal_assistant.entity_extractor import (
                    extract_entities,
                )
                extraction = extract_entities(
                    content_en + " " + content_zh,
                    locale="auto",
                )
                if extraction.entities:
                    value_json["_entities"] = [
                        {
                            "name": e.name,
                            "type": e.type.value,
                            "original": e.original_text,
                            "confidence": e.confidence,
                        }
                        for e in extraction.entities
                    ]
            except Exception:
                pass  # Entity extraction is best-effort, never blocks writes

        # Phase 3: Store content hash for O(1) dedup
        if content_en or content_zh:
            try:
                from plugins.memory.personal_assistant.content_hash import (
                    compute_content_hash,
                )
                content_hash = compute_content_hash(
                    content_en=content_en.lower(),
                    content_zh=content_zh.lower(),
                )
                value_json["content_hash"] = content_hash.hash
            except Exception:
                pass

        # Add version
        version = self._version_repo.add(
            stream_id=stream["id"],
            operation="set",
            value_json=value_json,
            summary=title,
            confidence=trust_score,
            source_type="user_input",
            observed_at=datetime.now().isoformat(),
        )

        # Sync FTS index (per spec section 10.3)
        self._sync_fts_for_stream(stream["id"])

        # Sync semantic index (per spec Section 9.3)
        self._sync_semantic_for_stream(stream["id"])

        return {
            "success": True,
            "fact_id": str(version["id"]),
            "stream_id": stream["id"],
        }

    def _save_general_memory(
        self,
        user: dict,
        content: dict,
        category_code: str,
        tags: list,
        trust_score: float,
        source_turn: int,
        input_text: str,
        extracted_fact: dict | None,
        workspace_path: str | None,
    ) -> dict:
        """Save a general memory (non-person) via MemorySubjectResolver.

        Per spec section 8.1, general memories use subjects (project, tool, environment, etc.)
        instead of person identity.
        """
        from .general_taxonomy import build_stream_key

        # Resolve subject via MemorySubjectResolver
        resolution = self._subject_resolver.resolve_for_write(
            owner_user_id=user["id"],
            input_text=input_text,
            extracted_fact=extracted_fact,
        )

        # Get or create the subject
        if resolution.subject_type and resolution.subject_key:
            subject, created = self._subject_resolver.get_or_create_subject(
                owner_user_id=user["id"],
                subject_type=resolution.subject_type,
                subject_key=resolution.subject_key,
                display_name=resolution.display_name or resolution.subject_key,
                metadata={"workspace_path": workspace_path} if workspace_path else None,
            )
            memory_subject_id = subject["id"]

            # Add aliases: explicit + default (stable aliases only, no contextual phrases)
            subject_aliases = list(extracted_fact.get("subject_aliases", [])) if extracted_fact else []
            # Subject key and display name are stable aliases
            if resolution.subject_type in ("project", "tool", "environment", "workflow"):
                if resolution.subject_key:
                    subject_aliases.append(resolution.subject_key)
                if resolution.display_name:
                    subject_aliases.append(resolution.display_name)
            for alias in subject_aliases:
                self._subject_resolver.add_alias(
                    owner_user_id=user["id"],
                    memory_subject_id=memory_subject_id,
                    alias=alias,
                    alias_type="inferred",
                    confidence=0.8,
                )
        else:
            # No subject resolved - use a generic subject
            memory_subject_id = None

        # Build stream key for general memory
        stream_key = resolution.stream_key_hint or build_stream_key(
            subject_kind=resolution.subject_kind or "general",
            subject_key=resolution.subject_key,
            category_code=category_code,
        )

        # Get or create stream for general memory
        title = content.get(self._locale) or content.get("zh") or content.get("en") or ""
        stream = self._get_or_create_general_stream(
            owner_user_id=user["id"],
            memory_subject_id=memory_subject_id,
            subject_kind=resolution.subject_type or "general",
            category_code=category_code,
            stream_key=stream_key,
            title=title,
        )

        # Prepare value_json with general memory metadata
        value_json = {
            "content": content,
            "tags": tags,
            "trust_score": trust_score,
            "source_turn": source_turn,
            "subject_type": resolution.subject_type,
            "subject_key": resolution.subject_key,
            "memory_subject_id": memory_subject_id,
        }

        # Add version
        version = self._version_repo.add(
            stream_id=stream["id"],
            operation="set",
            value_json=value_json,
            summary=title,
            confidence=trust_score,
            source_type="user_input",
            observed_at=datetime.now().isoformat(),
        )

        # Sync FTS index
        self._sync_fts_for_stream(stream["id"])

        # Sync semantic index
        self._sync_semantic_for_stream(stream["id"])

        return {
            "success": True,
            "fact_id": str(version["id"]),
            "stream_id": stream["id"],
        }

    def _get_or_create_general_stream(
        self,
        owner_user_id: int,
        memory_subject_id: int | None,
        subject_kind: str,
        category_code: str,
        stream_key: str,
        title: str,
    ) -> dict:
        """Get or create a memory stream for a general (non-person) memory.

        For general memories, the stream is identified by stream_key rather than
        subject_person_id + category_code. We use the primary person as a
        placeholder for subject_person_id since it has a NOT NULL constraint.
        """
        category_id = self._get_category_id(category_code)

        # Get primary person as placeholder for subject_person_id
        primary_person = self._get_or_create_primary_person(self._session_id)
        placeholder_person_id = primary_person["id"]

        # Check if stream exists for this stream_key
        streams = self._stream_repo.get_current_memories(
            owner_user_id=owner_user_id,
            subject_person_id=placeholder_person_id,
            category_code=category_code,
        )
        # Filter by stream_key for general memories
        for stream in streams:
            if stream.get("stream_key") == stream_key:
                return stream

        # Create new stream
        return self._stream_repo.create(
            owner_user_id=owner_user_id,
            subject_person_id=placeholder_person_id,  # Placeholder for NOT NULL constraint
            memory_subject_id=memory_subject_id,
            subject_kind=subject_kind or "general",
            category_id=category_id,
            stream_key=stream_key,
            title=title,
            value_json={},
            summary=title,
        )

    def _create_related_person(
        self,
        owner_user_id: int,
        display_name: str,
        relation_type: str,
        relation_alias: str | None = None,
    ) -> dict:
        """Create a new non-primary person for a relationship."""
        person = self._person_repo.create(
            owner_user_id=owner_user_id,
            display_name=display_name,
            is_primary=False,
        )
        # Per spec section 11.2: create aliases for new person
        self._alias_resolver.ensure_default_aliases_for_person(
            owner_user_id=owner_user_id,
            person_id=person["id"],
            display_name=display_name,
            relation_type=relation_type,
            relation_alias=relation_alias,
            source_type="system",
        )
        return person

    def _ensure_relationship_memory(
        self,
        owner_user_id: int,
        primary_person_id: int,
        related_person_id: int,
        relation_type: str,
        relation_alias: str | None = None,
    ) -> dict | None:
        """Create a relationship memory between primary person and related person."""
        # Get or check if relationship stream already exists
        streams = self._stream_repo.get_current_memories(
            owner_user_id=owner_user_id,
            subject_person_id=primary_person_id,
            category_code="relationship",
        )

        for stream in streams:
            if stream.get("related_person_id") == related_person_id:
                return stream  # Already exists

        # Get relationship category
        category = self._category_repo.get_by_code("relationship")
        if category is None:
            logger.warning("Relationship category not found in database")
            return None

        # Create relationship memory stream
        stream_key = f"relationship.{relation_type}.{related_person_id}"
        title = f"Relationship with {relation_type}"

        value_json = {
            "relation_type": relation_type,
            "status": "active",
            "notes": "",
        }

        result = self._stream_repo.create(
            owner_user_id=owner_user_id,
            subject_person_id=primary_person_id,
            related_person_id=related_person_id,
            category_id=category["id"],
            stream_key=stream_key,
            title=title,
            value_json=value_json,
            summary=title,
        )
        if result:
            # Per spec section 11.3: create relation aliases after relationship stream creation
            self._alias_resolver.ensure_relation_aliases(
                owner_user_id=owner_user_id,
                person_id=related_person_id,
                relation_type=relation_type,
                relation_alias=relation_alias,
                source_type="relationship",
                source_ref=str(result["id"]),
            )
            self._sync_fts_for_stream(result["id"])
            self._sync_semantic_for_stream(result["id"])
        return result

    def _detect_locale(self) -> str:
        """Detect locale from profile or environment."""
        profile = getattr(self, "_profile", None)
        if profile and profile.locale_preference != "auto":
            return profile.locale_preference
        return auto_detect_locale()

    def on_turn_start(self, turn_number: int, message: str, **kwargs) -> None:
        """Called at the start of each turn."""
        self._turn_count = turn_number

    def system_prompt_block(self, session_id: str | None = None) -> str:
        """Return bilingual system prompt with memory context and persona.

        Includes memory budget cap (8000 chars) to prevent context overflow.
        """
        if not self._initialized:
            return ""

        facts = self._active_facts_from_repositories()
        base = build_system_prompt(
            locale=self._locale,
            fact_count=len(facts),
        )

        parts = [base]

        # Inject recent conversation context (surface function)
        recent = self._get_recent_context(limit=5)
        if recent:
            parts.append(recent)

        # Append persona context if enabled
        if self._persona_enabled and self._persona_repo is not None:
            try:
                sid = session_id or self._session_id
                owner_id = self._get_default_user_id()
                if owner_id is not None:
                    effective = self._persona_repo.get_effective_persona(
                        owner_id, sid
                    )
                    if effective is not None:
                        persona_key = effective["persona_key"]
                        profile = get_builtin_profile(persona_key)
                        if profile is None:
                            # Try DB for custom personas
                            db_persona = self._persona_repo.get_persona(persona_key)
                            if db_persona is not None:
                                profile = _profile_from_db(db_persona)
                        if profile is not None:
                            overrides = self._persona_repo.get_style_overrides(
                                owner_id, persona_key
                            )
                            merged = merge_profile(profile, overrides)

                            if self._persona_context_builder is not None:
                                persona_block = (
                                    self._persona_context_builder.build_system_block(
                                        owner_user_id=owner_id,
                                        profile=merged,
                                        conn=self._conn,
                                        locale=self._locale,
                                    )
                                )
                                if persona_block:
                                    parts.append(persona_block)
            except Exception as e:
                logger.debug("Persona context injection failed: %s", e)

        result = "\n\n".join(parts)
        MAX_PROMPT_BLOCK_CHARS = 8000
        if len(result) > MAX_PROMPT_BLOCK_CHARS:
            result = result[:MAX_PROMPT_BLOCK_CHARS] + "\n\n[memory budget reached - truncated]"
        return result

    def _resolve_persona_injection_weights(
        self, session_id: str
    ) -> dict | None:
        """Resolve current persona weights for dynamic injection and opportunities.

        Returns dict with category_weights, subject_kind_weights,
        opportunity_type_weights, action_preferences, dynamic_limit,
        and persona_key, or None if persona is disabled/unavailable.
        """
        if not self._persona_enabled or self._persona_repo is None:
            return None
        try:
            owner_id = self._get_default_user_id()
            effective = self._persona_repo.get_effective_persona(owner_id, session_id)
            if effective is None:
                return None
            persona_key = effective["persona_key"]
            profile = get_builtin_profile(persona_key)
            if profile is None:
                return None
            return {
                "category_weights": dict(profile.policy.dynamic_category_weights),
                "subject_kind_weights": dict(profile.policy.dynamic_subject_kind_weights),
                "opportunity_type_weights": dict(profile.policy.opportunity_type_weights),
                "action_preferences": dict(profile.policy.action_preferences),
                "dynamic_limit": profile.policy.dynamic_limit,
                "persona_key": persona_key,
            }
        except Exception:
            logger.debug("Persona resolution for injection failed", exc_info=True)
            return None

    def prefetch(self, query: str, *, session_id: str = "") -> str:
        """Prefetch relevant memories and opportunity suggestions for context injection.

        Per spec: docx/spec/动态记忆注入_spec.md section 11.2 and
        docx/spec/主动机会发现系统_spec.md section 15.2
        """
        if not self._initialized or not query:
            return ""

        result_parts = []
        sid = session_id or self._session_id

        # Resolve persona weights for this turn
        persona_weights = self._resolve_persona_injection_weights(sid)

        # Build memory context via MemoryInjectionManager
        if self._injection_manager is not None:
            try:
                # Configure persona weights for injection (spec section 11.3)
                if persona_weights is not None:
                    self._injection_manager.configure_for_persona(
                        category_weights=persona_weights["category_weights"],
                        subject_kind_weights=persona_weights["subject_kind_weights"],
                        dynamic_limit=persona_weights["dynamic_limit"],
                    )

                memory_context = self._injection_manager.build_context(
                    query=query,
                    session_id=sid,
                    locale=self._locale,
                    turn_number=self._turn_count,
                )
                if memory_context:
                    result_parts.append(memory_context)
            except Exception:
                logger.debug("Personal assistant dynamic prefetch failed", exc_info=True)

        # Add contextual opportunity suggestion per spec section 15.2
        if self._opportunity_engine is not None:
            try:
                owner_id = self._get_default_user_id()
                suggestion = self._opportunity_engine.get_contextual_suggestion(
                    owner_user_id=owner_id,
                    query=query,
                    persona_weights=persona_weights,
                )

                if suggestion:
                    injection_text = self._opportunity_engine.formatter.format_injection_text(
                        [suggestion],
                        locale=self._locale,
                    )
                    if injection_text:
                        result_parts.append(injection_text)
            except Exception:
                logger.debug("Opportunity contextual suggestion failed", exc_info=True)

        return "\n".join(result_parts)

    def _diagnose_query(self, query: str, *, session_id: str = "", locale: str = "zh") -> dict[str, Any]:
        """Explain dynamic memory injection for one query.

        This is intentionally side-effect-light: it uses a diagnostic session id
        so focus updates inside the injection manager do not pollute the real
        conversation focus state.
        """
        if not self._initialized:
            return {"success": False, "error": "provider_not_initialized"}
        if not query or not query.strip():
            return {"success": False, "error": "query_required"}
        if self._injection_manager is None:
            return {"success": False, "error": "injection_manager_unavailable"}

        sid = session_id or self._session_id or "diagnose"
        diagnose_sid = f"{sid}:diagnose"

        persona_weights = self._resolve_persona_injection_weights(sid)
        if persona_weights is not None:
            self._injection_manager.configure_for_persona(
                category_weights=persona_weights["category_weights"],
                subject_kind_weights=persona_weights["subject_kind_weights"],
                dynamic_limit=persona_weights["dynamic_limit"],
            )

        decision = self._injection_manager.decide(
            query=query,
            session_id=diagnose_sid,
            locale=locale,
            turn_number=self._turn_count,
        )

        resolution = decision.resolution
        results = list(decision.results or ())
        from .experience_eval import build_diagnosis_recommendations

        return {
            "success": True,
            "query": query,
            "should_inject": decision.should_inject,
            "reason": decision.reason,
            "context": decision.context,
            "context_char_count": len(decision.context or ""),
            "resolution": _diagnostic_dataclass_to_dict(resolution),
            "result_count": len(results),
            "results": [_diagnostic_result_to_dict(r) for r in results],
            "persona": persona_weights.get("persona_key") if persona_weights else None,
            "recommendations": build_diagnosis_recommendations(
                decision.reason,
                should_inject=decision.should_inject,
            ),
        }

    def _generate_suggestions(self, query: str) -> str:
        """Generate proactive suggestions based on user profile and query context."""
        return ""  # Simplified - suggestions require profile analysis

        # Check for preferences relevant to query
        preferences = self._profile.get_facts_by_category(FactType.PREFERENCE)
        for pref in preferences[:2]:
            content_en = pref.content.get("en", "").lower()
            if any(kw in query.lower() for kw in ["like", "prefer", "want", "喜欢", "想要"]):
                suggestions_en.append(f"You prefer: {pref.content.get('en', '')}")

        if self._locale == "zh" and suggestions_zh:
            return suggestions_zh[0]
        return suggestions_en[0] if suggestions_en else ""

    def get_proactive_suggestions(
        self,
        time_of_day: str = "",
        day_of_week: str = "",
    ) -> str:
        """Generate proactive suggestions based on user profile and time patterns."""
        active_facts = self._active_facts_from_repositories()
        if not active_facts:
            return ""

        sorted_facts = sorted(active_facts, key=lambda f: (f.trust_score, f.updated_at), reverse=True)
        suggestions_en = []
        suggestions_zh = []

        self._collect_habit_suggestions(sorted_facts, time_of_day, day_of_week, suggestions_en, suggestions_zh)
        self._collect_project_suggestions(sorted_facts, suggestions_en, suggestions_zh)
        self._collect_preference_suggestions(sorted_facts, suggestions_en, suggestions_zh)
        self._collect_skill_suggestions(sorted_facts, suggestions_en, suggestions_zh)
        self._collect_goal_suggestions(sorted_facts, suggestions_en, suggestions_zh)
        self._collect_contact_suggestions(sorted_facts, suggestions_en, suggestions_zh)
        self._collect_relationship_suggestions(sorted_facts, suggestions_en, suggestions_zh)

        if not suggestions_en:
            habits = [f for f in sorted_facts if f.category == FactType.HABIT]
            if habits:
                suggestions_en.append(f"Your habit: {habits[0].content.get('en', '')}")
                suggestions_zh.append(f"您的习惯：{habits[0].content.get('zh', habits[0].content.get('en', ''))}")

        if self._locale == "zh" and suggestions_zh:
            return suggestions_zh[0]
        return suggestions_en[0] if suggestions_en else ""

    def _active_facts_from_repositories(self) -> list[Fact]:
        """Load active facts from the repository-backed memory stream schema."""
        if not self._initialized:
            return []

        try:
            user = self._get_or_create_user(self._session_id)
            person = self._get_or_create_primary_person(self._session_id)
            streams = self._stream_repo.get_current_memories(
                owner_user_id=user["id"],
                subject_person_id=person["id"],
            )
        except Exception:
            return []

        facts: list[Fact] = []
        for stream in streams:
            try:
                value_json = json.loads(stream.get("value_json") or "{}")
            except Exception:
                value_json = {}

            content = value_json.get("content", {})
            if not content:
                continue

            timestamp = stream.get("recorded_at") or stream.get("valid_from")
            try:
                updated_at = datetime.fromisoformat(timestamp) if timestamp else datetime.now()
            except ValueError:
                updated_at = datetime.now()

            facts.append(
                Fact(
                    id=str(stream.get("version_id") or stream.get("stream_id") or ""),
                    category=category_code_to_fact_type(stream.get("category_code", "personal_basic")),
                    content=dict(content),
                    tags=list(value_json.get("tags", [])),
                    trust_score=float(value_json.get("trust_score", stream.get("confidence") or 1.0)),
                    source_turn=int(value_json.get("source_turn", 0)),
                    created_at=updated_at,
                    updated_at=updated_at,
                    is_active=True,
                )
            )

        return facts

    def _collect_habit_suggestions(
        self, sorted_facts: list, time_of_day: str, day_of_week: str,
        suggestions_en: list, suggestions_zh: list
    ) -> None:
        """Collect habit-based suggestions based on time of day."""
        habits = [f for f in sorted_facts if f.category == FactType.HABIT]
        for habit in habits:
            content_en = habit.content.get("en", "").lower()
            content_zh = habit.content.get("zh", "")
            self._add_time_based_habit_suggestions(habit, content_en, content_zh, time_of_day, day_of_week, suggestions_en, suggestions_zh)

    def _add_time_based_habit_suggestions(
        self, habit, content_en: str, content_zh: str, time_of_day: str, day_of_week: str,
        suggestions_en: list, suggestions_zh: list
    ) -> None:
        """Add time-based habit suggestions if they match."""
        if time_of_day == "morning" and any(word in content_en for word in ["morning", "early", "coffee"]):
            suggestions_en.append(f"Good morning! {content_en.title()}")
            suggestions_zh.append(f"早上好！{content_zh}")
        elif time_of_day == "evening" and any(word in content_en for word in ["evening", "night", "bed"]):
            suggestions_en.append(f"Evening routine: {content_en.title()}")
            suggestions_zh.append(f"晚间习惯：{content_zh}")
        if day_of_week and any(day in content_en for day in [day_of_week.lower(), "friday", "monday", "weekend"]):
            suggestions_en.append(f"Reminder: {content_en}")
            suggestions_zh.append(f"提醒：{content_zh}")

    def _collect_project_suggestions(self, sorted_facts: list, suggestions_en: list, suggestions_zh: list) -> None:
        """Collect project-based suggestions."""
        projects = [f for f in sorted_facts if f.category == FactType.PROJECT]
        if projects:
            project = projects[0]
            content_en = project.content.get("en", "")
            suggestions_en.append(f"Active project to check: {content_en}")
            suggestions_zh.append(f"进行中的项目：{project.content.get('zh', content_en)}")

    def _collect_preference_suggestions(self, sorted_facts: list, suggestions_en: list, suggestions_zh: list) -> None:
        """Collect preference-based suggestions."""
        preferences = [f for f in sorted_facts if f.category == FactType.PREFERENCE]
        if preferences:
            pref = preferences[0]
            suggestions_en.append(f"Based on your preference: {pref.content.get('en', '')}")
            suggestions_zh.append(f"根据您的偏好：{pref.content.get('zh', pref.content.get('en', ''))}")

    def _collect_skill_suggestions(self, sorted_facts: list, suggestions_en: list, suggestions_zh: list) -> None:
        """Collect skill-based suggestions."""
        skills = [f for f in sorted_facts if f.category == FactType.SKILL]
        if skills:
            skill = skills[0]
            suggestions_en.append(f"Leverage your skill: {skill.content.get('en', '')}")
            suggestions_zh.append(f"利用您的技能：{skill.content.get('zh', skill.content.get('en', ''))}")

    def _collect_goal_suggestions(self, sorted_facts: list, suggestions_en: list, suggestions_zh: list) -> None:
        """Collect goal-based suggestions."""
        goals = [f for f in sorted_facts if f.category == FactType.GOAL]
        if goals:
            goal = goals[0]
            suggestions_en.append(f"Progress on your goal: {goal.content.get('en', '')}")
            suggestions_zh.append(f"推进您的目标：{goal.content.get('zh', goal.content.get('en', ''))}")

    def _collect_contact_suggestions(self, sorted_facts: list, suggestions_en: list, suggestions_zh: list) -> None:
        """Collect contact-based suggestions."""
        contacts = [f for f in sorted_facts if f.category == FactType.CONTACT]
        if contacts:
            contact = contacts[0]
            suggestions_en.append(f"Need to reach out? Use: {contact.content.get('en', '')}")
            suggestions_zh.append(f"需要联系？使用：{contact.content.get('zh', contact.content.get('en', ''))}")

    def _collect_relationship_suggestions(self, sorted_facts: list, suggestions_en: list, suggestions_zh: list) -> None:
        """Collect relationship-based suggestions."""
        relationships = [f for f in sorted_facts if f.category == FactType.RELATIONSHIP]
        if relationships:
            rel = relationships[0]
            suggestions_en.append(f"Check in with: {rel.content.get('en', '')}")
            suggestions_zh.append(f"联系一下：{rel.content.get('zh', rel.content.get('en', ''))}")

    def sync_turn(self, user_content: str, assistant_content: str, *, session_id: str = "") -> None:
        """Extract facts from conversation turn and store them via repositories."""
        if not self._initialized or not user_content:
            return

        # Store raw conversation as ground truth
        self._log_conversation_turn("user", user_content, turn_number=self._turn_count)
        if assistant_content:
            self._log_conversation_turn("assistant", assistant_content, turn_number=self._turn_count)

        user_id = session_id or self._session_id

        # Extract general memory facts first (project_convention, tool_habit, etc.)
        # These are more specific and should take precedence over generic person facts
        general_facts = extract_general_facts(user_content, self._turn_count)
        for fact_data in general_facts:
            # Build content dict from extracted fact
            content = {"en": fact_data.content_en, "zh": fact_data.content_zh}

            result = self._save_fact_via_repositories(
                content=content,
                category_code=fact_data.category_code,
                tags=fact_data.tags,
                trust_score=fact_data.trust_score,
                source_turn=self._turn_count,
                user_id=user_id,
                input_text=user_content,
                extracted_fact={
                    "category": fact_data.category_code,
                    "subject_type": fact_data.subject_type,
                    "subject_key": fact_data.subject_key,
                },
                is_general_memory=True,
                workspace_path=getattr(self, "_workspace_path", None),
            )

            if result.get("needs_clarification"):
                logger.debug(
                    "Skipping unresolved general memory: %s",
                    result["clarification_prompt"],
                )

        if general_facts:
            logger.debug("Extracted %d general facts from turn %d", len(general_facts), self._turn_count)

        # Extract person facts only if no general facts were extracted
        # This avoids duplicate Owner/habit entries for sentences already handled by general learning
        if not general_facts:
            facts = extract_facts_with_llm(
                user_content, self._turn_count, self._locale,
                llm_extractor=self._llm_extractor,
            )
            for fact_data in facts:
                category_code = fact_data["category"]

                result = self._save_fact_via_repositories(
                    content=fact_data["content"],
                    category_code=category_code,
                    tags=fact_data["tags"],
                    trust_score=fact_data["trust_score"],
                    source_turn=fact_data["source_turn"],
                    user_id=user_id,
                    input_text=user_content,
                    extracted_fact=fact_data,
                )

                if result.get("needs_clarification"):
                    logger.debug(
                        "Skipping unresolved other-person memory: %s",
                        result["clarification_prompt"],
                    )

            if facts:
                logger.debug("Extracted %d facts from turn %d", len(facts), self._turn_count)

    def get_tool_schemas(self) -> list[dict[str, Any]]:
        """Return tool schemas in bilingual format."""
        return [
            {
                "name": self.name,
                "description": get_tool_description("description", self._locale),
                "parameters": {
                    "type": "object",
                    "properties": {
                        "action": {
                            "type": "string",
                            "enum": [
                                "add", "search", "list", "update", "remove", "suggest", "stats",
                                "opportunity_scan", "opportunity_list", "opportunity_dismiss",
                                "opportunity_accept", "opportunity_snooze", "opportunity_complete",
                                "opportunity_action_plan", "opportunity_action_list",
                                "opportunity_action_confirm", "opportunity_action_execute",
                                "opportunity_action_cancel",
                                "diagnose_query", "experience_eval",
                                "persona_list", "persona_get", "persona_set",
                                "persona_update_style", "persona_preview",
                                "persona_reset", "persona_create", "persona_delete",
                            ],
                            "description": get_tool_description(f"action_{{action}}", self._locale)
                            if False
                            else "Action to perform",
                        },
                        "content_en": {
                            "type": "string",
                            "description": get_tool_description("param_content_en", self._locale),
                        },
                        "content_zh": {
                            "type": "string",
                            "description": get_tool_description("param_content_zh", self._locale),
                        },
                        "category": {
                            "type": "string",
                            "enum": [c.value for c in FactType],
                            "description": get_tool_description("param_category", self._locale),
                        },
                        "category_code": {
                            "type": "string",
                            "description": "Extended memory category code such as project_convention, tool_habit, environment_config, workflow_preference, decision, troubleshooting, resource, implementation_note",
                        },
                        "subject_type": {
                            "type": "string",
                            "description": "Subject type for general memories: project, tool, environment, workflow, resource, organization, concept, or general",
                        },
                        "subject_name": {
                            "type": "string",
                            "description": "Display name of the subject (e.g., hermes-agent, scripts/run_tests.sh)",
                        },
                        "subject_key": {
                            "type": "string",
                            "description": "Normalized subject key for stable identity (e.g., hermes-agent, scripts/run_tests.sh)",
                        },
                        "subject_aliases": {
                            "type": "array",
                            "items": {"type": "string"},
                            "description": "Alternative names or phrases that refer to this subject",
                        },
                        "workspace_path": {
                            "type": "string",
                            "description": "Workspace or repo path this memory relates to (e.g., /Users/xzc/hermes-agent)",
                        },
                        "tags": {
                            "type": "array",
                            "items": {"type": "string"},
                            "description": get_tool_description("param_tags", self._locale),
                        },
                        "fact_id": {
                            "type": "string",
                            "description": get_tool_description("param_fact_id", self._locale),
                        },
                        "query": {
                            "type": "string",
                            "description": get_tool_description("param_query", self._locale),
                        },
                        "locale": {
                            "type": "string",
                            "enum": ["en", "zh"],
                            "description": get_tool_description("param_locale", self._locale),
                        },
                        "person_name": {
                            "type": "string",
                            "description": "Name of the person this memory is about (for other-person memories)",
                        },
                        "relation": {
                            "type": "string",
                            "description": "Relationship to the person (e.g., 女朋友, 同事, 朋友)",
                        },
                        "time_of_day": {
                            "type": "string",
                            "description": "Time of day for context-aware suggestions (morning/afternoon/evening)",
                        },
                        "day_of_week": {
                            "type": "string",
                            "description": "Day of week for context-aware suggestions (monday-sunday)",
                        },
                        "scope": {
                            "type": "string",
                            "enum": ["auto", "primary", "all", "person"],
                            "description": "Search scope for search/list actions (search/list)",
                        },
                        "include_history": {
                            "type": "boolean",
                            "description": "Whether to include stream version history (search)",
                        },
                        "stream_id": {
                            "type": "string",
                            "description": "Specific stream ID to query history or current (search)",
                        },
                        "limit": {
                            "type": "integer",
                            "description": "Maximum number of results to return (search/list)",
                        },
                        "opportunity_id": {
                            "type": "string",
                            "description": "Opportunity ID for dismiss/accept/snooze/complete actions",
                        },
                        "opportunity_type": {
                            "type": "string",
                            "enum": ["capability_gap", "habit_automation", "forgotten_intent", "progress_check"],
                            "description": "Filter opportunities by type (opportunity_list)",
                        },
                        "trigger": {
                            "type": "string",
                            "enum": ["explicit", "prefetch", "turn_start"],
                            "description": "Context trigger for scoring (opportunity_list)",
                        },
                        "snooze_until": {
                            "type": "string",
                            "description": "ISO datetime to snooze opportunity until (opportunity_snooze)",
                        },
                        "action_id": {
                            "type": "integer",
                            "description": "Opportunity action ID for confirm/execute/cancel operations",
                        },
                        "confirm": {
                            "type": "boolean",
                            "description": "Explicit user confirmation for executing an action",
                        },
                        "dry_run": {
                            "type": "boolean",
                            "description": "Plan or validate without executing",
                        },
                        # Persona action params (spec section 14.1)
                        "persona_key": {
                            "type": "string",
                            "description": "Persona key: ai_companion, life_manager, intern (persona_get/set/update_style/preview)",
                        },
                        "style": {
                            "type": "object",
                            "description": "Style overrides dict with fields: tone, verbosity, initiative, user_address, closeness (persona_update_style)",
                        },
                        "persona_scope": {
                            "type": "string",
                            "enum": ["default", "session", "next_session"],
                            "description": "Scope for persona_set: default or session (persona_set)",
                        },
                        "include_inactive": {
                            "type": "boolean",
                            "description": "Include inactive personas in list (persona_list)",
                        },
                    },
                    "required": ["action"],
                },
            }
        ]

    def handle_tool_call(self, tool_name: str, args: dict[str, Any], **kwargs) -> str:
        """Handle tool calls for profile operations."""
        if not self._initialized:
            return json.dumps({"error": "Provider not initialized"})

        action = args.get("action")
        locale = args.get("locale", self._locale)

        if action == "add":
            return self._action_add(args, locale)
        elif action == "search":
            return self._action_search(args, locale)
        elif action == "list":
            return self._action_list(args, locale)
        elif action == "update":
            return self._action_update(args)
        elif action == "remove":
            return self._action_remove(args)
        elif action == "suggest":
            return self._action_suggest(args, locale)
        elif action == "stats":
            return self._action_stats(args, locale)
        elif action == "evolve":
            return self._action_evolve()
        elif action == "consolidate":
            return self._action_consolidate(args, locale)
        elif action == "diagnose_query":
            return self._action_diagnose_query(args, locale)
        elif action == "experience_eval":
            return self._action_experience_eval(args, locale)
        elif action == "person_add":
            return self._action_person_add(args, locale)
        elif action == "person_list":
            return self._action_person_list(args, locale)
        elif action == "person_show":
            return self._action_person_show(args, locale)
        # Opportunity actions per spec section 13.4
        elif action == "opportunity_list":
            return self._action_opportunity_list(args, locale)
        elif action == "opportunity_scan":
            return self._action_opportunity_scan(args, locale)
        elif action == "opportunity_dismiss":
            return self._action_opportunity_dismiss(args)
        elif action == "opportunity_accept":
            return self._action_opportunity_accept(args)
        elif action == "opportunity_snooze":
            return self._action_opportunity_snooze(args)
        elif action == "opportunity_complete":
            return self._action_opportunity_complete(args)
        # Opportunity action actions per spec section 12
        elif action == "opportunity_action_plan":
            return self._action_opportunity_action_plan(args)
        elif action == "opportunity_action_list":
            return self._action_opportunity_action_list(args)
        elif action == "opportunity_action_confirm":
            return self._action_opportunity_action_confirm(args)
        elif action == "opportunity_action_execute":
            return self._action_opportunity_action_execute(args)
        elif action == "opportunity_action_cancel":
            return self._action_opportunity_action_cancel(args)
        # Persona actions per spec section 14.1
        elif action == "persona_list":
            return self._action_persona_list(args)
        elif action == "persona_get":
            return self._action_persona_get(args)
        elif action == "persona_set":
            return self._action_persona_set(args)
        elif action == "persona_update_style":
            return self._action_persona_update_style(args)
        elif action == "persona_reset":
            return self._action_persona_reset(args)
        elif action == "persona_create":
            return self._action_persona_create(args)
        elif action == "persona_delete":
            return self._action_persona_delete(args)
        elif action == "persona_preview":
            return self._action_persona_preview(args)
        elif action == "persona_status":
            return self._action_persona_status(args)
        # Train actions per Train功能_spec section 6.3
        elif action == "train_scan":
            return self._action_train_scan(args)
        elif action == "train_report":
            return self._action_train_report(args)
        elif action == "train_apply":
            return self._action_train_apply(args)
        elif action == "train_rollback":
            return self._action_train_rollback(args)
        elif action == "train_status":
            return self._action_train_status(args)
        elif action == "train_list":
            return self._action_train_list(args)
        elif action == "train_candidates":
            return self._action_train_candidates(args)
        elif action == "train_candidate_approve":
            return self._action_train_candidate_approve(args)
        elif action == "train_candidate_reject":
            return self._action_train_candidate_reject(args)
        elif action == "train_candidate_edit":
            return self._action_train_candidate_edit(args)
        elif action == "train_candidate_reset":
            return self._action_train_candidate_reset(args)
        else:
            return json.dumps({"error": f"Unknown action: {action}"})

    def _get_train_repos(self) -> bool:
        """Check if train repositories are available."""
        return hasattr(self, '_train_run_repo') and self._train_run_repo is not None

    def _action_train_scan(self, args: dict[str, Any]) -> str:
        """Train scan: scan path and generate candidate memories."""
        if not self._get_train_repos():
            return json.dumps({"error": "Train system not initialized"})
        from .train_actions import action_train_scan
        return json.dumps(action_train_scan(self, args))

    def _action_train_report(self, args: dict[str, Any]) -> str:
        """Train report: show detailed run report."""
        if not self._get_train_repos():
            return json.dumps({"error": "Train system not initialized"})
        from .train_actions import action_train_report
        return json.dumps(action_train_report(self, args))

    def _action_train_apply(self, args: dict[str, Any]) -> str:
        """Train apply: apply planned writes for a run."""
        if not self._get_train_repos():
            return json.dumps({"error": "Train system not initialized"})
        from .train_actions import action_train_apply
        return json.dumps(action_train_apply(self, args))

    def _action_train_rollback(self, args: dict[str, Any]) -> str:
        """Train rollback: revert applied writes for a run."""
        if not self._get_train_repos():
            return json.dumps({"error": "Train system not initialized"})
        from .train_actions import action_train_rollback
        return json.dumps(action_train_rollback(self, args))

    def _action_train_status(self, args: dict[str, Any]) -> str:
        """Train status: get status of a specific run."""
        if not self._get_train_repos():
            return json.dumps({"error": "Train system not initialized"})
        run_id = args.get("run_id", "")
        run = self._train_run_repo.get_by_run_id(run_id) if run_id else None
        if not run:
            return json.dumps({"success": False, "error": f"Run not found: {run_id}"})
        return json.dumps({"success": True, "run": {k: str(v) for k, v in run.items()}})

    def _action_train_list(self, args: dict[str, Any]) -> str:
        """Train list: list recent train runs."""
        if not self._get_train_repos():
            return json.dumps({"error": "Train system not initialized"})
        limit = args.get("limit", 10)
        runs = self._train_run_repo.list_runs(limit=limit)
        return json.dumps({"success": True, "runs": [{k: str(v) for k, v in r.items()} for r in runs]})

    def _action_train_candidates(self, args: dict[str, Any]) -> str:
        """List candidates for a run with evidence, optionally filtered by status."""
        if not self._get_train_repos():
            return json.dumps({"error": "Train system not initialized"})
        run_id = args.get("run_id", "")
        if not run_id:
            return json.dumps({"success": False, "error": "run_id is required"})
        run = self._train_run_repo.get_by_run_id(run_id)
        if not run:
            return json.dumps({"success": False, "error": f"Run not found: {run_id}"})
        status = args.get("status")
        limit = args.get("limit", 100)
        offset = args.get("offset", 0)
        candidates = self._train_memory_candidate_repo.list_candidates(run_id, status=status, limit=limit, offset=offset)
        # Serialize for JSON
        def _sanitize(d):
            return {k: (str(v) if not isinstance(v, (str, int, float, bool, type(None), list, dict)) else v) for k, v in d.items()}
        return json.dumps({"success": True, "run_id": run_id, "candidates": [_sanitize(c) for c in candidates]})

    def _action_train_candidate_approve(self, args: dict[str, Any]) -> str:
        """Approve a candidate for apply."""
        if not self._get_train_repos():
            return json.dumps({"error": "Train system not initialized"})
        candidate_id = args.get("candidate_id")
        if not candidate_id:
            return json.dumps({"success": False, "error": "candidate_id is required"})
        cand = self._train_memory_candidate_repo.get_by_id(candidate_id)
        if not cand:
            return json.dumps({"success": False, "error": f"Candidate not found: {candidate_id}"})
        run_id = cand["run_id"]
        reason = args.get("reason", "")
        # Set review audit columns
        from datetime import datetime, timezone
        reviewed_at = datetime.now(timezone.utc).isoformat()
        run = self._train_run_repo.get_by_run_id(run_id)
        reviewed_by = str(run["owner_user_id"]) if run else ""
        self._train_memory_candidate_repo.update_decision(
            candidate_id, "approved", decision_reason=reason,
            reviewed_at=reviewed_at, reviewed_by=reviewed_by,
        )
        self._train_decision_repo.create(
            run_id=run_id, candidate_id=candidate_id,
            action="approve",
            before_json={"decision_status": cand["decision_status"]},
            after_json={"decision_status": "approved"},
            reason=reason,
        )
        return json.dumps({"success": True, "candidate_id": candidate_id, "decision_status": "approved"})

    def _action_train_candidate_reject(self, args: dict[str, Any]) -> str:
        """Reject a candidate."""
        if not self._get_train_repos():
            return json.dumps({"error": "Train system not initialized"})
        candidate_id = args.get("candidate_id")
        if not candidate_id:
            return json.dumps({"success": False, "error": "candidate_id is required"})
        cand = self._train_memory_candidate_repo.get_by_id(candidate_id)
        if not cand:
            return json.dumps({"success": False, "error": f"Candidate not found: {candidate_id}"})
        run_id = cand["run_id"]
        reason = args.get("reason", "")
        # Set review audit columns
        from datetime import datetime, timezone
        reviewed_at = datetime.now(timezone.utc).isoformat()
        run = self._train_run_repo.get_by_run_id(run_id)
        reviewed_by = str(run["owner_user_id"]) if run else ""
        self._train_memory_candidate_repo.update_decision(
            candidate_id, "rejected", decision_reason=reason,
            reviewed_at=reviewed_at, reviewed_by=reviewed_by,
        )
        self._train_decision_repo.create(
            run_id=run_id, candidate_id=candidate_id,
            action="reject",
            before_json={"decision_status": cand["decision_status"]},
            after_json={"decision_status": "rejected"},
            reason=reason,
        )
        return json.dumps({"success": True, "candidate_id": candidate_id, "decision_status": "rejected"})

    def _action_train_candidate_edit(self, args: dict[str, Any]) -> str:
        """Edit a candidate's content and/or category."""
        if not self._get_train_repos():
            return json.dumps({"error": "Train system not initialized"})
        candidate_id = args.get("candidate_id")
        if not candidate_id:
            return json.dumps({"success": False, "error": "candidate_id is required"})
        cand = self._train_memory_candidate_repo.get_by_id(candidate_id)
        if not cand:
            return json.dumps({"success": False, "error": f"Candidate not found: {candidate_id}"})
        run_id = cand["run_id"]
        category_code = args.get("category_code")
        content = args.get("content")
        reason = args.get("reason", "")
        # Set reviewed_by from run owner
        run = self._train_run_repo.get_by_run_id(run_id)
        reviewed_by = str(run["owner_user_id"]) if run else ""
        self._train_memory_candidate_repo.edit_candidate(
            candidate_id=candidate_id,
            category_code=category_code,
            content_json=content,
            decision_reason=reason,
            reviewed_by=reviewed_by,
        )
        self._train_decision_repo.create(
            run_id=run_id, candidate_id=candidate_id,
            action="edit",
            before_json={"category_code": cand["category_code"], "content_json": cand["content_json"]},
            after_json={"category_code": category_code or cand["category_code"], "content_json": content or cand["content_json"]},
            reason=reason,
        )
        return json.dumps({"success": True, "candidate_id": candidate_id, "decision_status": "edited"})

    def _action_train_candidate_reset(self, args: dict[str, Any]) -> str:
        """Reset a candidate's decision back to planned."""
        if not self._get_train_repos():
            return json.dumps({"error": "Train system not initialized"})
        candidate_id = args.get("candidate_id")
        if not candidate_id:
            return json.dumps({"success": False, "error": "candidate_id is required"})
        cand = self._train_memory_candidate_repo.get_by_id(candidate_id)
        if not cand:
            return json.dumps({"success": False, "error": f"Candidate not found: {candidate_id}"})
        run_id = cand["run_id"]
        self._train_memory_candidate_repo.update_decision(candidate_id, "planned", decision_reason="")
        self._train_decision_repo.create(
            run_id=run_id, candidate_id=candidate_id,
            action="reset",
            before_json={"decision_status": cand["decision_status"]},
            after_json={"decision_status": "planned"},
            reason="",
        )
        return json.dumps({"success": True, "candidate_id": candidate_id, "decision_status": "planned"})

    def _action_add(self, args: dict[str, Any], locale: str) -> str:
        """Handle add action using repositories."""
        content = {}
        if args.get("content_en"):
            content["en"] = args["content_en"]
        if args.get("content_zh"):
            content["zh"] = args["content_zh"]

        if not content:
            return json.dumps({"error": "content_en or content_zh required"})

        # Normalize category - accept category_code first, then legacy category, then infer
        category_code = args.get("category_code")
        if category_code:
            # Already a category code (project_convention, tool_habit, etc.)
            pass
        elif args.get("category"):
            # Legacy FactType values (backward compat)
            category_str = args["category"]
            try:
                fact_type = FactType(category_str)
                category_code = fact_type_to_category_code(fact_type)
            except ValueError:
                category_code = category_str
        else:
            # Infer from content
            content_text = content.get(locale, content.get("en", ""))
            inferred = infer_category_from_keywords(content_text.lower())
            if inferred:
                category_code = fact_type_to_category_code(inferred)
            else:
                category_code = "personal_basic"  # default

        tags = args.get("tags", [])
        trust_score = 0.8  # default

        # Build input_text for identity resolution
        input_text = content.get("en", "") or content.get("zh", "")

        # Build extracted_fact from optional person_name and relation
        person_name = args.get("person_name")
        relation = args.get("relation")
        extracted_fact = None
        if person_name or relation or category_code == "relationship":
            extracted_fact = {
                "person_name": person_name,
                "relation": relation,
                "category": category_code,
            }

        # Check if this is a general memory (not person-based)
        # General memories use subject_type, subject_key, etc.
        subject_type = args.get("subject_type")
        subject_name = args.get("subject_name")
        subject_key = args.get("subject_key")
        subject_aliases = args.get("subject_aliases", [])
        workspace_path = args.get("workspace_path")

        # If subject_type is explicitly provided and not "person", treat as general memory
        is_general_memory = (
            (subject_type and subject_type != "person") or
            (category_code in GENERAL_CATEGORY_CODES and not person_name and not relation)
        )

        if is_general_memory:
            extracted_fact = extracted_fact or {}
            extracted_fact.update({
                "subject_type": subject_type,
                "subject_name": subject_name,
                "subject_key": subject_key,
                "subject_aliases": subject_aliases,
                "category": category_code,
            })

        result = self._save_fact_via_repositories(
            content=content,
            category_code=category_code,
            tags=tags,
            trust_score=trust_score,
            source_turn=self._turn_count,
            user_id=self._session_id,
            input_text=input_text,
            extracted_fact=extracted_fact,
            is_general_memory=is_general_memory,
            workspace_path=workspace_path,
        )

        if result.get("needs_clarification"):
            return json.dumps({
                "success": False,
                "needs_clarification": True,
                "clarification_prompt": result["clarification_prompt"],
                "candidates": result.get("candidates", []),
            })

        # Trigger opportunity scan after successful add
        self._trigger_opportunity_scan()

        return json.dumps({"success": True, "fact_id": result["fact_id"]})

    def _action_search(self, args: dict[str, Any], locale: str) -> str:
        """Handle search action using MemoryQueryResolver and MemoryRetriever."""
        # Extract search parameters
        query = args.get("query", "")
        # category_code takes priority over legacy category
        category_code = args.get("category_code") or args.get("category")
        # Normalize legacy FactType values to category codes
        if category_code:
            try:
                fact_type = FactType(category_code)
                category_code = fact_type_to_category_code(fact_type)
            except ValueError:
                pass  # already a category code
        person_name = args.get("person_name")
        scope = args.get("scope", "auto")
        include_history = args.get("include_history", False)
        stream_id = args.get("stream_id")
        limit = args.get("limit", 20)
        relation = args.get("relation")
        workspace_path = args.get("workspace_path")

        # Get or create owner user
        user = self._get_or_create_user(self._session_id)

        # Handle stream_id + include_history: return stream history
        if stream_id and include_history:
            try:
                sid = int(stream_id)
            except (ValueError, TypeError):
                return json.dumps({"error": "invalid stream_id"})

            history = self._retriever.get_stream_history(user["id"], sid)
            facts = []
            for h in history:
                facts.append({
                    "stream_id": str(h["stream_id"]),
                    "version_id": str(h["version_id"]),
                    "summary": h.get("summary", ""),
                    "recorded_at": h.get("recorded_at"),
                    "is_current": h.get("is_current", False),
                })
            return json.dumps({
                "facts": facts,
                "count": len(facts),
                "query": query,
                "mode": "history",
            })

        # Resolve query using MemoryQueryResolver
        resolution = self._query_resolver.resolve(
            owner_user_id=user["id"],
            query=query,
            scope=scope,
            category_code=category_code,
            person_name=person_name,
            include_history=include_history,
            workspace_path=workspace_path,
        )

        # Handle ambiguous alias resolution
        if resolution.needs_clarification:
            serialized_candidates = []
            for c in resolution.candidates:
                if isinstance(c, dict):
                    serialized_candidates.append({
                        "id": c.get("memory_subject_id", c.get("id")),
                        "display_name": c.get("display_name", ""),
                        "subject_key": c.get("subject_key"),
                        "subject_type": c.get("subject_type"),
                    })
                else:
                    # Person AliasCandidate object
                    serialized_candidates.append({
                        "id": c.person_id,
                        "display_name": c.display_name,
                    })
            return json.dumps({
                "success": False,
                "needs_clarification": True,
                "clarification_prompt": resolution.clarification_prompt,
                "candidates": serialized_candidates,
            })

        # Search using MemoryRetriever
        # For group resolution (multiple person_ids), iterate and merge
        all_results: list = []
        if resolution.subject_person_ids:
            for pid in resolution.subject_person_ids:
                # Create a copy resolution with single person_id for each iteration
                from dataclasses import replace
                person_resolution = replace(resolution, subject_person_id=pid)
                person_results = self._retriever.search_current(
                    owner_user_id=user["id"],
                    resolution=person_resolution,
                    limit=limit,
                )
                all_results.extend(person_results)
            # Deduplicate by (stream_id, version_id)
            seen: set = set()
            deduplicated: list = []
            for r in all_results:
                key = (r.stream_id, r.version_id)
                if key not in seen:
                    seen.add(key)
                    deduplicated.append(r)
            all_results = deduplicated
        else:
            all_results = self._retriever.search_current(
                owner_user_id=user["id"],
                resolution=resolution,
                limit=limit,
            )

        # Format results as facts
        facts = []
        for r in all_results:
            # Extract content text from value_json based on locale
            # value_json may be a JSON string or dict - use _parse_value_json to handle both
            value_dict = self._parse_value_json(r.value_json)
            content_raw = value_dict.get("content", "") if isinstance(value_dict, dict) else ""
            # content can be a string (from person_add basic memory) or dict (from regular add)
            if isinstance(content_raw, str):
                content_text = content_raw
            elif isinstance(content_raw, dict):
                content_text = content_raw.get(locale) or content_raw.get("en", "")
            else:
                content_text = ""
            if not content_text:
                # Fallback: use summary as content
                content_text = r.summary or ""

            # Convert category code to FactType for display
            fact_type = category_code_to_fact_type(r.category_code)

            fact = {
                "id": str(r.version_id),
                "stream_id": str(r.stream_id),
                "version_id": str(r.version_id),
                "category": fact_type.value,
                "category_code": r.category_code,
                "content": content_text,
                "summary": r.summary,
                "title": r.title,
                "tags": r.tags,
                "score": r.score,
                "match_reasons": list(r.match_reasons),
                "subject_person": {
                    "id": r.subject_person_id,
                    "display_name": r.subject_display_name,
                    "is_primary": r.subject_display_name in ("Myself", "Owner"),
                },
                "related_person": None,
                "valid_from": r.valid_from,
                "recorded_at": r.recorded_at,
                "is_current": True,
            }

            # Add semantic_score if available
            if r.semantic_score is not None:
                fact["semantic_score"] = r.semantic_score

            # Add related person if present
            if r.related_person_id is not None:
                fact["related_person"] = {
                    "id": r.related_person_id,
                    "display_name": r.related_display_name or "",
                    "is_primary": False,
                }

            facts.append(fact)

        # If include_history flag is set (via natural language or explicit param),
        # attach version history to the top result's stream
        mode = resolution.mode
        if resolution.include_history and facts:
            top = facts[0]
            history = self._retriever.get_stream_history(user["id"], int(top["stream_id"]))
            if len(history) > 1:
                top["versions"] = [
                    {
                        "version_id": str(h["version_id"]),
                        "summary": h.get("summary", ""),
                        "recorded_at": h.get("recorded_at"),
                        "is_current": h.get("is_current", False),
                    }
                    for h in history
                ]
                mode = "history"

        # LIKE fallback when FTS/semantic return no results
        if not facts and query and query.strip():
            like_facts = self._search_like_fallback(user["id"], query, locale, limit)
            if like_facts:
                facts = like_facts
                mode = "like_fallback"

        return json.dumps({
            "facts": facts,
            "count": len(facts),
            "query": query,
            "mode": mode,
            "scope": resolution.scope,
        })

    def _action_list(self, args: dict[str, Any], locale: str) -> str:
        """Handle list action using MemoryRetriever.list_current()."""
        category_code = args.get("category_code") or args.get("category")
        # Normalize legacy FactType values to category codes
        if category_code:
            try:
                fact_type = FactType(category_code)
                category_code = fact_type_to_category_code(fact_type)
            except ValueError:
                pass  # already a category code
        scope = args.get("scope", "all")
        person_name = args.get("person_name")
        limit = args.get("limit", 50)

        # Get or create owner user
        user = self._get_or_create_user(self._session_id)

        # Resolve person_name to subject_person_id if provided
        # Uses alias_resolver for full alias support (per spec section 10.1)
        subject_person_id = None
        subject_person_ids: list[int] = []
        if person_name:
            alias_res = self._alias_resolver.resolve_reference(
                user["id"], person_name, allow_group=True
            )
            if alias_res.status == "resolved":
                subject_person_id = alias_res.person_id
                scope = "person"
            elif alias_res.status == "ambiguous":
                return json.dumps({
                    "success": False,
                    "needs_clarification": True,
                    "clarification_prompt": alias_res.clarification_prompt,
                    "candidates": [
                        {"id": c.person_id, "display_name": c.display_name}
                        for c in alias_res.candidates
                    ],
                })
            elif alias_res.status == "group":
                subject_person_ids = list(alias_res.person_ids)
                scope = "person"

        # List using MemoryRetriever
        # For group resolution (multiple person_ids), iterate and merge
        all_results: list = []
        if subject_person_ids:
            for pid in subject_person_ids:
                person_results = self._retriever.list_current(
                    owner_user_id=user["id"],
                    scope="person",
                    category_code=category_code,
                    subject_person_id=pid,
                    limit=limit,
                )
                all_results.extend(person_results)
        else:
            all_results = self._retriever.list_current(
                owner_user_id=user["id"],
                scope=scope,
                category_code=category_code,
                subject_person_id=subject_person_id,
                limit=limit,
            )

        # Format results as facts
        facts = []
        for r in all_results:
            # Extract content text from value_json based on locale
            content_dict = r.value_json.get("content", {}) if isinstance(r.value_json, dict) else {}
            content_text = content_dict.get(locale) or content_dict.get("en", "")
            if not content_text:
                content_text = r.summary or ""

            fact_type = category_code_to_fact_type(r.category_code)

            fact = {
                "id": str(r.version_id),
                "stream_id": str(r.stream_id),
                "version_id": str(r.version_id),
                "category": fact_type.value,
                "category_code": r.category_code,
                "content": content_text,
                "summary": r.summary,
                "title": r.title,
                "tags": r.tags,
                "score": r.score,
                "subject_person": {
                    "id": r.subject_person_id,
                    "display_name": r.subject_display_name,
                    "is_primary": r.subject_display_name in ("Myself", "Owner"),
                },
                "related_person": None,
                "valid_from": r.valid_from,
                "recorded_at": r.recorded_at,
                "is_current": True,
            }

            if r.related_person_id is not None:
                fact["related_person"] = {
                    "id": r.related_person_id,
                    "display_name": r.related_display_name or "",
                    "is_primary": False,
                }

            facts.append(fact)

        return json.dumps({
            "facts": facts,
            "count": len(facts),
            "scope": scope,
        })

    def _action_update(self, args: dict[str, Any]) -> str:
        """Handle update action using repositories."""
        fact_id = args.get("fact_id")
        if not fact_id:
            return json.dumps({"error": "fact_id required"})

        # Get current version to build new content
        try:
            version_id = int(fact_id)
        except ValueError:
            return json.dumps({"error": "invalid fact_id"})

        current_version = self._version_repo.get_by_id(version_id)
        if not current_version:
            return json.dumps({"error": "fact not found"})

        # Merge updates with existing content
        value_json = json.loads(current_version["value_json"])
        content = value_json.get("content", {})

        if "content_en" in args:
            content["en"] = args["content_en"]
        if "content_zh" in args:
            content["zh"] = args["content_zh"]
        if "tags" in args:
            value_json["tags"] = args["tags"]

        value_json["content"] = content

        # Add new version
        self._version_repo.add(
            stream_id=current_version["stream_id"],
            operation="set",
            value_json=value_json,
            summary=content.get("en", content.get("zh", "")),
            confidence=current_version.get("confidence", 0.8),
            source_type="user_input",
        )

        # Sync FTS index (per spec section 10.5)
        self._sync_fts_for_stream(current_version["stream_id"])

        # Sync semantic index (per spec Section 9.3)
        self._sync_semantic_for_stream(current_version["stream_id"])

        # Trigger opportunity scan after update
        self._trigger_opportunity_scan(stream_id=current_version["stream_id"])

        return json.dumps({"success": True})

    def _action_remove(self, args: dict[str, Any]) -> str:
        """Handle remove action using repositories."""
        fact_id = args.get("fact_id")
        if not fact_id:
            return json.dumps({"error": "fact_id required"})

        # Get version to find stream_id
        try:
            version_id = int(fact_id)
        except ValueError:
            return json.dumps({"error": "invalid fact_id"})

        version = self._version_repo.get_by_id(version_id)
        if not version:
            return json.dumps({"error": "fact not found"})

        # Soft delete the stream
        stream_id = version["stream_id"]
        self._stream_repo.delete(stream_id)

        # Delete FTS rows for this stream (per spec section 10.6)
        self._delete_fts_for_stream(stream_id)

        # Delete semantic embedding for this stream (per spec Section 9.3)
        self._delete_semantic_for_stream(stream_id)

        # Invalidate opportunities related to this stream
        if self._opportunity_repo is not None:
            self._opportunity_repo.invalidate_by_stream(stream_id)

        return json.dumps({"success": True})

    def _action_suggest(self, args: dict[str, Any], locale: str) -> str:
        """Get proactive suggestions via tool call.

        Uses OpportunityEngine.list_suggestions() for new opportunity system,
        with fallback to old get_proactive_suggestions() for backward compatibility.
        """
        result: dict[str, Any] = {"locale": locale}

        # Try new opportunity system first
        if self._opportunity_engine is not None:
            owner_id = self._get_default_user_id()
            limit = args.get("limit", 5)
            opportunity_type = args.get("opportunity_type")
            persona_weights = self._resolve_persona_injection_weights(
                self._session_id
            )

            suggestions = self._opportunity_engine.list_suggestions(
                owner_user_id=owner_id,
                trigger="explicit",
                limit=limit,
                opportunity_type=opportunity_type,
                persona_weights=persona_weights,  # engine applies boost before selection/threshold
            )

            result["success"] = True
            result["suggestions"] = suggestions
            result["opportunities"] = suggestions  # Alias
            result["count"] = len(suggestions)
            # Backward compatible: first suggestion as plain text
            result["suggestion"] = suggestions[0].get("suggestion", "") if suggestions else ""

            # Fall back to old system if no opportunities found
            if not suggestions:
                result["fallback"] = True

        if not result.get("suggestions"):
            # Fall back to old system
            time_of_day = args.get("time_of_day", "")
            day_of_week = args.get("day_of_week", "")
            suggestion = self.get_proactive_suggestions(
                time_of_day=time_of_day,
                day_of_week=day_of_week,
            )
            result["suggestion"] = suggestion
            result["success"] = True

        return json.dumps(result)

    def _action_stats(self, args: dict[str, Any], locale: str) -> str:
        """Get memory statistics via tool call."""
        stats = self.get_memory_stats()
        return json.dumps(stats)

    def _action_evolve(self) -> str:
        """Apply memory evolution - trust decay and archival (immutable)."""
        # Evolution requires repository-based implementation
        # For now, return a stub response indicating migration needed
        return json.dumps({
            "success": True,
            "evolved_count": 0,
            "archived_count": 0,
            "decayed_count": 0,
            "message": "Evolution not yet migrated to repository layer",
        })

    def _action_consolidate(self, args: dict[str, Any], locale: str) -> str:
        """Run memory consolidation to generate observations (Hindsight-inspired)."""
        try:
            from plugins.memory.personal_assistant.memory_consolidator import MemoryConsolidator
            consolidator = MemoryConsolidator(self)
            observations = consolidator.consolidate_all()
            return json.dumps({
                "success": True,
                "observations_generated": len(observations),
                "observations": [o.to_dict() for o in observations],
            })
        except Exception as e:
            return json.dumps({"success": False, "error": str(e)})

    def _action_diagnose_query(self, args: dict[str, Any], locale: str) -> str:
        """Diagnose whether and why a query receives memory injection."""
        query = str(args.get("query", "") or "")
        session_id = str(args.get("session_id", "") or self._session_id)
        try:
            result = self._diagnose_query(query, session_id=session_id, locale=locale)
            return json.dumps(result, ensure_ascii=False, default=str)
        except Exception as e:
            logger.debug("diagnose_query failed: %s", e, exc_info=True)
            return json.dumps({"success": False, "error": str(e)})

    def _action_experience_eval(self, args: dict[str, Any], locale: str) -> str:
        """Run built-in user-experience memory scenarios."""
        try:
            from .experience_eval import run_builtin_experience_suite, seed_demo_memories

            seed_results = []
            if args.get("seed_demo", False):
                seed_results = seed_demo_memories(self)

            report = run_builtin_experience_suite(
                self,
                session_id=str(args.get("session_id", "") or "experience-eval"),
                locale=locale,
            )
            if seed_results:
                report["seeded"] = seed_results
            return json.dumps(report, ensure_ascii=False, default=str)
        except Exception as e:
            logger.debug("experience_eval failed: %s", e, exc_info=True)
            return json.dumps({"success": False, "error": str(e)})

    def _evolve_facts(self, facts: list) -> tuple:
        """Evolve facts with trust decay and archival. Returns (new_facts, evolved, archived, decayed)."""
        decay_rates = {
            FactType.HEALTH: 0.15,
            FactType.GENERAL: 0.1,
            FactType.HABIT: 0.05,
            FactType.PREFERENCE: 0.05,
            FactType.PROJECT: 0.08,
            FactType.GOAL: 0.06,
            FactType.SKILL: 0.03,
            FactType.CONTACT: 0.02,
            FactType.RELATIONSHIP: 0.04,
            FactType.CUSTOM: 0.1,
        }

        new_facts = []
        evolved_count = 0
        archived_count = 0
        decayed_count = 0

        for fact in facts:
            if not fact.is_active:
                new_facts.append(fact)
                continue

            days_since_update = (datetime.now() - fact.updated_at).days
            result = self._evolve_single_fact(fact, days_since_update, decay_rates)
            new_facts.append(result.fact)
            evolved_count += result.evolved
            archived_count += result.archived
            decayed_count += result.decayed

        return new_facts, evolved_count, archived_count, decayed_count

    def _evolve_single_fact(self, fact, days_since_update: int, decay_rates: dict):
        """Evolve a single fact. Returns named tuple with results."""
        from dataclasses import dataclass

        @dataclass
        class EvolveResult:
            fact: Any
            evolved: int
            archived: int
            decayed: int

        if days_since_update > 60:
            logger.debug("Archived fact %s (%s) - %d days old",
                        fact.id, fact.category.value, days_since_update)
            return EvolveResult(fact.archived(), 1, 1, 0)

        rate = decay_rates.get(fact.category, 0.1)
        if days_since_update > 7:
            decay_amount = rate * (days_since_update / 30)
            decayed_fact = fact.with_trust_decay(decay_amount)
            if decayed_fact.trust_score < 0.2:
                return EvolveResult(decayed_fact.archived(), 1, 1, 1)
            return EvolveResult(decayed_fact, 1, 0, 1)

        return EvolveResult(fact, 0, 0, 0)

    # --- Person Onboarding Actions ---

    def _parse_value_json(self, value_json: Any) -> dict:
        """Parse value_json which may be a JSON string or dict."""
        if value_json is None:
            return {}
        if isinstance(value_json, dict):
            return value_json
        if isinstance(value_json, str):
            try:
                return json.loads(value_json)
            except json.JSONDecodeError:
                return {}
        return {}

    def _resolve_relation_type(self, relation: str) -> str | None:
        """Resolve a relation expression to canonical relation_type.

        Uses identity_resolver's RELATION_TYPE_MAP and alias_resolver's RELATION_ALIAS_MAP.
        Returns None if the relation cannot be resolved.
        """
        from .identity_resolver import RELATION_TYPE_MAP
        from .alias_resolver import RELATION_ALIAS_MAP

        # Try direct map lookup (handles both Chinese and English keys)
        if relation in RELATION_TYPE_MAP:
            return RELATION_TYPE_MAP[relation]
        # Also check alias map
        if relation in RELATION_ALIAS_MAP:
            return RELATION_ALIAS_MAP[relation]
        return None

    # === Opportunity Actions per spec section 13.4 ===

    def _action_opportunity_list(self, args: dict[str, Any], locale: str) -> str:
        """Handle opportunity_list action - return active opportunities.

        Per spec section 13.4.
        """
        if self._opportunity_engine is None:
            return json.dumps({"success": False, "error": "Opportunity system not available"})

        owner_id = self._get_default_user_id()
        limit = args.get("limit", 5)
        trigger = args.get("trigger", "explicit")
        opportunity_type = args.get("opportunity_type")
        persona_weights = self._resolve_persona_injection_weights(self._session_id)

        suggestions = self._opportunity_engine.list_suggestions(
            owner_id,
            trigger=trigger,
            limit=limit,
            opportunity_type=opportunity_type,
            persona_weights=persona_weights,
        )

        return json.dumps({
            "success": True,
            "locale": locale,
            "count": len(suggestions),
            "opportunities": suggestions,
            "suggestions": suggestions,  # Backward compat
            "suggestion": suggestions[0].get("suggestion", "") if suggestions else "",
        })

    def _normalize_memory_for_opportunity(self, raw_row: dict) -> dict:
        """Normalize current_memory_versions row to detector-expected format.

        Transforms:
        - summary/value_json -> content (plain text)
        - category_id (int) -> category_code (string)
        - recorded_at (SQLite format) -> ISO format with T separator

        Per spec: Provider/Engine boundary must transform memory rows.
        """
        result = {
            "stream_id": raw_row.get("stream_id"),
            "version_id": raw_row.get("version_id"),
            "owner_user_id": raw_row.get("owner_user_id"),
        }

        # Extract content from summary or value_json
        content = raw_row.get("summary", "")
        if not content:
            value_json = raw_row.get("value_json", "")
            if value_json:
                try:
                    parsed = json.loads(value_json)
                    content = parsed.get("content", "")
                except (json.JSONDecodeError, TypeError):
                    pass
        result["content"] = content

        # Convert category_id (int) to category_code (string)
        category_id = raw_row.get("category_id")
        category_code = "general"  # Default
        if category_id is not None:
            category = self._category_repo.get_by_id(category_id)
            if category:
                category_code = category.get("code", "general")
        result["category_id"] = category_code

        # Convert recorded_at to ISO format with T separator
        recorded_at = raw_row.get("recorded_at", "")
        if recorded_at and "T" not in recorded_at:
            # Convert SQLite format "2026-05-18 04:09:50" to ISO "2026-05-18T04:09:50"
            recorded_at = recorded_at.replace(" ", "T")
        result["recorded_at"] = recorded_at

        return result

    def _trigger_opportunity_scan(self, stream_id: int | None = None) -> int:
        """Trigger opportunity scan after memory changes.

        Per spec: Trigger opportunity scan after add/update.
        Returns the number of opportunities found.
        """
        if self._opportunity_engine is None:
            return 0

        owner_id = self._get_default_user_id()

        # Get memories (optionally filtered by stream_id)
        if stream_id:
            cursor = self._conn.execute(
                """
                SELECT * FROM current_memory_versions
                WHERE owner_user_id = ? AND stream_id = ?
                """,
                (owner_id, stream_id)
            )
        else:
            cursor = self._conn.execute(
                """
                SELECT * FROM current_memory_versions
                WHERE owner_user_id = ?
                """,
                (owner_id,)
            )
        raw_memories = [dict(row) for row in cursor.fetchall()]

        # Normalize to detector-expected format
        memories = [self._normalize_memory_for_opportunity(row) for row in raw_memories]

        # Create context
        from datetime import datetime, timezone
        from .opportunity_models import OpportunityContext

        context = OpportunityContext(
            owner_user_id=owner_id,
            now=datetime.now(timezone.utc),
            locale=self._locale,
            capabilities=self._capability_registry.get_snapshot() if self._capability_registry else None,
        )

        # Scan and upsert
        opportunities = self._opportunity_engine.scan_and_upsert(context, memories)
        return len(opportunities)

    def _action_opportunity_scan(self, args: dict[str, Any], locale: str) -> str:
        """Handle opportunity_scan action - scan memories for opportunities.

        Per spec section 13.2.
        """
        if self._opportunity_engine is None:
            return json.dumps({"success": False, "error": "Opportunity system not available"})

        owner_id = self._get_default_user_id()

        # Get current memories from repository
        cursor = self._conn.execute(
            """
            SELECT * FROM current_memory_versions
            WHERE owner_user_id = ?
            """,
            (owner_id,)
        )
        raw_memories = [dict(row) for row in cursor.fetchall()]

        # Normalize to detector-expected format
        memories = [self._normalize_memory_for_opportunity(row) for row in raw_memories]

        # Create context
        from datetime import datetime, timezone
        from .opportunity_models import OpportunityContext

        context = OpportunityContext(
            owner_user_id=owner_id,
            now=datetime.now(timezone.utc),
            locale=locale,
            capabilities=self._capability_registry.get_snapshot() if self._capability_registry else None,
        )

        # Scan
        opportunities = self._opportunity_engine.scan_and_upsert(context, memories)

        return json.dumps({
            "success": True,
            "locale": locale,
            "scanned_count": len(memories),
            "opportunities_found": len(opportunities),
        })

    def _action_opportunity_dismiss(self, args: dict[str, Any]) -> str:
        """Handle opportunity_dismiss action."""
        if self._opportunity_repo is None:
            return json.dumps({"success": False, "error": "Opportunity system not available"})

        opportunity_id = args.get("opportunity_id")
        if not opportunity_id:
            return json.dumps({"success": False, "error": "opportunity_id required"})

        self._opportunity_repo.dismiss(opportunity_id)
        return json.dumps({"success": True})

    def _action_opportunity_accept(self, args: dict[str, Any]) -> str:
        """Handle opportunity_accept action."""
        if self._opportunity_repo is None:
            return json.dumps({"success": False, "error": "Opportunity system not available"})

        opportunity_id = args.get("opportunity_id")
        if not opportunity_id:
            return json.dumps({"success": False, "error": "opportunity_id required"})

        self._opportunity_repo.accept(opportunity_id)
        return json.dumps({"success": True})

    def _action_opportunity_snooze(self, args: dict[str, Any]) -> str:
        """Handle opportunity_snooze action."""
        if self._opportunity_repo is None:
            return json.dumps({"success": False, "error": "Opportunity system not available"})

        opportunity_id = args.get("opportunity_id")
        snooze_until_str = args.get("snooze_until")
        if not opportunity_id or not snooze_until_str:
            return json.dumps({"success": False, "error": "opportunity_id and snooze_until required"})

        from datetime import datetime, timezone
        snooze_until = datetime.fromisoformat(snooze_until_str.replace("Z", "+00:00"))

        self._opportunity_repo.snooze(opportunity_id, until=snooze_until)
        return json.dumps({"success": True})

    def _action_opportunity_complete(self, args: dict[str, Any]) -> str:
        """Handle opportunity_complete action."""
        if self._opportunity_repo is None:
            return json.dumps({"success": False, "error": "Opportunity system not available"})

        opportunity_id = args.get("opportunity_id")
        if not opportunity_id:
            return json.dumps({"success": False, "error": "opportunity_id required"})

        self._opportunity_repo.complete(opportunity_id)
        return json.dumps({"success": True})

    def _get_default_user_id(self) -> int:
        """Get the default user ID for opportunity operations."""
        owner = self._user_repo.get_by_username("owner")
        if owner:
            return owner["id"]
        return 1

    def _action_person_add(self, args: dict[str, Any], locale: str) -> str:
        """Handle person_add action - create or reuse a person profile.

        Args:
            name: Display name for the person (required)
            relation: Relation to owner (required)
            aliases: Extra aliases (optional)
            note: Basic info to store as personal_basic memory (optional)
            locale: Locale for content
            dry_run: If True, only parse without writing

        Returns:
            JSON string with success status and person details
        """
        name = args.get("name")
        relation = args.get("relation")
        aliases = args.get("aliases", [])
        note = args.get("note")
        dry_run = args.get("dry_run", False)

        if not name:
            return json.dumps({
                "success": False,
                "error": "missing_name",
                "message": "name is required",
            })

        if not relation:
            return json.dumps({
                "success": False,
                "error": "missing_relation",
                "message": "relation is required",
            })

        # Resolve relation type
        relation_type = self._resolve_relation_type(relation)
        if relation_type is None:
            from .identity_resolver import RELATION_TYPE_MAP
            from .alias_resolver import RELATION_ALIAS_MAP
            all_relations = sorted(set(RELATION_TYPE_MAP.keys()) | set(RELATION_ALIAS_MAP.keys()))
            return json.dumps({
                "success": False,
                "error": "unknown_relation",
                "message": f"Unknown relation: {relation}",
                "supported_relations": all_relations,
            })

        # Get owner
        user = self._get_or_create_user("default_user")
        owner_user_id = user["id"]

        # Get primary person
        primary_person = self._get_or_create_primary_person("default_user")

        # Resolve name via alias resolver to check for existing person
        alias_resolution = self._alias_resolver.resolve_reference(owner_user_id, name)

        person = None
        person_is_new = False
        resolution_status = alias_resolution.status

        if resolution_status == "ambiguous":
            # Return clarification without creating - MUST happen before any writes
            candidates = []
            for cand in alias_resolution.candidates:
                cand_person = self._person_repo.get_by_id(cand.person_id)
                if cand_person:
                    candidates.append({
                        "person_id": str(cand.person_id),
                        "display_name": cand_person["display_name"],
                        "matched_alias": cand.alias,
                    })
            return json.dumps({
                "success": False,
                "needs_clarification": True,
                "clarification_prompt": alias_resolution.clarification_prompt,
                "candidates": candidates,
            })

        if resolution_status == "resolved" and alias_resolution.person_id:
            # Reuse existing person
            person = self._person_repo.get_by_id(alias_resolution.person_id)
            person_is_new = False

        if person is None:
            # Creating new person - check singleton relation conflict FIRST (Bug 6)
            from .alias_resolver import RELATION_CARDINALITY
            if RELATION_CARDINALITY.get(relation_type) == "singleton":
                # Check if there's already a person with this singleton relation
                existing_rel_memories = self._stream_repo.get_current_memories(
                    owner_user_id=owner_user_id,
                    subject_person_id=primary_person["id"],
                    category_code="relationship",
                )
                for rel_mem in existing_rel_memories:
                    vj = self._parse_value_json(rel_mem.get("value_json"))
                    existing_type = vj.get("relation_type") if vj else None
                    if existing_type == relation_type:
                        # Find the existing person
                        existing_person = self._person_repo.get_by_id(rel_mem.get("related_person_id"))
                        existing_name = existing_person["display_name"] if existing_person else "someone"
                        return json.dumps({
                            "success": False,
                            "error": "singleton_relation_conflict",
                            "message": f"{relation_type} already assigned to {existing_name}. Use a future relation update command to change it.",
                        })

        # DRY RUN: return planned operations BEFORE any writes (Bug 3 fix)
        if dry_run:
            will_create_person = person is None
            will_create_aliases = will_create_person or len(aliases) > 0
            will_create_basic_memory = note is not None

            # Check if this specific relationship already exists for this person
            relationship_exists_for_type = False
            if person is not None:
                rel_streams = self._stream_repo.get_current_memories(
                    owner_user_id=owner_user_id,
                    subject_person_id=primary_person["id"],
                    category_code="relationship",
                )
                for rel_stream in rel_streams:
                    if rel_stream.get("related_person_id") == person["id"]:
                        vj = self._parse_value_json(rel_stream.get("value_json"))
                        existing_type = vj.get("relation_type") if vj else None
                        if existing_type == relation_type:
                            relationship_exists_for_type = True
                            break
            will_create_relationship = not relationship_exists_for_type

            planned_operations = [
                op for op in [
                    f"create_person: {name}" if will_create_person else f"reuse_person: {name}",
                    f"ensure_relationship: {relation_type}",
                    f"create_default_aliases" if will_create_person else None,
                    f"add_aliases: {aliases}" if aliases else None,
                    f"create_basic_memory: {note[:50]}..." if note else None,
                ] if op is not None
            ]

            return json.dumps({
                "success": True,
                "action": "person_add",
                "dry_run": True,
                "person": {
                    "id": str(person["id"]) if person else None,
                    "display_name": name,
                    "is_primary": False,
                    "is_new": will_create_person,
                },
                "relation": {
                    "relation_type": relation_type,
                    "relation_alias": relation,
                    "relationship_stream_id": None,
                    "is_new": will_create_relationship,
                },
                "aliases": [],
                "warnings": [],
                "planned_operations": planned_operations,
            })

        # Check for relationship conflict BEFORE any writes (Bug 5)
        # Check if this existing person already has a different relation type
        if person is not None:
            existing_rel_memories = self._stream_repo.get_current_memories(
                owner_user_id=owner_user_id,
                subject_person_id=primary_person["id"],
                category_code="relationship",
            )
            for rel_mem in existing_rel_memories:
                if rel_mem.get("related_person_id") == person["id"]:
                    vj = self._parse_value_json(rel_mem.get("value_json"))
                    existing_type = vj.get("relation_type") if vj else None
                    if existing_type and existing_type != relation_type:
                        return json.dumps({
                            "success": False,
                            "error": "relationship_conflict",
                            "message": f"{name} already has relation_type={existing_type}. Use a future relation update command to change it.",
                        })

        if person is None:
            # Create new person
            person = self._person_repo.create(
                owner_user_id=owner_user_id,
                display_name=name,
                is_primary=False,
            )
            person_is_new = True

            # Create default aliases for new person
            self._alias_resolver.ensure_default_aliases_for_person(
                owner_user_id=owner_user_id,
                person_id=person["id"],
                display_name=name,
                relation_type=relation_type,
                relation_alias=relation,
                source_type="system",
            )

        # Add explicit aliases
        added_aliases = []
        for alias_text in aliases:
            try:
                self._alias_resolver._alias_repo.get_or_create(
                    owner_user_id=owner_user_id,
                    person_id=person["id"],
                    alias=alias_text,
                    alias_type="nickname",
                )
                added_aliases.append({"alias": alias_text, "alias_type": "nickname"})
            except Exception:
                pass  # Ignore duplicate alias errors

        # Ensure relationship memory exists (Bug 4 fix: create if missing for existing person)
        relationship_stream_id = None
        relationship_is_new = False

        # First check if relationship already exists
        rel_streams = self._stream_repo.get_current_memories(
            owner_user_id=owner_user_id,
            subject_person_id=primary_person["id"],
            category_code="relationship",
        )
        for rel_stream in rel_streams:
            if rel_stream.get("related_person_id") == person["id"]:
                relationship_stream_id = str(rel_stream.get("stream_id"))
                break
        relationship_is_new = relationship_stream_id is None

        if relationship_is_new:
            # Create relationship memory (for both new and existing persons without relationship)
            rel_stream = self._ensure_relationship_memory(
                owner_user_id=owner_user_id,
                primary_person_id=primary_person["id"],
                related_person_id=person["id"],
                relation_type=relation_type,
                relation_alias=relation,
            )
            if rel_stream:
                relationship_stream_id = str(rel_stream["id"])

        # Create basic memory if note provided
        basic_memory = None
        if note:
            basic_memory = self._ensure_person_basic_memory(
                owner_user_id=owner_user_id,
                person_id=person["id"],
                note=note,
                locale=locale,
            )

        # Build alias list for response
        all_aliases = []
        person_aliases = self._alias_resolver._alias_repo.list_by_person(owner_user_id, person["id"], active_only=True)
        for pa in person_aliases:
            all_aliases.append({
                "alias": pa["alias"],
                "alias_type": pa["alias_type"],
            })

        result = {
            "success": True,
            "action": "person_add",
            "person": {
                "id": str(person["id"]),
                "display_name": person["display_name"],
                "is_primary": person.get("is_primary", False),
                "is_new": person_is_new,
            },
            "relation": {
                "relation_type": relation_type,
                "relation_alias": relation,
                "relationship_stream_id": relationship_stream_id,
                "is_new": relationship_is_new,
            },
            "aliases": all_aliases,
            "warnings": [],
        }

        if basic_memory:
            result["basic_memory"] = basic_memory

        return json.dumps(result)

    def _ensure_person_basic_memory(
        self,
        owner_user_id: int,
        person_id: int,
        note: str,
        locale: str = "zh",
    ) -> dict | None:
        """Ensure a personal_basic memory exists for a person with the given note.

        If a personal_basic stream exists with different content, creates a new version.
        """
        # Get or create stream
        category = self._category_repo.get_by_code("personal_basic")
        if category is None:
            return None

        stream_key = f"person_profile.basic.{person_id}"
        title = note[:50] if len(note) > 50 else note

        # Check if stream exists
        existing_streams = self._stream_repo.get_current_memories(
            owner_user_id=owner_user_id,
            subject_person_id=person_id,
            category_code="personal_basic",
        )

        value_json = {
            "content": note,
            "tags": ["person_profile"],
            "trust_score": 1.0,
            "source_type": "manual_cli",
        }

        if existing_streams:
            # Check if content is the same
            existing = existing_streams[0]
            stream_id = existing["stream_id"]
            version_id = existing.get("version_id")

            # value_json from current_memory_versions is a JSON string
            existing_value = existing.get("value_json", "{}")
            if isinstance(existing_value, str):
                try:
                    existing_value = json.loads(existing_value)
                except json.JSONDecodeError:
                    existing_value = {}
            existing_content = existing_value.get("content") if existing_value else None

            if existing_content == note:
                # Same content, don't create duplicate
                return {
                    "stream_id": str(stream_id),
                    "version_id": str(version_id) if version_id else str(stream_id),
                    "is_new": False,
                }
            # Different content - create new version
            version = self._version_repo.add(
                stream_id=stream_id,
                operation="set",
                value_json=value_json,
                summary=title,
                confidence=1.0,
                source_type="manual_cli",
                observed_at=datetime.now().isoformat(),
            )
            self._sync_fts_for_stream(stream_id)
            self._sync_semantic_for_stream(stream_id)
            return {
                "stream_id": str(stream_id),
                "version_id": str(version["id"]),
                "is_new": True,
            }
        else:
            # Create new stream
            result = self._stream_repo.create(
                owner_user_id=owner_user_id,
                subject_person_id=person_id,
                category_id=category["id"],
                stream_key=stream_key,
                title=title,
                value_json=value_json,
                summary=title,
            )
            if result:
                result_stream_id = result.get("id") or result.get("stream_id")
                self._sync_fts_for_stream(result_stream_id)
                self._sync_semantic_for_stream(result_stream_id)
                return {
                    "stream_id": str(result_stream_id),
                    "version_id": str(result.get("version_id") or result_stream_id),
                    "is_new": True,
                }
        return None

    def _action_person_list(self, args: dict[str, Any], locale: str) -> str:
        """Handle person_list action - list non-primary persons.

        Args:
            relation: Filter by relation type (optional)
            query: Filter by display_name/alias (optional)
            include_aliases: Include alias list (optional)
            limit: Max results (default 50)
            locale: Locale

        Returns:
            JSON string with list of persons
        """
        relation_filter = args.get("relation")
        query_filter = args.get("query")
        include_aliases = args.get("include_aliases", False)
        limit = args.get("limit", 50)

        # Get owner
        user = self._get_or_create_user("default_user")
        owner_user_id = user["id"]

        # Get all non-primary persons
        all_persons = self._person_repo.list_by_owner(owner_user_id)
        non_primary = [p for p in all_persons if not p.get("is_primary")]

        # Get primary person id for relationship lookup
        primary_person = self._get_or_create_primary_person("default_user")

        results = []
        for person in non_primary[:limit]:
            person_id = person["id"]

            # Get relationship info
            rel_memories = self._stream_repo.get_current_memories(
                owner_user_id=owner_user_id,
                subject_person_id=primary_person["id"],
                category_code="relationship",
            )
            rel_type = None
            rel_aliases = []
            for rel_mem in rel_memories:
                if rel_mem.get("related_person_id") == person_id:
                    vj = self._parse_value_json(rel_mem.get("value_json"))
                    rel_type = vj.get("relation_type") if vj else None
                    break

            # Filter by relation if specified
            if relation_filter:
                resolved_rel = self._resolve_relation_type(relation_filter)
                if resolved_rel and rel_type != resolved_rel:
                    continue

            # Get basic memory summary
            basic_memories = self._stream_repo.get_current_memories(
                owner_user_id=owner_user_id,
                subject_person_id=person_id,
                category_code="personal_basic",
            )
            latest_basic_summary = None
            if basic_memories:
                latest = basic_memories[0]
                vj = self._parse_value_json(latest.get("value_json"))
                latest_basic_summary = vj.get("content", latest.get("summary")) if vj else latest.get("summary")

            # Get aliases
            person_aliases = []
            alias_count = 0
            if include_aliases or query_filter:
                person_aliases = self._alias_resolver._alias_repo.list_by_person(
                    owner_user_id, person_id, active_only=True
                )
                alias_count = len(person_aliases)

            # Filter by query if specified
            if query_filter:
                q = query_filter.lower()
                name_match = q in person["display_name"].lower() if person["display_name"] else False
                alias_match = any(q in pa["alias"].lower() for pa in person_aliases) if person_aliases else False
                if not (name_match or alias_match):
                    continue

            entry = {
                "id": str(person_id),
                "display_name": person["display_name"],
                "is_primary": person.get("is_primary", 0),
                "relation_type": rel_type,
                "relation_aliases": rel_aliases,
                "latest_basic_summary": latest_basic_summary,
                "memory_count": len(basic_memories),
            }

            if include_aliases:
                entry["aliases"] = [pa["alias"] for pa in person_aliases]
                entry["alias_count"] = alias_count

            results.append(entry)

        return json.dumps({
            "success": True,
            "persons": results,
            "count": len(results),
        })

    def _action_person_show(self, args: dict[str, Any], locale: str) -> str:
        """Handle person_show action - show a specific person profile.

        Args:
            name: Name or alias to resolve (mutually exclusive with id)
            id: Person ID directly (mutually exclusive with name)
            include_memories: Include memory streams (optional)
            include_history: Include version history (optional)
            locale: Locale

        Returns:
            JSON string with person details
        """
        name = args.get("name")
        person_id = args.get("id")
        include_memories = args.get("include_memories", False)
        include_history = args.get("include_history", False)

        if not name and not person_id:
            return json.dumps({
                "success": False,
                "error": "missing_parameter",
                "message": "Either name or id is required",
            })

        if name and person_id:
            return json.dumps({
                "success": False,
                "error": "conflicting_parameters",
                "message": "Cannot specify both name and id",
            })

        # Get owner
        user = self._get_or_create_user("default_user")
        owner_user_id = user["id"]

        # Resolve person
        target_person = None
        if person_id:
            target_person = self._person_repo.get_by_id(int(person_id))
        else:
            # Resolve via alias
            alias_resolution = self._alias_resolver.resolve_reference(owner_user_id, name)
            if alias_resolution.status == "ambiguous":
                candidates = []
                for cand in alias_resolution.candidates:
                    cand_person = self._person_repo.get_by_id(cand.person_id)
                    if cand_person:
                        candidates.append({
                            "person_id": str(cand.person_id),
                            "display_name": cand_person["display_name"],
                            "matched_alias": cand.alias,
                        })
                return json.dumps({
                    "success": False,
                    "needs_clarification": True,
                    "clarification_prompt": alias_resolution.clarification_prompt,
                    "candidates": candidates,
                })
            if alias_resolution.status == "resolved" and alias_resolution.person_id:
                target_person = self._person_repo.get_by_id(alias_resolution.person_id)

        if target_person is None:
            return json.dumps({
                "success": False,
                "error": "person_not_found",
                "message": f"Person not found: {name or person_id}",
            })

        # Get primary person
        primary_person = self._get_or_create_primary_person("default_user")

        # Get aliases
        person_aliases = self._alias_resolver._alias_repo.list_by_person(
            owner_user_id, target_person["id"], active_only=True
        )

        # Get relationships
        relationships = []
        if target_person["id"] != primary_person["id"]:
            # Get relationship memories where this person is the related person
            rel_memories = self._stream_repo.get_current_memories(
                owner_user_id=owner_user_id,
                subject_person_id=primary_person["id"],
                category_code="relationship",
            )
            for rel_mem in rel_memories:
                if rel_mem.get("related_person_id") == target_person["id"]:
                    vj = self._parse_value_json(rel_mem.get("value_json"))
                    relationships.append({
                        "stream_id": str(rel_mem.get("stream_id")),
                        "subject_person": primary_person["display_name"],
                        "related_person": target_person["display_name"],
                        "relation_type": vj.get("relation_type") if vj else None,
                        "status": vj.get("status", "active") if vj else "active",
                    })

        # Get memories
        memories = []
        if include_memories:
            all_memories = self._stream_repo.get_current_memories(
                owner_user_id=owner_user_id,
                subject_person_id=target_person["id"],
            )
            for mem in all_memories:
                vj = self._parse_value_json(mem.get("value_json"))
                mem_entry = {
                    "stream_id": str(mem.get("stream_id")),
                    "version_id": str(mem.get("version_id")),
                    "category": mem.get("category_code"),
                    "content": vj.get("content", mem.get("summary")) if vj else mem.get("summary"),
                }
                memories.append(mem_entry)

        return json.dumps({
            "success": True,
            "person": {
                "id": str(target_person["id"]),
                "display_name": target_person["display_name"],
                "is_primary": target_person.get("is_primary", False),
            },
            "aliases": [
                {"alias": pa["alias"], "alias_type": pa["alias_type"]}
                for pa in person_aliases
            ],
            "relationships": relationships,
            "memories": memories,
        })

    def shutdown(self) -> None:
        """Close database connection on shutdown."""
        if self._conn:
            self._conn.close()
            self._conn = None
        logger.info("PersonalAssistantProvider shutdown")

    # --- Memory Evolution ---

    def _apply_trust_decay(self) -> None:
        """Apply trust decay to facts based on category and time since update (immutable)."""
        # Deprecated: Migration to repository layer pending
        pass

    def _cleanup_duplicates(self) -> None:
        """Remove duplicate or very similar facts."""
        # Deprecated: Migration to repository layer pending
        pass

    def get_memory_stats(self) -> dict[str, Any]:
        """Return memory statistics from repositories."""
        if not self._initialized:
            return {"total": 0, "by_category": {}}

        try:
            user = self._get_or_create_user(self._session_id)
            person = self._get_or_create_primary_person(self._session_id)

            streams = self._stream_repo.get_current_memories(
                owner_user_id=user["id"],
                subject_person_id=person["id"],
            )

            by_category: dict[str, int] = {}
            total_trust = 0.0
            count = 0

            for stream in streams:
                version = self._version_repo.get_current(stream["stream_id"])
                if version:
                    value_json = json.loads(version["value_json"])
                    category_code = stream.get("category_code", "general")
                    # Convert category code back to old FactType value for display
                    fact_type = category_code_to_fact_type(category_code)
                    cat = fact_type.value
                    by_category[cat] = by_category.get(cat, 0) + 1
                    total_trust += value_json.get("trust_score", 0.8)
                    count += 1

            return {
                "total": count,
                "total_turns": self._turn_count,
                "by_category": by_category,
                "avg_trust": total_trust / count if count > 0 else 0,
            }
        except Exception as e:
            logger.error(f"Error getting memory stats: {e}")
            return {"total": 0, "by_category": {}}

    # === Opportunity Action Methods per spec section 12 ===

    def _action_opportunity_action_plan(self, args: dict[str, Any]) -> str:
        """Handle opportunity_action_plan action."""
        try:
            opportunity_id = args.get("opportunity_id")
            if not opportunity_id:
                return json.dumps({"success": False, "error": "opportunity_id required"})

            result = self.opportunity_action_plan(opportunity_id=opportunity_id)
            return json.dumps(result, ensure_ascii=False, default=str)
        except Exception as e:
            logger.error(f"Error in opportunity_action_plan: {e}")
            return json.dumps({"success": False, "error": str(e)})

    def _action_opportunity_action_list(self, args: dict[str, Any]) -> str:
        """Handle opportunity_action_list action."""
        try:
            opportunity_id = args.get("opportunity_id")
            include_terminal = args.get("include_terminal", True)

            result = self.opportunity_action_list(
                opportunity_id=opportunity_id,
                include_terminal=include_terminal,
            )
            return json.dumps(result, ensure_ascii=False, default=str)
        except Exception as e:
            logger.error(f"Error in opportunity_action_list: {e}")
            return json.dumps({"success": False, "error": str(e)})

    def _action_opportunity_action_confirm(self, args: dict[str, Any]) -> str:
        """Handle opportunity_action_confirm action."""
        try:
            action_id = args.get("action_id")
            confirm = args.get("confirm", True)

            if not action_id:
                return json.dumps({"success": False, "error": "action_id required"})

            result = self.opportunity_action_confirm(
                action_id=int(action_id),
                confirm=confirm,
            )
            return json.dumps(result, ensure_ascii=False, default=str)
        except Exception as e:
            logger.error(f"Error in opportunity_action_confirm: {e}")
            return json.dumps({"success": False, "error": str(e)})

    def _action_opportunity_action_execute(self, args: dict[str, Any]) -> str:
        """Handle opportunity_action_execute action."""
        try:
            action_id = args.get("action_id")
            confirm = args.get("confirm", False)

            if not action_id:
                return json.dumps({"success": False, "error": "action_id required"})

            result = self.opportunity_action_execute(
                action_id=int(action_id),
                confirm=confirm,
            )
            return json.dumps(result, ensure_ascii=False, default=str)
        except Exception as e:
            logger.error(f"Error in opportunity_action_execute: {e}")
            return json.dumps({"success": False, "error": str(e)})

    def _action_opportunity_action_cancel(self, args: dict[str, Any]) -> str:
        """Handle opportunity_action_cancel action."""
        try:
            action_id = args.get("action_id")

            if not action_id:
                return json.dumps({"success": False, "error": "action_id required"})

            result = self.opportunity_action_cancel(action_id=int(action_id))
            return json.dumps(result, ensure_ascii=False, default=str)
        except Exception as e:
            logger.error(f"Error in opportunity_action_cancel: {e}")
            return json.dumps({"success": False, "error": str(e)})

    # ---- Persona action handlers (spec section 14.1) ----

    def _action_persona_list(self, args: dict[str, Any]) -> str:
        """Handle persona_list action."""
        if self._persona_repo is None:
            return json.dumps({"success": False, "error": "persona_not_available"})
        try:
            include_inactive = args.get("include_inactive", False)
            owner_id = self._get_default_user_id()

            if include_inactive:
                personas = self._persona_repo.list_personas(owner_user_id=owner_id)
            else:
                personas = self._persona_repo.list_personas(owner_user_id=owner_id)
                personas = [p for p in personas if p.get("is_active", 1) == 1]

            # Format for API response (spec section 14.1)
            result = []
            for p in personas:
                style_defaults = self._safe_parse_json(p.get("style_defaults_json", "{}"))
                entry = {
                    "key": p["persona_key"],
                    "display_name": p["display_name"],
                    "description": p.get("description", ""),
                    "is_default": p.get("is_default", 0) == 1,
                    "style": style_defaults,
                }
                result.append(entry)

            return json.dumps({"success": True, "personas": result},
                              ensure_ascii=False, default=str)
        except Exception as e:
            logger.error("Error in persona_list: %s", e)
            return json.dumps({"success": False, "error": str(e)})

    def _action_persona_get(self, args: dict[str, Any]) -> str:
        """Handle persona_get action."""
        if self._persona_repo is None:
            return json.dumps({"success": False, "error": "persona_not_available"})
        try:
            persona_key = args.get("persona_key")
            if not persona_key:
                return json.dumps({"success": False, "error": "persona_key required"})

            owner_id = self._get_default_user_id()
            db_persona = self._persona_repo.get_persona(persona_key)
            if db_persona is None:
                return json.dumps({"success": False, "error": "persona_not_found"})

            profile = get_builtin_profile(persona_key)
            if profile is not None:
                overrides = self._persona_repo.get_style_overrides(owner_id, persona_key)
                merged = merge_profile(profile, overrides)
                policy = merged.policy

                # Format response (spec section 14.1)
                high_cats = [k for k, v in policy.baseline_category_weights.items() if v >= 0.7]
                entry = {
                    "key": merged.key,
                    "display_name": merged.display_name,
                    "description": merged.description,
                    "is_builtin": db_persona.get("is_builtin", 0) == 1,
                    "is_default": False,
                    "style": {
                        "tone": merged.style.tone,
                        "verbosity": merged.style.verbosity,
                        "initiative": merged.style.initiative,
                        "user_address": merged.style.user_address,
                    },
                    "policy_summary": {
                        "high_priority_categories": high_cats,
                        "baseline_limit": policy.baseline_limit,
                        "dynamic_limit": policy.dynamic_limit,
                    },
                }

                # Check if this is default
                default_p = self._persona_repo.get_default_persona(owner_id)
                if default_p is not None and default_p["persona_key"] == persona_key:
                    entry["is_default"] = True

                return json.dumps({"success": True, "persona": entry},
                                  ensure_ascii=False, default=str)
            else:
                return json.dumps({
                    "success": True,
                    "persona": {
                        "key": persona_key,
                        "display_name": db_persona.get("display_name", persona_key),
                    },
                }, ensure_ascii=False, default=str)
        except Exception as e:
            logger.error("Error in persona_get: %s", e)
            return json.dumps({"success": False, "error": str(e)})

    def _action_persona_set(self, args: dict[str, Any]) -> str:
        """Handle persona_set action."""
        if self._persona_repo is None:
            return json.dumps({"success": False, "error": "persona_not_available"})
        try:
            persona_key = args.get("persona_key")
            persona_scope = args.get("persona_scope", "default")
            session_id = args.get("session_id", self._session_id)
            apply_now = args.get("apply_now", False)

            if not persona_key:
                return json.dumps({"success": False, "error": "persona_key required"})

            if not self._check_persona_exists(persona_key):
                return json.dumps({
                    "success": False,
                    "error": "persona_not_found",
                    "message": f"Persona '{persona_key}' does not exist",
                })

            if apply_now:
                return json.dumps({
                    "success": False,
                    "error": "unsupported_apply_now",
                    "message": "Apply-now not supported in MVP. Will take effect next session.",
                })

            owner_id = self._get_default_user_id()

            if persona_scope == "default":
                self._persona_repo.set_default_persona(owner_id, persona_key)
                return json.dumps({
                    "success": True,
                    "persona_key": persona_key,
                    "persona_scope": "default",
                    "message": f"Default persona set to {persona_key}",
                }, ensure_ascii=False)
            elif persona_scope in ("session", "next_session"):
                self._persona_repo.set_session_persona(
                    owner_user_id=owner_id,
                    session_id=session_id,
                    persona_key=persona_key,
                )
                return json.dumps({
                    "success": True,
                    "persona_key": persona_key,
                    "persona_scope": persona_scope,
                    "session_id": session_id,
                    "message": f"Session persona set to {persona_key}",
                }, ensure_ascii=False)
            else:
                return json.dumps({"success": False, "error": f"Invalid persona_scope: {persona_scope}"})
        except ValueError as e:
            return json.dumps({"success": False, "error": str(e)})
        except Exception as e:
            logger.error("Error in persona_set: %s", e)
            return json.dumps({"success": False, "error": str(e)})

    def _action_persona_update_style(self, args: dict[str, Any]) -> str:
        """Handle persona_update_style action.

        Per spec section 14.1: updates style overrides for a persona.
        Safety boundaries cannot be overridden (spec section 18.2).
        """
        if self._persona_repo is None:
            return json.dumps({"success": False, "error": "persona_not_available"})
        try:
            persona_key = args.get("persona_key")
            style = args.get("style", {})

            if not persona_key:
                return json.dumps({"success": False, "error": "persona_key required"})

            if not self._check_persona_exists(persona_key):
                return json.dumps({
                    "success": False,
                    "error": "persona_not_found",
                    "message": f"Persona '{persona_key}' does not exist",
                })

            if not style:
                return json.dumps({"success": False, "error": "style required"})

            # Whitelist allowed fields (spec section 14.1)
            allowed_fields = {
                "tone", "verbosity", "initiative", "user_address",
                "closeness", "custom_instructions",
            }
            unknown = [k for k in style if k not in allowed_fields]
            if unknown:
                return json.dumps({
                    "success": False,
                    "error": "unsupported_style_field",
                    "message": (
                        f"Unsupported style field(s): {', '.join(unknown)}. "
                        f"Allowed: {', '.join(sorted(allowed_fields))}"
                    ),
                })
            filtered = {k: v for k, v in style.items() if k in allowed_fields}
            if not filtered:
                return json.dumps({
                    "success": False,
                    "error": "no_valid_fields",
                    "message": f"Allowed fields: {', '.join(sorted(allowed_fields))}",
                })

            owner_id = self._get_default_user_id()
            result = self._persona_repo.update_style_overrides(
                owner_id, persona_key, filtered,
            )

            return json.dumps({
                "success": True,
                "persona_key": persona_key,
                "updated_fields": list(filtered.keys()),
            }, ensure_ascii=False, default=str)
        except Exception as e:
            logger.error("Error in persona_update_style: %s", e)
            return json.dumps({"success": False, "error": str(e)})

    def _action_persona_reset(self, args: dict[str, Any]) -> str:
        """Handle persona_reset action - restore factory defaults."""
        if self._persona_repo is None:
            return json.dumps({"success": False, "error": "persona_not_available"})
        try:
            persona_key = args.get("persona_key")
            if not persona_key:
                return json.dumps({"success": False, "error": "persona_key required"})

            if not self._check_persona_exists(persona_key):
                return json.dumps({
                    "success": False,
                    "error": "persona_not_found",
                    "message": f"Persona '{persona_key}' does not exist",
                })

            owner_id = self._get_default_user_id()
            result = self._persona_repo.reset_persona(owner_id, persona_key)
            return json.dumps(result, ensure_ascii=False, default=str)
        except ValueError as e:
            return json.dumps({"success": False, "error": str(e)})
        except Exception as e:
            logger.error("Error in persona_reset: %s", e)
            return json.dumps({"success": False, "error": str(e)})

    def _action_persona_create(self, args: dict[str, Any]) -> str:
        """Handle persona_create action - create custom persona."""
        if self._persona_repo is None:
            return json.dumps({"success": False, "error": "persona_not_available"})
        try:
            persona_key = args.get("persona_key")
            display_name = args.get("display_name")
            description = args.get("description", "")
            base_prompt = args.get("base_prompt", "")
            tone = args.get("tone", "neutral")
            verbosity = args.get("verbosity", "medium")
            initiative = args.get("initiative", "moderate")

            if not persona_key or not display_name:
                return json.dumps({
                    "success": False,
                    "error": "persona_key and display_name required",
                })

            result = self._persona_repo.create_persona(
                persona_key=persona_key,
                display_name=display_name,
                description=description,
                base_prompt=base_prompt,
                tone=tone,
                verbosity=verbosity,
                initiative=initiative,
            )
            return json.dumps({
                "success": True,
                "persona_key": persona_key,
                "display_name": display_name,
                "is_builtin": False,
                "message": f"Custom persona '{persona_key}' created",
            }, ensure_ascii=False, default=str)
        except ValueError as e:
            return json.dumps({"success": False, "error": str(e)})
        except Exception as e:
            logger.error("Error in persona_create: %s", e)
            return json.dumps({"success": False, "error": str(e)})

    def _action_persona_delete(self, args: dict[str, Any]) -> str:
        """Handle persona_delete action - delete custom persona."""
        if self._persona_repo is None:
            return json.dumps({"success": False, "error": "persona_not_available"})
        try:
            persona_key = args.get("persona_key")
            if not persona_key:
                return json.dumps({"success": False, "error": "persona_key required"})

            persona = self._persona_repo.get_persona(persona_key)
            if persona is None:
                return json.dumps({
                    "success": False,
                    "error": "persona_not_found",
                })

            if persona.get("is_builtin", 1):
                return json.dumps({
                    "success": False,
                    "error": "cannot_delete_builtin",
                    "message": "Builtin personas cannot be deleted. Use persona_reset to restore defaults.",
                })

            owner_id = self._get_default_user_id()
            result = self._persona_repo.reset_persona(owner_id, persona_key)
            return json.dumps(result, ensure_ascii=False, default=str)
        except ValueError as e:
            return json.dumps({"success": False, "error": str(e)})
        except Exception as e:
            logger.error("Error in persona_delete: %s", e)
            return json.dumps({"success": False, "error": str(e)})

    def _action_persona_preview(self, args: dict[str, Any]) -> str:
        """Handle persona_preview action.

        Per spec section 14.1: preview persona injection content
        without changing state.
        """
        if self._persona_repo is None or self._persona_context_builder is None:
            return json.dumps({"success": False, "error": "persona_not_available"})
        try:
            persona_key = args.get("persona_key")
            limit = args.get("limit", 8)

            if not persona_key:
                return json.dumps({"success": False, "error": "persona_key required"})

            if not self._check_persona_exists(persona_key):
                return json.dumps({
                    "success": False,
                    "error": "persona_not_found",
                    "message": f"Persona '{persona_key}' does not exist",
                })

            profile = get_builtin_profile(persona_key)
            if profile is None:
                # Build PersonaProfile from DB for custom personas
                db_persona = self._persona_repo.get_persona(persona_key)
                if db_persona is None:
                    return json.dumps({"success": False, "error": "persona_not_found"})
                profile = _profile_from_db(db_persona)

            owner_id = self._get_default_user_id()

            # Apply any user overrides
            overrides = self._persona_repo.get_style_overrides(owner_id, persona_key)
            merged = merge_profile(profile, overrides)

            # Build blocks
            persona_block = self._persona_context_builder.build_persona_block(
                merged, locale=self._locale,
            )
            baseline_block = self._persona_context_builder.build_baseline_memory_block(
                owner_id, merged, self._conn, limit=limit,
            )

            # Parse baseline memories for structured output
            import re
            baseline_memories = []
            memory_pattern = re.compile(r"- \[([^\]]+)\] (.+)")
            for line in baseline_block.split("\n"):
                match = memory_pattern.match(line)
                if match:
                    baseline_memories.append({
                        "label": match.group(1),
                        "content": match.group(2),
                        "score": 0.0,
                    })

            rendered = f"{persona_block}\n\n{baseline_block}"

            return json.dumps({
                "success": True,
                "persona_context": persona_block,
                "baseline_memories": baseline_memories,
                "rendered": rendered,
            }, ensure_ascii=False, default=str)
        except Exception as e:
            logger.error("Error in persona_preview: %s", e)
            return json.dumps({"success": False, "error": str(e)})

    def _action_persona_status(self, args: dict[str, Any]) -> str:
        """Handle persona_status action.

        Per spec section 6.4: returns effective persona, source,
        style, memory_focus, and cache note.
        """
        if self._persona_repo is None:
            return json.dumps({"success": False, "error": "persona_not_available"})
        try:
            session_id = args.get("session_id", self._session_id)
            include_weights = args.get("include_weights", False)
            include_style = args.get("include_style", False)

            owner_id = self._get_default_user_id()

            # Resolve effective persona
            effective = self._persona_repo.get_effective_persona(owner_id, session_id)
            if effective is None:
                return json.dumps({
                    "success": False,
                    "error": "no_persona_configured",
                    "message": "No persona configured. Use persona_set to configure one.",
                })

            persona_key = effective["persona_key"]

            # Determine source (session vs default)
            session_p = self._persona_repo.get_session_persona(owner_id, session_id)
            if session_p is not None:
                source = "session"
                effective_now = True
            else:
                source = "default"
                effective_now = False

            result: dict[str, Any] = {
                "success": True,
                "persona_key": persona_key,
                "source": source,
                "session_id": session_id,
                "effective_now": effective_now,
                "prompt_cache_note": (
                    "Persona changes apply next session unless explicitly supported."
                ),
            }

            # Style override
            if include_style:
                profile = get_builtin_profile(persona_key)
                if profile is not None:
                    overrides = self._persona_repo.get_style_overrides(owner_id, persona_key)
                    merged = merge_profile(profile, overrides)
                    result["style"] = {
                        "tone": merged.style.tone,
                        "verbosity": merged.style.verbosity,
                        "initiative": merged.style.initiative,
                        "user_address": merged.style.user_address,
                        "closeness": merged.style.closeness,
                    }

            # Memory focus weights
            if include_weights:
                profile = get_builtin_profile(persona_key)
                if profile is not None:
                    overrides = self._persona_repo.get_style_overrides(owner_id, persona_key)
                    merged = merge_profile(profile, overrides)
                    weights = dict(merged.policy.dynamic_category_weights)
                    # Map numeric weights to labels
                    focus = {}
                    for k, v in weights.items():
                        if v >= 0.8:
                            focus[k] = "high"
                        elif v >= 0.5:
                            focus[k] = "medium"
                        else:
                            focus[k] = "low"
                    result["memory_focus"] = focus

            return json.dumps(result, ensure_ascii=False, default=str)
        except Exception as e:
            logger.error("Error in persona_status: %s", e)
            return json.dumps({"success": False, "error": str(e)})

    @staticmethod
    def _safe_parse_json(raw: str) -> dict:
        """Parse JSON safely, returning empty dict on failure."""
        if not raw:
            return {}
        try:
            return json.loads(raw) if isinstance(raw, str) else raw
        except (json.JSONDecodeError, TypeError):
            return {}

    def _check_persona_exists(self, persona_key: str) -> bool:
        """Check if a persona exists in the database."""
        if self._persona_repo is None:
            return False
        return self._persona_repo.get_persona(persona_key) is not None


    # Public API methods for opportunity actions

    def opportunity_action_plan(self, *, opportunity_id: int) -> dict:
        """Plan actions from an opportunity.

        Per spec section 12.3: input opportunity_id, output actions list.
        """
        if self._action_repo is None or self._action_planner is None:
            return {"success": False, "error": {"code": "action_system_not_available"}}

        if self._opportunity_repo is None:
            return {"success": False, "error": {"code": "action_system_not_available"}}

        # Get the opportunity
        opp = self._opportunity_repo.get(opportunity_id)
        if opp is None:
            return {"success": False, "error": {"code": "opportunity_not_found"}}

        # Check if opportunity is active
        if opp.status in ("dismissed", "completed", "expired", "invalidated"):
            return {
                "success": False,
                "error": {
                    "code": "opportunity_not_active",
                    "status": opp.status,
                },
            }

        # Plan actions with current capability snapshot
        capabilities = self._capability_registry.get_snapshot() if self._capability_registry else None
        candidates = self._action_planner.plan(
            opp,
            capabilities=capabilities,
            locale="zh",
        )

        if not candidates:
            return {
                "success": True,
                "opportunity_id": opportunity_id,
                "actions": [],
                "message": "No actions can be planned for this opportunity",
            }

        # Persist candidates
        actions = []
        for candidate in candidates:
            action = self._action_repo.upsert_candidate(candidate)
            actions.append({
                "id": action.id,
                "action_type": action.action_type,
                "status": action.status,
                "title": action.title,
                "confirmation_prompt": action.confirmation_prompt,
                "required_capabilities": list(action.required_capabilities),
                "missing_capabilities": list(action.missing_capabilities),
                "risk_level": action.risk_level,
                "action_level": action.action_level,
                "execution_mode": action.execution_mode,
            })

        return {
            "success": True,
            "opportunity_id": opportunity_id,
            "actions": actions,
            "recommended_action_id": actions[0]["id"] if actions else None,
        }

    def opportunity_action_list(
        self,
        *,
        opportunity_id: int | None = None,
        include_terminal: bool = True,
    ) -> dict:
        """List opportunity actions.

        Per spec section 12.4.
        """
        if self._action_repo is None:
            return {"success": False, "error": {"code": "action_system_not_available"}}

        if opportunity_id:
            actions = self._action_repo.list_for_opportunity(
                opportunity_id,
                include_terminal=include_terminal,
            )
        else:
            owner_user_id = self._get_default_user_id()
            actions = self._action_repo.list_active(owner_user_id)

        action_list = [
            {
                "id": action.id,
                "action_type": action.action_type,
                "status": action.status,
                "title": action.title,
                "confirmation_prompt": action.confirmation_prompt,
                "opportunity_id": action.opportunity_id,
                "risk_level": action.risk_level,
            }
            for action in actions
        ]

        return {"success": True, "actions": action_list}

    def opportunity_action_confirm(self, *, action_id: int, confirm: bool) -> dict:
        """Confirm or cancel an action.

        Per spec section 12.5: only confirm/cancel, don't execute.
        """
        if self._action_repo is None:
            return {"success": False, "error": {"code": "action_system_not_available"}}

        action = self._action_repo.get(action_id)
        if action is None:
            return {"success": False, "error": {"code": "opportunity_action_not_found"}}

        if not confirm:
            # Not confirmed yet — return the confirmation prompt without side effects
            return {
                "success": False,
                "status": action.status,
                "message": "Please confirm before proceeding",
                "confirmation_prompt": action.confirmation_prompt,
                "action": {
                    "id": action.id,
                    "status": action.status,
                    "title": action.title,
                    "confirmation_prompt": action.confirmation_prompt,
                },
            }

        # Confirm the action
        result = self._action_repo.mark_confirmed(action_id)
        if isinstance(result, dict) and not result.get("success", True):
            return result

        return {
            "success": True,
            "action": {"id": action_id, "status": "confirmed"},
        }

    def opportunity_action_execute(self, *, action_id: int, confirm: bool = False) -> dict:
        """Execute a confirmed action.

        Per spec section 12.6: must have explicit confirm=true.
        """
        if self._action_repo is None or self._action_executor is None:
            return {"success": False, "error": {"code": "action_system_not_available"}}

        action = self._action_repo.get(action_id)
        if action is None:
            return {"success": False, "error": {"code": "opportunity_action_not_found"}}

        # If not confirmed yet and confirm flag is set, confirm first
        if action.status == "planned" and confirm:
            result = self._action_repo.mark_confirmed(action_id)
            if isinstance(result, dict) and not result.get("success", True):
                return result
            action = self._action_repo.get(action_id)

        # If not confirmed, return prompt
        if action.status != "confirmed":
            return {
                "success": False,
                "status": action.status,
                "message": "Action needs confirmation before execution",
                "confirmation_prompt": action.confirmation_prompt,
                "action": {
                    "id": action.id,
                    "status": action.status,
                    "title": action.title,
                },
            }

        # Execute the action
        if not confirm:
            # Return confirmation prompt without executing
            return {
                "success": False,
                "status": action.status,
                "message": "Please confirm to execute this action",
                "confirmation_prompt": action.confirmation_prompt,
                "action": {
                    "id": action.id,
                    "status": action.status,
                    "title": action.title,
                },
            }

        # Execute
        result = self._action_executor.execute(action, self._action_repo)

        # Per spec section 10.2: update opportunity status to match action status
        if result.status == "completed":
            self._opportunity_repo.complete(result.opportunity_id)
            self._opportunity_repo.suppress_siblings(result.opportunity_id)
        elif result.status == "needs_setup":
            self._opportunity_repo.accept(result.opportunity_id)
            self._opportunity_repo.suppress_siblings(result.opportunity_id)

        # Build response
        response = {
            "success": result.success,
            "status": result.status,
            "message": result.message,
            "action": {
                "id": result.action_id,
                "status": result.status,
            },
            "opportunity": {
                "id": result.opportunity_id,
            },
        }

        if result.missing_capabilities:
            response["missing_capabilities"] = list(result.missing_capabilities)
            response["setup_hints"] = {
                cap: f"Configure {cap} capability"
                for cap in result.missing_capabilities
            }

        if result.error:
            response["error"] = dict(result.error)

        if result.result:
            response["result"] = dict(result.result)

        return response

    def opportunity_action_cancel(self, *, action_id: int) -> dict:
        """Cancel an action.

        Per spec section 12.7.
        """
        if self._action_repo is None:
            return {"success": False, "error": {"code": "action_system_not_available"}}

        action = self._action_repo.get(action_id)
        if action is None:
            return {"success": False, "error": {"code": "opportunity_action_not_found"}}

        result = self._action_repo.cancel(action_id)
        if isinstance(result, dict) and not result.get("success", True):
            return result

        return {
            "success": True,
            "action": {"id": action_id, "status": "cancelled"},
        }

    # =========================================================================
    # System Diagnostics (Items 2-4)
    # =========================================================================

    def get_embedding_status(self) -> dict:
        """Get comprehensive embedding/vector search status.

        Returns a clear, structured report on whether vector search is enabled,
        which provider is active, and how to enable/configure it.
        """
        import os

        status = {
            "success": True,
            "enabled": False,
            "provider_name": "disabled",
            "provider_available": False,
            "model": "",
            "dimension": None,
            "semantic_index_exists": False,
            "semantic_index_count": 0,
            "min_similarity": 0.35,
            "sync_on_write": False,
            "environment": {},
            "how_to_enable": "",
        }

        env_enabled = os.environ.get("HERMES_EMBEDDING_ENABLED", "true").lower()
        env_provider = os.environ.get("HERMES_EMBEDDING_PROVIDER", "fake")
        env_model = os.environ.get("HERMES_EMBEDDING_MODEL", "")
        env_base_url = os.environ.get("HERMES_EMBEDDING_BASE_URL", "")
        env_api_key_env = os.environ.get("HERMES_EMBEDDING_API_KEY_ENV", "")

        status["environment"] = {
            "HERMES_EMBEDDING_ENABLED": env_enabled,
            "HERMES_EMBEDDING_PROVIDER": env_provider,
            "HERMES_EMBEDDING_MODEL": env_model or "(using default)",
            "HERMES_EMBEDDING_BASE_URL": env_base_url or "(not set)",
            "HERMES_EMBEDDING_API_KEY_ENV": "***" if env_api_key_env else "(not set)",
        }

        embedding_config = getattr(self, "_embedding_config", None)
        if embedding_config:
            status["enabled"] = embedding_config.enabled
            status["provider_name"] = embedding_config.provider
            status["model"] = embedding_config.model
            status["dimension"] = embedding_config.dim
            status["min_similarity"] = embedding_config.min_similarity
            status["sync_on_write"] = embedding_config.sync_on_write

        embedding_provider = getattr(self, "_embedding_provider", None)
        if embedding_provider:
            status["provider_available"] = embedding_provider.is_available()
            status["provider_name"] = getattr(embedding_provider, "name", status["provider_name"])
            status["model"] = getattr(embedding_provider, "model", status["model"])

        semantic_index = getattr(self, "_semantic_index", None)
        if semantic_index:
            status["semantic_index_exists"] = True
            try:
                stats = semantic_index.get_stats()
                status["semantic_index_count"] = stats.get("embedding_count", 0)
            except Exception:
                pass

        if status["enabled"] and status["provider_available"]:
            status["summary"] = (
                f"嵌入向量已启用，当前提供商: {status['provider_name']}，"
                f"模型: {status['model']}，已索引 {status['semantic_index_count']} 条记忆。"
            )
        elif status["enabled"] and not status["provider_available"]:
            status["summary"] = (
                f"嵌入向量已启用但提供商不可用。当前提供商: {status['provider_name']}。"
                f"请检查 API 密钥和网络连接。"
            )
        else:
            status["summary"] = "嵌入向量未启用。语义搜索和向量召回功能不可用。"

        status["how_to_enable"] = (
            "设置环境变量 HERMES_EMBEDDING_ENABLED=true 并配置提供商。\n"
            "选项 1 (测试): HERMES_EMBEDDING_PROVIDER=fake (使用关键词模拟向量)\n"
            "选项 2 (生产): HERMES_EMBEDDING_PROVIDER=openai_compatible\n"
            "               HERMES_EMBEDDING_BASE_URL=https://api.example.com\n"
            "               HERMES_EMBEDDING_API_KEY_ENV=EMBEDDING_API_KEY\n"
            "               EMBEDDING_API_KEY=your-key\n"
            "               HERMES_EMBEDDING_MODEL=text-embedding-3-small"
        )

        return status

    def get_llm_status(self) -> dict:
        """Get comprehensive LLM semantic extractor status."""
        import os

        status = {
            "success": True,
            "enabled": False,
            "provider": "none",
            "model": "",
            "client_available": False,
            "client_type": "",
            "environment": {},
            "how_to_enable": "",
        }

        env_provider = os.environ.get("LLM_PROVIDER", "none")
        env_model = os.environ.get("LLM_MODEL", "")
        minimax_key = os.environ.get("MINIMAX_API_KEY", "")
        deepseek_key = os.environ.get("DEEPSEEK_API_KEY", "")
        env_base_url = os.environ.get("LLM_BASE_URL", "")

        status["environment"] = {
            "LLM_PROVIDER": env_provider or "(not set)",
            "LLM_MODEL": env_model or "(using default)",
            "LLM_BASE_URL": env_base_url or "(using default)",
            "MINIMAX_API_KEY": "*** (set)" if minimax_key else "(not set)",
            "DEEPSEEK_API_KEY": "*** (set)" if deepseek_key else "(not set)",
        }

        status["provider"] = env_provider
        llm_client = getattr(self, "_llm_client", None)
        if llm_client:
            status["enabled"] = True
            status["client_available"] = llm_client.is_available()
            status["client_type"] = type(llm_client).__name__
            if hasattr(llm_client, "_model"):
                status["model"] = llm_client._model
            elif hasattr(llm_client, "model"):
                status["model"] = llm_client.model

        if status["enabled"] and status["client_available"]:
            status["summary"] = (
                f"LLM 语义提取已启用，提供商: {env_provider}，"
                f"模型: {status['model']}。"
            )
        elif status["enabled"] and not status["client_available"]:
            status["summary"] = (
                f"LLM 提供商 '{env_provider}' 已配置但不可用。"
                f"将降级使用正则提取。"
            )
        else:
            status["summary"] = "LLM 语义提取未启用。将使用正则表达式提取。"

        status["how_to_enable"] = (
            "设置 LLM_PROVIDER 环境变量:\n"
            "  LLM_PROVIDER=minimax  (需要 MINIMAX_API_KEY)\n"
            "  LLM_PROVIDER=deepseek (需要 DEEPSEEK_API_KEY)\n"
            "  LLM_PROVIDER=ollama   (需要本地 Ollama 服务)\n"
            "可选: LLM_MODEL 覆盖默认模型, LLM_BASE_URL 覆盖默认地址"
        )

        return status

    def get_opportunity_status(self) -> dict:
        """Get comprehensive opportunity discovery system status."""
        status = {
            "success": True,
            "system_enabled": False,
            "active_opportunity_count": 0,
            "total_opportunity_count": 0,
            "active_opportunities": [],
            "trigger_conditions": {},
            "last_scan_info": {},
        }

        if self._opportunity_engine is None:
            status["summary"] = "机会发现系统未初始化。"
            status["system_enabled"] = False
            return status

        status["system_enabled"] = True

        try:
            cursor = self._conn.execute(
                """
                SELECT id, opportunity_type, title, score, status, created_at
                FROM opportunities
                WHERE owner_user_id = ?
                ORDER BY created_at DESC
                """,
                (self._get_default_user_id(),)
            )
            all_rows = [dict(row) for row in cursor.fetchall()]
            status["total_opportunity_count"] = len(all_rows)
            active = [r for r in all_rows if r.get("status") in ("active", "pending", "accepted")]
            status["active_opportunity_count"] = len(active)
            status["active_opportunities"] = [
                {
                    "id": r["id"],
                    "type": r.get("opportunity_type", ""),
                    "title": r.get("title", ""),
                    "score": r.get("score", 0),
                    "status": r.get("status", ""),
                    "created_at": str(r.get("created_at", "")),
                }
                for r in active[:5]
            ]
            if all_rows:
                latest = all_rows[0]
                status["last_scan_info"] = {
                    "last_opportunity_created": str(latest.get("created_at", "")),
                    "last_opportunity_type": latest.get("opportunity_type", ""),
                    "last_opportunity_title": latest.get("title", ""),
                }
        except Exception:
            pass

        status["trigger_conditions"] = {
            "automatic_triggers": [
                {
                    "trigger": "after_memory_add",
                    "description": "每次添加新记忆后自动触发机会扫描",
                    "frequency": "每次添加记忆时",
                },
                {
                    "trigger": "after_memory_update",
                    "description": "每次更新记忆后自动触发机会扫描",
                    "frequency": "每次更新记忆时",
                },
            ],
            "manual_triggers": [
                {
                    "trigger": "memory_opportunity_scan",
                    "description": "手动触发全量扫描所有记忆",
                    "frequency": "按需",
                },
            ],
            "scoring": {
                "explicit_threshold": 0.45,
                "prefetch_threshold": 0.70,
                "turn_start_threshold": 0.80,
                "description": "评分阈值决定机会是否被推荐",
            },
            "throttling": {
                "shown_cooldown_hours": 24,
                "dismiss_throttle_count": 2,
                "description": "已展示的机会24小时内不会重复推荐",
            },
        }

        status["summary"] = (
            f"机会发现系统已启用。共有 {status['active_opportunity_count']} 个活跃机会"
            f"（总计 {status['total_opportunity_count']} 个）。"
            f"系统在每次添加/更新记忆后自动触发扫描。"
        )

        status["how_to_use"] = (
            "自动触发: 每次 add/update 记忆后自动扫描\n"
            "手动扫描: 使用 memory_opportunity_scan 触发全量扫描\n"
            "查看机会: 使用 memory_opportunity_list 查看活跃机会\n"
            "接受机会: 使用 memory_opportunity_accept <id> 接受机会"
        )

        return status

    def get_fts_status(self) -> dict:
        """Get FTS5 search index status for diagnostics."""
        from .search_index import build_fts_query, build_cjk_ngrams

        search_index = getattr(self, "_search_index", None)
        fts_available = search_index.is_available() if search_index and hasattr(search_index, "is_available") else False

        doc_count = 0
        try:
            if fts_available:
                cursor = self._conn.execute("SELECT COUNT(*) FROM memory_search_fts")
                doc_count = cursor.fetchone()[0]
        except Exception:
            pass

        test_query = "测试"
        test_fts = build_fts_query(test_query)
        test_ngrams = build_cjk_ngrams(test_query, min_n=1, max_n=4)

        return {
            "success": True,
            "fts5_available": fts_available,
            "indexed_documents": doc_count,
            "tokenizer": "unicode61 + CJK n-gram (1-4 char)",
            "cjk_ngram_config": {"min_n": 1, "max_n": 4, "description": "单字到四字 n-gram，支持短词匹配"},
            "fallback_enabled": True,
            "fallback_type": "SQL LIKE on summary and title",
            "test_query": {"input": test_query, "fts_query": test_fts, "cjk_ngrams": test_ngrams},
            "how_to_improve": (
                "如需更好的中文分词效果，可安装 jieba: pip install jieba\n"
                "当前使用 CJK n-gram (1-4 字) + LIKE 回退，满足大多数中文搜索需求。"
            ),
        }

    def _search_like_fallback(
        self, owner_user_id: int, query: str, locale: str, limit: int = 20
    ) -> list[dict]:
        """LIKE-based search fallback when FTS5 returns no results.

        Directly searches summary and title in current_memory_versions using SQL LIKE,
        which is effective for Chinese substring matching when FTS5 n-gram fails.
        """
        try:
            like_pattern = f"%{query}%"
            cursor = self._conn.execute(
                """
                SELECT
                    m.stream_id, m.version_id, m.owner_user_id,
                    m.title, m.summary, m.value_json,
                    m.recorded_at, m.valid_from,
                    m.subject_person_id, m.related_person_id,
                    m.category_id,
                    sp.display_name AS subject_display_name,
                    rp.display_name AS related_display_name,
                    c.code AS category_code, c.name AS category_name
                FROM current_memory_versions m
                LEFT JOIN persons sp ON sp.id = m.subject_person_id
                LEFT JOIN persons rp ON rp.id = m.related_person_id
                JOIN memory_categories c ON c.id = m.category_id
                WHERE m.owner_user_id = ?
                  AND (m.summary LIKE ? OR m.title LIKE ?)
                ORDER BY m.recorded_at DESC
                LIMIT ?
                """,
                (owner_user_id, like_pattern, like_pattern, limit),
            )
            rows = cursor.fetchall()
            if not rows:
                return []

            facts = []
            columns = [desc[0] for desc in cursor.description]
            for row in rows:
                r = dict(zip(columns, row))
                value_dict = self._parse_value_json(r.get("value_json", "{}"))
                content_raw = value_dict.get("content", "") if isinstance(value_dict, dict) else ""
                if isinstance(content_raw, str):
                    content_text = content_raw
                elif isinstance(content_raw, dict):
                    content_text = content_raw.get(locale) or content_raw.get("en", "")
                else:
                    content_text = ""
                if not content_text:
                    content_text = r.get("summary", "") or ""

                facts.append({
                    "id": str(r.get("version_id", "")),
                    "stream_id": str(r.get("stream_id", "")),
                    "version_id": str(r.get("version_id", "")),
                    "category": r.get("category_name", "General"),
                    "category_code": r.get("category_code", "general"),
                    "content": content_text,
                    "summary": r.get("summary", ""),
                    "title": r.get("title", ""),
                    "tags": [],
                    "score": 0.1,
                    "match_reasons": ["like_fallback"],
                    "subject_person": {
                        "id": r.get("subject_person_id", 0),
                        "display_name": r.get("subject_display_name", ""),
                        "is_primary": False,
                    },
                    "related_person": None,
                    "valid_from": str(r.get("valid_from", "")),
                    "recorded_at": str(r.get("recorded_at", "")),
                    "is_current": True,
                })

            return facts
        except Exception:
            return []


def _profile_from_db(db_persona: dict) -> "PersonaProfile":
    """Build a PersonaProfile from database row data.

    Used for custom personas (is_builtin=0) that don't have a builtin builder.
    """
    import json
    from plugins.memory.personal_assistant.personas import (
        PersonaProfile, PersonaStyle, PersonaPolicy,
    )

    style_raw = db_persona.get("style_defaults_json") or "{}"
    try:
        style_data = json.loads(style_raw)
    except (json.JSONDecodeError, TypeError):
        style_data = {}

    return PersonaProfile(
        key=db_persona["persona_key"],
        display_name=db_persona.get("display_name", ""),
        description=db_persona.get("description", ""),
        base_prompt=db_persona.get("base_prompt", ""),
        style=PersonaStyle(
            tone=style_data.get("tone", "neutral"),
            verbosity=style_data.get("verbosity", "medium"),
            initiative=style_data.get("initiative", "moderate"),
            user_address=style_data.get("user_address", "你"),
            closeness=style_data.get("closeness", "normal"),
        ),
        policy=PersonaPolicy(),
        safety_boundaries=(),
    )
