"""DiagnosticService — system health and status checks.

Extracted from provider.py to reduce god-class size.
Provides diagnostic methods for embedding, LLM, opportunity, FTS, and query analysis.
"""

from __future__ import annotations

import json
import logging
from dataclasses import asdict, is_dataclass
from typing import Any

logger = logging.getLogger(__name__)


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
    """Serialize a MemorySearchResult with full score breakdown and recall explanation."""
    match_reasons = list(getattr(result, "match_reasons", ()) or ())
    score = getattr(result, "score", 0)
    semantic_score = getattr(result, "semantic_score", None)
    importance = getattr(result, "importance", 0)
    confidence = getattr(result, "confidence", 0)
    recorded_at = getattr(result, "recorded_at", None)

    # Score breakdown
    breakdown = _compute_score_breakdown(result, score, semantic_score, match_reasons)
    proof_count = _compute_proof_count(match_reasons, semantic_score, result)
    explanation = _generate_recall_explanation(score, breakdown, match_reasons, result)

    return {
        "stream_id": getattr(result, "stream_id", None),
        "version_id": getattr(result, "version_id", None),
        "subject": getattr(result, "subject_display_name", None),
        "subject_kind": getattr(result, "subject_kind", None),
        "subject_key": getattr(result, "subject_key", None),
        "category_code": getattr(result, "category_code", None),
        "title": getattr(result, "title", ""),
        "summary": getattr(result, "summary", ""),
        "score": score,
        "match_reasons": match_reasons,
        "semantic_score": semantic_score,
        "importance": importance,
        "confidence": confidence,
        "recorded_at": str(recorded_at) if recorded_at else None,
        "proof_count": proof_count,
        "score_breakdown": breakdown,
        "recall_explanation": explanation,
    }


def _compute_score_breakdown(
    result: Any,
    score: float,
    semantic_score: float | None,
    match_reasons: list[str],
) -> dict[str, float]:
    """Decompose a result's score into estimated component contributions.

    Reconstructs the scoring formula from retriever.py _score_result():
      base  = person_exact(50) + related_person(45) + relation(40) +
              category_explicit(35)/inferred(15) + mode(25/20) +
              title(25) + summary(20) + content(20) +
              importance(importance/10*2) + confidence(confidence*2)
      fts   = max(1.0, 30.0 / fts_rank) if fts match
      sem   = max(0, (sem_score - 0.35) * 100) if semantic match
      entity = entity_boost * 30 if entity match
    """
    components: dict[str, float] = {}

    # Estimated structural/match components
    has_subject_person = bool(getattr(result, "subject_person_id", None) or getattr(result, "subject_person_ids", None))
    has_related_person = bool(getattr(result, "related_person_id", None))
    has_fts = "fts" in match_reasons
    has_semantic = "semantic" in match_reasons and semantic_score is not None
    has_subject_match = "subject_person" in match_reasons
    has_relation = "relationship" in match_reasons
    has_category = "category" in match_reasons
    has_title = "title" in match_reasons
    has_summary = "summary" in match_reasons
    has_content = "content" in match_reasons

    # Estimate base contributions
    est_base = 0.0
    if has_subject_person:
        est_base += 50.0 if has_subject_match else 25.0
    if has_related_person:
        est_base += 45.0
    if has_relation:
        est_base += 40.0
    if has_category:
        est_base += 35.0
    if has_title:
        est_base += 25.0
    if has_summary:
        est_base += 20.0
    if has_content:
        est_base += 20.0
    components["base_match"] = round(est_base, 1)

    # FTS contribution
    if has_fts:
        # If FTS matched, estimate its contribution as the non-base portion
        fts_contribution = max(1.0, score - est_base - (components.get("semantic_boost", 0)))
        components["fts_boost"] = round(max(0, min(fts_contribution, 30.0)), 1)
    else:
        components["fts_boost"] = 0.0

    # Semantic contribution
    if has_semantic and isinstance(semantic_score, (int, float)):
        sem_boost = max(0.0, (semantic_score - 0.35) * 100)
        components["semantic_boost"] = round(min(sem_boost, 50.0), 1)
    else:
        components["semantic_boost"] = 0.0

    # Importance contribution
    imp = getattr(result, "importance", 0) or 0
    components["importance_contrib"] = round(float(imp) / 10 * 2, 1)

    # Confidence contribution
    conf = getattr(result, "confidence", 0) or 0
    components["confidence_contrib"] = round(float(conf) * 2, 1)

    components["estimated_total"] = round(
        components["base_match"]
        + components["fts_boost"]
        + components["semantic_boost"]
        + components["importance_contrib"]
        + components["confidence_contrib"],
        1,
    )

    return components


def _compute_proof_count(
    match_reasons: list[str],
    semantic_score: float | None,
    result: Any,
) -> int:
    """Count distinct evidence sources that support this result.

    Each match reason type counts as one proof source. Semantic match
    above threshold adds another.
    """
    # Each distinct match reason is one proof source
    proof_sources = set(match_reasons)

    # High-quality semantic match adds an extra proof
    if semantic_score is not None and semantic_score >= 0.6:
        proof_sources.add("strong_semantic")

    # Having a subject person adds a proof
    if getattr(result, "subject_person_id", None):
        proof_sources.add("has_subject")

    return len(proof_sources)


def _generate_recall_explanation(
    score: float,
    breakdown: dict[str, float],
    match_reasons: list[str],
    result: Any,
) -> str:
    """Generate a human-readable explanation of why this result was ranked as it was.

    Explains positive contributors (why ranked high) and missing signals (why could be lower).
    """
    positive: list[str] = []
    negative: list[str] = []

    base = breakdown.get("base_match", 0)
    if base >= 50:
        positive.append(f"强主体匹配(+{base:.0f})")
    elif base >= 20:
        positive.append(f"部分匹配(+{base:.0f})")

    fts = breakdown.get("fts_boost", 0)
    if fts > 0:
        positive.append(f"全文搜索命中(+{fts:.0f})")
    else:
        negative.append("未命中全文搜索")

    sem = breakdown.get("semantic_boost", 0)
    if sem > 0:
        positive.append(f"语义相似(+{sem:.0f})")
    else:
        negative.append("无语义匹配")

    if "subject_person" in match_reasons:
        positive.append("人物关联")
    if "category" in match_reasons:
        positive.append("类别匹配")
    if "title" in match_reasons:
        positive.append("标题匹配")

    parts: list[str] = []
    if positive:
        parts.append("正向信号: " + "、".join(positive))
    if negative:
        parts.append("缺失信号: " + "、".join(negative))
    if not parts:
        parts.append("弱匹配 — 仅基线召回")

    category = getattr(result, "category_code", "") or ""
    if category:
        parts.insert(0, f"[{category}]")

    return f"Score={score:.1f}: " + " | ".join(parts)


class DiagnosticService:
    """System diagnostics extracted from PersonalAssistantProvider.

    Provides health checks and status reporting for all memory subsystems:
    embedding, LLM extraction, opportunity discovery, FTS search, and query diagnosis.
    """

    def __init__(
        self,
        conn: Any,
        *,
        embedding_config: Any = None,
        embedding_provider: Any = None,
        semantic_index: Any = None,
        llm_client: Any = None,
        opportunity_engine: Any = None,
        search_index: Any = None,
        injection_manager: Any = None,
        get_default_user_id: Any = None,
        resolve_persona_weights: Any = None,
        session_id: str = "",
        turn_count: int = 0,
    ):
        self._conn = conn
        self._embedding_config = embedding_config
        self._embedding_provider = embedding_provider
        self._semantic_index = semantic_index
        self._llm_client = llm_client
        self._opportunity_engine = opportunity_engine
        self._search_index = search_index
        self._injection_manager = injection_manager
        self._get_default_user_id = get_default_user_id or (lambda: 1)
        self._resolve_persona_weights = resolve_persona_weights or (lambda sid: None)
        self._session_id = session_id
        self._turn_count = turn_count

    # ------------------------------------------------------------------
    # Embedding status
    # ------------------------------------------------------------------

    def get_embedding_status(self) -> dict:
        """Get comprehensive embedding/vector search status."""
        import os

        status: dict[str, Any] = {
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

        if self._embedding_config:
            status["enabled"] = self._embedding_config.enabled
            status["provider_name"] = self._embedding_config.provider
            status["model"] = self._embedding_config.model
            status["dimension"] = self._embedding_config.dim
            status["min_similarity"] = self._embedding_config.min_similarity
            status["sync_on_write"] = self._embedding_config.sync_on_write

        if self._embedding_provider:
            status["provider_available"] = self._embedding_provider.is_available()
            status["provider_name"] = getattr(self._embedding_provider, "name", status["provider_name"])
            status["model"] = getattr(self._embedding_provider, "model", status["model"])

        if self._semantic_index:
            status["semantic_index_exists"] = True
            try:
                stats = self._semantic_index.get_stats()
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

    # ------------------------------------------------------------------
    # LLM status
    # ------------------------------------------------------------------

    def get_llm_status(self) -> dict:
        """Get comprehensive LLM semantic extractor status."""
        import os

        status: dict[str, Any] = {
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
        if self._llm_client:
            status["enabled"] = True
            status["client_available"] = self._llm_client.is_available()
            status["client_type"] = type(self._llm_client).__name__
            if hasattr(self._llm_client, "_model"):
                status["model"] = self._llm_client._model
            elif hasattr(self._llm_client, "model"):
                status["model"] = self._llm_client.model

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

    # ------------------------------------------------------------------
    # Opportunity status
    # ------------------------------------------------------------------

    def get_opportunity_status(self) -> dict:
        """Get comprehensive opportunity discovery system status."""
        status: dict[str, Any] = {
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

    # ------------------------------------------------------------------
    # FTS status
    # ------------------------------------------------------------------

    def get_fts_status(self) -> dict:
        """Get FTS5 search index status for diagnostics."""
        from ..search_index import build_fts_query, build_cjk_ngrams

        fts_available = False
        if self._search_index and hasattr(self._search_index, "is_available"):
            fts_available = self._search_index.is_available()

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

    # ------------------------------------------------------------------
    # Query diagnosis
    # ------------------------------------------------------------------

    def diagnose_query(self, query: str, *, session_id: str = "", locale: str = "zh") -> dict[str, Any]:
        """Explain dynamic memory injection for one query.

        Uses a diagnostic session id so focus updates do not pollute the real
        conversation focus state.
        """
        if not query or not query.strip():
            return {"success": False, "error": "query_required"}
        if self._injection_manager is None:
            return {"success": False, "error": "injection_manager_unavailable"}

        sid = session_id or self._session_id or "diagnose"
        diagnose_sid = f"{sid}:diagnose"

        persona_weights = self._resolve_persona_weights(sid)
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

        try:
            from ..experience_eval import build_diagnosis_recommendations
            recommendations = build_diagnosis_recommendations(
                decision.reason,
                should_inject=decision.should_inject,
            )
        except ImportError:
            recommendations = []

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
            "recommendations": recommendations,
        }

    # ------------------------------------------------------------------
    # LIKE fallback search
    # ------------------------------------------------------------------

    def search_like_fallback(
        self, owner_user_id: int, query: str, locale: str, limit: int = 20
    ) -> list[dict]:
        """LIKE-based search fallback when FTS5 returns no results.

        Directly searches summary and title in current_memory_versions using SQL LIKE.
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

    # ------------------------------------------------------------------
    # Helpers
    # ------------------------------------------------------------------

    def _parse_value_json(self, value_json: Any) -> dict:
        """Parse value_json field, handling string JSON."""
        if value_json is None:
            return {}
        if isinstance(value_json, dict):
            return value_json
        if isinstance(value_json, str):
            try:
                parsed = json.loads(value_json)
                return parsed if isinstance(parsed, dict) else {}
            except (json.JSONDecodeError, TypeError):
                return {}
        return {}
