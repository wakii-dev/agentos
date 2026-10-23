"""Tests for G8 — Schedule Parser."""
import pytest


class TestScheduleParser:
    def test_weekday_7am(self):
        from services.runtime.ai.schedule_parser import parse_schedule
        r = parse_schedule("every weekday at 7am")
        assert r["ok"] is True
        assert r["cron"] == "0 7 * * 1-5"

    def test_daily_930(self):
        from services.runtime.ai.schedule_parser import parse_schedule
        r = parse_schedule("daily at 9:30")
        assert r["ok"] is True
        assert r["cron"] == "30 9 * * *"

    def test_every_monday(self):
        from services.runtime.ai.schedule_parser import parse_schedule
        r = parse_schedule("every Monday")
        assert r["ok"] is True
        assert "1" in r["cron"]  # dow=1
        assert r["cron"].endswith("1")

    def test_explicit_cron_passthrough(self):
        from services.runtime.ai.schedule_parser import parse_schedule
        r = parse_schedule("0 0 * * *")
        assert r["ok"] is True
        assert r["cron"] == "0 0 * * *"

    def test_garbage_input(self):
        from services.runtime.ai.schedule_parser import parse_schedule
        r = parse_schedule("xyzzy blorp")
        assert r["ok"] is False

    def test_empty_input(self):
        from services.runtime.ai.schedule_parser import parse_schedule
        r = parse_schedule("")
        assert r["ok"] is False

    def test_timezone_default(self):
        from services.runtime.ai.schedule_parser import parse_schedule
        r = parse_schedule("daily at 8:00")
        assert r["timezone"] == "Asia/Ho_Chi_Minh"

    def test_every_30_minutes(self):
        from services.runtime.ai.schedule_parser import parse_schedule
        r = parse_schedule("every 30 minutes")
        assert r["ok"] is True
        assert r["cron"] == "*/30 * * * *"

    def test_every_hour(self):
        from services.runtime.ai.schedule_parser import parse_schedule
        r = parse_schedule("every hour")
        assert r["ok"] is True
        assert r["cron"] == "0 * * * *"
def test_vietnamese_monthly_schedule_uses_first_day():
    from services.runtime.ai.schedule_parser import parse_schedule

    result = parse_schedule("mỗi tháng lúc 07:00", allow_monthly=True)
    assert result["ok"] is True
    assert result["cron"] == "0 7 1 * *"


def test_classic_schedule_parser_keeps_original_time_only_fallback():
    from services.runtime.ai.schedule_parser import parse_schedule

    assert parse_schedule("mỗi tháng lúc 07:00")["cron"] == "0 7 * * *"


class TestScheduleSpecToCron:
    """cowork-teach-activate-wizard R-4: structured choice → cron, deterministic."""

    def test_daily(self):
        from services.runtime.ai.schedule_parser import schedule_spec_to_cron
        assert schedule_spec_to_cron({"freq": "daily", "time": "08:00"}) == "0 8 * * *"
        assert schedule_spec_to_cron({"freq": "daily", "time": "7:05"}) == "5 7 * * *"

    def test_weekly_picks_the_chosen_weekday(self):
        from services.runtime.ai.schedule_parser import schedule_spec_to_cron
        # Wednesday = 3 (NOT hard-coded Monday like the NL path).
        assert schedule_spec_to_cron({"freq": "weekly", "time": "08:30", "day_of_week": 3}) == "30 8 * * 3"
        assert schedule_spec_to_cron({"freq": "weekly", "time": "09:00", "day_of_week": 0}) == "0 9 * * 0"

    def test_monthly_specific_day_first_and_last(self):
        from services.runtime.ai.schedule_parser import schedule_spec_to_cron
        assert schedule_spec_to_cron({"freq": "monthly", "time": "08:00", "day_of_month": 15}) == "0 8 15 * *"
        assert schedule_spec_to_cron({"freq": "monthly", "time": "08:00", "day_of_month": "first"}) == "0 8 1 * *"
        # "last" → cron L (real last day of month, resolved by croniter).
        assert schedule_spec_to_cron({"freq": "monthly", "time": "08:00", "day_of_month": "last"}) == "0 8 L * *"

    def test_malformed_spec_is_rejected(self):
        from services.runtime.ai.schedule_parser import ScheduleSpecError, schedule_spec_to_cron
        for bad in [
            {"freq": "yearly", "time": "08:00"},
            {"freq": "daily"},                                   # no time
            {"freq": "daily", "time": "25:00"},                  # hour out of range
            {"freq": "daily", "time": "8h"},                     # not HH:MM
            {"freq": "weekly", "time": "08:00"},                 # no weekday
            {"freq": "weekly", "time": "08:00", "day_of_week": 9},
            {"freq": "weekly", "time": "08:00", "day_of_week": True},  # bool is not an int here
            {"freq": "monthly", "time": "08:00"},                # no day_of_month
            {"freq": "monthly", "time": "08:00", "day_of_month": 31},  # >28: use "last"
            {"freq": "monthly", "time": "08:00", "day_of_month": "mid"},
        ]:
            with pytest.raises(ScheduleSpecError):
                schedule_spec_to_cron(bad)

    def test_last_day_resolves_to_the_real_month_end(self):
        from datetime import datetime
        from zoneinfo import ZoneInfo
        from croniter import croniter
        from services.runtime.ai.schedule_parser import schedule_spec_to_cron

        cron = schedule_spec_to_cron({"freq": "monthly", "time": "08:00", "day_of_month": "last"})
        tz = ZoneInfo("Asia/Ho_Chi_Minh")
        # Feb 2025 (28), Feb 2024 (29 leap), Apr 2025 (30), Jan 2025 (31).
        cases = {
            datetime(2025, 2, 1, tzinfo=tz): 28,
            datetime(2024, 2, 1, tzinfo=tz): 29,
            datetime(2025, 4, 1, tzinfo=tz): 30,
            datetime(2025, 1, 1, tzinfo=tz): 31,
        }
        for start, expected_day in cases.items():
            nxt = croniter(cron, start).get_next(datetime)
            assert nxt.day == expected_day, f"{start:%Y-%m} → day {nxt.day}, expected {expected_day}"
            assert (nxt.hour, nxt.minute) == (8, 0)



class TestComputeNextRunStructured:
    """R-4/AD-2: compute_next_run must honour day-of-month/last-day/day-of-week,
    not just minute/hour. RED before the croniter rewrite (the old heuristic
    discarded dom/dow and returned a daily-semantics next_run for ``L``)."""

    def test_last_day_next_run_lands_on_real_month_end(self):
        from datetime import datetime
        from zoneinfo import ZoneInfo
        from services.runtime.ai.activate_flow import compute_next_run
        from services.runtime.ai.schedule_parser import schedule_spec_to_cron

        tz = ZoneInfo("Asia/Ho_Chi_Minh")
        cron = schedule_spec_to_cron({"freq": "monthly", "time": "08:00", "day_of_month": "last"})
        # Mid-February 2025 → next last-day run is 28 Feb 2025 08:00 (NOT 16 Feb).
        nxt = datetime.fromisoformat(
            compute_next_run(cron, now=datetime(2025, 2, 15, 9, 0, tzinfo=tz))
        )
        assert (nxt.month, nxt.day) == (2, 28)
        assert (nxt.hour, nxt.minute) == (8, 0)

    def test_monthly_specific_day_next_run(self):
        from datetime import datetime
        from zoneinfo import ZoneInfo
        from services.runtime.ai.activate_flow import compute_next_run
        from services.runtime.ai.schedule_parser import schedule_spec_to_cron

        tz = ZoneInfo("Asia/Ho_Chi_Minh")
        cron = schedule_spec_to_cron({"freq": "monthly", "time": "08:00", "day_of_month": 15})
        # Past the 15th → next month's 15th.
        nxt = datetime.fromisoformat(
            compute_next_run(cron, now=datetime(2025, 2, 20, 9, 0, tzinfo=tz))
        )
        assert (nxt.month, nxt.day) == (3, 15)

    def test_weekly_weekday_next_run(self):
        from datetime import datetime
        from zoneinfo import ZoneInfo
        from services.runtime.ai.activate_flow import compute_next_run
        from services.runtime.ai.schedule_parser import schedule_spec_to_cron

        tz = ZoneInfo("Asia/Ho_Chi_Minh")
        # Wednesday = 3. 2025-02-17 is a Monday → next Wednesday is the 19th.
        cron = schedule_spec_to_cron({"freq": "weekly", "time": "08:00", "day_of_week": 3})
        nxt = datetime.fromisoformat(
            compute_next_run(cron, now=datetime(2025, 2, 17, 9, 0, tzinfo=tz))
        )
        assert nxt.weekday() == 2  # Python weekday(): Wednesday == 2
        assert nxt.day == 19
