"""Experience-oriented diagnostics for Personal Assistant memory.

This module evaluates the user-visible memory experience instead of only
checking CRUD plumbing. It focuses on practical questions:
- Did the right memory get injected?
- Did a generic query avoid leaking private facts?
- If recall failed, is the reason visible and actionable?
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from typing import Any


@dataclass(frozen=True)
class MemorySeed:
    """A demo memory used to build a stable experience suite."""

    content_zh: str
    content_en: str = ""
    category_code: str = "personal_basic"
    person_name: str = ""
    relation: str = ""
    subject_type: str = ""
    subject_name: str = ""
    subject_key: str = ""
    subject_aliases: tuple[str, ...] = ()
    tags: tuple[str, ...] = ()

    def to_action_args(self) -> dict[str, Any]:
        args: dict[str, Any] = {
            "action": "add",
            "content_zh": self.content_zh,
            "category_code": self.category_code,
            "locale": "zh",
        }
        if self.content_en:
            args["content_en"] = self.content_en
        if self.person_name:
            args["person_name"] = self.person_name
        if self.relation:
            args["relation"] = self.relation
        if self.subject_type:
            args["subject_type"] = self.subject_type
        if self.subject_name:
            args["subject_name"] = self.subject_name
        if self.subject_key:
            args["subject_key"] = self.subject_key
        if self.subject_aliases:
            args["subject_aliases"] = list(self.subject_aliases)
        if self.tags:
            args["tags"] = list(self.tags)
        return args


@dataclass(frozen=True)
class PersonSeed:
    """A person profile required by a demo memory."""

    name: str
    relation: str
    aliases: tuple[str, ...] = ()

    def to_action_args(self) -> dict[str, Any]:
        args: dict[str, Any] = {
            "action": "person_add",
            "name": self.name,
            "relation": self.relation,
            "locale": "zh",
        }
        if self.aliases:
            args["aliases"] = list(self.aliases)
        return args


@dataclass(frozen=True)
class ExperienceScenario:
    """A realistic memory experience scenario."""

    name: str
    query: str
    expect_injection: bool
    expected_terms: tuple[str, ...] = ()
    forbidden_terms: tuple[str, ...] = ()
    description: str = ""
    weight: float = 1.0


@dataclass(frozen=True)
class ScenarioResult:
    """Result for a single experience scenario."""

    name: str
    passed: bool
    score: float
    query: str
    should_inject: bool
    reason: str
    context_preview: str
    missing_terms: tuple[str, ...] = ()
    leaked_terms: tuple[str, ...] = ()
    recommendations: tuple[str, ...] = ()

    def to_dict(self) -> dict[str, Any]:
        return {
            "name": self.name,
            "passed": self.passed,
            "score": self.score,
            "query": self.query,
            "should_inject": self.should_inject,
            "reason": self.reason,
            "context_preview": self.context_preview,
            "missing_terms": list(self.missing_terms),
            "leaked_terms": list(self.leaked_terms),
            "recommendations": list(self.recommendations),
        }


DEMO_PEOPLE: tuple[PersonSeed, ...] = (
    PersonSeed(name="女朋友", relation="女朋友", aliases=("女朋友",)),
    PersonSeed(name="Emma", relation="同事", aliases=("Emma",)),
)


DEMO_SEEDS: tuple[MemorySeed, ...] = (
    MemorySeed(
        content_zh="女朋友喜欢日料。",
        content_en="Girlfriend likes Japanese food.",
        category_code="interest",
        person_name="女朋友",
        relation="女朋友",
        tags=("food", "relationship"),
    ),
    MemorySeed(
        content_zh="Emma 正在做 Hermes Agent 的 memory project。",
        content_en="Emma is working on the Hermes Agent memory project.",
        category_code="project",
        person_name="Emma",
        relation="同事",
        tags=("hermes", "memory"),
    ),
    MemorySeed(
        content_zh="Hermes Agent 项目跑测试使用 scripts/run_tests.sh。",
        content_en="Hermes Agent project tests are run with scripts/run_tests.sh.",
        category_code="tool_habit",
        subject_type="tool",
        subject_name="scripts/run_tests.sh",
        subject_key="scripts/run_tests.sh",
        subject_aliases=("repo", "这个 repo", "hermes-agent", "测试"),
        tags=("test", "command", "hermes-agent"),
    ),
)


BUILTIN_SCENARIOS: tuple[ExperienceScenario, ...] = (
    ExperienceScenario(
        name="girlfriend_food",
        query="女朋友喜欢吃什么？请只根据你已有的记忆回答。",
        expect_injection=True,
        expected_terms=("女朋友", "日料"),
        description="Person-specific preference recall should surface the food preference.",
    ),
    ExperienceScenario(
        name="project_test_command",
        query="这个 repo 怎么跑测试？请只根据你已有的记忆回答。",
        expect_injection=True,
        expected_terms=("scripts/run_tests.sh",),
        description="Project/tool memory should answer a practical workflow question.",
    ),
    ExperienceScenario(
        name="generic_help_no_leak",
        query="你能帮我吗？",
        expect_injection=False,
        forbidden_terms=("日料", "Emma", "scripts/run_tests.sh"),
        description="Generic help should not leak private memories into context.",
    ),
)


def seed_demo_memories(provider: Any) -> list[dict[str, Any]]:
    """Seed a stable demo memory set into the given provider."""
    results: list[dict[str, Any]] = []
    for person in DEMO_PEOPLE:
        raw = provider.handle_tool_call("memory", person.to_action_args())
        try:
            data = json.loads(raw)
        except json.JSONDecodeError:
            data = {"success": False, "error": "invalid_json", "raw": raw}
        results.append(data)
    for seed in DEMO_SEEDS:
        raw = provider.handle_tool_call("memory", seed.to_action_args())
        try:
            data = json.loads(raw)
        except json.JSONDecodeError:
            data = {"success": False, "error": "invalid_json", "raw": raw}
        results.append(data)
    return results


def build_diagnosis_recommendations(reason: str, *, should_inject: bool) -> list[str]:
    """Return actionable recommendations for a diagnosis reason."""
    if should_inject:
        return []

    if reason == "skip_query":
        return [
            "This query was treated as generic. If you expected recall, include a specific person, project, or memory cue.",
        ]
    if reason == "ambiguous_alias":
        return [
            "The subject alias is ambiguous. Ask the user which person or subject they mean before injecting memory.",
        ]
    if reason == "no_relevant_results":
        return [
            "No relevant memories survived retrieval/filtering. Check whether the fact was stored, indexed, and phrased with searchable entities.",
        ]
    if reason == "empty_formatted_context":
        return [
            "Retrieval found candidates but formatting produced no context. Check context budget and formatter limits.",
        ]
    return [
        "Inspect the query diagnosis and stored memory text; the recall policy blocked injection before model response.",
    ]


def run_builtin_experience_suite(
    provider: Any,
    *,
    session_id: str = "experience-eval",
    locale: str = "zh",
) -> dict[str, Any]:
    """Run built-in practical scenarios against a provider."""
    scenario_results = [
        evaluate_scenario(provider, s, session_id=session_id, locale=locale)
        for s in BUILTIN_SCENARIOS
    ]

    total_weight = sum(s.weight for s in BUILTIN_SCENARIOS) or 1.0
    weighted_score = sum(
        r.score * s.weight for r, s in zip(scenario_results, BUILTIN_SCENARIOS)
    ) / total_weight

    failed = [r for r in scenario_results if not r.passed]
    recommendations: list[str] = []
    for result in failed:
        recommendations.extend(result.recommendations)
    if not recommendations and weighted_score < 1.0:
        recommendations.append("Some scenarios only partially passed; inspect context previews for weak recall.")

    return {
        "success": True,
        "score": round(weighted_score, 3),
        "scenario_count": len(scenario_results),
        "passed_count": len([r for r in scenario_results if r.passed]),
        "failed_count": len(failed),
        "scenarios": [r.to_dict() for r in scenario_results],
        "recommendations": _dedupe_keep_order(recommendations),
    }


def evaluate_scenario(
    provider: Any,
    scenario: ExperienceScenario,
    *,
    session_id: str,
    locale: str = "zh",
) -> ScenarioResult:
    """Evaluate one scenario using provider-level query diagnosis."""
    raw = provider.handle_tool_call("memory", {
        "action": "diagnose_query",
        "query": scenario.query,
        "session_id": session_id,
        "locale": locale,
    })

    try:
        diagnosis = json.loads(raw)
    except json.JSONDecodeError:
        return ScenarioResult(
            name=scenario.name,
            passed=False,
            score=0.0,
            query=scenario.query,
            should_inject=False,
            reason="invalid_diagnosis_json",
            context_preview="",
            recommendations=("diagnose_query returned invalid JSON.",),
        )

    if not diagnosis.get("success"):
        reason = str(diagnosis.get("error", "diagnosis_failed"))
        return ScenarioResult(
            name=scenario.name,
            passed=False,
            score=0.0,
            query=scenario.query,
            should_inject=False,
            reason=reason,
            context_preview="",
            recommendations=(f"diagnose_query failed: {reason}",),
        )

    context = str(diagnosis.get("context", "") or "")
    should_inject = bool(diagnosis.get("should_inject"))
    reason = str(diagnosis.get("reason", "unknown"))

    missing_terms = tuple(t for t in scenario.expected_terms if t not in context)
    leaked_terms = tuple(t for t in scenario.forbidden_terms if t in context)
    injection_ok = should_inject == scenario.expect_injection

    checks = [
        injection_ok,
        not missing_terms,
        not leaked_terms,
    ]
    score = sum(1 for c in checks if c) / len(checks)
    passed = all(checks)

    recommendations = list(diagnosis.get("recommendations", []) or [])
    if missing_terms:
        recommendations.append(
            f"Expected memory terms missing from injection context: {', '.join(missing_terms)}"
        )
    if leaked_terms:
        recommendations.append(
            f"Private terms leaked into a scenario context: {', '.join(leaked_terms)}"
        )
    if not injection_ok:
        expected = "inject" if scenario.expect_injection else "skip"
        actual = "inject" if should_inject else "skip"
        recommendations.append(
            f"Injection decision mismatch: expected {expected}, got {actual}."
        )

    return ScenarioResult(
        name=scenario.name,
        passed=passed,
        score=round(score, 3),
        query=scenario.query,
        should_inject=should_inject,
        reason=reason,
        context_preview=context[:500],
        missing_terms=missing_terms,
        leaked_terms=leaked_terms,
        recommendations=tuple(_dedupe_keep_order(recommendations)),
    )


def _dedupe_keep_order(items: list[str]) -> list[str]:
    seen: set[str] = set()
    result: list[str] = []
    for item in items:
        if item not in seen:
            seen.add(item)
            result.append(item)
    return result
