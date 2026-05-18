"""ScheduleNormalizer - Converts schedule_hint to cron schedule strings.

Per spec section 8: transforms schedule_hint dict into a cron schedule string
suitable for cron.jobs.create_job().
"""

from __future__ import annotations

import re
from typing import Any

# Time-of-day to HH:MM mapping per spec section 8.3
TIME_OF_DAY_MAP: dict[str, str] = {
    "morning": "09:00",
    "noon": "12:00",
    "afternoon": "15:00",
    "evening": "20:00",
    "night": "21:00",
}

# Day-of-week to cron numeric mapping per spec section 8.4
DAY_OF_WEEK_MAP: dict[str, str] = {
    "monday": "1",
    "tuesday": "2",
    "wednesday": "3",
    "thursday": "4",
    "friday": "5",
    "saturday": "6",
    "sunday": "0",
}

# Valid frequencies per spec section 8.1
VALID_FREQUENCIES = frozenset({"daily", "weekly", "monthly", "recurring", "once"})


class ScheduleNormalizer:
    """Converts schedule_hint dict to cron schedule string.

    Per spec section 8: handles frequency, day_of_week, day_of_month,
    time, time_of_day, timezone, interval, cron, and run_at fields.
    """

    @staticmethod
    def normalize(hint: dict[str, Any]) -> dict[str, Any]:
        """Normalize a schedule_hint dict into a cron schedule string.

        Args:
            hint: Schedule hint dict per spec section 8.1.

        Returns:
            On success: {"success": True, "schedule": ..., "display": ..., "timezone": ...}
            On failure: {"success": False, "error": {"code": ..., "message": ...}}
        """
        if not hint:
            return {
                "success": False,
                "error": {
                    "code": "schedule_hint_insufficient",
                    "message": "Empty schedule_hint",
                },
            }

        # Priority 1: cron field passes through (spec section 8.2)
        if "cron" in hint:
            return {
                "success": True,
                "schedule": hint["cron"],
                "display": hint["cron"],
                "timezone": hint.get("timezone", "Asia/Shanghai"),
            }

        # Priority 2: interval field passes through (spec section 8.2)
        if "interval" in hint:
            return {
                "success": True,
                "schedule": hint["interval"],
                "display": hint["interval"],
                "timezone": hint.get("timezone", "Asia/Shanghai"),
            }

        # Priority 3: run_at field passes through (spec section 8.2)
        if "run_at" in hint:
            return {
                "success": True,
                "schedule": hint["run_at"],
                "display": f"once at {hint['run_at']}",
                "timezone": hint.get("timezone", "Asia/Shanghai"),
            }

        # Priority 4: frequency + time fields -> cron expression
        frequency = hint.get("frequency")
        if not frequency or frequency not in VALID_FREQUENCIES:
            return {
                "success": False,
                "error": {
                    "code": "invalid_schedule_hint",
                    "message": f"Invalid or missing frequency: {frequency}",
                },
            }

        # Resolve time
        time_str = hint.get("time", "")
        if not time_str:
            time_of_day = hint.get("time_of_day", "")
            if time_of_day in TIME_OF_DAY_MAP:
                time_str = TIME_OF_DAY_MAP[time_of_day]
            else:
                # Spec section 8.3: no time and no time_of_day -> insufficient
                return {
                    "success": False,
                    "error": {
                        "code": "schedule_hint_insufficient",
                        "message": "Missing execution time; provide 'time' (HH:MM) or 'time_of_day'",
                    },
                }

        # Validate time format (HH:MM)
        time_match = re.match(r"^(\d{1,2}):(\d{2})$", time_str)
        if not time_match:
            return {
                "success": False,
                "error": {
                    "code": "invalid_schedule_hint",
                    "message": f"Invalid time format: {time_str!r}",
                },
            }

        hour = int(time_match.group(1))
        minute = int(time_match.group(2))
        if hour < 0 or hour > 23 or minute < 0 or minute > 59:
            return {
                "success": False,
                "error": {
                    "code": "invalid_schedule_hint",
                    "message": f"Invalid time value: {time_str!r}",
                },
            }

        # Build cron expression based on frequency
        if frequency == "daily" or frequency == "recurring":
            cron_expr = f"{minute} {hour} * * *"
            display = f"每天 {time_str}"
        elif frequency == "weekly":
            day_of_week = hint.get("day_of_week", "").lower()
            dow_number = DAY_OF_WEEK_MAP.get(day_of_week)
            if dow_number is None:
                return {
                    "success": False,
                    "error": {
                        "code": "invalid_schedule_hint",
                        "message": f"Invalid day_of_week: {day_of_week!r}",
                    },
                }
            cron_expr = f"{minute} {hour} * * {dow_number}"
            display = f"每周{_day_of_week_display(day_of_week)} {time_str}"
        elif frequency == "monthly":
            day_of_month = hint.get("day_of_month")
            if day_of_month is None:
                return {
                    "success": False,
                    "error": {
                        "code": "invalid_schedule_hint",
                        "message": "Missing day_of_month for monthly frequency",
                    },
                }
            cron_expr = f"{minute} {hour} {day_of_month} * *"
            display = f"每月{day_of_month}日 {time_str}"
        else:
            cron_expr = f"{minute} {hour} * * *"
            display = f"每天 {time_str}"

        return {
            "success": True,
            "schedule": cron_expr,
            "display": display,
            "timezone": hint.get("timezone", "Asia/Shanghai"),
        }


def _day_of_week_display(day: str) -> str:
    """Return Chinese display name for a day of week."""
    display_map = {
        "monday": "周一",
        "tuesday": "周二",
        "wednesday": "周三",
        "thursday": "周四",
        "friday": "周五",
        "saturday": "周六",
        "sunday": "周日",
    }
    return display_map.get(day, day)
