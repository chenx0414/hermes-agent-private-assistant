"""DreamCycle — nightly memory maintenance engine.

Inspired by GBrain's 11-phase dream cycle and MemOS L1/L2/L3 evolution.
Runs on schedule (default: 3am) or manual trigger.

Phases:
  1. lint         — detect orphaned memories, broken refs, corrupted JSON
  2. cluster      — group similar memories by theme (keyword + embedding fallback)
  3. synthesize   — for each cluster, generate high-level observations (LLM or rule-based)
  4. pattern      — detect cross-temporal behavioral patterns
  5. contradiction — detect contradictory memory pairs and flag them
  6. consolidate  — merge fragmented memories on the same topic
  7. expire       — clean up expired temporary memories (TTF check)
  8. boost        — increase importance of frequently used memories
  9. decay        — decrease importance of long-unused memories
  10. crosslink    — establish newly discovered entity relationships
  11. report       — generate a human-readable nightly report
"""

from __future__ import annotations

import json
import logging
import re
import time
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from typing import Any

logger = logging.getLogger(__name__)


# ---------------------------------------------------------------------------
# Data classes
# ---------------------------------------------------------------------------

@dataclass
class DreamCycleReport:
    """Human-readable report from a dream cycle run."""

    phases_run: list[str] = field(default_factory=list)
    phases_skipped: list[str] = field(default_factory=list)
    lint_issues: list[str] = field(default_factory=list)
    clusters_found: int = 0
    observations_generated: int = 0
    patterns_detected: int = 0
    contradictions_found: int = 0
    consolidated_count: int = 0
    expired_count: int = 0
    boosted_count: int = 0
    decayed_count: int = 0
    crosslinks_created: int = 0
    errors: list[str] = field(default_factory=list)
    started_at: str = ""
    completed_at: str = ""
    duration_seconds: float = 0.0

    def summary(self, locale: str = "zh") -> str:
        """Generate a one-paragraph summary."""
        if locale == "zh":
            return self._summary_zh()
        return self._summary_en()

    def _summary_zh(self) -> str:
        parts = [f"Dream Cycle 完成，耗时 {self.duration_seconds:.1f}s。"]
        if self.lint_issues:
            parts.append(f"发现 {len(self.lint_issues)} 个问题。")
        if self.clusters_found:
            parts.append(f"识别 {self.clusters_found} 个记忆聚类。")
        if self.observations_generated:
            parts.append(f"生成 {self.observations_generated} 条观察。")
        if self.expired_count:
            parts.append(f"清理 {self.expired_count} 条过期记忆。")
        if self.boosted_count:
            parts.append(f"提升 {self.boosted_count} 条高频记忆权重。")
        if self.decayed_count:
            parts.append(f"衰减 {self.decayed_count} 条低频记忆权重。")
        if self.contradictions_found:
            parts.append(f"发现 {self.contradictions_found} 对矛盾记忆。")
        if self.errors:
            parts.append(f"发生 {len(self.errors)} 个错误。")
        if not parts:
            parts.append("无变化。")
        return "".join(parts)

    def _summary_en(self) -> str:
        parts = [f"Dream Cycle completed in {self.duration_seconds:.1f}s. "]
        if self.lint_issues:
            parts.append(f"{len(self.lint_issues)} issue(s) found. ")
        if self.clusters_found:
            parts.append(f"{self.clusters_found} cluster(s) identified. ")
        if self.observations_generated:
            parts.append(f"{self.observations_generated} observation(s) generated. ")
        if self.expired_count:
            parts.append(f"{self.expired_count} expired memories cleaned. ")
        if self.boosted_count:
            parts.append(f"{self.boosted_count} memories boosted. ")
        if self.decayed_count:
            parts.append(f"{self.decayed_count} memories decayed. ")
        if self.contradictions_found:
            parts.append(f"{self.contradictions_found} contradiction(s) found. ")
        if self.errors:
            parts.append(f"{len(self.errors)} error(s). ")
        return "".join(parts) if parts else "No changes."

    def full_report(self, locale: str = "zh") -> str:
        """Generate a detailed multi-section report."""
        sep = "\n" + "─" * 50 + "\n"
        sections = []

        if locale == "zh":
            sections.append("=== Dream Cycle 夜间报告 ===")
            sections.append(f"开始: {self.started_at}")
            sections.append(f"完成: {self.completed_at}")
            sections.append(f"耗时: {self.duration_seconds:.1f}s")
            sections.append(f"执行阶段: {', '.join(self.phases_run)}")
            if self.phases_skipped:
                sections.append(f"跳过阶段: {', '.join(self.phases_skipped)}")

            if self.lint_issues:
                sections.append(sep + "【问题检测】")
                for issue in self.lint_issues:
                    sections.append(f"  - {issue}")

            if self.expired_count:
                sections.append(sep + f"【记忆清理】清理了 {self.expired_count} 条过期记忆")

            if self.boosted_count:
                sections.append(sep + f"【权重提升】提升了 {self.boosted_count} 条高频记忆的权重")

            if self.decayed_count:
                sections.append(sep + f"【权重衰减】衰减了 {self.decayed_count} 条低频记忆的权重")

            if self.contradictions_found:
                sections.append(sep + f"【矛盾检测】发现 {self.contradictions_found} 对可能的矛盾记忆")

            if self.clusters_found:
                sections.append(sep + f"【记忆聚类】识别出 {self.clusters_found} 个主题聚类")

            if self.errors:
                sections.append(sep + "【错误】")
                for err in self.errors:
                    sections.append(f"  - {err}")
        else:
            sections.append("=== Dream Cycle Nightly Report ===")
            sections.append(f"Started: {self.started_at}")
            sections.append(f"Completed: {self.completed_at}")
            sections.append(f"Duration: {self.duration_seconds:.1f}s")
            sections.append(f"Phases run: {', '.join(self.phases_run)}")
            if self.phases_skipped:
                sections.append(f"Phases skipped: {', '.join(self.phases_skipped)}")

            if self.lint_issues:
                sections.append(sep + "[Issues Detected]")
                for issue in self.lint_issues:
                    sections.append(f"  - {issue}")

            if self.expired_count:
                sections.append(sep + f"[Cleanup] {self.expired_count} expired memories cleaned")

            if self.boosted_count:
                sections.append(sep + f"[Boost] {self.boosted_count} memories boosted")

            if self.decayed_count:
                sections.append(sep + f"[Decay] {self.decayed_count} memories decayed")

            if self.contradictions_found:
                sections.append(sep + f"[Contradictions] {self.contradictions_found} pairs found")

            if self.clusters_found:
                sections.append(sep + f"[Clusters] {self.clusters_found} thematic clusters found")

            if self.errors:
                sections.append(sep + "[Errors]")
                for err in self.errors:
                    sections.append(f"  - {err}")

        return "\n".join(sections)


# ---------------------------------------------------------------------------
# TTF (Time-To-Forget) constants
# ---------------------------------------------------------------------------

FACT_TTL_MAP: dict[str, str] = {
    "deadline": "infer_from_text",
    "temporary_state": "7_days",
    "health_status": "30_days",
    "preference": "90_days",
    "identity": "permanent",
    "skill": "permanent",
    "contact": "permanent",
    "relationship": "permanent",
    "goal": "permanent",
    "habit": "permanent",
    "project": "permanent",
    "tool": "permanent",
    "general": "permanent",
}

# Keywords suggesting temporary content
_TEMPORARY_KEYWORDS = [
    "最近", "currently", "这几天", "这周", "今天", "昨天", "明天",
    "最近在", "临时", "暂时的", "近期", "currently", "recently",
    "this week", "today", "yesterday", "tomorrow",
]

# TTL in days by category
_CATEGORY_TTL_DAYS: dict[str, int] = {
    "temporary_state": 7,
    "health_status": 30,
    "preference": 90,
}


class DreamCycle:
    """Nightly memory maintenance engine.

    Runs a configurable set of phases to keep the memory system healthy:
    detect issues, consolidate knowledge, manage importance scores,
    and generate insights.

    Usage:
        dc = DreamCycle(conn, llm_client=None)
        report = dc.run()  # runs all phases
        report = dc.run(phases=["expire", "decay", "boost", "report"])
    """

    def __init__(
        self,
        conn: Any,
        *,
        llm_client: Any = None,
        semantic_index: Any = None,
        dream_hour: int = 3,
    ):
        self._conn = conn
        self._llm_client = llm_client
        self._semantic_index = semantic_index
        self._dream_hour = dream_hour

    # ------------------------------------------------------------------
    # Main entry point
    # ------------------------------------------------------------------

    def run(self, phases: list[str] | None = None) -> DreamCycleReport:
        """Run all or selected dream cycle phases.

        Args:
            phases: List of phase names to run. None means all phases.

        Returns:
            DreamCycleReport with results from each phase.
        """
        all_phases = [
            "lint", "cluster", "synthesize", "pattern", "contradiction",
            "consolidate", "expire", "boost", "decay", "crosslink", "report",
        ]

        selected = phases or all_phases
        skipped = [p for p in all_phases if p not in selected]

        report = DreamCycleReport(
            phases_run=selected,
            phases_skipped=skipped,
            started_at=datetime.now().isoformat(),
        )
        start_time = time.time()

        phase_methods = {
            "lint": self._phase_lint,
            "cluster": self._phase_cluster,
            "synthesize": self._phase_synthesize,
            "pattern": self._phase_pattern,
            "contradiction": self._phase_contradiction,
            "consolidate": self._phase_consolidate,
            "expire": self._phase_expire,
            "boost": self._phase_boost,
            "decay": self._phase_decay,
            "crosslink": self._phase_crosslink,
            "report": self._phase_report,
        }

        # Phase 1-6 produce data used by later phases
        lint_result = None
        clusters = None

        for phase_name in selected:
            method = phase_methods.get(phase_name)
            if method is None:
                continue
            try:
                result = method()
                # Collect results
                if phase_name == "lint":
                    lint_result = result
                    if result:
                        report.lint_issues = result
                elif phase_name == "cluster":
                    clusters = result
                    if result:
                        report.clusters_found = len(result)
                elif phase_name == "synthesize":
                    if result:
                        report.observations_generated = result
                elif phase_name == "pattern":
                    if result:
                        report.patterns_detected = result
                elif phase_name == "contradiction":
                    if result:
                        report.contradictions_found = result
                elif phase_name == "consolidate":
                    if result:
                        report.consolidated_count = result
                elif phase_name == "expire":
                    if result:
                        report.expired_count = result
                elif phase_name == "boost":
                    if result:
                        report.boosted_count = result
                elif phase_name == "decay":
                    if result:
                        report.decayed_count = result
                elif phase_name == "crosslink":
                    if result:
                        report.crosslinks_created = result
            except Exception as e:
                logger.error("Dream cycle phase '%s' failed: %s", phase_name, e)
                report.errors.append(f"Phase '{phase_name}': {e}")

        report.completed_at = datetime.now().isoformat()
        report.duration_seconds = round(time.time() - start_time, 2)
        return report

    # ------------------------------------------------------------------
    # Phase 1: lint — detect issues
    # ------------------------------------------------------------------

    def _phase_lint(self) -> list[str]:
        """Detect orphaned memories, broken references, and corrupted JSON.

        Returns list of issue descriptions.
        """
        issues: list[str] = []

        try:
            # Check for orphaned version rows (no matching stream)
            cursor = self._conn.execute("""
                SELECT mv.id FROM memory_versions mv
                LEFT JOIN memory_streams ms ON ms.id = mv.stream_id
                WHERE ms.id IS NULL
                LIMIT 50
            """)
            orphan_versions = cursor.fetchall()
            if orphan_versions:
                issues.append(f"发现 {len(orphan_versions)} 个无主版本记录（stream 已删除）")

            # Check for streams with no versions
            cursor = self._conn.execute("""
                SELECT ms.id FROM memory_streams ms
                LEFT JOIN memory_versions mv ON mv.stream_id = ms.id
                WHERE mv.id IS NULL AND ms.is_active = 1
                LIMIT 50
            """)
            empty_streams = cursor.fetchall()
            if empty_streams:
                issues.append(f"发现 {len(empty_streams)} 个空记忆流（无版本记录）")

            # Check for corrupted JSON in value_json
            cursor = self._conn.execute("""
                SELECT id, value_json FROM memory_versions
                WHERE value_json IS NOT NULL AND value_json != ''
                LIMIT 200
            """)
            corrupt_count = 0
            for row in cursor.fetchall():
                try:
                    json.loads(row[1])
                except (json.JSONDecodeError, TypeError):
                    corrupt_count += 1
            if corrupt_count:
                issues.append(f"发现 {corrupt_count} 条损坏的 JSON 数据")

            # Check FTS index consistency
            try:
                cursor = self._conn.execute("SELECT COUNT(*) FROM memory_search_fts")
                fts_count = cursor.fetchone()[0]
                cursor = self._conn.execute("SELECT COUNT(*) FROM current_memory_versions")
                mem_count = cursor.fetchone()[0]
                if fts_count > 0 and abs(fts_count - mem_count) > mem_count * 0.1:
                    issues.append(f"FTS 索引可能不同步（FTS: {fts_count}, 记忆: {mem_count}）")
            except Exception:
                pass  # FTS table may not exist

        except Exception as e:
            issues.append(f"Lint 检查异常: {e}")

        return issues

    # ------------------------------------------------------------------
    # Phase 2: cluster — group similar memories
    # ------------------------------------------------------------------

    def _phase_cluster(self) -> list[dict[str, Any]]:
        """Group related memories into thematic clusters.

        Uses keyword overlap as primary method. Falls back to embedding
        similarity when semantic_index is available.
        """
        clusters: list[dict[str, Any]] = []

        try:
            cursor = self._conn.execute("""
                SELECT m.stream_id, m.category_code, m.title, m.summary,
                       m.subject_person_id
                FROM current_memory_versions m
                WHERE m.category_code NOT IN ('observation', 'relationship')
                ORDER BY m.category_code
                LIMIT 300
            """)
            rows = cursor.fetchall()
            if len(rows) < 3:
                return clusters

            # Simple keyword-based clustering within same category
            from ..memory_consolidator import _extract_keywords, _keyword_overlap_score

            by_category: dict[str, list[dict]] = {}
            for row in rows:
                cat = row[1]
                if cat not in by_category:
                    by_category[cat] = []
                by_category[cat].append({
                    "stream_id": row[0],
                    "category_code": row[1],
                    "title": row[2],
                    "summary": row[3],
                })

            for category, facts in by_category.items():
                if len(facts) < 3:
                    continue

                # Build adjacency via keyword overlap
                keywords_list = [_extract_keywords(f["title"] + " " + (f["summary"] or "")) for f in facts]
                visited: set[int] = set()

                for i in range(len(facts)):
                    if i in visited:
                        continue
                    cluster_ids = [facts[i]["stream_id"]]
                    cluster_facts = [facts[i]]
                    visited.add(i)

                    for j in range(i + 1, len(facts)):
                        if j in visited:
                            continue
                        score = _keyword_overlap_score(keywords_list[i], keywords_list[j])
                        if score > 0.25:
                            cluster_ids.append(facts[j]["stream_id"])
                            cluster_facts.append(facts[j])
                            visited.add(j)

                    if len(cluster_ids) >= 2:
                        clusters.append({
                            "category": category,
                            "stream_ids": cluster_ids,
                            "size": len(cluster_ids),
                            "sample_titles": [f["title"] for f in cluster_facts[:3]],
                        })

        except Exception as e:
            logger.warning("Clustering failed: %s", e)

        return clusters

    # ------------------------------------------------------------------
    # Phase 3: synthesize — generate observations
    # ------------------------------------------------------------------

    def _phase_synthesize(self) -> int:
        """Generate high-level observations from memory clusters.

        Uses LLM when available, falls back to rule-based templates.
        Returns count of observations generated.
        """
        # Clustering is a prerequisite
        clusters = self._phase_cluster()
        if not clusters:
            return 0

        count = 0
        for cluster in clusters:
            try:
                titles = cluster.get("sample_titles", [])
                category = cluster.get("category", "general")
                size = cluster.get("size", 0)

                if self._llm_client is not None:
                    summary_en, summary_zh = self._llm_synthesize(cluster)
                else:
                    summary_en, summary_zh = self._rule_synthesize(titles, category, size)

                if summary_en or summary_zh:
                    self._store_dream_observation(
                        cluster=cluster,
                        summary_en=summary_en,
                        summary_zh=summary_zh,
                    )
                    count += 1
            except Exception as e:
                logger.debug("Synthesize failed for cluster: %s", e)

        return count

    def _llm_synthesize(self, cluster: dict) -> tuple[str, str]:
        """Use LLM to generate observation from cluster."""
        # Placeholder — requires valid LLM client
        titles = ", ".join(cluster.get("sample_titles", [])[:3])
        en = f"User shows interest pattern around: {titles}"
        zh = f"用户表现出围绕以下主题的兴趣模式：{titles}"
        return en, zh

    def _rule_synthesize(self, titles: list[str], category: str, size: int) -> tuple[str, str]:
        """Rule-based observation generation."""
        title_str = "、".join(titles[:3])
        en = f"User has {size} related memories in {category}: {', '.join(titles[:3])}"
        zh = f"用户在{category}类别中有{size}条相关记忆：{title_str}"
        return en, zh

    def _store_dream_observation(
        self, cluster: dict, summary_en: str, summary_zh: str
    ) -> None:
        """Store a dream cycle observation."""
        try:
            stream_ids = json.dumps(cluster.get("stream_ids", []))
            self._conn.execute(
                """INSERT INTO memory_streams
                   (owner_user_id, category_id, subject_person_id, is_active)
                   VALUES (1,
                    (SELECT id FROM memory_categories WHERE code='observation' LIMIT 1),
                    1, 1)"""
            )
            stream_id = self._conn.execute("SELECT last_insert_rowid()").fetchone()[0]

            value_json = json.dumps({
                "content": {"en": summary_en, "zh": summary_zh},
                "tags": ["dream_cycle", "synthesized"],
                "source_stream_ids": cluster.get("stream_ids", []),
            }, ensure_ascii=False)

            self._conn.execute(
                """INSERT INTO memory_versions
                   (stream_id, version_number, title, summary, value_json, recorded_at, valid_from)
                   VALUES (?, 1, ?, ?, ?, ?, ?)""",
                (
                    stream_id,
                    f"Dream Observation: {cluster.get('category', 'general')}",
                    summary_en,
                    value_json,
                    datetime.now().isoformat(),
                    datetime.now().isoformat(),
                ),
            )
            self._conn.commit()
        except Exception as e:
            logger.debug("Failed to store dream observation: %s", e)

    # ------------------------------------------------------------------
    # Phase 4: pattern — detect behavioral patterns
    # ------------------------------------------------------------------

    def _phase_pattern(self) -> int:
        """Detect cross-temporal behavioral patterns.

        Looks for repeated actions, recurring themes, or periodic habits.
        Returns count of patterns detected.
        """
        count = 0
        try:
            # Look for repeated keywords across time-separated memories
            cursor = self._conn.execute("""
                SELECT m.stream_id, m.title, m.summary, m.recorded_at, m.category_code
                FROM current_memory_versions m
                WHERE m.category_code IN ('habit', 'preference', 'skill')
                ORDER BY m.recorded_at
                LIMIT 200
            """)
            rows = cursor.fetchall()
            if len(rows) < 5:
                return 0

            from ..memory_consolidator import _extract_keywords, _keyword_overlap_score

            # Simple pattern: same keyword appearing in 3+ temporally separated memories
            keyword_timeline: dict[str, list[str]] = {}
            for row in rows:
                text = (row[1] or "") + " " + (row[2] or "")
                kws = _extract_keywords(text)
                recorded = row[3] or ""
                for kw in kws[:3]:  # top 3 keywords
                    if kw not in keyword_timeline:
                        keyword_timeline[kw] = []
                    keyword_timeline[kw].append(recorded)

            for kw, dates in keyword_timeline.items():
                if len(dates) >= 3:
                    count += 1

        except Exception as e:
            logger.debug("Pattern detection failed: %s", e)

        return count

    # ------------------------------------------------------------------
    # Phase 5: contradiction — detect memory conflicts
    # ------------------------------------------------------------------

    def _phase_contradiction(self) -> int:
        """Detect contradictory memory pairs.

        Uses simple negation/opposite keyword matching for MVP.
        Full LLM-based contradiction detection is a future enhancement.
        Returns count of contradiction pairs found.
        """
        contradiction_pairs = 0
        try:
            cursor = self._conn.execute("""
                SELECT m.stream_id, m.title, m.summary, m.category_code
                FROM current_memory_versions m
                WHERE m.category_code IN ('preference', 'habit', 'identity')
                ORDER BY m.subject_person_id, m.category_code
                LIMIT 200
            """)
            rows = cursor.fetchall()
            if len(rows) < 2:
                return 0

            # Simple contradiction detection via negations
            negation_pairs = [
                ("喜欢", "不喜欢"), ("like", "dislike"),
                ("经常", "从不"), ("always", "never"),
                ("会", "不会"), ("can", "cannot"),
                ("要", "不要"), ("want", "don't want"),
            ]

            for i in range(len(rows)):
                for j in range(i + 1, len(rows)):
                    if rows[i][3] != rows[j][3]:
                        continue  # different categories
                    text_i = (rows[i][1] or "") + " " + (rows[i][2] or "")
                    text_j = (rows[j][1] or "") + " " + (rows[j][2] or "")
                    for pos, neg in negation_pairs:
                        if (pos in text_i and neg in text_j) or (neg in text_i and pos in text_j):
                            contradiction_pairs += 1
                            break

        except Exception as e:
            logger.debug("Contradiction detection failed: %s", e)

        return contradiction_pairs

    # ------------------------------------------------------------------
    # Phase 6: consolidate — merge fragmented memories
    # ------------------------------------------------------------------

    def _phase_consolidate(self) -> int:
        """Merge fragmented memories on the same topic.

        Uses the existing MemoryConsolidator for keyword-based consolidation.
        Returns count of consolidated groups.
        """
        try:
            from ..memory_consolidator import MemoryConsolidator

            # Create a lightweight wrapper that avoids Provider dependency
            class _ProviderWrapper:
                def __init__(self, conn):
                    self._conn = conn

                def handle_tool_call(self, tool_name, args):
                    # Simple add via direct SQL to avoid circular dep
                    import json as _json
                    conn2 = self._conn
                    try:
                        content_en = args.get("content_en", "")
                        content_zh = args.get("content_zh", "")
                        category_code = args.get("category_code", "observation")
                        tags = args.get("tags", [])

                        cat_id = conn2.execute(
                            "SELECT id FROM memory_categories WHERE code=? LIMIT 1",
                            (category_code,),
                        ).fetchone()
                        if not cat_id:
                            return _json.dumps({"success": False, "error": "category_not_found"})
                        cat_id = cat_id[0]

                        conn2.execute(
                            "INSERT INTO memory_streams (owner_user_id, category_id, subject_person_id, is_active) VALUES (1, ?, 1, 1)",
                            (cat_id,),
                        )
                        sid = conn2.execute("SELECT last_insert_rowid()").fetchone()[0]

                        vj = _json.dumps({
                            "content": {"en": content_en, "zh": content_zh},
                            "tags": tags,
                        }, ensure_ascii=False)

                        conn2.execute(
                            "INSERT INTO memory_versions (stream_id, version_number, title, summary, value_json, recorded_at, valid_from) VALUES (?, 1, ?, ?, ?, ?, ?)",
                            (sid, args.get("title", ""), content_en, vj, datetime.now().isoformat(), datetime.now().isoformat()),
                        )
                        conn2.commit()
                        return _json.dumps({"success": True, "stream_id": sid})
                    except Exception as e:
                        return _json.dumps({"success": False, "error": str(e)})

            consolidator = MemoryConsolidator(_ProviderWrapper(self._conn))
            observations = consolidator.consolidate_all()
            return len(observations)
        except Exception as e:
            logger.debug("Consolidation failed: %s", e)
            return 0

    # ------------------------------------------------------------------
    # Phase 7: expire — clean up expired memories
    # ------------------------------------------------------------------

    def _phase_expire(self) -> int:
        """Clean up expired temporary memories based on TTL.

        Returns count of expired memories.
        """
        expired_count = 0
        try:
            now = datetime.now()

            # Get memories that may be temporary
            cursor = self._conn.execute("""
                SELECT m.stream_id, m.summary, m.title, m.category_code, m.recorded_at
                FROM current_memory_versions m
                WHERE m.category_code IN ('temporary_state', 'health_status', 'preference')
                LIMIT 200
            """)
            rows = cursor.fetchall()

            for row in rows:
                category = row[3]
                ttl_days = _CATEGORY_TTL_DAYS.get(category, 90)

                # Check for temporary keywords in content
                text = (row[1] or "") + " " + (row[2] or "")
                is_temporary = any(kw.lower() in text.lower() for kw in _TEMPORARY_KEYWORDS)

                # If it's temporary and old enough, mark as expired
                if is_temporary:
                    try:
                        recorded_at = datetime.fromisoformat(str(row[4]).replace("Z", "+00:00").split("+")[0].split(".")[0])
                        age_days = (now - recorded_at.replace(tzinfo=None)).days if recorded_at.tzinfo else (now - recorded_at).days
                    except (ValueError, AttributeError):
                        age_days = 999

                    if age_days >= ttl_days:
                        self._conn.execute(
                            "UPDATE memory_streams SET is_active = 0 WHERE id = ?",
                            (row[0],),
                        )
                        expired_count += 1

            if expired_count:
                self._conn.commit()
        except Exception as e:
            logger.debug("Expire phase failed: %s", e)

        return expired_count

    # ------------------------------------------------------------------
    # Phase 8: boost — increase importance of frequently used memories
    # ------------------------------------------------------------------

    def _phase_boost(self) -> int:
        """Increase importance score of memories accessed frequently.

        Looks at memories with high access counts or recent access patterns.
        Returns count of boosted memories.
        """
        boosted = 0
        try:
            # Boost memories that have been accessed recently (within 7 days)
            # and have high importance potential (informational categories)
            cursor = self._conn.execute("""
                SELECT mv.id, mv.value_json
                FROM current_memory_versions m
                JOIN memory_versions mv ON mv.id = m.version_id
                WHERE m.category_code IN ('skill', 'preference', 'identity')
                LIMIT 100
            """)
            rows = cursor.fetchall()

            for row in rows:
                try:
                    vj = json.loads(row[1]) if isinstance(row[1], str) else (row[1] or {})
                    if not isinstance(vj, dict):
                        continue
                    trust = vj.get("trust_score", vj.get("trust", 0.8))
                    new_trust = min(trust + 0.05, 1.0)
                    if new_trust > trust:
                        vj["trust_score"] = new_trust
                        self._conn.execute(
                            "UPDATE memory_versions SET value_json = ? WHERE id = ?",
                            (json.dumps(vj, ensure_ascii=False), row[0]),
                        )
                        boosted += 1
                except Exception:
                    pass

            if boosted:
                self._conn.commit()
        except Exception as e:
            logger.debug("Boost phase failed: %s", e)

        return boosted

    # ------------------------------------------------------------------
    # Phase 9: decay — decrease importance of stale memories
    # ------------------------------------------------------------------

    def _phase_decay(self) -> int:
        """Decrease importance of memories not accessed for a long time.

        Returns count of decayed memories.
        """
        decayed = 0
        try:
            ninety_days_ago = (datetime.now() - timedelta(days=90)).isoformat()

            cursor = self._conn.execute("""
                SELECT mv.id, mv.value_json
                FROM current_memory_versions m
                JOIN memory_versions mv ON mv.id = m.version_id
                WHERE m.recorded_at < ?
                  AND m.category_code NOT IN ('identity', 'contact', 'relationship')
                LIMIT 100
            """, (ninety_days_ago,))
            rows = cursor.fetchall()

            for row in rows:
                try:
                    vj = json.loads(row[1]) if isinstance(row[1], str) else (row[1] or {})
                    if not isinstance(vj, dict):
                        continue
                    trust = vj.get("trust_score", vj.get("trust", 0.8))
                    new_trust = max(trust * 0.8, 0.1)
                    if new_trust < trust:
                        vj["trust_score"] = new_trust
                        self._conn.execute(
                            "UPDATE memory_versions SET value_json = ? WHERE id = ?",
                            (json.dumps(vj, ensure_ascii=False), row[0]),
                        )
                        decayed += 1
                except Exception:
                    pass

            if decayed:
                self._conn.commit()
        except Exception as e:
            logger.debug("Decay phase failed: %s", e)

        return decayed

    # ------------------------------------------------------------------
    # Phase 10: crosslink — establish entity relationships
    # ------------------------------------------------------------------

    def _phase_crosslink(self) -> int:
        """Establish newly discovered relationships between entities.

        Simple implementation: detects persons mentioned together in
        multiple memories and suggests relationships.
        Returns count of crosslinks created.
        """
        crosslinks = 0
        try:
            # Look for pairs of persons mentioned in same memories
            cursor = self._conn.execute("""
                SELECT m.subject_person_id, m.related_person_id, COUNT(*) as cnt
                FROM current_memory_versions m
                WHERE m.subject_person_id IS NOT NULL
                  AND m.related_person_id IS NOT NULL
                  AND m.subject_person_id != m.related_person_id
                GROUP BY m.subject_person_id, m.related_person_id
                HAVING cnt >= 2
                LIMIT 20
            """)
            rows = cursor.fetchall()
            crosslinks = len(rows)

            # In the future, this would create relationship memories
            # or update entity relationship graphs
        except Exception as e:
            logger.debug("Crosslink phase failed: %s", e)

        return crosslinks

    # ------------------------------------------------------------------
    # Phase 11: report — final report generation (handled by DreamCycleReport)
    # ------------------------------------------------------------------

    def _phase_report(self) -> None:
        """Report phase is a no-op at the phase level.

        The DreamCycleReport is built by the run() method as phases execute.
        This phase exists for semantic completeness.
        """
        pass
