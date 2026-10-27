"""ONE business date for the KB lifecycle (spec kb-doc-faq-lifecycle BR-08, review pass 1
decision 2): dates turn at 00:00 Asia/Ho_Chi_Minh everywhere — the serving predicate
(FAQ tier + hybrid), FAQ_SQL, the unservable gauge, admin date filters, the job day,
upload / date-edit checks (``doc_lifecycle.db_today``) and the warnings.

The clock is pinned to instants in 2030 so a revert to ``CURRENT_DATE`` (the real day, in
2026) answers differently and the test goes RED — whatever hour the suite runs at.
"""
from __future__ import annotations

from datetime import date, datetime, timezone

import pytest

from services.api._kb_db import kb_connection
from services.runtime.knowledge import business_date as bd

#: 23:30 UTC = 06:30 the NEXT day in Viet Nam.
LATE_UTC = "'2030-01-01 23:30+00'::timestamptz"
#: 16:59 UTC = 23:59 the SAME day in Viet Nam.
EVENING_UTC = "'2030-01-01 16:59+00'::timestamptz"


def _scalar(sql: str, params: tuple = ()) -> object:
    with kb_connection() as conn, conn.cursor() as cur:
        cur.execute(sql, params)
        row = cur.fetchone()
    return next(iter(row.values())) if isinstance(row, dict) else row[0]


def _served(today_sql: str, *, effective_from: date | None, effective_to: date | None,
            lifecycle: str | None = "effective") -> bool:
    """Evaluate the REAL serving predicate over one synthetic ``kb_document`` row."""
    from services.runtime.knowledge.kb_acl_predicates import document_serving

    sql = ("SELECT count(*) FROM (VALUES ('ready', %s::date, %s::date, %s::text, true)) "
           "AS d(status, effective_from, effective_to, lifecycle_status, serving) "
           f"WHERE {document_serving('d', today_sql=today_sql)}")
    return _scalar(sql, (effective_from, effective_to, lifecycle)) == 1


def test_the_sql_clock_is_vietnam_local():
    assert _scalar(f"SELECT {bd.business_date_sql(LATE_UTC)}") == date(2030, 1, 2)
    assert _scalar(f"SELECT {bd.business_date_sql(EVENING_UTC)}") == date(2030, 1, 1)


def test_at_2330_utc_a_document_effective_today_in_vietnam_is_served():
    assert _served(bd.business_date_sql(LATE_UTC),
                   effective_from=date(2030, 1, 2), effective_to=None)


def test_at_2359_vietnam_a_document_expiring_tomorrow_is_still_served():
    assert _served(bd.business_date_sql(EVENING_UTC),
                   effective_from=date(2030, 1, 1), effective_to=date(2030, 1, 2))
    # …and on its expiry day (06:30 VN next morning) it is not (BR-07: first day out).
    assert not _served(bd.business_date_sql(LATE_UTC),
                       effective_from=date(2030, 1, 1), effective_to=date(2030, 1, 2))


def test_the_default_predicate_uses_the_business_clock():
    """Every date comparison of the lifecycle renders the ONE expression — no
    ``CURRENT_DATE`` left in the serving SQL."""
    from services.api._kb_docs_db import _EFFECTIVE_SQL
    from services.runtime.ai.kb_faq_sql import FAQ_SQL
    from services.runtime.knowledge.faq_unservable import NOT_LIVE_SQL
    from services.runtime.knowledge.kb_acl_predicates import KB_ACL_PREDICATES

    for name, sql in {"FAQ_SQL": FAQ_SQL, "KB_ACL_PREDICATES": KB_ACL_PREDICATES,
                      "NOT_LIVE_SQL": NOT_LIVE_SQL,
                      **{f"effective={k}": v for k, v in _EFFECTIVE_SQL.items()}}.items():
        assert "CURRENT_DATE" not in sql.upper(), name
        assert bd.BUSINESS_DATE_SQL in sql, name


def test_python_callers_read_the_same_clock(monkeypatch):
    """``doc_lifecycle.db_today`` (BR-07 upload / date-edit checks, apply dates),
    ``faq_lifecycle._db_today`` and ``kb_warnings.business_today`` (job day, warnings)
    all answer the business date the SQL predicate uses."""
    from services.runtime.knowledge import doc_lifecycle, faq_lifecycle, kb_warnings

    monkeypatch.setattr(bd, "BUSINESS_DATE_SQL", bd.business_date_sql(LATE_UTC))
    with kb_connection() as conn:
        assert doc_lifecycle.db_today(conn) == date(2030, 1, 2)
        assert faq_lifecycle._db_today(conn) == date(2030, 1, 2)
        assert kb_warnings.business_today(conn) == date(2030, 1, 2)
        pinned = datetime(2030, 1, 1, 23, 30, tzinfo=timezone.utc)
        assert kb_warnings.business_today(conn, now=pinned) == date(2030, 1, 2)


def test_the_platform_setting_is_the_source_of_the_zone():
    with kb_connection() as conn:
        assert str(bd.business_timezone(conn)) == "Asia/Ho_Chi_Minh"
        with conn.cursor() as cur:
            cur.execute("UPDATE kb_lifecycle_setting SET value = '\"UTC\"'::jsonb "
                        "WHERE key = %s AND tenant_id IS NULL AND department_slug IS NULL",
                        (bd.SETTING_TIMEZONE,))
            cur.execute(f"SELECT {bd.business_date_sql(LATE_UTC)} AS d")
            row = cur.fetchone()
        assert (row["d"] if isinstance(row, dict) else row[0]) == date(2030, 1, 1)
        assert str(bd.business_timezone(conn)) == "UTC"
        conn.rollback()


def test_an_unknown_configured_zone_fails_loud():
    with pytest.raises(ValueError, match="time zone"):
        bd._zone("Mars/Olympus")


def test_metric_windows_use_the_business_zone():
    from services.runtime.knowledge import faq_quality_metrics as fqm

    with kb_connection() as conn:
        since, until = fqm.week_window(conn, "fptshop", date(2030, 1, 8))
    assert str(until.tzinfo) == "Asia/Ho_Chi_Minh"
    assert until.isoformat() == "2030-01-08T00:00:00+07:00"
    assert (until - since).days == 7
