"""The platform summary of the "Tất cả phòng ban" view — tab "Tổng quan" of ``/insights`` (spec
platform-overview-dashboard §Design; R-3…R-8, R-11).

Harness component: **Observability** (how many digital workers and processes run, how often, how
they end, how long they take — across every department) behind **Governance** (admin only, decided
by the route). Read only: no LLM, no write. Reliability comes from ONE classification of a run
(:func:`outcome_of`, R-4) that every number counts, and ONE rule for the department of a process
(``insights_tickets_read.domains_of`` — the one the ticket dashboard uses); a run status that has
no class, or a process whose department cannot be told, is never silently folded into another
group (the first raises, the second is shown as "Chưa gắn phòng").

Periods (``insights_tickets_period``) are calendar days in Asia/Ho_Chi_Minh, today included; the
previous period has the same length just before. A run belongs to a period by its start. Only
``today`` is hourly. Statements: ``insights_platform_sql``; the pure arithmetic:
``insights_platform_parts``.
"""
from __future__ import annotations

from datetime import date, datetime, timedelta
from typing import Any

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

#: ``runs.status`` → outcome class (R-4; the vocabulary is ``migrations/_status_vocab.py`` "runs").
FAILED_STATUSES = frozenset({"failed", "partially_failed", "cancelled"})
WAITING_STATUSES = frozenset({"pending", "running", "awaiting_approval", "awaiting_login"})
DONE_STATUSES = frozenset({"succeeded", "degraded"})


def outcome_of(status: str, approvals: int) -> str:
    """The outcome class of ONE run (R-4) — the single source every number counts:
    ``failed`` (failed / partially_failed / cancelled), ``running`` (still going or parked for a
    person or a login), else it ran to its end: ``human`` with at least one ``approvals`` row,
    ``full_auto`` with none. A status that is none of these raises — never guessed."""
    if status in FAILED_STATUSES:
        return pt.FAILED
    if status in WAITING_STATUSES:
        return pt.RUNNING
    if status in DONE_STATUSES:
        return pt.HUMAN if approvals > 0 else pt.FULL_AUTO
    raise InsightsSourceError("runs", f"run status {status!r} has no outcome class")


def _run_of(row: dict[str, Any], wf_worker: dict[str, Any]) -> pt.Run:
    """A run row as a :class:`pt.Run`. Times (R-5) only for a run that ended: total =
    ``finished_at − started_at``, wait = the seconds on approvals (cut to the run, never above the
    total), machine = total − wait. A finish before the start has no usable time (the run is
    still counted by its outcome)."""
    outcome = outcome_of(str(row["status"]), int(row["approvals"]))
    start, end = row["started_at"], row["finished_at"]
    total = wait = machine = None
    if outcome != pt.RUNNING and end is not None and end >= start:
        total = (end - start).total_seconds()
        wait = min(float(row["wait_s"]), total)
        machine = total - wait
    wf = str(row["workflow_id"])
    return pt.Run(wf, str(row["tenant_id"]), row["worker_id"] or wf_worker.get(wf), outcome, start,
                  total, wait, machine)


def _ids(runs: list[pt.Run], among: set[str]) -> set[str]:
    return {r.workflow_id for r in runs} & among


def summary(store: Any, tenant: str | None, window: str | None, date_from: date | str | None,
            date_to: date | str | None, now: datetime) -> dict[str, Any]:
    """The ``GET /insights/platform/summary`` body. ``tenant`` = one slug of the registry or
    ``None`` (every tenant); an unknown slug ⇒ ``InsightsQueryError('tenant')``. ``date_from`` /
    ``date_to`` (both or neither) replace ``window``."""
    cur, prev = periods_for(window, date_from, date_to, now)
    tenant = (tenant or "").strip() or None
    tenants = rd.fetch(store, q.TENANTS_SQL, {})
    if tenant is not None and tenant not in {t["id"] for t in tenants}:
        raise InsightsQueryError("tenant", f"tenant {tenant!r} is not a tenant of the registry")
    scope = {"tenant": tenant}
    # a run starts at or before ``now``; the buckets (days / hours up to now) hold every run
    end = min(cur.end, now + timedelta(microseconds=1))
    raw = rd.fetch(store, q.RUNS_SQL, {**scope, "start": prev.start, "end": end})
    wf_rows = rd.fetch(store, q.WORKFLOWS_SQL,
                       {**scope, "ids": sorted({str(r["workflow_id"]) for r in raw})})
    wfs = {w["id"]: w for w in wf_rows}
    active = {r["worker_id"] for r in rd.fetch(store, q.WORKERS_SQL, scope)}

    known = departments()
    domains = rd.domains_of(store, wf_rows, "id", "sample_run_id")
    dept_of = {wf: (domains.get(wf, "") if domains.get(wf, "") in known else pt.UNASSIGNED)
               for wf in wfs}
    order = sorted(known, key=lambda d: (known[d].name, d)) + [pt.UNASSIGNED]

    wf_worker = {wf: w["worker_id"] for wf, w in wfs.items()}
    runs = [_run_of(r, wf_worker) for r in raw]
    current = [r for r in runs if r.started_at >= cur.start]
    previous = [r for r in runs if r.started_at < cur.start]
    published = [w for w in wf_rows if w["status"] == "published"
                 and (tenant is None or w["tenant_id"] == tenant)]
    published_ids = {w["id"] for w in published}
    buckets = cur.buckets(now)
    series = pt.series_blocks(pt.by_bucket(current, cur, buckets))
    now_c, was_c = pt.tally(current), pt.tally(previous)
    by_dept: dict[str, list[dict]] = {d: [] for d in order}
    for w in published:
        by_dept[dept_of[w["id"]]].append(w)
    dept_rows = pt.department_rows(known, order, current, dept_of, buckets, cur, by_dept, active)

    def ratio(part: str, name: str) -> dict[str, Any]:
        return {"current": pt.rate(now_c[part], len(current)),
                "previous": pt.rate(was_c[part], len(previous)), "series": series[name]}

    return {
        "period": cur.as_json(), "previous": prev.as_json(),
        "window": None if date_from is not None else (window or DEFAULT_WINDOW),
        "tenant": tenant, "tenants": tenants, "as_of": now.isoformat(), "hourly": cur.hourly,
        "buckets": buckets,
        "kpis": {
            "workers_active": {"current": len({r.worker_id for r in current} & active),
                               "previous": len({r.worker_id for r in previous} & active),
                               "total": len(active)},
            "workflows": {"published": len(published),
                          "ran": len(_ids(current, published_ids)),
                          "previous_ran": len(_ids(previous, published_ids))},
            "runs": {"current": len(current), "previous": len(previous),
                     "series": series["runs"]},
            "full_auto_rate": ratio(pt.FULL_AUTO, "full_auto_rate"),
            "error_rate": ratio(pt.FAILED, "error_rate"),
            "duration_p50_s": {"current": pt.p50_of(current, "total_s"),
                               "previous": pt.p50_of(previous, "total_s"),
                               "machine": pt.p50_of(current, "machine_s"),
                               "wait": pt.p50_of(current, "wait_s"),
                               "series": series["duration"]}},
        "outcomes": now_c, "runs_by_bucket": series["runs_by_bucket"],
        "timing_by_bucket": series["timing_by_bucket"], "departments": dept_rows,
        "top_workflows": pt.top_workflows(current, wfs, dept_of, TOP_N),
        "growth": _growth(store, scope, now),
        "heatmap": pt.heatmap(current),
        "attention": pt.attention(published, current, dept_rows, known,
                                  {wf: w["name"] for wf, w in wfs.items()},
                                  HIGH_ERROR_MIN_RUNS, HIGH_ERROR_RATE)}


def _growth(store: Any, scope: dict[str, Any], now: datetime) -> list[dict[str, Any]]:
    """Active digital workers and published processes, running total at the end of each of the
    last 12 months (R-7): workers by ``created_at``, processes by ``published_at``."""
    params = {**scope, "tz": TZ.key}
    labels = pt.month_labels(now)
    workers = {r["month"]: r["n"] for r in rd.fetch(store, q.WORKER_GROWTH_SQL, params)}
    flows = {r["month"]: r["n"] for r in rd.fetch(store, q.WORKFLOW_GROWTH_SQL, params)}
    return [{"month": m, "workers": w, "workflows": f} for m, w, f in
            zip(labels, pt.cumulative(workers, labels), pt.cumulative(flows, labels))]


__all__ = ["DONE_STATUSES", "FAILED_STATUSES", "HIGH_ERROR_MIN_RUNS", "HIGH_ERROR_RATE", "TOP_N",
           "WAITING_STATUSES", "outcome_of", "summary"]
