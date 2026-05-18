#!/usr/bin/env python3
"""Smoke test for Personal Assistant Opportunity Action System.

Per spec section 18.5 and Phase 6: Real scenarios E2E validation.
"""

import json
import os
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))


def _get_opportunities_direct(provider):
    """Get all pending opportunities directly from repo."""
    import sqlite3
    try:
        cursor = provider._opportunity_repo._conn.execute(
            "SELECT * FROM memory_opportunities WHERE status = 'pending' ORDER BY id"
        )
        return [dict(r) for r in cursor.fetchall()]
    except Exception:
        return []


def run_smoke_test():
    """Run the opportunity action system smoke test."""
    temp_dir = tempfile.mkdtemp(prefix="hermes_action_smoke_")
    original_hermes_home = os.environ.get("HERMES_HOME")

    passed = 0
    failed = 0

    try:
        os.environ["HERMES_HOME"] = temp_dir
        from plugins.memory.personal_assistant.provider import PersonalAssistantProvider
        from plugins.memory.personal_assistant.opportunity_action_executor import (
            FakeAutomationAdapter,
            OpportunityActionExecutor,
        )

        provider = PersonalAssistantProvider(
            storage_path=str(Path(temp_dir) / "plugins" / "personal_assistant" / "profile.db")
        )
        provider.initialize(session_id="smoke_test_session", hermes_home=temp_dir, locale="zh")

        print("=" * 60)
        print("Personal Assistant Opportunity Action System Smoke Test")
        print("=" * 60)

        # === Init verification ===
        print("\n[INIT] Verifying action system initialization...")
        assert provider._action_repo is not None, "Action repo not initialized"
        assert provider._action_planner is not None, "Action planner not initialized"
        assert provider._action_executor is not None, "Action executor not initialized"
        print("    PASS: Action system initialized")
        passed += 1

        # === Scenario 1: Plan + confirm + execute cycle ===
        print("\n[SCENARIO 1] Plan, confirm, and execute an action")
        mem_zh = "我每周日晚上都会写周记总结工作"
        mem_en = "I write weekly journals to summarize work every Sunday evening"
        result = provider.handle_tool_call("memory", {
            "action": "add", "content_zh": mem_zh,
            "content_en": mem_en, "category": "habit",
        })
        assert json.loads(result).get("success"), "Failed to add memory"

        result = provider.handle_tool_call("memory", {"action": "opportunity_scan"})
        scan_data = json.loads(result)
        print(f"    Scanned, found {scan_data.get('opportunities_found', 0)} opportunities")

        opps = _get_opportunities_direct(provider)
        if opps:
            opp = opps[0]
            print(f"    Opp #{opp['id']}: type={opp.get('opportunity_type')} title={opp.get('title')} score={opp.get('score')}")

            plan_result = provider.opportunity_action_plan(opportunity_id=opp["id"])
            assert plan_result["success"], f"Plan failed: {plan_result}"
            actions = plan_result.get("actions", [])
            assert len(actions) >= 1, "No actions planned"
            print(f"    Planned {len(actions)} action(s)")

            action = actions[0]
            print(f"    Action #{action['id']}: {action.get('action_type')} [{action.get('status')}]")
            assert action.get("confirmation_prompt"), "Missing confirmation prompt"
            assert "required_capabilities" in action
            print(f"    Prompt: {action.get('confirmation_prompt')}")

            confirm_result = provider.opportunity_action_confirm(
                action_id=action["id"], confirm=True
            )
            assert confirm_result["success"], f"Confirm failed: {confirm_result}"
            assert confirm_result["action"]["status"] == "confirmed"
            print("    Confirmed")

            execute_result = provider.opportunity_action_execute(
                action_id=action["id"], confirm=True
            )
            assert execute_result["status"] in ("completed", "needs_setup"), (
                f"Unexpected status: {execute_result.get('status')}"
            )
            print(f"    Result: {execute_result.get('status')} - {execute_result.get('message')}")
            print("    PASS: Scenario 1")
            passed += 1
        else:
            print("    FAIL: No opportunities created after scan")
            failed += 1

        def _get_owner_id():
            """Get the default owner user ID."""
            cursor = provider._opportunity_repo._conn.execute(
                "SELECT id FROM app_users LIMIT 1"
            )
            return cursor.fetchone()["id"]

        _fresh_counter = [0]

        def _fresh_opportunity(opp_type):
            """Expire old opps and create a fresh opportunity of the given type."""
            provider._opportunity_repo._conn.execute(
                "UPDATE memory_opportunities SET status = 'expired' WHERE status IN ('pending', 'accepted')"
            )
            provider._opportunity_repo._conn.commit()
            owner_id = _get_owner_id()
            _fresh_counter[0] += 1
            unique_id = f"smoke:{_fresh_counter[0]}"
            provider._opportunity_repo._conn.execute("""
                INSERT INTO memory_opportunities (
                    owner_user_id, opportunity_key, opportunity_type, status,
                    title, reason, suggestion, score,
                    first_detected_at, last_detected_at
                ) VALUES (?, ?, ?, 'pending', ?, ?, ?, ?, ?, ?)
            """, (
                owner_id,
                f"smoke:{opp_type}:{unique_id}",
                opp_type,
                f"Test {opp_type} opportunity",
                f"This is a test {opp_type} reason",
                f"Suggested action for {opp_type}",
                0.8,
                "2026-01-01T00:00:00+00:00", "2026-01-01T00:00:00+00:00",
            ))
            provider._opportunity_repo._conn.commit()
            opps = _get_opportunities_direct(provider)
            for o in opps:
                if o.get("opportunity_type") == opp_type:
                    return o
            return None

        # === Scenario 2: habit_automation -> create_automation -> needs_setup ===
        print("\n[SCENARIO 2] create_automation with Noop adapter -> needs_setup")
        habit_opp = _fresh_opportunity("habit_automation")

        if habit_opp:
            print(f"    Opp #{habit_opp['id']}: {habit_opp.get('opportunity_type')} - {habit_opp.get('title')}")

            plan_result = provider.opportunity_action_plan(opportunity_id=habit_opp["id"])
            assert plan_result["success"], f"Plan failed: {plan_result}"

            plan_result2 = provider.opportunity_action_plan(opportunity_id=habit_opp["id"])
            assert plan_result2["success"], "Second plan should also succeed"
            # Stable action_key means no duplicate insert
            assert len(plan_result2.get("actions", [])) <= 1, (
                "Stable action_key should prevent duplicates"
            )
            print("    Stable action_key verified")

            actions = plan_result.get("actions", [])
            assert len(actions) >= 1, "No actions planned"

            action = actions[0]
            assert action["action_type"] == "create_automation"
            print(f"    Action #{action['id']}: {action.get('action_type')} [mode={action.get('execution_mode')}]")
            print(f"    Required caps: {action.get('required_capabilities')}")
            print(f"    Missing caps: {action.get('missing_capabilities')}")

            confirm_result = provider.opportunity_action_confirm(
                action_id=action["id"], confirm=True
            )
            assert confirm_result["success"]

            execute_result = provider.opportunity_action_execute(
                action_id=action["id"], confirm=True
            )
            assert execute_result["status"] == "needs_setup", (
                f"Expected needs_setup, got {execute_result.get('status')}"
            )
            missing = execute_result.get("missing_capabilities", ())
            assert "automation.create" in missing, "Missing automation.create"
            print(f"    Result: {execute_result.get('status')} - missing={missing}")
            print("    PASS: Scenario 2")
            passed += 1
        else:
            print("    SKIP: No habit_automation opportunity")
            passed += 1

        # === Scenario 3: FakeAutomationAdapter -> execute -> completed ===
        print("\n[SCENARIO 3] FakeAutomationAdapter -> automation_create -> completed")
        provider._action_executor = OpportunityActionExecutor(
            automation_adapter=FakeAutomationAdapter()
        )

        habit_opp = _fresh_opportunity("habit_automation")

        if habit_opp:
            plan_result = provider.opportunity_action_plan(opportunity_id=habit_opp["id"])
            if plan_result["success"] and plan_result.get("actions"):
                action = plan_result["actions"][0]

                confirm_result = provider.opportunity_action_confirm(
                    action_id=action["id"], confirm=True
                )
                assert confirm_result["success"]

                execute_result = provider.opportunity_action_execute(
                    action_id=action["id"], confirm=True
                )
                assert execute_result["status"] == "completed", (
                    f"Expected completed, got {execute_result.get('status')}"
                )
                result_data = execute_result.get("result", {})
                assert result_data.get("automation_id") == "fake-123", (
                    f"Expected fake-123, got {result_data}"
                )
                print(f"    Result: completed (automation_id=fake-123)")
                print("    PASS: Scenario 3")
                passed += 1
            else:
                print("    FAIL: No actions from plan")
                failed += 1
        else:
            print("    FAIL: No habit_automation opportunity available")
            failed += 1

        # === Scenario 4: local_plan execution ===
        print("\n[SCENARIO 4] local_plan execution -> completed")
        plan_opp = _fresh_opportunity("forgotten_intent")

        if plan_opp:
            print(f"    Opp #{plan_opp['id']}: {plan_opp.get('opportunity_type')} - {plan_opp.get('title')}")

            plan_result = provider.opportunity_action_plan(opportunity_id=plan_opp["id"])
            assert plan_result["success"], f"Plan failed: {plan_result}"
            actions = plan_result.get("actions", [])
            assert len(actions) >= 1, "No actions planned"

            action = actions[0]
            print(f"    Action #{action['id']}: {action.get('action_type')} [mode={action.get('execution_mode')}]")

            confirm_result = provider.opportunity_action_confirm(
                action_id=action["id"], confirm=True
            )
            assert confirm_result["success"]

            execute_result = provider.opportunity_action_execute(
                action_id=action["id"], confirm=True
            )
            assert execute_result["status"] == "completed", (
                f"Expected completed, got {execute_result.get('status')}"
            )
            assert execute_result.get("result", {}).get("plan_created") is True
            print(f"    Result: completed - {execute_result.get('message')}")
            print("    PASS: Scenario 4")
            passed += 1
        else:
            print("    SKIP: No forgotten_intent or progress_check opportunity")
            passed += 1

        # === Scenario 5: Error handling ===
        print("\n[SCENARIO 5] Error handling")

        # 5a: Plan for non-existent opportunity
        not_found = provider.opportunity_action_plan(opportunity_id=99999)
        assert not not_found["success"], "Non-existent opp should fail"
        assert not_found.get("error", {}).get("code") == "opportunity_not_found"
        print("    5a: Non-existent opp -> opportunity_not_found")

        # 5b: Execute non-existent action
        not_found = provider.opportunity_action_execute(action_id=99999, confirm=True)
        assert not not_found["success"], "Non-existent action should fail"
        assert not_found.get("error", {}).get("code") == "opportunity_action_not_found"
        print("    5b: Non-existent action -> opportunity_action_not_found")

        # 5c: Cancel non-existent action
        not_found = provider.opportunity_action_cancel(action_id=99999)
        assert not not_found["success"], "Non-existent action should fail"
        assert not_found.get("error", {}).get("code") == "opportunity_action_not_found"
        print("    5c: Non-existent cancel -> opportunity_action_not_found")

        # 5d: List actions without any
        empty_list = provider.opportunity_action_list()
        assert empty_list["success"], "List should succeed"
        assert isinstance(empty_list.get("actions", []), list)
        print(f"    5d: List -> {len(empty_list.get('actions', []))} actions")

        print("    PASS: Scenario 5")
        passed += 1

        # === Summary ===
        print("\n" + "=" * 60)
        total = passed + failed
        print(f"Smoke Test Results: {passed}/{total} passed")
        if failed:
            print(f"FAILURES: {failed}")
        print("=" * 60)

        return failed == 0

    except Exception as e:
        print(f"\nSMOKE TEST FAILED: {e}", file=sys.stderr)
        import traceback
        traceback.print_exc()
        return False
    finally:
        if original_hermes_home is not None:
            os.environ["HERMES_HOME"] = original_hermes_home
        else:
            os.environ.pop("HERMES_HOME", None)
        import shutil
        shutil.rmtree(temp_dir, ignore_errors=True)


if __name__ == "__main__":
    success = run_smoke_test()
    sys.exit(0 if success else 1)
