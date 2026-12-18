"""The platform summary of the "Tất cả phòng ban" view — tab "Tổng quan" of ``/insights`` (spec
platform-overview-dashboard §Design; R-3…R-8, R-11, R-12).

Harness component: **Observability** (how many digital workers and processes run, how often, how
they end, how long they take — across every department) behind **Governance** (admin only, decided
by the route). Read only: no LLM, no write. Reliability comes from ONE classification of a run
(:func:`outcome_of`, R-4; the SQL builds the same classes from the same status sets) that every
number counts, and ONE rule for the department of a process (``insights_tickets_read.domains_of``
— the one the ticket dashboard uses); a run status that has no class, a run of a process the
summary does not know, or a process whose department cannot be told, is never silently folded
into another group (the first two raise, the third is shown as "Chưa gắn phòng").

Periods (``insights_tickets_period``) are calendar days in Asia/Ho_Chi_Minh, today included; the
previous period has the same length just before. A run belongs to a period by its start. The
bucket granularity follows the length of the period (``insights_platform_parts.granularity_of``:
hour / day / week / month, sent as ``granularity``).

R-12: the numbers are aggregated in SQL (``insights_platform_sql.SUMMARY_SQL``, one statement of
``GROUPING SETS``); this module reads the process rows (cheap), asks ``domains_of`` for their
departments, hands them to the statement as arrays and builds the screen from the group rows —
never one row per run. The statements share one transaction with ``statement_timeout`` set
(:data:`STATEMENT_TIMEOUT_MS`); a statement past it raises :class:`InsightsTimeoutError`.
"""
from __future__ import annotations

from contextlib import contextmanager
from datetime import date, datetime, timedelta
from typing import Any, Iterator

import psycopg.errors

from . import insights_platform_parts as pt
from . import insights_platform_sql as q
from . import insights_tickets_read as rd
from .insights_tickets import InsightsQueryError, InsightsSourceError, departments
from .insights_tickets_period import DEFAULT_WINDOW, TZ, periods_for

#: "Cần chú ý" (R-8): a process with at least this many runs in the period …
HIGH_ERROR_MIN_RUNS = 20
#: … of which at least this share failed.
HIGH_ERROR_RATE = 0.10
#: Rows of the "top processes" list (R-7).
TOP_N = 10
#: ``statement_timeout`` (ms) of the summary statements (R-12 c).
STATEMENT_TIMEOUT_MS = 20_000

#: ``runs.status`` → outcome class (R-4; the vocabulary is ``migrations/_status_vocab.py`` "runs").
FAILED_STATUSES = frozenset({"failed", "partially_failed", "cancelled"})
WAITING_STATUSES = frozenset({"pending", "running", "awaiting_approval", "awaiting_login"})
DONE_STATUSES = frozenset({"succeeded", "degraded"})


class InsightsTimeoutError(RuntimeError):
    """A summary statement ran past :data:`STATEMENT_TIMEOUT_MS` (the route answers 503
    ``INSIGHTS_TIMEOUT``)."""


def outcome_of(status: str, approvals: int) -> str:
    """The outcome class of ONE run (R-4) — the single definition every number counts:
    ``failed`` (failed / partially_failed / cancelled), ``running`` (still going or parked for a
    person or a login), else it ran to its end: ``human`` with at least one ``approvals`` row,
    ``full_auto`` with none. A status that is none of these raises — never guessed. The SQL
    (``insights_platform_sql.OUTCOME_SQL`` with :func:`outcome_params`) must give the same class
    for every status of the vocabulary; a test holds the two together."""
    if status in FAILED_STATUSES:
        return pt.FAILED
    if status in WAITING_STATUSES:
        return pt.RUNNING
    if status in DONE_STATUSES:
        return pt.HUMAN if approvals > 0 else pt.FULL_AUTO
    raise InsightsSourceError("runs", f"run status {status!r} has no outcome class")


def outcome_params() -> dict[str, Any]:
    """The parameters of ``OUTCOME_SQL``: the three status sets this module exports and the four
    class names of ``insights_platform_parts``."""
    return {"st_failed": sorted(FAILED_STATUSES), "st_waiting": sorted(WAITING_STATUSES),
            "st_done": sorted(DONE_STATUSES), "c_failed": pt.FAILED, "c_running": pt.RUNNING,
            "c_human": pt.HUMAN, "c_full_auto": pt.FULL_AUTO}


@contextmanager
def _timed(store: Any) -> Iterator[Any]:
    """ONE transaction whose statements may not run past :data:`STATEMENT_TIMEOUT_MS` (``SET
    LOCAL``: it ends with the transaction). Yields the connection ``rd.fetch`` reads through."""
    with store._conn() as conn:  # noqa: SLF001 — the one door ``membership.cursor_of`` uses too
        rd.fetch(conn, q.TIMEOUT_SQL, {"ms": STATEMENT_TIMEOUT_MS})
        yield conn


def summary(store: Any, tenant: str | None, window: str | None, date_from: date | str | None,
            date_to: date | str | None, now: datetime, locked: bool = False) -> dict[str, Any]:
    """The ``GET /insights/platform/summary`` body. ``tenant`` = one slug of the registry or
    ``None`` (every tenant); an unknown slug ⇒ ``InsightsQueryError('tenant')``. ``date_from`` /
    ``date_to`` (both or neither) replace ``window``. ``locked`` = the caller is bound to
    ``tenant`` (the route decides): ``tenants`` then lists that one tenant only, so no other
    tenant's slug or name reaches the body; ``locked`` without a ``tenant`` is refused. A statement
    past the timeout ⇒ :class:`InsightsTimeoutError`."""
    try:
        return _summary(store, tenant, window, date_from, date_to, now, locked)
    except psycopg.errors.QueryCanceled as exc:
        raise InsightsTimeoutError(
            f"the platform summary ran past {STATEMENT_TIMEOUT_MS} ms") from exc


def _summary(store: Any, tenant: str | None, window: str | None, date_from: date | str | None,
             date_to: date | str | None, now: datetime, locked: bool) -> dict[str, Any]:
    cur, prev = periods_for(window, date_from, date_to, now)
    tenant = (tenant or "").strip() or None
    if locked and tenant is None:
        raise InsightsQueryError("tenant", "a locked summary needs the tenant it is locked to")
    gran = pt.granularity_of(cur)
    buckets = pt.bucket_keys(cur, gran, now)
    # a run starts at or before ``now``; the buckets (up to now) hold every run
    span = {"tenant": tenant, "start": prev.start,
            "end": min(cur.end, now + timedelta(microseconds=1))}
    tenants, wf_rows, active_ids, growth = _catalog(store, tenant, span, now, locked)
    active = set(active_ids)
    wfs = {w["id"]: w for w in wf_rows}

    known = departments()
    domains = rd.domains_of(store, wf_rows, "id", "sample_run_id")
    dept_of = {wf: (domains.get(wf, "") if domains.get(wf, "") in known else pt.UNASSIGNED)
               for wf in wfs}
    order = sorted(known, key=lambda d: (known[d].name, d)) + [pt.UNASSIGNED]
    ids = sorted(wfs)
    groups = _aggregate(store, span, {
        **outcome_params(), **pt.bucket_params(gran), "tz": TZ.key, "cur_start": cur.start,
        "wf_ids": ids, "wf_depts": [dept_of[wf] for wf in ids],
        "wf_workers": [wfs[wf]["worker_id"] for wf in ids], "active": sorted(active)})

    published = [w for w in wf_rows if w["status"] == "published"
                 and (tenant is None or w["tenant_id"] == tenant)]
    published_ids = {w["id"] for w in published}
    now_row, was_row = pt.period_pair(groups["period"])
    per_wf = {r["wf"]: r for r in groups["workflow"] if r["cur"]}
    ran_before = {r["wf"] for r in groups["workflow"] if not r["cur"]}
    series = pt.series_blocks(buckets, pt.by_bucket(groups["bucket"], buckets))
    now_c, was_c = pt.tally(now_row), pt.tally(was_row)
    by_dept: dict[str, list[dict]] = {d: [] for d in order}
    for w in published:
        by_dept[dept_of[w["id"]]].append(w)
    dept_rows = pt.department_rows(known, order, groups, buckets, by_dept, active)

    def ratio(part: str, name: str) -> dict[str, Any]:
        return {"current": pt.rate(now_c[part], now_row["n"]),
                "previous": pt.rate(was_c[part], was_row["n"]), "series": series[name]}

    return {
        "period": cur.as_json(), "previous": prev.as_json(),
        "window": None if date_from is not None else (window or DEFAULT_WINDOW),
        "tenant": tenant, "tenants": tenants, "as_of": now.isoformat(), "hourly": cur.hourly,
        "granularity": gran, "buckets": buckets,
        "kpis": {
            "workers_active": {"current": now_row["workers"], "previous": was_row["workers"],
                               "total": len(active)},
            "workflows": {"published": len(published),
                          "ran": len(published_ids & set(per_wf)),
                          "previous_ran": len(published_ids & ran_before)},
            "runs": {"current": now_row["n"], "previous": was_row["n"], "series": series["runs"]},
            "full_auto_rate": ratio(pt.FULL_AUTO, "full_auto_rate"),
            "error_rate": ratio(pt.FAILED, "error_rate"),
            "duration_p50_s": {"current": pt.p50_total(now_row), "previous": pt.p50_total(was_row),
                               "machine": pt.p50_machine(now_row), "wait": pt.p50_wait(now_row),
                               "series": series["duration"]}},
        "outcomes": now_c, "runs_by_bucket": series["runs_by_bucket"],
        "timing_by_bucket": series["timing_by_bucket"], "departments": dept_rows,
        "top_workflows": pt.top_workflows(per_wf, wfs, dept_of, TOP_N),
        "top_workflows_auto": pt.top_workflows(
            {wf: r for wf, r in per_wf.items() if wfs[wf]["auto"]}, wfs, dept_of, TOP_N),
        "top_workflows_manual": pt.top_workflows(
            {wf: r for wf, r in per_wf.items() if not wfs[wf]["auto"]}, wfs, dept_of, TOP_N),
        "growth": growth, "heatmap": pt.heatmap(groups["heat"]),
        "attention": pt.attention(published, per_wf, dept_rows, known,
                                  {wf: w["name"] for wf, w in wfs.items()},
                                  HIGH_ERROR_MIN_RUNS, HIGH_ERROR_RATE)}


def _catalog(store: Any, tenant: str | None, span: dict[str, Any], now: datetime,
             locked: bool = False
             ) -> tuple[list[dict], list[dict], list[str], list[dict[str, Any]]]:
    """The cheap reads, in one timed transaction: the tenants (and the ``tenant`` check; when
    ``locked`` only the caller's own tenant is listed), the process rows (the published ones +
    those a run of the period names, each with ``auto`` = a schedule that is on), the active
    workers' ids, the growth curve."""
    scope = {"tenant": tenant}
    with _timed(store) as conn:
        tenants = rd.fetch(conn, q.TENANTS_SQL, {})
        if tenant is not None and tenant not in {t["id"] for t in tenants}:
            raise InsightsQueryError("tenant", f"tenant {tenant!r} is not a tenant of the registry")
        if locked:
            tenants = [t for t in tenants if t["id"] == tenant]
        ids = sorted({str(r["workflow_id"]) for r in rd.fetch(conn, q.RUN_WORKFLOWS_SQL, span)})
        wf_rows = rd.fetch(conn, q.WORKFLOWS_SQL, {**scope, "ids": ids})
        active = [r["worker_id"] for r in rd.fetch(conn, q.WORKERS_SQL, scope)]
        growth = _growth(conn, scope, now)
    return tenants, wf_rows, active, growth


def _aggregate(store: Any, span: dict[str, Any], params: dict[str, Any]) -> dict[str, list]:
    """The group rows of :data:`q.SUMMARY_SQL` by kind. A run whose status has no class, or whose
    process is not among the summary's, raises ``InsightsSourceError('runs')``."""
    with _timed(store) as conn:
        groups = pt.split(rd.fetch(conn, q.SUMMARY_SQL, {**span, **params}))
        bad = pt.period_pair(groups["period"])
        unknown, orphans = (sum(r[k] for r in bad) for k in ("unknown", "orphans"))
        names = (rd.fetch(conn, q.UNKNOWN_STATUS_SQL, {
            **span, "st_known": sorted(FAILED_STATUSES | WAITING_STATUSES | DONE_STATUSES)})
            if unknown else [])
    if unknown:
        listed = ", ".join(repr(r["status"]) for r in names)
        raise InsightsSourceError(
            "runs", f"run status {listed} has no outcome class ({unknown} run(s))")
    if orphans:
        raise InsightsSourceError("runs", f"{orphans} run(s) belong to a process that is not known")
    return groups


def _growth(target: Any, scope: dict[str, Any], now: datetime) -> list[dict[str, Any]]:
    """Active digital workers and published processes, running total at the end of each of the
    last 12 months (R-7): workers by ``created_at``, processes by ``published_at``."""
    params = {**scope, "tz": TZ.key}
    labels = pt.month_labels(now)
    workers = {r["month"]: r["n"] for r in rd.fetch(target, q.WORKER_GROWTH_SQL, params)}
    flows = {r["month"]: r["n"] for r in rd.fetch(target, q.WORKFLOW_GROWTH_SQL, params)}
    return [{"month": m, "workers": w, "workflows": f} for m, w, f in
            zip(labels, pt.cumulative(workers, labels), pt.cumulative(flows, labels))]


__all__ = ["DONE_STATUSES", "FAILED_STATUSES", "HIGH_ERROR_MIN_RUNS", "HIGH_ERROR_RATE",
           "InsightsTimeoutError", "STATEMENT_TIMEOUT_MS", "TOP_N", "WAITING_STATUSES",
           "outcome_of", "outcome_params", "summary"]
