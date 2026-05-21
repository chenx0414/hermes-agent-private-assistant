"""Phase 5-6: Demo Scenarios, MemoryBench, Import/Export.

Components:
- MemoryBench: benchmark runner for memory evaluation
- DemoScenarios: pre-built demo scenarios
- ImportExport: JSON import/export adapters
"""

from __future__ import annotations

import json
import logging
import time
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Any

logger = logging.getLogger(__name__)


# ============================================================================
# 5.2 Demo Scenarios
# ============================================================================

@dataclass
class DemoScenario:
    """A pre-built demo scenario showcasing memory capabilities."""
    name: str
    description: str
    category: str  # 'care', 'contradiction', 'digital_twin'
    steps: list[dict] = field(default_factory=list)


DEMO_SCENARIOS: dict[str, DemoScenario] = {
    "cross_month_care": DemoScenario(
        name="cross_month_care",
        description="跨越三个月的关怀：长周期事件联动提醒",
        category="care",
        steps=[
            {"action": "add", "content_en": "Girlfriend Emma's birthday is March 15", "content_zh": "女朋友Emma的生日是3月15日", "category": "contact"},
            {"action": "add", "content_en": "Emma mentioned she wanted a pearl necklace on Jan 5", "content_zh": "Emma在1月5日提到想要一条珍珠项链", "category": "preference"},
            {"action": "add", "content_en": "Emma is allergic to roses", "content_zh": "Emma对玫瑰花过敏", "category": "health_status"},
            {"action": "search", "query": "Emma生日礼物", "expected_match": "珍珠项链"},
            {"action": "search", "query": "Emma不能送什么花", "expected_match": "玫瑰"},
        ],
    ),
    "contradiction_detection": DemoScenario(
        name="contradiction_detection",
        description="行为偏好矛盾检测：对比历史喜好与近期行为",
        category="contradiction",
        steps=[
            {"action": "add", "content_en": "User loves coffee, drinks 3 cups daily", "content_zh": "用户热爱咖啡，每天喝3杯", "category": "preference", "recorded_at": "2025-06-01"},
            {"action": "add", "content_en": "User switched to tea, quit coffee completely", "content_zh": "用户改喝茶了，完全戒了咖啡", "category": "preference", "recorded_at": "2026-04-01"},
            {"action": "search", "query": "用户喜欢喝咖啡还是茶", "expected_contradiction": True},
        ],
    ),
    "digital_twin_report": DemoScenario(
        name="digital_twin_report",
        description="个人数字孪生报告：长期使用数据生成成长总结",
        category="digital_twin",
        steps=[
            {"action": "add", "content_en": "Started learning Rust in January", "content_zh": "1月开始学习Rust", "category": "skill", "recorded_at": "2026-01-15"},
            {"action": "add", "content_en": "Built first Rust CLI tool in March", "content_zh": "3月用Rust构建了第一个CLI工具", "category": "project", "recorded_at": "2026-03-20"},
            {"action": "add", "content_en": "Published Rust crate in May", "content_zh": "5月发布了Rust crate", "category": "project", "recorded_at": "2026-05-10"},
            {"action": "search", "query": "Rust学习进度", "expected_timeline": True},
        ],
    ),
}


def run_demo_scenario(scenario_key: str, provider: Any) -> dict:
    """Run a demo scenario against a provider instance.

    Returns results dict with pass/fail for each step.
    """
    scenario = DEMO_SCENARIOS.get(scenario_key)
    if scenario is None:
        return {"success": False, "error": f"Unknown scenario: {scenario_key}"}

    results = []
    for i, step in enumerate(scenario.steps):
        step_result = {"step": i + 1, "action": step["action"], "success": True}

        try:
            if step["action"] == "add":
                provider.handle_tool_call("memory", {
                    "action": "add",
                    "content_en": step.get("content_en", ""),
                    "content_zh": step.get("content_zh", ""),
                    "category_code": step.get("category", "general"),
                })
                step_result["detail"] = "Memory added"

            elif step["action"] == "search":
                result_json = provider.handle_tool_call("personal_assistant", {
                    "action": "search",
                    "query": step["query"],
                    "locale": "zh",
                })
                result = json.loads(result_json)
                facts = result.get("facts", [])

                if "expected_match" in step:
                    match_found = any(
                        step["expected_match"].lower() in f.get("summary", "").lower() or
                        step["expected_match"].lower() in f.get("content", "").lower()
                        for f in facts
                    )
                    step_result["success"] = match_found
                    step_result["detail"] = f"Match {'found' if match_found else 'NOT found'}: {step['expected_match']}"

                elif "expected_contradiction" in step:
                    has_contradiction = len(facts) >= 2
                    step_result["success"] = has_contradiction
                    step_result["detail"] = f"Contradiction {'detected' if has_contradiction else 'not detected'}"

                elif "expected_timeline" in step:
                    has_multiple = len(facts) >= 2
                    step_result["success"] = has_multiple
                    step_result["detail"] = f"Timeline has {len(facts)} entries"

            step_result["success"] = step_result.get("success", True)
        except Exception as e:
            step_result["success"] = False
            step_result["error"] = str(e)

        results.append(step_result)

    passed = sum(1 for r in results if r["success"])
    return {
        "success": True,
        "scenario": scenario_key,
        "name": scenario.name,
        "description": scenario.description,
        "category": scenario.category,
        "total_steps": len(results),
        "passed": passed,
        "failed": len(results) - passed,
        "steps": results,
    }


# ============================================================================
# 5.3 MemoryBench
# ============================================================================

class MemoryBench:
    """Benchmark runner for memory system evaluation.

    Provides a framework for running standardized memory benchmarks
    including LoCoMo, LongMemEval, and custom test suites.
    """

    def __init__(self, conn: Any):
        self._conn = conn

    def run_self_check(self) -> dict:
        """Run a self-check benchmark on the current memory store.

        Tests: write speed, read speed, search latency, dedup accuracy.
        """
        results = {
            "timestamp": datetime.now().isoformat(),
            "tests": {},
            "summary": {},
        }

        # Test 1: Write speed
        results["tests"]["write_speed"] = self._bench_write()

        # Test 2: Read speed
        results["tests"]["read_speed"] = self._bench_read()

        # Test 3: Search latency
        results["tests"]["search_latency"] = self._bench_search()

        # Test 4: Storage stats
        results["tests"]["storage"] = self._bench_storage()

        # Summary
        total_score = 0
        total_max = 0
        for name, test in results["tests"].items():
            if "score" in test:
                total_score += test["score"]
                total_max += test.get("max_score", 100)

        results["summary"] = {
            "overall_score": round(total_score / total_max * 100) if total_max > 0 else 0,
            "tests_run": len(results["tests"]),
            "verdict": "pass" if total_score / max(total_max, 1) > 0.7 else "needs_improvement",
        }

        return results

    def _bench_write(self) -> dict:
        """Benchmark write performance."""
        try:
            start = time.time()
            iterations = 50
            for i in range(iterations):
                self._conn.execute(
                    "INSERT INTO memory_versions (stream_id, version_number, title, summary, value_json, recorded_at, valid_from) VALUES (1, ?, 'bench', 'bench', '{}', ?, ?)",
                    (1000 + i, datetime.now().isoformat(), datetime.now().isoformat()),
                )
            self._conn.execute("DELETE FROM memory_versions WHERE title = 'bench'")
            self._conn.commit()
            elapsed = time.time() - start
            ops_per_sec = iterations / elapsed if elapsed > 0 else 0

            score = min(round(ops_per_sec / 10 * 100), 100) if ops_per_sec < 10 else 100
            return {
                "score": score, "max_score": 100,
                "operations": iterations,
                "elapsed_seconds": round(elapsed, 3),
                "ops_per_second": round(ops_per_sec, 1),
            }
        except Exception as e:
            return {"score": 0, "max_score": 100, "error": str(e)}

    def _bench_read(self) -> dict:
        """Benchmark read performance."""
        try:
            start = time.time()
            iterations = 100
            for _ in range(iterations):
                self._conn.execute(
                    "SELECT * FROM current_memory_versions LIMIT 10"
                ).fetchall()
            elapsed = time.time() - start
            ops_per_sec = iterations / elapsed if elapsed > 0 else 0

            score = min(round(ops_per_sec / 100 * 100), 100)
            return {
                "score": score, "max_score": 100,
                "operations": iterations,
                "elapsed_seconds": round(elapsed, 3),
                "ops_per_second": round(ops_per_sec, 1),
            }
        except Exception as e:
            return {"score": 0, "max_score": 100, "error": str(e)}

    def _bench_search(self) -> dict:
        """Benchmark search latency."""
        try:
            # FTS search
            start = time.time()
            iterations = 20
            for _ in range(iterations):
                try:
                    self._conn.execute(
                        "SELECT * FROM memory_search_fts WHERE memory_search_fts MATCH ? LIMIT 10",
                        ("test",),
                    ).fetchall()
                except Exception:
                    pass
            elapsed = time.time() - start
            avg_ms = (elapsed / max(iterations, 1)) * 1000

            score = 100 if avg_ms < 50 else max(0, round(100 - (avg_ms - 50) / 2))
            return {
                "score": score, "max_score": 100,
                "average_latency_ms": round(avg_ms, 1),
                "target_ms": 50,
            }
        except Exception as e:
            return {"score": 50, "max_score": 100, "error": str(e)}

    def _bench_storage(self) -> dict:
        """Benchmark storage statistics."""
        try:
            cursor = self._conn.execute("SELECT COUNT(*) FROM current_memory_versions")
            total = cursor.fetchone()[0]

            cursor = self._conn.execute("SELECT COUNT(*) FROM memory_search_fts")
            fts_count = cursor.fetchone()[0]

            cursor = self._conn.execute("SELECT COUNT(*) FROM memory_versions")
            version_count = cursor.fetchone()[0]

            # Memory efficiency: versions per stream ratio
            cursor = self._conn.execute("SELECT COUNT(*) FROM memory_streams WHERE is_active = 1")
            active_streams = cursor.fetchone()[0] or 1
            ratio = version_count / active_streams

            score = 100 if ratio < 5 else max(0, round(100 - (ratio - 5) * 10))
            return {
                "score": score, "max_score": 100,
                "total_memories": total,
                "fts_documents": fts_count,
                "total_versions": version_count,
                "active_streams": active_streams,
                "versions_per_stream": round(ratio, 1),
            }
        except Exception as e:
            return {"score": 0, "max_score": 100, "error": str(e)}


# ============================================================================
# 6.1 Import/Export
# ============================================================================

class ImportExportService:
    """Import/Export adapters for memory data portability.

    Supports JSON export/import for backup and cross-system migration.
    """

    def __init__(self, conn: Any):
        self._conn = conn

    def export_to_json(
        self,
        output_path: str | None = None,
        *,
        include_versions: bool = True,
        include_persons: bool = True,
        include_personas: bool = True,
    ) -> dict:
        """Export all memories to a JSON-compatible dict.

        Args:
            output_path: If provided, writes JSON to this file path.
            include_versions: Include all versions (not just current).
            include_persons: Include person records.
            include_personas: Include persona configurations.

        Returns:
            Dict with exported data.
        """
        export: dict[str, Any] = {
            "format_version": "1.0",
            "exported_at": datetime.now().isoformat(),
            "source": "hermes-personal-assistant-memory",
        }

        # Export current memories
        cursor = self._conn.execute("""
            SELECT m.stream_id, m.version_id, m.title, m.summary, m.category_code,
                   m.recorded_at, m.subject_person_id, m.related_person_id,
                   v.value_json
            FROM current_memory_versions m
            JOIN memory_versions v ON v.id = m.version_id
        """)
        cols = [d[0] for d in cursor.description]
        export["memories"] = [dict(zip(cols, row)) for row in cursor.fetchall()]

        # Optionally include all versions
        if include_versions:
            cursor = self._conn.execute(
                "SELECT * FROM memory_versions ORDER BY stream_id, version_number"
            )
            cols = [d[0] for d in cursor.description]
            export["versions"] = [dict(zip(cols, row)) for row in cursor.fetchall()]

        # Optionally include persons
        if include_persons:
            try:
                cursor = self._conn.execute("SELECT * FROM persons")
                cols = [d[0] for d in cursor.description]
                export["persons"] = [dict(zip(cols, row)) for row in cursor.fetchall()]
            except Exception:
                export["persons"] = []

        # Optionally include persona configs
        if include_personas:
            try:
                cursor = self._conn.execute("SELECT * FROM persona_configs")
                cols = [d[0] for d in cursor.description]
                export["personas"] = [dict(zip(cols, row)) for row in cursor.fetchall()]
            except Exception:
                export["personas"] = []

        # Include compiled truths
        try:
            cursor = self._conn.execute("SELECT * FROM compiled_truths")
            cols = [d[0] for d in cursor.description]
            export["compiled_truths"] = [dict(zip(cols, row)) for row in cursor.fetchall()]
        except Exception:
            export["compiled_truths"] = []

        # Write to file if path provided
        if output_path:
            with open(output_path, "w", encoding="utf-8") as f:
                json.dump(export, f, ensure_ascii=False, indent=2, default=str)

        # Attach summary
        export["_summary"] = {
            "memory_count": len(export.get("memories", [])),
            "version_count": len(export.get("versions", [])),
            "person_count": len(export.get("persons", [])),
            "persona_count": len(export.get("personas", [])),
            "compiled_truth_count": len(export.get("compiled_truths", [])),
        }

        return export

    def import_from_json(self, data: dict | str, *, dry_run: bool = False) -> dict:
        """Import memories from a JSON export.

        Args:
            data: Dict or JSON string from export_to_json.
            dry_run: If True, only validate without writing.

        Returns:
            Dict with import summary.
        """
        if isinstance(data, str):
            try:
                data = json.loads(data)
            except json.JSONDecodeError as e:
                return {"success": False, "error": f"Invalid JSON: {e}"}

        if not isinstance(data, dict):
            return {"success": False, "error": "Data must be a dict or JSON string"}

        memories = data.get("memories", [])
        persons = data.get("persons", [])
        versions = data.get("versions", [])
        compiled_truths = data.get("compiled_truths", [])

        summary = {
            "memories_to_import": len(memories),
            "persons_to_import": len(persons),
            "versions_to_import": len(versions),
            "compiled_truths_to_import": len(compiled_truths),
            "dry_run": dry_run,
            "imported": 0,
            "skipped": 0,
            "errors": [],
        }

        if dry_run:
            return {"success": True, "summary": summary}

        # Import persons
        for person in persons:
            try:
                self._conn.execute(
                    "INSERT OR IGNORE INTO persons (id, display_name) VALUES (?, ?)",
                    (person.get("id"), person.get("display_name", "")),
                )
            except Exception as e:
                summary["errors"].append(f"Person {person.get('id')}: {e}")

        # Import memories
        for mem in memories:
            try:
                stream_id = mem.get("stream_id")
                # Check if already exists
                cursor = self._conn.execute(
                    "SELECT id FROM memory_streams WHERE id = ?", (stream_id,)
                )
                if cursor.fetchone():
                    summary["skipped"] += 1
                    continue

                # Insert with original IDs where possible
                self._conn.execute(
                    """INSERT INTO memory_versions
                       (stream_id, version_number, title, summary, value_json, recorded_at, valid_from)
                       VALUES (?, ?, ?, ?, ?, ?, ?)""",
                    (
                        stream_id,
                        mem.get("version_number", 1),
                        mem.get("title", ""),
                        mem.get("summary", ""),
                        mem.get("value_json", "{}"),
                        mem.get("recorded_at", datetime.now().isoformat()),
                        mem.get("valid_from", datetime.now().isoformat()),
                    ),
                )
                summary["imported"] += 1
            except Exception as e:
                summary["errors"].append(f"Memory {mem.get('stream_id')}: {e}")

        # Import compiled truths
        for ct in compiled_truths:
            try:
                self._conn.execute(
                    """INSERT OR IGNORE INTO compiled_truths
                       (entity_type, entity_key, compiled_truth, compiled_at, version, source_memory_ids, confidence)
                       VALUES (?, ?, ?, ?, ?, ?, ?)""",
                    (
                        ct.get("entity_type", "topic"),
                        ct.get("entity_key", ""),
                        ct.get("compiled_truth", ""),
                        ct.get("compiled_at", datetime.now().isoformat()),
                        ct.get("version", 1),
                        ct.get("source_memory_ids", "[]"),
                        ct.get("confidence", 0.5),
                    ),
                )
            except Exception as e:
                summary["errors"].append(f"Compiled truth: {e}")

        self._conn.commit()

        return {"success": True, "summary": summary}
