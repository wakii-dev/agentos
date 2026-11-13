"""The KB lifecycle's ONE business date (spec kb-doc-faq-lifecycle BR-08, review pass 1
decision 2).

A document's dates turn at **00:00 local time** (BR-08: GMT+7), not at the database's
UTC midnight. Before this module the daily job used GMT+7 while the serving predicate,
upload checks, date edits and the FAQ tier used ``CURRENT_DATE`` (the DB session's UTC
date): between 00:00 and 07:00 VN a fresh upload dated "today" was classified Chờ hiệu
lực and a document the job had just made effective was hidden from answers. Every date
decision of the lifecycle now goes through here:

* SQL — :data:`BUSINESS_DATE_SQL` (or :func:`business_date_sql` with an explicit
  instant) in the serving predicate (``kb_acl_predicates.document_serving`` → FAQ tier +
  hybrid search), ``kb_faq_sql.FAQ_SQL``, ``faq_unservable``, ``kb_events``, the admin
  date filters;
* Python — :func:`business_today` (job day, BR-07 checks, apply/edit dates, warnings,
  metric windows) and :func:`business_timezone`.

Source of the zone: the PLATFORM row of ``kb_lifecycle_setting`` ``daily_job_timezone``
(``tenant_id IS NULL`` — the same row the single ``kb-lifecycle-daily`` schedule runs on),
falling back to :data:`DEFAULT_TIMEZONE`. One clock for every tenant: the job is one
schedule, so a per-tenant zone would re-open the two-clock gap.
"""
from __future__ import annotations

from datetime import date, datetime
from typing import Any
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

#: BR-08 — the business zone when no platform setting exists (and the seed's value).
DEFAULT_TIMEZONE = "Asia/Ho_Chi_Minh"
#: ``kb_lifecycle_setting.key`` that configures the zone (platform row).
SETTING_TIMEZONE = "daily_job_timezone"

#: The zone as a SQL expression: the platform setting, else the default. Uncorrelated ⇒
#: PostgreSQL evaluates it once per statement (InitPlan), not per row. JSONB string ⇒
#: ``#>> '{}'`` unwraps it.
TIMEZONE_SQL = (
    "coalesce((SELECT s.value #>> '{}' FROM kb_lifecycle_setting s "
    f"WHERE s.key = '{SETTING_TIMEZONE}' AND s.tenant_id IS NULL "
    "AND s.department_slug IS NULL LIMIT 1), "
    f"'{DEFAULT_TIMEZONE}')"
)


def business_date_sql(at: str = "now()") -> str:
    """The business date of the instant ``at`` (a ``timestamptz`` SQL expression) — the
    ONE builder of the SQL clock. ``now()`` = the statement's transaction time."""
    return f"(({at}) AT TIME ZONE {TIMEZONE_SQL})::date"


#: Today's business date in SQL — use it wherever a query compares a lifecycle date.
BUSINESS_DATE_SQL = business_date_sql()


def _zone(name: Any) -> ZoneInfo:
    try:
        return ZoneInfo(str(name)) if isinstance(name, str) and name else ZoneInfo(
            DEFAULT_TIMEZONE)
    except (ZoneInfoNotFoundError, ValueError) as exc:
        # The admin writer validates the zone; an unknown one here is corrupt data —
        # fail loud rather than silently move every date to another clock.
        raise ValueError(f"kb_lifecycle_setting {SETTING_TIMEZONE}={name!r} is not a "
                         "known time zone") from exc


def business_timezone(conn: Any = None) -> ZoneInfo:
    """The business zone (platform setting → :data:`DEFAULT_TIMEZONE`). Without a
    connection only the default is known."""
    if conn is None:
        return ZoneInfo(DEFAULT_TIMEZONE)
    with conn.cursor() as cur:
        cur.execute(f"SELECT {TIMEZONE_SQL} AS tz")
        row = cur.fetchone()
    value = row["tz"] if isinstance(row, dict) else row[0]
    return _zone(value)


def business_today(conn: Any = None, *, now: datetime | None = None) -> date:
    """Today's business date — the Python twin of :data:`BUSINESS_DATE_SQL`.

    With a connection and no ``now`` the DATABASE answers (same statement clock and
    zone as the serving predicate, so a write and the read after it agree). ``now``
    (aware) pins the instant — the daily job's planned day and tests."""
    if conn is not None and now is None:
        with conn.cursor() as cur:
            cur.execute(f"SELECT {BUSINESS_DATE_SQL} AS today")
            row = cur.fetchone()
        return row["today"] if isinstance(row, dict) else row[0]
    zone = business_timezone(conn)
    return (now or datetime.now(zone)).astimezone(zone).date()


__all__ = ["BUSINESS_DATE_SQL", "DEFAULT_TIMEZONE", "SETTING_TIMEZONE", "TIMEZONE_SQL",
           "business_date_sql", "business_timezone", "business_today"]
