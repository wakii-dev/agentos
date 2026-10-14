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
