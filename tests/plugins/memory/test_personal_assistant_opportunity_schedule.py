"""TDD Tests for ScheduleNormalizer per spec section 8 and Phase 1.

Tests cover:
1. daily + time -> cron
2. weekly + sunday + evening -> cron
3. monthly + day_of_month + time -> cron
4. cron field passes through
5. interval field passes through
6. run_at field passes through
7. Missing time -> schedule_hint_insufficient
8. Invalid day_of_week -> invalid_schedule_hint
9. Invalid time -> invalid_schedule_hint
"""

import pytest
from plugins.memory.personal_assistant.opportunity_schedule import ScheduleNormalizer


class TestScheduleNormalizer:
    """Tests for ScheduleNormalizer."""

    def test_daily_with_time_returns_cron(self):
        """daily + time should produce daily cron expression."""
        result = ScheduleNormalizer.normalize({
            "frequency": "daily",
            "time": "09:30",
        })
        assert result["success"] is True
        assert result["schedule"] == "30 9 * * *"

    def test_weekly_sunday_evening_returns_cron(self):
        """weekly + sunday + evening should produce weekly cron."""
        result = ScheduleNormalizer.normalize({
            "frequency": "weekly",
            "day_of_week": "sunday",
            "time_of_day": "evening",
        })
        assert result["success"] is True
        assert result["schedule"] == "0 20 * * 0"

    def test_monthly_with_day_and_time_returns_cron(self):
        """monthly + day_of_month + time should produce monthly cron."""
        result = ScheduleNormalizer.normalize({
            "frequency": "monthly",
            "day_of_month": 1,
            "time": "10:00",
        })
        assert result["success"] is True
        assert result["schedule"] == "0 10 1 * *"

    def test_cron_field_passes_through(self):
        """cron field should pass through as-is."""
        result = ScheduleNormalizer.normalize({
            "cron": "0 9 * * 1",
        })
        assert result["success"] is True
        assert result["schedule"] == "0 9 * * 1"

    def test_interval_field_passes_through(self):
        """interval field should pass through as-is."""
        result = ScheduleNormalizer.normalize({
            "interval": "every 30m",
        })
        assert result["success"] is True
        assert result["schedule"] == "every 30m"

    def test_run_at_field_passes_through(self):
        """run_at field should pass through as-is."""
        result = ScheduleNormalizer.normalize({
            "run_at": "2026-05-18T10:00:00",
        })
        assert result["success"] is True
        assert result["schedule"] == "2026-05-18T10:00:00"

    def test_missing_time_returns_insufficient(self):
        """Missing time should return schedule_hint_insufficient."""
        result = ScheduleNormalizer.normalize({
            "frequency": "weekly",
        })
        assert result["success"] is False
        assert result["error"]["code"] == "schedule_hint_insufficient"

    def test_invalid_day_of_week_returns_error(self):
        """Invalid day_of_week should return invalid_schedule_hint."""
        result = ScheduleNormalizer.normalize({
            "frequency": "weekly",
            "day_of_week": "funday",
            "time_of_day": "evening",
        })
        assert result["success"] is False
        assert result["error"]["code"] == "invalid_schedule_hint"

    def test_invalid_time_returns_error(self):
        """Invalid time format should return invalid_schedule_hint."""
        result = ScheduleNormalizer.normalize({
            "frequency": "daily",
            "time": "25:00",
        })
        assert result["success"] is False
        assert result["error"]["code"] == "invalid_schedule_hint"

    def test_time_of_day_defaults(self):
        """time_of_day defaults should map correctly."""
        cases = {
            "morning": "0 9",
            "noon": "0 12",
            "afternoon": "0 15",
            "evening": "0 20",
            "night": "0 21",
        }
        for time_of_day, expected_prefix in cases.items():
            result = ScheduleNormalizer.normalize({
                "frequency": "daily",
                "time_of_day": time_of_day,
            })
            assert result["success"] is True
            assert result["schedule"].startswith(expected_prefix), (
                f"{time_of_day} -> expected {expected_prefix}*, got {result['schedule']}"
            )

    def test_timezone_defaults_to_asia_shanghai(self):
        """Timezone should default to Asia/Shanghai."""
        result = ScheduleNormalizer.normalize({
            "frequency": "daily",
            "time": "09:00",
        })
        assert result["success"] is True
        assert result["timezone"] == "Asia/Shanghai"

    def test_display_string_for_daily(self):
        """Display string should be human-readable for daily."""
        result = ScheduleNormalizer.normalize({
            "frequency": "daily",
            "time": "09:30",
        })
        assert result["success"] is True
        assert "每天" in result["display"] or "09:30" in result["display"]

    def test_display_string_for_weekly(self):
        """Display string should be human-readable for weekly."""
        result = ScheduleNormalizer.normalize({
            "frequency": "weekly",
            "day_of_week": "sunday",
            "time_of_day": "evening",
        })
        assert result["success"] is True
        assert "20:00" in result["display"]

    def test_empty_hint_returns_error(self):
        """Empty schedule_hint should return error."""
        result = ScheduleNormalizer.normalize({})
        assert result["success"] is False
        assert "error" in result

    def test_day_of_week_mapping(self):
        """All day_of_week values should map correctly."""
        days = {
            "monday": "1", "tuesday": "2", "wednesday": "3",
            "thursday": "4", "friday": "5", "saturday": "6", "sunday": "0",
        }
        for day, expected_digit in days.items():
            result = ScheduleNormalizer.normalize({
                "frequency": "weekly",
                "day_of_week": day,
                "time": "10:00",
            })
            assert result["success"] is True
            assert result["schedule"].endswith(expected_digit), (
                f"{day} -> expected *{expected_digit}, got {result['schedule']}"
            )

    def test_priority_cron_over_frequency(self):
        """cron field should take priority over frequency."""
        result = ScheduleNormalizer.normalize({
            "frequency": "daily",
            "time": "09:00",
            "cron": "0 9 * * 1",
        })
        assert result["success"] is True
        assert result["schedule"] == "0 9 * * 1"

    def test_priority_interval_over_frequency(self):
        """interval field should take priority over frequency."""
        result = ScheduleNormalizer.normalize({
            "frequency": "daily",
            "time": "09:00",
            "interval": "every 30m",
        })
        assert result["success"] is True
        assert result["schedule"] == "every 30m"

    def test_daily_with_morning_time_of_day(self):
        """daily + morning should produce 0 9 * * *."""
        result = ScheduleNormalizer.normalize({
            "frequency": "daily",
            "time_of_day": "morning",
        })
        assert result["success"] is True
        assert result["schedule"] == "0 9 * * *"

    def test_weekly_wednesday_afternoon(self):
        """weekly + wednesday + afternoon should produce 0 15 * * 3."""
        result = ScheduleNormalizer.normalize({
            "frequency": "weekly",
            "day_of_week": "wednesday",
            "time_of_day": "afternoon",
        })
        assert result["success"] is True
        assert result["schedule"] == "0 15 * * 3"

    def test_recurring_frequency_with_time(self):
        """recurring frequency with time should produce daily cron."""
        result = ScheduleNormalizer.normalize({
            "frequency": "recurring",
            "time": "08:00",
        })
        assert result["success"] is True
        assert result["schedule"] == "0 8 * * *"


@pytest.mark.parametrize("hint,expected_schedule", [
    ({"frequency": "daily", "time": "00:00"}, "0 0 * * *"),
    ({"frequency": "daily", "time": "23:59"}, "59 23 * * *"),
    ({"frequency": "weekly", "day_of_week": "monday", "time": "06:30"}, "30 6 * * 1"),
    ({"frequency": "monthly", "day_of_month": 15, "time": "12:00"}, "0 12 15 * *"),
])
def test_parametrized_valid_schedules(hint, expected_schedule):
    """Parametrized test for valid schedule conversions."""
    result = ScheduleNormalizer.normalize(hint)
    assert result["success"] is True
    assert result["schedule"] == expected_schedule
