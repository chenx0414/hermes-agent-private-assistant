"""Phase 3-4: Interactive Experience + Active Intelligence.

Components:
- MemoryCorrection: memory_correct, memory_reject, memory_confirm
- BrainHealth: system health scoring
- RewardTracker: implicit/explicit feedback tracking
- SessionWarmup: context continuity across sessions
"""

from __future__ import annotations

import json
import logging
from datetime import datetime, timedelta
from typing import Any

logger = logging.getLogger(__name__)


# ============================================================================
# 3.1 Memory Correction
# ============================================================================

class MemoryCorrectionService:
    """Allow users to correct, reject, or confirm extracted memories.

    Provides CLI/MCP tools for:
    - memory_correct: fix incorrect fact content
    - memory_reject: mark a fact as invalid (from jokes, sarcasm, etc.)
    - memory_confirm: explicitly confirm a fact as accurate
    """

    def __init__(self, conn: Any):
        self._conn = conn

    def correct(
        self,
        version_id: int,
        *,
        content_en: str | None = None,
        content_zh: str | None = None,
        title: str | None = None,
        reason: str = "",
    ) -> dict:
        """Correct an existing memory's content.

        Creates a new version with the corrected content rather than
        modifying the original (immutable versioning).
        """
        try:
            # Get current version
            cursor = self._conn.execute(
                "SELECT stream_id, value_json, title, summary FROM memory_versions WHERE id = ?",
                (version_id,),
            )
            row = cursor.fetchone()
            if row is None:
                return {"success": False, "error": "version_not_found"}

            stream_id = row[0]
            value_json = json.loads(row[1]) if isinstance(row[1], str) else (row[1] or {})
            if not isinstance(value_json, dict):
                value_json = {}

            # Update content
            content = value_json.get("content", {})
            if not isinstance(content, dict):
                content = {}
            if content_en is not None:
                content["en"] = content_en
            if content_zh is not None:
                content["zh"] = content_zh
            value_json["content"] = content

            # Record correction metadata
            corrections = value_json.get("corrections", [])
            corrections.append({
                "timestamp": datetime.now().isoformat(),
                "reason": reason,
                "changed_fields": [k for k, v in {"en": content_en, "zh": content_zh, "title": title}.items() if v is not None],
            })
            value_json["corrections"] = corrections
            value_json["user_confirmed"] = True

            # Create new version
            cursor = self._conn.execute(
                "SELECT MAX(version_number) FROM memory_versions WHERE stream_id = ?",
                (stream_id,),
            )
            current_version = cursor.fetchone()[0] or 1
            new_version = current_version + 1

            new_title = title if title is not None else row[2]
            new_summary = content_en if content_en is not None else row[3]

            self._conn.execute(
                """INSERT INTO memory_versions
                   (stream_id, version_number, title, summary, value_json, recorded_at, valid_from)
                   VALUES (?, ?, ?, ?, ?, ?, ?)""",
                (
                    stream_id, new_version, new_title, new_summary,
                    json.dumps(value_json, ensure_ascii=False),
                    datetime.now().isoformat(), datetime.now().isoformat(),
                ),
            )
            self._conn.commit()

            return {
                "success": True,
                "version_id": self._conn.execute("SELECT last_insert_rowid()").fetchone()[0],
                "stream_id": stream_id,
                "version_number": new_version,
                "message": f"Memory {version_id} corrected (new version {new_version})",
            }
        except Exception as e:
            logger.error("Failed to correct memory: %s", e)
            return {"success": False, "error": str(e)}

    def reject(self, version_id: int, *, reason: str = "") -> dict:
        """Reject a memory (mark as invalid).

        Soft-deletes the memory by setting it to inactive and recording
        the rejection reason. Used when a fact was extracted from
        sarcasm, jokes, or incorrect inference.
        """
        try:
            cursor = self._conn.execute(
                "SELECT stream_id FROM memory_versions WHERE id = ?",
                (version_id,),
            )
            row = cursor.fetchone()
            if row is None:
                return {"success": False, "error": "version_not_found"}

            stream_id = row[0]

            # Mark stream as inactive
            self._conn.execute(
                "UPDATE memory_streams SET is_active = 0 WHERE id = ?",
                (stream_id,),
            )

            # Record rejection in the version
            self._conn.execute(
                """UPDATE memory_versions
                   SET value_json = json_set(
                       COALESCE(value_json, '{}'),
                       '$.rejected', json_object('timestamp', ?, 'reason', ?)
                   )
                   WHERE id = ?""",
                (datetime.now().isoformat(), reason, version_id),
            )
            self._conn.commit()

            return {
                "success": True,
                "message": f"Memory {version_id} rejected: {reason or 'no reason provided'}",
            }
        except Exception as e:
            logger.error("Failed to reject memory: %s", e)
            return {"success": False, "error": str(e)}

    def confirm(self, version_id: int) -> dict:
        """Confirm a memory as accurate.

        Increases the trust/confidence score for the memory.
        """
        try:
            cursor = self._conn.execute(
                "SELECT value_json FROM memory_versions WHERE id = ?",
                (version_id,),
            )
            row = cursor.fetchone()
            if row is None:
                return {"success": False, "error": "version_not_found"}

            value_json = json.loads(row[0]) if isinstance(row[0], str) else (row[0] or {})
            if not isinstance(value_json, dict):
                value_json = {}

            value_json["user_confirmed"] = True
            current_trust = value_json.get("trust_score", 0.8)
            value_json["trust_score"] = min(current_trust + 0.15, 1.0)

            self._conn.execute(
                "UPDATE memory_versions SET value_json = ? WHERE id = ?",
                (json.dumps(value_json, ensure_ascii=False), version_id),
            )
            self._conn.commit()

            return {
                "success": True,
                "message": f"Memory {version_id} confirmed",
                "new_trust_score": value_json["trust_score"],
            }
        except Exception as e:
            logger.error("Failed to confirm memory: %s", e)
            return {"success": False, "error": str(e)}


# ============================================================================
# 3.4 Brain Health
# ============================================================================

class BrainHealthService:
    """System health scoring inspired by Neural Memory's nmem_health.

    Computes a composite health score (0-100) based on multiple dimensions:
    - Memory freshness: ratio of recently updated memories
    - Index health: FTS coverage and consistency
    - Storage efficiency: orphan/dead record ratio
    - LLM status: whether semantic extraction is active
    - User engagement: confirmed vs rejected memories
    """

    def __init__(self, conn: Any, *, llm_client: Any = None):
        self._conn = conn
        self._llm_client = llm_client

    def compute_health(self) -> dict:
        """Compute comprehensive brain health report.

        Returns:
            Dict with overall score, dimension scores, issues, and recommendations.
        """
        dimensions = {}
        issues = []
        recommendations = []

        # 1. Memory Freshness (0-25 points)
        dim = self._check_freshness()
        dimensions["freshness"] = dim
        if dim["score"] < 15:
            issues.append(f"记忆新鲜度较低 ({dim['score']}/25): 最近30天仅更新了 {dim['recent_updates']} 条记忆")
            recommendations.append("多使用系统以保持记忆库活跃")

        # 2. Index Health (0-25 points)
        dim = self._check_index_health()
        dimensions["index_health"] = dim
        if dim["score"] < 15:
            issues.append(f"索引健康度较低 ({dim['score']}/25)")
            recommendations.append("运行 memory_dream_cycle 修复索引问题")

        # 3. Storage Efficiency (0-20 points)
        dim = self._check_storage_efficiency()
        dimensions["storage"] = dim
        if dim["score"] < 12:
            issues.append(f"存储效率低 ({dim['score']}/20): {dim['orphan_count']} 个孤立记录")
            recommendations.append("运行 Dream Cycle lint 阶段清理孤立记录")

        # 4. LLM Status (0-15 points)
        dim = self._check_llm_status()
        dimensions["llm"] = dim
        if dim["score"] < 10:
            issues.append(f"LLM 未完全启用 ({dim['score']}/15)")
            recommendations.append("配置 LLM_PROVIDER 和 API key 启用语义提取")

        # 5. User Engagement (0-15 points)
        dim = self._check_engagement()
        dimensions["engagement"] = dim
        if dim["score"] < 8:
            issues.append(f"用户参与度较低 ({dim['score']}/15)")
            recommendations.append("使用 memory_confirm/memory_correct 提供反馈以提升记忆质量")

        total_score = sum(d["score"] for d in dimensions.values())
        total_max = sum(d["max_score"] for d in dimensions.values())
        normalized = round(total_score / total_max * 100) if total_max > 0 else 0

        # Grade
        if normalized >= 90:
            grade = "A"
            grade_desc = "记忆系统健康状态优秀"
        elif normalized >= 75:
            grade = "B"
            grade_desc = "记忆系统运行良好，有小幅优化空间"
        elif normalized >= 60:
            grade = "C"
            grade_desc = "记忆系统需要维护，建议运行 Dream Cycle"
        elif normalized >= 40:
            grade = "D"
            grade_desc = "记忆系统存在较多问题，需要立即关注"
        else:
            grade = "F"
            grade_desc = "记忆系统严重不健康，建议重新初始化"

        return {
            "success": True,
            "overall_score": normalized,
            "grade": grade,
            "grade_description": grade_desc,
            "dimensions": dimensions,
            "issues": issues,
            "recommendations": recommendations,
            "checked_at": datetime.now().isoformat(),
        }

    def _check_freshness(self) -> dict:
        """Check how recently memories have been updated."""
        try:
            thirty_days_ago = (datetime.now() - timedelta(days=30)).isoformat()
            cursor = self._conn.execute(
                "SELECT COUNT(*) FROM current_memory_versions WHERE recorded_at > ?",
                (thirty_days_ago,),
            )
            recent = cursor.fetchone()[0]

            cursor = self._conn.execute("SELECT COUNT(*) FROM current_memory_versions")
            total = cursor.fetchone()[0] or 1

            ratio = recent / total if total > 0 else 0
            score = min(round(ratio * 25), 25)
            return {"score": score, "max_score": 25, "recent_updates": recent, "total_memories": total}
        except Exception:
            return {"score": 0, "max_score": 25, "recent_updates": 0, "total_memories": 0}

    def _check_index_health(self) -> dict:
        """Check FTS index consistency."""
        try:
            cursor = self._conn.execute("SELECT COUNT(*) FROM memory_search_fts")
            fts_count = cursor.fetchone()[0]
            cursor = self._conn.execute("SELECT COUNT(*) FROM current_memory_versions")
            mem_count = cursor.fetchone()[0] or 1

            ratio = min(fts_count / mem_count, 1.0) if mem_count > 0 else 0
            score = round(ratio * 25)
            return {"score": score, "max_score": 25, "fts_documents": fts_count, "total_memories": mem_count}
        except Exception:
            return {"score": 0, "max_score": 25, "fts_documents": 0, "total_memories": 0}

    def _check_storage_efficiency(self) -> dict:
        """Check for orphan records and storage waste."""
        try:
            cursor = self._conn.execute("""
                SELECT COUNT(*) FROM memory_versions mv
                LEFT JOIN memory_streams ms ON ms.id = mv.stream_id
                WHERE ms.id IS NULL
            """)
            orphan_versions = cursor.fetchone()[0]

            cursor = self._conn.execute("""
                SELECT COUNT(*) FROM memory_streams ms
                LEFT JOIN memory_versions mv ON mv.stream_id = ms.id
                WHERE mv.id IS NULL AND ms.is_active = 1
            """)
            empty_streams = cursor.fetchone()[0]

            total_orphans = orphan_versions + empty_streams
            cursor = self._conn.execute("SELECT COUNT(*) FROM memory_versions")
            total = cursor.fetchone()[0] or 1

            orphan_ratio = total_orphans / total if total > 0 else 0
            score = max(0, round((1 - orphan_ratio) * 20))
            return {
                "score": score, "max_score": 20,
                "orphan_count": total_orphans,
                "orphan_versions": orphan_versions,
                "empty_streams": empty_streams,
            }
        except Exception:
            return {"score": 0, "max_score": 20, "orphan_count": 0}

    def _check_llm_status(self) -> dict:
        """Check LLM availability."""
        score = 15 if self._llm_client is not None else 5
        return {"score": score, "max_score": 15, "llm_available": self._llm_client is not None}

    def _check_engagement(self) -> dict:
        """Check user engagement via confirmed/rejected ratio."""
        try:
            cursor = self._conn.execute("""
                SELECT COUNT(*) FROM memory_versions
                WHERE value_json LIKE '%"user_confirmed": true%'
            """)
            confirmed = cursor.fetchone()[0]
            cursor = self._conn.execute("SELECT COUNT(*) FROM memory_versions")
            total = cursor.fetchone()[0] or 1

            ratio = confirmed / total if total > 0 else 0
            score = min(round(ratio * 30), 15)
            return {"score": score, "max_score": 15, "confirmed_memories": confirmed, "total_memories": total}
        except Exception:
            return {"score": 0, "max_score": 15, "confirmed_memories": 0}


# ============================================================================
# 4.1 Reward Tracker
# ============================================================================

class RewardTracker:
    """Track implicit and explicit feedback on memory usage.

    Inspired by MemOS L1/L2/L3 reward backpropagation.
    Records user feedback signals and adjusts memory importance scores.
    """

    def __init__(self, conn: Any):
        self._conn = conn

    def record_usage(self, memory_id: int, outcome: str) -> dict:
        """Record a usage outcome for a memory.

        Outcomes:
        - 'used_positive': Memory was used and user responded positively
        - 'used_negative': Memory was used but user corrected/rejected
        - 'used_neutral': Memory was injected but no explicit feedback
        - 'ignored': Memory was retrieved but not used
        - 'explicit_confirm': User explicitly confirmed the memory
        - 'explicit_reject': User explicitly rejected the memory
        """
        reward_map = {
            "used_positive": 0.2,
            "used_negative": -0.15,
            "used_neutral": 0.02,
            "ignored": -0.05,
            "explicit_confirm": 0.3,
            "explicit_reject": -0.3,
        }
        reward = reward_map.get(outcome, 0.0)

        try:
            cursor = self._conn.execute(
                "SELECT value_json FROM memory_versions WHERE id = ?",
                (memory_id,),
            )
            row = cursor.fetchone()
            if row is None:
                return {"success": False, "error": "memory_not_found"}

            vj = json.loads(row[0]) if isinstance(row[0], str) else (row[0] or {})
            if not isinstance(vj, dict):
                vj = {}

            current_trust = vj.get("trust_score", 0.8)
            new_trust = max(0.1, min(1.0, current_trust + reward))
            vj["trust_score"] = new_trust

            # Record feedback history
            feedback = vj.get("feedback_history", [])
            feedback.append({
                "timestamp": datetime.now().isoformat(),
                "outcome": outcome,
                "reward": reward,
                "trust_before": current_trust,
                "trust_after": new_trust,
            })
            # Keep last 20 entries
            vj["feedback_history"] = feedback[-20:]

            self._conn.execute(
                "UPDATE memory_versions SET value_json = ? WHERE id = ?",
                (json.dumps(vj, ensure_ascii=False), memory_id),
            )
            self._conn.commit()

            return {
                "success": True,
                "memory_id": memory_id,
                "outcome": outcome,
                "reward": reward,
                "trust_before": current_trust,
                "trust_after": new_trust,
            }
        except Exception as e:
            logger.error("Failed to record usage: %s", e)
            return {"success": False, "error": str(e)}

    def backpropagate(self, memory_id: int, reward: float, depth: int = 2) -> list[int]:
        """Backpropagate reward through entity relationship graph.

        Affected memories (up to 'depth' hops away) receive diminishing rewards.
        Returns list of affected memory IDs.
        """
        affected = [memory_id]
        try:
            cursor = self._conn.execute(
                "SELECT related_person_id, subject_person_id FROM current_memory_versions WHERE version_id = ?",
                (memory_id,),
            )
            row = cursor.fetchone()
            if row is None:
                return affected

            # Find related memories via shared persons
            for hop in range(1, depth + 1):
                decay = reward * (0.5 ** hop)
                cursor = self._conn.execute(
                    """SELECT version_id FROM current_memory_versions
                       WHERE (subject_person_id = ? OR related_person_id = ?)
                         AND version_id != ?""",
                    (row[0], row[1], memory_id),
                )
                related = [r[0] for r in cursor.fetchall()[:10]]
                for rid in related:
                    try:
                        cursor2 = self._conn.execute(
                            "SELECT value_json FROM memory_versions WHERE id = ?", (rid,),
                        )
                        vr = cursor2.fetchone()
                        if vr:
                            vj = json.loads(vr[0]) if isinstance(vr[0], str) else (vr[0] or {})
                            if isinstance(vj, dict):
                                ct = vj.get("trust_score", 0.8)
                                vj["trust_score"] = max(0.1, min(1.0, ct + decay))
                                self._conn.execute(
                                    "UPDATE memory_versions SET value_json = ? WHERE id = ?",
                                    (json.dumps(vj, ensure_ascii=False), rid),
                                )
                    except Exception:
                        pass
                    affected.append(rid)

            self._conn.commit()
        except Exception as e:
            logger.debug("Backpropagation failed: %s", e)

        return affected


# ============================================================================
# 4.3 Session Warmup
# ============================================================================

class SessionWarmup:
    """Build context continuity across sessions.

    Inspired by TencentDB's warmup mode. On new session start,
    compiles a warmup block with:
    - Last session's active topics
    - Pending/active opportunities
    - Recent important memories
    """

    def __init__(self, conn: Any):
        self._conn = conn

    def build_warmup_block(
        self,
        *,
        previous_session_id: str = "",
        locale: str = "zh",
        max_chars: int = 2000,
    ) -> str:
        """Build a session warmup block for context continuity.

        Returns formatted text ready for system prompt injection.
        """
        parts: list[str] = []

        if locale == "zh":
            parts.append("<session-warmup>")

            # Recent memories (last 7 days)
            week_ago = (datetime.now() - timedelta(days=7)).isoformat()
            try:
                cursor = self._conn.execute(
                    """SELECT title, summary, category_code, recorded_at
                       FROM current_memory_versions
                       WHERE recorded_at > ?
                       ORDER BY recorded_at DESC
                       LIMIT 5""",
                    (week_ago,),
                )
                recent = cursor.fetchall()
                if recent:
                    parts.append("最近一周的记忆:")
                    for r in recent:
                        parts.append(f"  [{r[2]}] {r[0] or r[1]}")
                    parts.append("")
            except Exception:
                pass

            # Active opportunities
            try:
                cursor = self._conn.execute(
                    """SELECT title, opportunity_type, score
                       FROM opportunities
                       WHERE status IN ('active', 'accepted')
                       ORDER BY score DESC
                       LIMIT 3"""
                )
                opportunities = cursor.fetchall()
                if opportunities:
                    parts.append("活跃机会:")
                    for o in opportunities:
                        parts.append(f"  [{o[1]}] {o[0]} (score: {o[2]:.0%})")
                    parts.append("")
            except Exception:
                pass

            # Top important memories
            try:
                cursor = self._conn.execute(
                    """SELECT m.title, m.summary, m.category_code
                       FROM current_memory_versions m
                       JOIN memory_versions v ON v.id = m.version_id
                       WHERE v.value_json LIKE '%"trust_score"%'
                       ORDER BY v.recorded_at DESC
                       LIMIT 5"""
                )
                important = cursor.fetchall()
                if important:
                    parts.append("高信任度记忆:")
                    for imp in important:
                        parts.append(f"  [{imp[2]}] {imp[0] or imp[1]}")
                    parts.append("")
            except Exception:
                pass

            parts.append("</session-warmup>")
        else:
            parts.append("<session-warmup>")
            week_ago = (datetime.now() - timedelta(days=7)).isoformat()
            try:
                cursor = self._conn.execute(
                    """SELECT title, summary, category_code, recorded_at
                       FROM current_memory_versions
                       WHERE recorded_at > ?
                       ORDER BY recorded_at DESC
                       LIMIT 5""",
                    (week_ago,),
                )
                recent = cursor.fetchall()
                if recent:
                    parts.append("Recent memories (7 days):")
                    for r in recent:
                        parts.append(f"  [{r[2]}] {r[0] or r[1]}")
                    parts.append("")
            except Exception:
                pass
            parts.append("</session-warmup>")

        result = "\n".join(parts)
        if len(result) > max_chars:
            result = result[:max_chars] + "\n..."
        return result
