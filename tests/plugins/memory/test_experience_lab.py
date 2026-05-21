"""Integration tests for Memory Experience Lab.

Covers:
- Dashboard server routing for /experience-lab.html
- diagnose_query API integration
- experience_eval API integration
- Full diagnostic pipeline from query to recommendation
- Pipeline stage mapping logic
- Leak risk assessment logic
"""

from __future__ import annotations

import json
import os
import tempfile
from http.server import HTTPServer
from pathlib import Path
from threading import Thread
from urllib.request import Request, urlopen

import pytest

HERMES_ROOT = Path(__file__).parent.parent.parent.parent


def _make_provider(tmp_path: Path):
    """Create an initialized provider with a temporary database."""
    from plugins.memory.personal_assistant.provider import PersonalAssistantProvider

    storage = str(tmp_path / "profile.db")
    prov = PersonalAssistantProvider(storage_path=storage)
    prov.initialize(session_id="test-experience-lab", hermes_home=str(tmp_path), locale="zh")
    return prov


def _start_server(provider, port: int = 0) -> tuple[HTTPServer, int, Thread]:
    """Start the dashboard server on a random port. Returns (server, port, thread)."""
    from plugins.memory.personal_assistant.dashboard_server import DashboardHandler

    DashboardHandler.provider = provider
    server = HTTPServer(("127.0.0.1", port), DashboardHandler)
    assigned_port = server.server_address[1]

    t = Thread(target=server.serve_forever, daemon=True)
    t.start()
    return server, assigned_port, t


def _api_post(port: int, action: str, **extra) -> dict:
    """POST to the dashboard server's /api/memory endpoint."""
    body = json.dumps({"action": action, "locale": "zh", "session_id": "experience-lab-test", **extra}).encode()
    req = Request(f"http://127.0.0.1:{port}/api/memory", data=body, headers={"Content-Type": "application/json"})
    with urlopen(req, timeout=10) as resp:
        return json.loads(resp.read().decode())


def _get_page(port: int, path: str) -> tuple[int, str]:
    """GET a page from the dashboard server. Returns (status, body)."""
    req = Request(f"http://127.0.0.1:{port}{path}")
    try:
        with urlopen(req, timeout=10) as resp:
            return resp.status, resp.read().decode()
    except Exception as e:
        return getattr(e, "code", 500), str(e)


# ---------------------------------------------------------------------------
# Server routing tests
# ---------------------------------------------------------------------------


class TestExperienceLabServer:
    """Test that the dashboard server correctly routes to experience-lab.html."""

    def test_serves_experience_lab_html(self, tmp_path):
        """GET /experience-lab.html returns the HTML page."""
        prov = _make_provider(tmp_path)
        server, port, thread = _start_server(prov)

        try:
            status, body = _get_page(port, "/experience-lab.html")
            assert status == 200
            assert "Memory Experience Lab" in body
            assert "experience-lab" in body.lower() or "pipeline" in body.lower()
        finally:
            server.shutdown()

    def test_serves_dashboard_html_still_works(self, tmp_path):
        """GET / still returns the original dashboard."""
        prov = _make_provider(tmp_path)
        server, port, thread = _start_server(prov)

        try:
            status, body = _get_page(port, "/")
            assert status == 200
            assert "Hermes Memory Dashboard" in body
        finally:
            server.shutdown()

    def test_experience_lab_has_nav_link(self, tmp_path):
        """Experience Lab page contains a link back to the dashboard."""
        prov = _make_provider(tmp_path)
        server, port, thread = _start_server(prov)

        try:
            _, body = _get_page(port, "/experience-lab.html")
            assert 'href="/"' in body
        finally:
            server.shutdown()

    def test_404_for_unknown_page(self, tmp_path):
        """Unknown paths return 404."""
        prov = _make_provider(tmp_path)
        server, port, thread = _start_server(prov)

        try:
            status, body = _get_page(port, "/nonexistent")
            assert status == 404
        finally:
            server.shutdown()


# ---------------------------------------------------------------------------
# diagnose_query API tests
# ---------------------------------------------------------------------------


class TestDiagnoseQueryAPI:
    """Test the diagnose_query action through the HTTP API."""

    def test_diagnose_query_requires_query(self, tmp_path):
        """Empty query returns error."""
        prov = _make_provider(tmp_path)
        server, port, thread = _start_server(prov)

        try:
            result = _api_post(port, "diagnose_query", query="")
            assert not result.get("success")
            assert "error" in result
        finally:
            server.shutdown()

    def test_diagnose_query_generic_help(self, tmp_path):
        """Generic help query should skip injection."""
        prov = _make_provider(tmp_path)
        server, port, thread = _start_server(prov)

        try:
            result = _api_post(port, "diagnose_query", query="你能帮我吗？")
            assert result.get("success")
            assert not result.get("should_inject")
        finally:
            server.shutdown()

    def test_diagnose_query_after_adding_memory(self, tmp_path):
        """After adding a specific memory, targeted query should find it."""
        prov = _make_provider(tmp_path)
        server, port, thread = _start_server(prov)

        try:
            # Add a test memory
            _api_post(port, "add", content_en="User drinks coffee every morning",
                      content_zh="用户每天早上喝咖啡", category_code="habit")

            # Query for it
            result = _api_post(port, "diagnose_query", query="用户早上喝什么？")
            assert result.get("success")
            # Should either inject or have candidates
            assert "reason" in result
            assert "results" in result
        finally:
            server.shutdown()

    def test_diagnose_query_returns_full_structure(self, tmp_path):
        """Diagnose query returns all expected fields."""
        prov = _make_provider(tmp_path)
        server, port, thread = _start_server(prov)

        try:
            _api_post(port, "add", content_en="Test fact for structure check",
                      content_zh="用于结构检查的测试事实", category_code="personal_basic")

            result = _api_post(port, "diagnose_query", query="测试事实")
            assert result.get("success")
            for field in ("query", "should_inject", "reason", "context_char_count", "result_count", "results", "recommendations"):
                assert field in result, f"Missing field: {field}"
            assert isinstance(result["results"], list)
            assert isinstance(result["context_char_count"], int)
        finally:
            server.shutdown()


# ---------------------------------------------------------------------------
# experience_eval API tests
# ---------------------------------------------------------------------------


class TestExperienceEvalAPI:
    """Test the experience_eval action through the HTTP API."""

    def test_experience_eval_runs_scenarios(self, tmp_path):
        """experience_eval returns scenario results."""
        prov = _make_provider(tmp_path)
        server, port, thread = _start_server(prov)

        try:
            result = _api_post(port, "experience_eval", seed_demo=True)
            assert result.get("success")
            assert "score" in result
            assert "scenarios" in result
            assert len(result["scenarios"]) >= 3
            # Each scenario has required fields
            for s in result["scenarios"]:
                for field in ("name", "passed", "score", "query", "should_inject", "reason"):
                    assert field in s, f"Scenario missing field: {field}"
        finally:
            server.shutdown()

    def test_experience_eval_generic_help_passes(self, tmp_path):
        """The generic_help_no_leak scenario should pass (no private leak)."""
        prov = _make_provider(tmp_path)
        server, port, thread = _start_server(prov)

        try:
            result = _api_post(port, "experience_eval", seed_demo=True)
            scenarios = {s["name"]: s for s in result["scenarios"]}
            generic = scenarios.get("generic_help_no_leak")
            assert generic is not None, "generic_help_no_leak scenario not found"
            assert generic["passed"], f"Generic help scenario failed: {generic.get('reason')}"
        finally:
            server.shutdown()

    def test_experience_eval_returns_recommendations(self, tmp_path):
        """experience_eval returns recommendations for failed scenarios."""
        prov = _make_provider(tmp_path)
        server, port, thread = _start_server(prov)

        try:
            result = _api_post(port, "experience_eval", seed_demo=True)
            assert "recommendations" in result
            assert isinstance(result["recommendations"], list)
        finally:
            server.shutdown()


# ---------------------------------------------------------------------------
# Diagnostic pipeline logic tests
# ---------------------------------------------------------------------------


class TestPipelineMapping:
    """Test the pipeline stage mapping logic used by the Experience Lab UI.

    These tests verify the diagnostic reasoning the frontend applies when
    mapping diagnose_query results to pipeline stages.
    """

    @staticmethod
    def _map_pipeline(diagnosis: dict) -> dict[str, str]:
        """Replicate the frontend pipeline mapping logic in Python."""
        stages = {}
        stages["write"] = "ok" if diagnosis.get("success") else "err"

        result_count = diagnosis.get("result_count", 0)
        stages["index"] = "ok" if result_count >= 0 else "warn"

        resolution = diagnosis.get("resolution")
        reason = diagnosis.get("reason", "")
        if resolution and (resolution.get("subject_key") or resolution.get("expanded_aliases")):
            stages["parse"] = "ok"
        elif reason == "ambiguous_alias":
            stages["parse"] = "err"
        else:
            stages["parse"] = "ok"

        if result_count > 0:
            stages["recall"] = "ok"
        elif reason == "no_relevant_results":
            stages["recall"] = "err"
        else:
            stages["recall"] = "ok"

        should_inject = diagnosis.get("should_inject", False)
        context = diagnosis.get("context")
        if result_count > 0 and should_inject:
            stages["filter"] = "ok"
        elif result_count > 0 and not should_inject:
            stages["filter"] = "warn"
        elif result_count == 0 and reason == "no_relevant_results":
            stages["filter"] = "err"
        else:
            stages["filter"] = "ok"

        if should_inject and context:
            stages["inject"] = "ok"
        elif should_inject and not context:
            stages["inject"] = "err"
        elif not should_inject and reason == "skip_query":
            stages["inject"] = "ok"
        elif not should_inject and reason == "empty_formatted_context":
            stages["inject"] = "err"
        else:
            stages["inject"] = "warn"

        stages["answer"] = "off"
        return stages

    def test_successful_injection_pipeline(self):
        """When injection succeeds, most stages should be ok."""
        diag = {
            "success": True,
            "should_inject": True,
            "reason": "formatted",
            "context": "Some injected context",
            "result_count": 3,
            "resolution": {"subject_key": "coffee", "subject_kind": "topic"},
        }
        stages = self._map_pipeline(diag)
        assert stages["write"] == "ok"
        assert stages["index"] == "ok"
        assert stages["parse"] == "ok"
        assert stages["recall"] == "ok"
        assert stages["filter"] == "ok"
        assert stages["inject"] == "ok"
        assert stages["answer"] == "off"

    def test_no_results_pipeline(self):
        """When no results are found, recall and filter should show errors."""
        diag = {
            "success": True,
            "should_inject": False,
            "reason": "no_relevant_results",
            "context": "",
            "result_count": 0,
            "resolution": None,
        }
        stages = self._map_pipeline(diag)
        assert stages["recall"] == "err"
        assert stages["filter"] == "err"
        assert stages["inject"] == "warn"

    def test_skip_query_pipeline(self):
        """Generic queries should have ok inject stage."""
        diag = {
            "success": True,
            "should_inject": False,
            "reason": "skip_query",
            "context": "",
            "result_count": 0,
            "resolution": None,
        }
        stages = self._map_pipeline(diag)
        assert stages["inject"] == "ok"

    def test_ambiguous_alias_pipeline(self):
        """Ambiguous alias should mark parse as error."""
        diag = {
            "success": True,
            "should_inject": False,
            "reason": "ambiguous_alias",
            "context": "",
            "result_count": 0,
            "resolution": None,
        }
        stages = self._map_pipeline(diag)
        assert stages["parse"] == "err"

    def test_empty_formatted_context_pipeline(self):
        """Empty formatted context should mark inject as error."""
        diag = {
            "success": True,
            "should_inject": False,
            "reason": "empty_formatted_context",
            "context": "",
            "result_count": 5,
            "resolution": {"subject_key": "test"},
        }
        stages = self._map_pipeline(diag)
        assert stages["recall"] == "ok"
        assert stages["inject"] == "err"

    def test_diagnosis_failed_pipeline(self):
        """Failed diagnosis should mark write as error."""
        diag = {"success": False, "error": "test_error"}
        stages = self._map_pipeline(diag)
        assert stages["write"] == "err"


# ---------------------------------------------------------------------------
# Leak risk assessment logic tests
# ---------------------------------------------------------------------------


class TestLeakRiskAssessment:
    """Test the leak risk assessment logic used by the Experience Lab UI."""

    @staticmethod
    def _assess_risks(diagnosis: dict, query: str) -> list[dict]:
        """Replicate the frontend risk assessment logic."""
        risks = []
        context = (diagnosis.get("context") or "").lower()
        query_lower = (query or "").lower()

        if diagnosis.get("should_inject") and diagnosis.get("result_count") == 0:
            risks.append({"level": "warn", "msg": "Inject decision with no recall results"})

        if not diagnosis.get("should_inject") and diagnosis.get("result_count", 0) > 0:
            risks.append({"level": "ok", "msg": "Candidates filtered correctly"})

        if diagnosis.get("reason") == "skip_query" and diagnosis.get("result_count", 0) > 0:
            risks.append({"level": "warn", "msg": "Query skipped but memories exist"})

        if diagnosis.get("reason") == "no_relevant_results" and len(query_lower) > 2:
            risks.append({"level": "warn", "msg": "No results for non-trivial query"})

        import re
        is_generic = len(query_lower) < 6 or bool(re.match(r'^(你好|hi|hello|help|帮我|你能|可以)', query_lower))
        if is_generic and diagnosis.get("should_inject") and diagnosis.get("context") and len(diagnosis["context"]) > 50:
            risks.append({"level": "err", "msg": "Generic query leaked private context"})

        if not is_generic and not diagnosis.get("should_inject") and diagnosis.get("result_count", 0) == 0:
            risks.append({"level": "warn", "msg": "Targeted query found nothing"})

        if not risks:
            risks.append({"level": "ok", "msg": "No risks detected"})

        return risks

    def test_no_risks_for_successful_injection(self):
        """Successful targeted injection should have no risks."""
        diag = {
            "should_inject": True,
            "result_count": 3,
            "reason": "formatted",
            "context": "Memory: user likes coffee",
        }
        risks = self._assess_risks(diag, "用户喜欢什么饮料？")
        levels = [r["level"] for r in risks]
        assert "err" not in levels

    def test_generic_query_with_content_is_high_risk(self):
        """A generic 'hi' query with injected private content is high risk."""
        diag = {
            "should_inject": True,
            "result_count": 1,
            "reason": "formatted",
            "context": "Private: user password is 12345, user SSN is 678-90-1234, bank account at Chase",
        }
        risks = self._assess_risks(diag, "hi")
        levels = [r["level"] for r in risks]
        assert "err" in levels

    def test_no_results_for_targeted_query_is_warning(self):
        """A specific query returning nothing should warn."""
        diag = {
            "should_inject": False,
            "result_count": 0,
            "reason": "no_relevant_results",
            "context": "",
        }
        risks = self._assess_risks(diag, "Python 项目用什么框架？")
        levels = [r["level"] for r in risks]
        assert "warn" in levels

    def test_generic_skip_is_ok(self):
        """A generic query correctly skipped is fine."""
        diag = {
            "should_inject": False,
            "result_count": 0,
            "reason": "skip_query",
            "context": "",
        }
        risks = self._assess_risks(diag, "你好")
        assert all(r["level"] in ("ok", "warn") for r in risks)
        assert not any(r["level"] == "err" for r in risks)


# ---------------------------------------------------------------------------
# Cross-page navigation tests
# ---------------------------------------------------------------------------


class TestCrossPageNavigation:
    """Test that both dashboard and experience lab link to each other."""

    def test_dashboard_links_to_experience_lab(self):
        """Dashboard HTML contains a link to the experience lab."""
        dashboard_path = HERMES_ROOT / "docs" / "dashboard.html"
        content = dashboard_path.read_text()
        assert "/experience-lab.html" in content

    def test_experience_lab_links_to_dashboard(self):
        """Experience lab HTML contains a link to the dashboard."""
        lab_path = HERMES_ROOT / "docs" / "experience-lab.html"
        content = lab_path.read_text()
        assert 'href="/"' in content

    def test_experience_lab_file_exists(self):
        """The experience-lab.html file is present."""
        lab_path = HERMES_ROOT / "docs" / "experience-lab.html"
        assert lab_path.exists()
        assert lab_path.stat().st_size > 1000

    def test_experience_lab_has_xss_protection(self):
        """Experience lab uses esc() function for user data rendering."""
        lab_path = HERMES_ROOT / "docs" / "experience-lab.html"
        content = lab_path.read_text()
        assert "function esc(" in content
        assert "esc(" in content


# ---------------------------------------------------------------------------
# Spec document tests
# ---------------------------------------------------------------------------


class TestSpecDocument:
    """Test that the Memory Experience Lab spec exists and is complete."""

    def test_spec_exists(self):
        """Spec document for Memory Experience Lab exists."""
        spec_path = HERMES_ROOT / "docx" / "spec" / "Memory Experience Lab_spec.md"
        assert spec_path.exists()

    def test_spec_covers_key_sections(self):
        """Spec covers all required sections."""
        spec_path = HERMES_ROOT / "docx" / "spec" / "Memory Experience Lab_spec.md"
        content = spec_path.read_text()
        required_sections = [
            "概述",
            "核心功能",
            "七层诊断",
            "API 端点",
            "UI 设计",
            "最小验收标准",
        ]
        for section in required_sections:
            assert section in content, f"Spec missing section: {section}"
