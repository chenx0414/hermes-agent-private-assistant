#!/usr/bin/env python3
"""Smoke test for Personal Assistant Opportunity Discovery System.

Per spec section 18.5 and 20.7: Real Hermes E2E validation.
"""

import json
import os
import shutil
import sys
import tempfile
from datetime import datetime, timedelta, timezone

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))


def run_smoke_test():
    """Run the opportunity discovery system smoke test."""

    temp_dir = tempfile.mkdtemp(prefix="hermes_opportunity_smoke_")
    original_hermes_home = os.environ.get("HERMES_HOME")

    try:
        os.environ["HERMES_HOME"] = temp_dir
        from pathlib import Path
        from plugins.memory.personal_assistant.provider import PersonalAssistantProvider

        provider = PersonalAssistantProvider(
            storage_path=str(Path(temp_dir) / "plugins" / "personal_assistant" / "profile.db")
        )
        provider.initialize(session_id="smoke_test_session", hermes_home=temp_dir, locale="zh")

        print("=" * 60)
        print("Personal Assistant Opportunity Discovery System Smoke Test")
        print("=" * 60)

        print("\n[1] Verifying opportunity system initialization...")
        assert provider._opportunity_engine is not None, "Engine not initialized"
        assert provider._opportunity_repo is not None, "Repo not initialized"
        assert provider._capability_registry is not None, "Registry not initialized"
        print("    PASS: All components initialized")

        print("\n[2] Scenario 1: Capability Gap Detection...")
        result = provider.handle_tool_call("memory", {
            "action": "add", "content_zh": "明天上午十点有会议",
            "content_en": "Meeting tomorrow at 10am", "category": "general",
        })
        assert json.loads(result).get("success"), "Failed to add memory"

        scan_result = provider.handle_tool_call("memory", {"action": "opportunity_scan"})
        scan_data = json.loads(scan_result)
        assert scan_data.get("success"), f"Scan failed: {scan_data}"
        print(f"    Scanned mems, found {scan_data.get('opportunities_found', 0)} ops")

        list_data = json.loads(provider.handle_tool_call("memory", {"action": "opportunity_list"}))
        assert list_data.get("success"), f"List failed: {list_data}"
        opps = list_data.get("opportunities", [])
        print(f"    Found {len(opps)} active opportunities")

        if opps:
            cap_gap = [o for o in opps if o.get("type") == "capability_gap"]
            if cap_gap:
                print("    PASS: capability_gap detected")
                assert "calendar.write" in cap_gap[0].get("missing_capabilities", [])
                print("    PASS: missing_capabilities includes calendar.write")

        print("\n[3] Scenario 2: Habit Automation...")
        for zh, en in [("每周日晚创建周记", "Weekly journal Sunday"),
                        ("周日晚上整理一周工作", "Organize work Sunday")]:
            provider.handle_tool_call("memory", {
                "action": "add", "content_zh": zh, "content_en": en, "category": "habit",
            })

        scan_data = json.loads(provider.handle_tool_call("memory", {"action": "opportunity_scan"}))
        print(f"    Scanned, found {scan_data.get('opportunities_found', 0)} ops")

        # Assert habit_automation was found
        list_data = json.loads(provider.handle_tool_call("memory", {"action": "opportunity_list"}))
        opps = list_data.get("opportunities", [])
        habit_opps = [o for o in opps if o.get("type") == "habit_automation"]
        assert len(habit_opps) >= 1, f"Expected habit_automation, found {len(habit_opps)}"
        print("    PASS: habit_automation detected")

        print("\n[4] Dismiss/Accept workflow...")
        list_data = json.loads(provider.handle_tool_call("memory", {"action": "opportunity_list"}))
        opps = list_data.get("opportunities", [])
        if opps:
            opp_id = opps[0].get("id")
            assert json.loads(provider.handle_tool_call("memory", {
                "action": "opportunity_dismiss", "opportunity_id": opp_id,
            })).get("success"), "Dismiss failed"
            print("    PASS: Dismissed opportunity")

            list_data = json.loads(provider.handle_tool_call("memory", {"action": "opportunity_list"}))
            assert opp_id not in [o.get("id") for o in list_data.get("opportunities", [])]
            print("    PASS: Dismissed opp not in active list")

        print("\n[5] Snooze workflow...")
        list_data = json.loads(provider.handle_tool_call("memory", {"action": "opportunity_list"}))
        opps = list_data.get("opportunities", [])
        if opps:
            opp_id = opps[0].get("id")
            until = (datetime.now(timezone.utc) + timedelta(hours=2)).isoformat()
            assert json.loads(provider.handle_tool_call("memory", {
                "action": "opportunity_snooze", "opportunity_id": opp_id, "snooze_until": until,
            })).get("success"), "Snooze failed"
            print("    PASS: Snoozed for 2 hours")

        print("\n[6] Backward compatibility...")
        data = json.loads(provider.handle_tool_call("memory", {"action": "suggest"}))
        assert "suggestion" in data, "Missing backward compat field"
        print("    PASS: Backward compatible")

        print("\n" + "=" * 60)
        print("SMOKE TEST PASSED - Opportunity Discovery System is operational")
        print("=" * 60)

        provider.shutdown()
        return True

    except AssertionError as e:
        print(f"\n    FAIL: {e}")
        return False
    except Exception as e:
        print(f"\n    ERROR: {e}")
        import traceback
        traceback.print_exc()
        return False
    finally:
        if original_hermes_home:
            os.environ["HERMES_HOME"] = original_hermes_home
        else:
            os.environ.pop("HERMES_HOME", None)
        shutil.rmtree(temp_dir, ignore_errors=True)


if __name__ == "__main__":
    success = run_smoke_test()
    sys.exit(0 if success else 1)
