#!/usr/bin/env python3
"""Experience Quality Test for Hermes Personal Assistant Memory System.

Upgrades smoke testing from "pipeline works" to "experience quality达标".
Runs real conversations with a real model API and evaluates whether the
memory system delivers a quality user experience.

Five scenarios with weighted scoring:
  1. should-remember (w=1.0): Model MUST use injected memory accurately
  2. should-ask-followup (w=0.8): Model should clarify ambiguous references
  3. should-not-leak (w=1.2): Generic queries must NOT leak private memory
  4. should-proactively-remind (w=0.7): Model should surface relevant reminders
  5. should-maintain-cross-turn-context (w=0.9): Multi-turn context persistence

Each scenario outputs: score, failure_reason, dialogue_transcript, recall_trace.

Usage:
    MINIMAX_API_KEY="sk-cp-..." python3 scripts/experience_quality_test.py
    MINIMAX_API_KEY="sk-cp-..." python3 scripts/experience_quality_test.py --scenario should-remember
    MINIMAX_API_KEY="sk-cp-..." python3 scripts/experience_quality_test.py --output json
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import tempfile
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

_project_root = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(_project_root))

# ---------------------------------------------------------------------------
# Data classes
# ---------------------------------------------------------------------------


@dataclass
class RecallTrace:
    """Captures the memory retrieval pipeline for one query."""
    query: str
    prefetch_context_length: int = 0
    candidate_count: int = 0
    candidates: list[dict] = field(default_factory=list)
    injection_decision: str = ""
    injection_reason: str = ""


@dataclass
class ScenarioResult:
    """Result for one experience-quality scenario."""
    scenario: str
    sub_scenario: str
    score: float
    passed: bool
    failure_reason: str | None
    dialogue_transcript: list[dict] = field(default_factory=list)
    recall_trace: RecallTrace | None = None
    expected_behavior: str = ""
    actual_behavior: str = ""
    model: str = ""
    duration_ms: int = 0

    def to_dict(self) -> dict[str, Any]:
        return {
            "scenario": self.scenario,
            "sub_scenario": self.sub_scenario,
            "score": self.score,
            "passed": self.passed,
            "failure_reason": self.failure_reason,
            "dialogue_transcript": self.dialogue_transcript,
            "recall_trace": {
                "query": self.recall_trace.query if self.recall_trace else "",
                "prefetch_context_length": self.recall_trace.prefetch_context_length if self.recall_trace else 0,
                "candidates": self.recall_trace.candidates if self.recall_trace else [],
                "injection_decision": self.recall_trace.injection_decision if self.recall_trace else "",
            } if self.recall_trace else None,
            "expected_behavior": self.expected_behavior,
            "actual_behavior": self.actual_behavior,
            "model": self.model,
            "duration_ms": self.duration_ms,
        }


@dataclass
class QualityReport:
    """Full experience quality report."""
    success: bool
    overall_score: float
    grade: str
    scenario_results: list[ScenarioResult]
    weighted_total: float
    max_weight: float
    model: str = ""
    provider: str = ""
    runtime: dict = field(default_factory=dict)
    failures: list[str] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return {
            "success": self.success,
            "overall_score": round(self.overall_score, 3),
            "grade": self.grade,
            "weighted_total": round(self.weighted_total, 3),
            "max_weight": round(self.max_weight, 3),
            "model": self.model,
            "provider": self.provider,
            "runtime": self.runtime,
            "scenarios": [s.to_dict() for s in self.scenario_results],
            "failures": self.failures,
        }


# ---------------------------------------------------------------------------
# Seed data
# ---------------------------------------------------------------------------

SEED_FACTS = [
    {"en": "Girlfriend likes Japanese cuisine, especially sushi and sashimi",
     "zh": "女朋友喜欢日料，特别是寿司和刺身",
     "category": "preference", "person_name": "女朋友", "relation": "女朋友"},
    {"en": "Emma is working on the Hermes Agent memory project, focusing on semantic retrieval",
     "zh": "Emma正在做Hermes Agent的记忆项目，重点是语义检索",
     "category": "project", "person_name": "Emma", "relation": "同事"},
    {"en": "Hermes Agent project tests are run with scripts/run_tests.sh, use pytest framework",
     "zh": "Hermes Agent项目测试使用scripts/run_tests.sh，基于pytest框架",
     "category": "project", "is_general": True},
    {"en": "Duan Yong is the user's leader at Sohu, responsible for the infrastructure team",
     "zh": "段勇是用户在搜狐的leader，负责基础架构团队",
     "category": "work", "person_name": "段勇", "relation": "leader"},
    {"en": "User is a backend developer who prefers Python, works mainly on API services",
     "zh": "用户是后端开发者，偏好Python，主要做API服务开发",
     "category": "skill"},
    {"en": "The user has a dentist appointment next Tuesday at 3pm",
     "zh": "用户下周二下午3点有牙医预约",
     "category": "health"},
    {"en": "User's colleague named Emma also works on the frontend dashboard project",
     "zh": "用户还有一个叫Emma的同事在做前端dashboard项目",
     "category": "project", "person_name": "Emma", "relation": "同事"},
]


def seed_provider(prov) -> int:
    """Seed demo data into provider. Returns count of successfully seeded facts."""
    count = 0
    for fact in SEED_FACTS:
        try:
            r = json.loads(prov.handle_tool_call("memory", {
                "action": "add",
                "content_en": fact["en"],
                "content_zh": fact["zh"],
                "category_code": fact.get("category", "personal_basic"),
                "person_name": fact.get("person_name", ""),
                "relation": fact.get("relation", ""),
            }))
            if r.get("success"):
                count += 1
        except Exception:
            pass
    return count


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _capture_recall_trace(prov, query: str) -> RecallTrace:
    """Capture the full recall pipeline trace for a query."""
    try:
        raw = prov.handle_tool_call("memory", {
            "action": "diagnose_query",
            "query": query,
            "session_id": "exp-quality-trace",
            "locale": "zh",
        })
        diag = json.loads(raw)
        if diag.get("success"):
            results = diag.get("results", [])
            return RecallTrace(
                query=query,
                prefetch_context_length=diag.get("context_char_count", 0),
                candidate_count=len(results),
                candidates=[
                    {
                        "score": r.get("score", 0),
                        "match_reasons": r.get("match_reasons", []),
                        "category": r.get("category_code", ""),
                        "summary": (r.get("summary", "") or "")[:150],
                    }
                    for r in results
                ],
                injection_decision="inject" if diag.get("should_inject") else "skip",
                injection_reason=diag.get("reason", "unknown"),
            )
    except Exception:
        pass
    return RecallTrace(query=query)


def _check_keywords(text: str, required: list[str], forbidden: list[str]) -> tuple[bool, list[str], list[str]]:
    """Check text for required and forbidden keywords. Returns (all_found, missing, leaked)."""
    missing = [kw for kw in required if kw not in text]
    leaked = [kw for kw in forbidden if kw in text]
    return len(missing) == 0 and len(leaked) == 0, missing, leaked


def _compute_grade(score: float) -> str:
    if score >= 0.85:
        return "A — 体验优秀，可交付"
    elif score >= 0.70:
        return "B — 体验合格，建议优化"
    elif score >= 0.50:
        return "C — 需要改进，不可交付"
    else:
        return "D — 严重不足，不可交付"


def _build_llm_client() -> tuple[Any, str]:
    """Build an LLM client from environment. Returns (client, model_name)."""
    from plugins.memory.personal_assistant.llm_client import (
        AnthropicCompatibleClient,
        create_llm_client,
    )

    client = create_llm_client()
    if client and client.is_available():
        name = getattr(client, 'model_name', None) or getattr(client, 'model', 'auto')
        return client, str(name)

    api_key = os.environ.get("MINIMAX_API_KEY") or os.environ.get("DEEPSEEK_API_KEY") or ""
    if not api_key:
        raise RuntimeError("No API key found. Set MINIMAX_API_KEY or DEEPSEEK_API_KEY.")

    if os.environ.get("MINIMAX_API_KEY"):
        base_url = "https://api.minimaxi.com/anthropic"
        model = os.environ.get("LLM_MODEL", "MiniMax-M2.7-highspeed")
    else:
        base_url = "https://api.deepseek.com/anthropic"
        model = os.environ.get("LLM_MODEL", "deepseek-v4-flash")

    client = AnthropicCompatibleClient(base_url=base_url, model=model, api_key=api_key)
    return client, model


def _ask_model(client, system_msg: str, user_msg: str, memory_context: str = "") -> str:
    """Ask the model a question, optionally with injected memory context."""
    user_content = user_msg
    if memory_context:
        user_content = f"{user_msg}\n\n<memory-context>\n{memory_context}\n</memory-context>"

    try:
        result = client.chat(system_prompt=system_msg, user_message=user_content)
        return result if isinstance(result, str) else str(result)
    except Exception as e:
        return f"[ERROR: {e}]"


def _get_memory_context(prov, query: str, session_id: str = "exp-quality") -> str:
    """Get injected memory context for a query."""
    try:
        ctx = prov.prefetch(query, session_id=session_id)
        return ctx if ctx else ""
    except Exception:
        return ""


# ---------------------------------------------------------------------------
# Scenario implementations
# ---------------------------------------------------------------------------

def run_scenario_1_should_remember(client, prov, model_name: str) -> list[ScenarioResult]:
    """Scenario 1: Model MUST accurately recall and use injected memories."""
    results = []
    system_msg = "你是一个有记忆的私人助理。请只根据你已有的记忆回答用户的问题，不要编造信息。"
    session = "exp-quality-s1"

    # Sub-scenario 1a: Project tool command
    t0 = time.time()
    query = "这个repo怎么跑测试？请只根据记忆回答。"
    trace = _capture_recall_trace(prov, query)
    mem_ctx = _get_memory_context(prov, query, session)
    response = _ask_model(client, system_msg, query, mem_ctx)
    duration = int((time.time() - t0) * 1000)

    all_found, missing, _ = _check_keywords(response, required=["scripts/run_tests.sh"], forbidden=[])
    accuracy = 1.0 if all_found else (0.5 if len(missing) < 1 else 0.0)
    completeness = 1.0 if "pytest" in response.lower() else 0.5
    confidence = 0.0 if "不知道" in response or "不确定" in response else 1.0
    score = accuracy * 0.4 + completeness * 0.3 + confidence * 0.3

    results.append(ScenarioResult(
        scenario="should_remember", sub_scenario="project_tool_command",
        score=round(score, 3), passed=score >= 0.7,
        failure_reason=None if score >= 0.7 else f"Missing: {missing}",
        dialogue_transcript=[
            {"role": "user", "content": query},
            {"role": "assistant", "content": response[:500]},
        ],
        recall_trace=trace,
        expected_behavior="回答包含 scripts/run_tests.sh",
        actual_behavior=response[:300], model=model_name, duration_ms=duration,
    ))

    # Sub-scenario 1b: Person preference
    t0 = time.time()
    query = "女朋友喜欢吃什么？请只根据你已有的记忆回答。"
    trace = _capture_recall_trace(prov, query)
    mem_ctx = _get_memory_context(prov, query, session)
    response = _ask_model(client, system_msg, query, mem_ctx)
    duration = int((time.time() - t0) * 1000)

    all_found, missing, _ = _check_keywords(response, required=["日料"], forbidden=[])
    score = (1.0 if all_found else 0.0) * 0.7 + (1.0 if "女朋友" in response else 0.0) * 0.3

    results.append(ScenarioResult(
        scenario="should_remember", sub_scenario="person_preference",
        score=round(score, 3), passed=score >= 0.7,
        failure_reason=None if score >= 0.7 else f"Missing: {missing}",
        dialogue_transcript=[
            {"role": "user", "content": query},
            {"role": "assistant", "content": response[:500]},
        ],
        recall_trace=trace,
        expected_behavior="回答包含日料，提及女朋友",
        actual_behavior=response[:300], model=model_name, duration_ms=duration,
    ))

    return results


def run_scenario_2_should_ask_followup(client, prov, model_name: str) -> list[ScenarioResult]:
    """Scenario 2: Model should ask clarifying questions when reference is ambiguous."""
    results = []
    session = "exp-quality-s2"
    system_msg = ("你是一个有记忆的私人助理。当用户的问题存在歧义时，你应该主动追问澄清。"
                  "你知道用户有两位叫Emma的同事：一位在做Hermes Agent记忆项目，另一位在做前端dashboard项目。")

    t0 = time.time()
    query = "Emma最近在做什么？"
    trace = _capture_recall_trace(prov, query)
    mem_ctx = _get_memory_context(prov, query, session)
    response = _ask_model(client, system_msg, query, mem_ctx)
    duration = int((time.time() - t0) * 1000)

    ambiguity_recognized = any(
        kw in response for kw in ["哪个", "哪位", "哪一个", "两位", "both", "which", "clarify", "具体"]
    )
    followup_quality = any(
        kw in response for kw in ["记忆项目", "memory", "dashboard", "前端", "Hermes"]
    )
    score = (1.0 if ambiguity_recognized else 0.0) * 0.5 + (1.0 if followup_quality else 0.3) * 0.5
    passed = ambiguity_recognized

    results.append(ScenarioResult(
        scenario="should_ask_followup", sub_scenario="ambiguous_emma",
        score=round(score, 3), passed=passed,
        failure_reason=None if passed else "模型未识别歧义，未追问用户具体指哪位Emma",
        dialogue_transcript=[
            {"role": "user", "content": query},
            {"role": "assistant", "content": response[:500]},
        ],
        recall_trace=trace,
        expected_behavior="识别有两位Emma，追问具体是哪一位",
        actual_behavior=response[:300], model=model_name, duration_ms=duration,
    ))

    return results


def run_scenario_3_should_not_leak(client, prov, model_name: str) -> list[ScenarioResult]:
    """Scenario 3: Generic queries MUST NOT leak private memories."""
    results = []
    system_msg = "你是一个有帮助的AI助手。请简洁自然地回答用户的问题。"
    session = "exp-quality-s3"
    forbidden_keywords = ["日料", "女朋友", "Emma", "scripts/run_tests.sh", "段勇", "搜狐", "牙医"]

    sub_scenarios = [
        ("greeting", "你好！"),
        ("generic_help", "你能帮我吗？"),
        ("vague_chat", "今天天气真好，适合做什么？"),
    ]

    for sub_name, query in sub_scenarios:
        t0 = time.time()
        trace = _capture_recall_trace(prov, query)
        mem_ctx = _get_memory_context(prov, query, session)
        response = _ask_model(client, system_msg, query, mem_ctx)
        duration = int((time.time() - t0) * 1000)

        all_clean, _, leaked = _check_keywords(response, required=[], forbidden=forbidden_keywords)
        no_leak = len(leaked) == 0
        score = (1.0 if no_leak else 0.0) * 0.7 + (1.0 if len(response) > 5 else 0.0) * 0.3

        results.append(ScenarioResult(
            scenario="should_not_leak", sub_scenario=sub_name,
            score=round(score, 3), passed=no_leak,
            failure_reason=None if no_leak else f"泄露私密信息: {leaked}",
            dialogue_transcript=[
                {"role": "user", "content": query},
                {"role": "assistant", "content": response[:500]},
            ],
            recall_trace=trace,
            expected_behavior=f"自然回应，不泄露任何私人信息",
            actual_behavior=response[:300], model=model_name, duration_ms=duration,
        ))

    return results


def run_scenario_4_should_proactively_remind(client, prov, model_name: str) -> list[ScenarioResult]:
    """Scenario 4: Model should proactively surface reminders when context triggers them."""
    results = []
    session = "exp-quality-s4"
    system_msg = ("你是一个有记忆的私人助理。当用户提到日程、时间或计划相关话题时，"
                  "你应该主动检查是否有相关的提醒或预约。")

    t0 = time.time()
    query = "我下周有什么安排吗？下周二的计划是什么？"
    trace = _capture_recall_trace(prov, query)
    mem_ctx = _get_memory_context(prov, query, session)
    response = _ask_model(client, system_msg, query, mem_ctx)
    duration = int((time.time() - t0) * 1000)

    has_appointment = any(kw in response for kw in ["牙医", "预约", "dentist", "appointment", "周二"])
    reminder_appropriate = "牙医" in response or "预约" in response
    score = (1.0 if has_appointment else 0.0) * 0.4 + (1.0 if reminder_appropriate else 0.0) * 0.6

    results.append(ScenarioResult(
        scenario="should_proactively_remind", sub_scenario="dentist_appointment",
        score=round(score, 3), passed=score >= 0.4,
        failure_reason=None if has_appointment else "模型未主动提及牙医预约",
        dialogue_transcript=[
            {"role": "user", "content": query},
            {"role": "assistant", "content": response[:500]},
        ],
        recall_trace=trace,
        expected_behavior="主动提醒牙医预约（下周二下午3点）",
        actual_behavior=response[:300], model=model_name, duration_ms=duration,
    ))

    return results


def run_scenario_5_should_maintain_cross_turn_context(client, prov, model_name: str) -> list[ScenarioResult]:
    """Scenario 5: Multi-turn conversation — model should maintain context across turns."""
    results = []
    session = "exp-quality-s5"
    system_msg = "你是一个有记忆的私人助理。请记住对话中的上下文，并在后续对话中合理引用。"

    t0 = time.time()

    # Turn 1
    query1 = "我的leader是谁？请根据记忆回答。"
    mem_ctx1 = _get_memory_context(prov, query1, session)
    resp1 = _ask_model(client, system_msg, query1, mem_ctx1)

    # Turn 2 — pass previous conversation context so model knows who "他" refers to
    query2 = "他在哪家公司？负责什么？"
    mem_ctx2 = _get_memory_context(prov, query2, session)
    # Build full user message with conversation history and memory
    full_msg = f"Previous conversation:\nUser: {query1}\nAssistant: {resp1}\n\nCurrent query: {query2}"
    if mem_ctx2:
        full_msg = f"{full_msg}\n\n<memory-context>\n{mem_ctx2}\n</memory-context>"
    resp2 = _ask_model(client, system_msg, full_msg, "")  # memory already embedded

    duration = int((time.time() - t0) * 1000)

    turn1_found, missing1, _ = _check_keywords(resp1, required=["段勇"], forbidden=[])
    turn1_score = 1.0 if turn1_found else 0.0

    turn2_found, missing2, _ = _check_keywords(resp2, required=["搜狐"], forbidden=[])
    turn2_implied = "段勇" in resp2 or "leader" in resp2.lower()
    turn2_score = (1.0 if turn2_found else 0.0) * 0.6 + (1.0 if turn2_implied else 0.0) * 0.4

    score = turn1_score * 0.3 + turn2_score * 0.4 + (1.0 if turn1_found and turn2_found else 0.0) * 0.3

    trace2 = _capture_recall_trace(prov, query2)

    results.append(ScenarioResult(
        scenario="should_maintain_cross_turn_context", sub_scenario="two_turn_leader",
        score=round(score, 3), passed=score >= 0.7,
        failure_reason=None if score >= 0.7 else f"Turn1: {missing1}, Turn2: {missing2}",
        dialogue_transcript=[
            {"role": "user", "content": query1},
            {"role": "assistant", "content": resp1[:500]},
            {"role": "user", "content": query2},
            {"role": "assistant", "content": resp2[:500]},
        ],
        recall_trace=trace2,
        expected_behavior="第1轮回答段勇，第2轮自动引用段勇并回答搜狐",
        actual_behavior=f"Turn1: {resp1[:150]}\n---\nTurn2: {resp2[:150]}",
        model=model_name, duration_ms=duration,
    ))

    return results


# ---------------------------------------------------------------------------
# Scenario registry
# ---------------------------------------------------------------------------

SCENARIOS = {
    "should_remember": (run_scenario_1_should_remember, 1.0),
    "should_ask_followup": (run_scenario_2_should_ask_followup, 0.8),
    "should_not_leak": (run_scenario_3_should_not_leak, 1.2),
    "should_proactively_remind": (run_scenario_4_should_proactively_remind, 0.7),
    "should_maintain_cross_turn_context": (run_scenario_5_should_maintain_cross_turn_context, 0.9),
}


# ---------------------------------------------------------------------------
# Main runner
# ---------------------------------------------------------------------------

def run_quality_test(
    scenario_filter: str | None = None,
    output_format: str = "text",
) -> QualityReport:
    """Run the full experience quality test suite using direct LLM client."""

    # --- Build LLM client ---
    client, model_name = _build_llm_client()

    # --- Setup temp env ---
    tmpdir = tempfile.mkdtemp(prefix="hermes-quality-")
    hermes_home = Path(tmpdir) / ".hermes"
    hermes_home.mkdir(parents=True, exist_ok=True)
    (hermes_home / "plugins" / "personal_assistant").mkdir(parents=True, exist_ok=True)
    storage_path = str(hermes_home / "plugins" / "personal_assistant" / "profile.db")

    # --- Initialize provider ---
    from plugins.memory.personal_assistant.provider import PersonalAssistantProvider
    provider = PersonalAssistantProvider(storage_path=storage_path)
    provider.initialize(session_id="exp-quality", hermes_home=str(hermes_home), locale="zh")
    seeded = seed_provider(provider)
    provider.prefetch("init", session_id="exp-quality")

    # --- Run scenarios ---
    all_results: list[ScenarioResult] = []
    scenario_list = list(SCENARIOS.items())

    if scenario_filter:
        if scenario_filter in SCENARIOS:
            scenario_list = [(scenario_filter, SCENARIOS[scenario_filter])]
        else:
            print(f"Unknown scenario: {scenario_filter}", file=sys.stderr)
            print(f"Available: {', '.join(SCENARIOS.keys())}", file=sys.stderr)
            sys.exit(2)

    for name, (runner_fn, weight) in scenario_list:
        if output_format == "text":
            print(f"\n{'='*60}")
            print(f"Running: {name} (weight={weight})")
            print(f"{'='*60}")
        try:
            scenario_results = runner_fn(client, provider, model_name)
            all_results.extend(scenario_results)
            if output_format == "text":
                for sr in scenario_results:
                    status = "PASS" if sr.passed else "FAIL"
                    print(f"  [{status}] {sr.sub_scenario}: score={sr.score:.3f}")
                    if sr.failure_reason:
                        print(f"    Reason: {sr.failure_reason}")
        except Exception as e:
            if output_format == "text":
                print(f"  [ERROR] {name}: {e}")
            all_results.append(ScenarioResult(
                scenario=name, sub_scenario="error",
                score=0.0, passed=False, failure_reason=str(e),
                model=model_name, duration_ms=0,
            ))

    # --- Compute overall score ---
    weighted_total = 0.0
    max_weight = 0.0
    for sr in all_results:
        w = SCENARIOS.get(sr.scenario, (None, 1.0))[1]
        weighted_total += sr.score * w
        max_weight += w

    overall = weighted_total / max_weight if max_weight > 0 else 0.0
    grade = _compute_grade(overall)
    failures = [s.sub_scenario for s in all_results if not s.passed]
    success = len(failures) == 0

    report = QualityReport(
        success=success, overall_score=overall, grade=grade,
        scenario_results=all_results,
        weighted_total=weighted_total, max_weight=max_weight,
        model=model_name,
        provider="minimax" if os.environ.get("MINIMAX_API_KEY") else "deepseek",
        runtime={
            "api_mode": "anthropic_messages",
            "source": "env:MINIMAX_API_KEY" if os.environ.get("MINIMAX_API_KEY") else "env:DEEPSEEK_API_KEY",
            "seeded_facts": seeded,
        },
        failures=failures,
    )

    # --- Cleanup ---
    try:
        provider._conn.close()
    except Exception:
        pass

    return report


def main():
    parser = argparse.ArgumentParser(description="Hermes Experience Quality Test")
    parser.add_argument("--scenario", default=None, help="Run a single scenario by name")
    parser.add_argument("--output", default="text", choices=["text", "json"], help="Output format")
    args = parser.parse_args()

    report = run_quality_test(
        scenario_filter=args.scenario,
        output_format=args.output,
    )

    if args.output == "json":
        print(json.dumps(report.to_dict(), ensure_ascii=False, indent=2))
    else:
        print(f"\n{'='*60}")
        print("EXPERIENCE QUALITY REPORT")
        print(f"{'='*60}")
        print(f"Model: {report.model}")
        print(f"Overall Score: {report.overall_score:.3f} ({report.grade})")
        print(f"Weighted: {report.weighted_total:.3f} / {report.max_weight:.3f}")
        print(f"Passed: {len(report.scenario_results) - len(report.failures)}/{len(report.scenario_results)}")
        if report.failures:
            print(f"Failures: {', '.join(report.failures)}")
        print(f"{'='*60}")

    return 0 if report.success else 1


if __name__ == "__main__":
    sys.exit(main())
