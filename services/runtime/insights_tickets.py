"""The rows behind the ticket dashboard of a department (spec insights-ticket-dashboard §Design 2).

Harness component: **Observability** (how many tickets came in, where they are, what was
reminded, what was approved without a person) behind **Governance** (only the department and
tenants the caller may see — :class:`Scope`, decided by the route). Reliability comes from ONE
row builder per source feeding the three outputs: a number of ``summary`` is ``len`` of the
rows :func:`select` keeps, ``items`` is those rows, the Excel sheets are those rows — there is
no second count statement (R-5).

Which workflow "receives" a ticket, which one "concludes" it and which one "reminds" it, and
the steps holding their data, are the department's ``insights`` block
(``domain_packs.schema.InsightsConfig``) — no process is named in this module (rules G0 / P1.2).

Periods (``insights_tickets_period``) are calendar days in Asia/Ho_Chi_Minh, today included; the
previous period has the same length just before. A ticket belongs to a period by its Jira
creation time when the department declares how to read it, else by the first time the system saw
it. Titles are read for the screen only and are never logged.
"""
from __future__ import annotations

import logging
from dataclasses import dataclass
from datetime import date, datetime
from typing import Any, Callable, Iterable

from . import insights_tickets_enrich as en
from . import insights_tickets_read as rd
from . import insights_tickets_sql as q
from .domain_packs.schema import InsightsConfig
from .insights_tickets_period import (
    DEFAULT_WINDOW,
    TZ,
    WINDOWS,
    InsightsQueryError,
    Period,
    check_window,
    periods,
    periods_for,
)

logger = logging.getLogger("agentos.runtime.insights_tickets")

#: Status groups, in the order of the bar; first matching rule wins (§Design 2).
STATUS_IDS = ("auto_done", "rerun_done", "manual_done", "system_error", "needs_review",
              "running", "unconcluded")
#: Why a ticket is "unconcluded" (§Design 9c); the other groups have no reason.
REASONS = rd.REASONS
METRICS = ("status", "project", "request_type", "reminder", "approval", *en.METRICS)
PERIODS = ("current", "previous")
ALL = "all"
UNCLASSIFIED = "__none__"
FAILED_SUFFIX = "|failed"
APPROVAL_KINDS = ("auto", "human")
TOP_TYPES = 5
SUCCEEDED = "succeeded"
FAILED = "failed"
#: The public shape of one row (``items``); other keys of a row are internal.
ITEM_KEYS = ("ticket_key", "title", "ticket_url", "project", "request_type", "state", "at",
             "run_id", "approval_id", "workflow_name", "step", "decided_by", "reason_code",
             "created_at", "monitor", "created_unknown", "reason", *en.ITEM_KEYS)

Link = Callable[[str], "str | None"]


class InsightsSourceError(RuntimeError):
    """Stored data the dashboard cannot read (never shown as 0). ``block`` = the summary block."""

    def __init__(self, block: str, message: str) -> None:
        super().__init__(message)
        self.block = block


# ── departments (the packs that declare ``insights``) ────────────────────────

@dataclass(frozen=True)
class Department:
    id: str
    name: str
    config: InsightsConfig | None

    @property
    def configured(self) -> bool:
        return self.config is not None


def _packs() -> list[Any]:
    """Every loaded department pack (seam patched in tests)."""
    from .domain_packs.registry import load_all_packs

    try:
        from services.api.config import get_domain_packs_dir
        external = get_domain_packs_dir() or None
    except Exception:  # noqa: BLE001 - config optional; built-ins still load (as loader.py)
        external = None
    return load_all_packs(external)


def departments() -> dict[str, Department]:
    """``{department id: Department}`` — the id is the pack slug (the domain)."""
    return {pack.slug: Department(pack.slug, str((pack.department or {}).get("name") or pack.name),
                                  pack.insights) for pack in _packs()}


@dataclass(frozen=True)
class Scope:
    """What the caller may see: one department, ``tenants=None`` = every tenant (admin)."""

    department: str
    tenants: tuple[str, ...] | None


# ── shared reads ─────────────────────────────────────────────────────────────

def _fetch(store: Any, sql: str, params: dict[str, Any]) -> list[dict[str, Any]]:
    return rd.fetch(store, sql, params)


def _tenants(scope: Scope) -> list[str] | None:
    return None if scope.tenants is None else list(scope.tenants)


def _iso(value: Any) -> str | None:
    return value.isoformat() if isinstance(value, datetime) else (str(value) if value else None)


def _text(value: Any) -> str | None:
    return (value.strip() or None) if isinstance(value, str) else None


def project_of(key: str | None) -> str | None:
    """The letters before the first ``-`` of a ticket key (``None`` without one)."""
    head, sep, _ = str(key or "").partition("-")
    return head if sep and head else None


def _in_department(store: Any, scope: Scope, rows: list[dict], wf_key: str, run_key: str
                   ) -> list[dict]:
    return rd.in_department(store, scope.department, rows, wf_key, run_key)


# ── tickets ──────────────────────────────────────────────────────────────────

def ticket_state(row: dict[str, Any]) -> str:
    """The status group of one ticket row (§Design 2 table; first match wins)."""
    from .auto_run_failure import KIND_NEEDS_REVIEW

    if row.get("open_kind") is not None:
        return "needs_review" if row["open_kind"] == KIND_NEEDS_REVIEW else "system_error"
    if row.get("running"):
        return "running"
    last = row.get("last_failure_status")
    if last == "resolved_manual":
        return "manual_done"
    if row.get("concluded") and last == "resolved_rerun":
        return "rerun_done"
    if row.get("concluded") and last is None:
        return "auto_done"
    return "unconcluded"


def ticket_rows(store: Any, dept: Department, scope: Scope, period: Period, link: Link
                ) -> list[dict[str, Any]]:
    """One row per ticket of ``period`` (newest first): dated by its Jira creation time when the
    intake role declares how to read it, else by the first time the system saw it."""
    from .auto_run_failure import TICKET_MONITOR_SOURCE

    intake = dept.config.intake if dept.config else None
    if intake is None:
        raise InsightsQueryError("metric", "the intake role is not configured for this department")
    conclude = dept.config.conclude
    params = {"intake": intake.workflow, "conclude": conclude.workflow if conclude else "",
              "tenants": _tenants(scope), "start": period.start, "end": period.end,
              "terminal": rd.terminal(), "type_field": intake.type_field,
              "read_skill": intake.read_skill, "key_param": TICKET_MONITOR_SOURCE.key_param,
              "created_field": intake.created_field, "monitor_field": intake.monitor_field,
              **q.path_params("title", (intake.ticket_step, intake.title_field)),
              **q.path_params("type", intake.type_path),
              **q.path_params("hold", conclude.hold_path if conclude else None)}
    raw = _in_department(store, scope, rd.ticket_reads(store, params),
                         "intake_workflow_id", "intake_run_id")
    return [_ticket_item(r, link) for r in raw]


def _ticket_item(r: dict[str, Any], link: Link) -> dict[str, Any]:
    key, failing = str(r["item_key"]), r.get("open_kind") is not None
    state = ticket_state(r)
    created = r.get("created_at")
    return {"ticket_key": key, "title": _text(r.get("title")), "ticket_url": link(key),
            "project": project_of(key), "request_type": _text(r.get("request_type")),
            "state": state, "at": _iso(r["received_at"]),
            "run_id": r.get("open_run_id") if failing else r.get("intake_run_id"),
            "approval_id": None,
            "workflow_name": r.get("open_workflow_name") if failing else r.get(
                "intake_workflow_name"),
            "step": r.get("open_step") if failing else None, "decided_by": None,
            "reason_code": r.get("open_code") if failing else None, "tenant_id": r["tenant_id"],
            "created_at": _iso(created.astimezone(TZ)) if isinstance(created, datetime) else None,
            "monitor": _text(r.get("monitor")), "created_unknown": bool(r.get("created_unknown")),
            "reason": rd.unconcluded_reason(r) if state == "unconcluded" else None}


# ── reminders ────────────────────────────────────────────────────────────────

@dataclass(frozen=True)
class Reminders:
    rows: list[dict[str, Any]]
    scanned: frozenset[str]          # buckets with a scan run that ran to its end (COMPLETED)
    last_run_at: str | None          # the latest of those runs


def _records(frame: Any, run_id: str) -> list[Any]:
    """A stored frame: a plain list, or ``{"columns", "records": [...]}``; none ⇒ empty."""
    if frame is None:
        return []
    if isinstance(frame, list):
        return frame
    if isinstance(frame, dict) and isinstance(frame.get("records"), list):
        return frame["records"]
    raise InsightsSourceError("reminders", f"scan run {run_id}: the scanned frame is unreadable")


def _writes(run: dict[str, Any], key_field: str) -> list[tuple[str, dict]]:
    """``(status, scanned record)`` of every entry of the write step's ``report``; an index
    with no record (or a record without a key) is broken data and raises — never dropped."""
    report = run.get("report")
    if report is None:
        return []
    run_id = str(run["run_id"])
    if not isinstance(report, list):
        raise InsightsSourceError("reminders", f"scan run {run_id}: the write report is not a list")
    records = _records(run.get("items"), run_id)
    out = []
    for entry in report:
        idx = entry.get("index") if isinstance(entry, dict) else None
        if not isinstance(idx, int) or isinstance(idx, bool):
            raise InsightsSourceError("reminders",
                                      f"scan run {run_id}: a report entry has no index")
        record = records[idx] if 0 <= idx < len(records) else None
        if not isinstance(record, dict) or not _text(record.get(key_field)):
            logger.error("insights reminder: run=%s report index=%s matches no scanned ticket",
                         run_id, idx)
            raise InsightsSourceError(
                "reminders", f"scan run {run_id}: report index {idx} matches no scanned ticket")
        out.append((str(entry.get("status") or ""), record))
    return out


def reminder_rows(store: Any, dept: Department, scope: Scope, period: Period, link: Link
                  ) -> Reminders:
    """A succeeded row per (bucket, tenant, ticket) — the first write of it — and a row per
    failed write, of every finished scan run (a failed / cancelled run's writes still happened);
    ``scanned`` tells "no scan ran" (``None`` on the chart) from "0" and counts only a run that
    ran to its end (``q.COMPLETED``) — a failed scan proves nothing about the silent tickets."""
    cfg = dept.config.reminder if dept.config else None
    if cfg is None:
        raise InsightsQueryError("metric", "the reminder role is not configured here")
    params = {"wf": cfg.workflow, "start": period.start, "end": period.end,
              "terminal": rd.terminal(), "tenants": _tenants(scope),
              **q.path_params("items", cfg.items_path),
              **q.path_params("report", (cfg.write_step, "report"))}
    runs = _in_department(store, scope, _fetch(store, q.REMINDER_RUNS_SQL, params),
                          "workflow_id", "run_id")
    rows: list[dict[str, Any]] = []
    seen: set[tuple[str, str, str]] = set()
    for run in runs:
        bucket = period.bucket_of(run["started_at"])
        for status, record in _writes(run, cfg.key_field):
            key = str(_text(record.get(cfg.key_field)))
            ok = status == SUCCEEDED
            if ok:
                if (bucket, run["tenant_id"], key) in seen:
                    continue
                seen.add((bucket, run["tenant_id"], key))
            rows.append({"ticket_key": key, "title": _text(record.get(cfg.title_field)),
                         "ticket_url": link(key), "project": project_of(key),
                         "request_type": None, "state": SUCCEEDED if ok else FAILED,
                         "at": _iso(run["started_at"]), "run_id": run["run_id"],
                         "approval_id": None, "workflow_name": run.get("workflow_name"),
                         "step": cfg.write_step, "decided_by": None,
                         "reason_code": None if ok or status == FAILED else status,
                         "tenant_id": run["tenant_id"], "bucket": bucket})
    rows.sort(key=lambda r: (r["at"], r["ticket_key"]), reverse=True)
    done = [run for run in runs if run.get("status") in q.COMPLETED]
    last = max((run["started_at"] for run in done), default=None)
    return Reminders(rows, frozenset(period.bucket_of(r["started_at"]) for r in done), _iso(last))


# ── approvals ────────────────────────────────────────────────────────────────

def approval_rows(store: Any, dept: Department, scope: Scope, period: Period, link: Link
                  ) -> list[dict[str, Any]]:
    """Approvals of the department decided (approved / rejected) in ``period``, newest first;
    ``kind`` = auto (approved by the auto-approval rules) or human; ticket through lineage."""
    from .approval_auto_rules import AUTO_DECIDER

    params = {"start": period.start, "end": period.end, "tenants": _tenants(scope),
              "department": scope.department}
    raw = _in_department(store, scope, _fetch(store, q.APPROVALS_SQL, params),
                         "workflow_id", "run_id")
    run_ids = sorted({str(r["run_id"]) for r in raw})
    lineage = {r["run_id"]: (r["tenant_id"], r["item_key"])
               for r in (_fetch(store, q.LINEAGE_SQL, {"run_ids": run_ids}) if run_ids else [])}
    titles = rd.titles(store, dept.config.intake if dept.config else None, lineage.values())
    out = []
    for r in raw:
        ticket = lineage.get(str(r["run_id"]))
        key = ticket[1] if ticket else None
        auto = r["status"] == "approved" and r.get("decided_by") == AUTO_DECIDER
        out.append({"ticket_key": key, "title": titles.get(ticket) if ticket else None,
                    "ticket_url": link(key) if key else None, "project": project_of(key),
                    "request_type": None, "state": r["status"], "at": _iso(r["decided_at"]),
                    "run_id": r["run_id"], "approval_id": r["approval_id"],
                    "workflow_name": r.get("workflow_name"), "step": r.get("step_id"),
                    "decided_by": r.get("decided_by"), "reason_code": None,
                    "tenant_id": r["tenant_id"], "kind": "auto" if auto else "human"})
    return out


# ── the ONE filter (summary counts, items, export) ───────────────────────────

def check_value(metric: str, value: str | None, buckets: Iterable[str] = ()) -> str:
    """``value`` validated for ``metric`` (``buckets`` = the period's reminder points)."""
    if metric not in METRICS:
        raise InsightsQueryError("metric", f"metric must be one of {list(METRICS)}")
    v = (value or "").strip()
    ok = {"status": lambda: v == ALL or v in STATUS_IDS,
          "project": lambda: bool(v), "request_type": lambda: bool(v),
          "reminder": lambda: v.removesuffix(FAILED_SUFFIX) in set(buckets),
          "approval": lambda: v == ALL or v in APPROVAL_KINDS,
          **{m: (lambda m=m: en.valid(m, v)) for m in en.METRICS}}[metric]()
    if not ok:
        raise InsightsQueryError("value", f"value {v!r} is not a {metric} of this period")
    return v


def select(rows: list[dict[str, Any]], metric: str, value: str) -> list[dict[str, Any]]:
    """The rows of one cell. Every number of the summary is ``len`` of this."""
    if metric == "status":
        return rows if value == ALL else [r for r in rows if r["state"] == value]
    if metric == "project":
        return [r for r in rows if r["project"] == value]
    if metric == "request_type":
        want = None if value == UNCLASSIFIED else value
        return [r for r in rows if r["request_type"] == want]
    if metric == "reminder":
        failed = value.endswith(FAILED_SUFFIX)
        bucket, state = value.removesuffix(FAILED_SUFFIX), FAILED if failed else SUCCEEDED
        return [r for r in rows if r["bucket"] == bucket and r["state"] == state]
    if metric == "approval":
        return rows if value == ALL else [r for r in rows if r["kind"] == value]
    if metric in en.METRICS:
        return en.select(rows, metric, value)
    raise InsightsQueryError("metric", f"metric must be one of {list(METRICS)}")


def public(row: dict[str, Any]) -> dict[str, Any]:
    return {k: row.get(k) for k in ITEM_KEYS}


def items(store: Any, dept: Department, scope: Scope, window: str | None, metric: str,
          value: str | None, period: str, now: datetime, link: Link, *,
          date_from: date | str | None = None, date_to: date | str | None = None
          ) -> list[dict[str, Any]]:
    """Every row of one cell (the drawer and the one-list export) — validated before any read.
    ``date_from`` / ``date_to`` (both or neither) pick a free range instead of ``window``."""
    if period not in PERIODS:
        raise InsightsQueryError("period", f"period must be one of {list(PERIODS)}")
    p = periods_for(window, date_from, date_to, now)[PERIODS.index(period)]
    value = check_value(metric, value, p.buckets(now) if metric == "reminder" else ())
    cfg = dept.config
    if metric == "approval":
        return select(approval_rows(store, dept, scope, p, link), metric, value)
    if metric == "reminder":
        return select(reminder_rows(store, dept, scope, p, link).rows, metric, value)
    if (metric == "status" and not (cfg and cfg.conclude)) or (
            metric == "request_type" and not (cfg and cfg.intake and cfg.intake.type_path)
    ) or en.missing(metric, cfg):
        raise InsightsQueryError("metric", f"{metric} is not configured for this department")
    rows = ticket_rows(store, dept, scope, p, link)
    if metric in en.NEEDS_READ:      # the cell is decided by what Jira / the ledger say now
        return select(en.enrich_rows(store, dept, rows, now), metric, value)
    return en.enrich_rows(store, dept, select(rows, metric, value), now)


# ── the whole screen: one snapshot → summary + export ────────────────────────

@dataclass(frozen=True)
class Snapshot:
    """Every row the screen of one department / window reads, built once."""

    dept: Department
    window: str | None                          # None = a free from / to range
    now: datetime
    current: Period
    previous: Period
    tickets: dict[str, list[dict]] | None      # period → rows; None = intake not configured
    reminders: Reminders | None                # current period; None = not configured
    approvals: dict[str, list[dict]]           # period → rows
    type_names: tuple[str, ...] = ()           # the department's workflow names


def snapshot(store: Any, dept: Department, scope: Scope, window: str | None, now: datetime,
             link: Link, *, date_from: date | str | None = None,
             date_to: date | str | None = None) -> Snapshot:
    cur, prev = periods_for(window, date_from, date_to, now)
    cfg, both = dept.config, {"current": cur, "previous": prev}
    tickets = ({n: ticket_rows(store, dept, scope, p, link) for n, p in both.items()}
               if cfg and cfg.intake else None)
    if tickets is not None:    # ONE Jira read and ONE timing read for both periods
        tickets = en.enrich(store, dept, tickets, now)
    names = (tuple(r["name"] for r in _fetch(store, q.WORKFLOW_NAMES_SQL,
                                             {"department": dept.id}))
             if tickets is not None and cfg.intake.type_path else ())
    return Snapshot(dept, window, now, cur, prev, tickets,
                    reminder_rows(store, dept, scope, cur, link) if cfg and cfg.reminder else None,
                    {n: approval_rows(store, dept, scope, p, link) for n, p in both.items()}, names)


def _type_name(names: Iterable[str], code: str) -> str | None:
    return next((n for n in names if code.casefold() in n.casefold()), None)


def summary_of(s: Snapshot) -> dict[str, Any]:
    """The ``/insights/tickets/summary`` body; every count is ``len(select(...))``."""
    cfg, t, a = s.dept.config, s.tickets, s.approvals
    body: dict[str, Any] = {
        "department": s.dept.id, "window": s.window, "as_of": _iso(s.now),
        "period": s.current.as_json(), "previous": s.previous.as_json(), "status": None,
        "projects": None, "request_types": None, "reminders": None, "monitors": None,
        "jira_status": None, "timing": None}
    if t is not None and cfg.conclude:
        body["status"] = {"total": len(select(t["current"], "status", ALL)),
                          "groups": [{"id": g, "count": len(select(t["current"], "status", g))}
                                     for g in STATUS_IDS],
                          "reasons": en.reasons(t["current"])}
    if t is not None:
        body.update(en.blocks(t["current"], cfg))
        keys = {r["project"] for rows in t.values() for r in rows if r["project"]}
        body["projects"] = sorted(
            ({"key": k, "count": len(select(t["current"], "project", k)),
              "previous": len(select(t["previous"], "project", k))} for k in keys),
            key=lambda e: (-e["count"], e["key"]))
    if t is not None and cfg.intake.type_path:
        codes = {r["request_type"] for r in t["current"] if r["request_type"]}
        top = sorted(codes, key=lambda c: (-len(select(t["current"], "request_type", c)), c))
        unclassified = len(select(t["current"], "request_type", UNCLASSIFIED))
        body["request_types"] = {
            "top": [{"code": c, "name": _type_name(s.type_names, c),
                     "count": len(select(t["current"], "request_type", c)),
                     "previous": len(select(t["previous"], "request_type", c))}
                    for c in top[:TOP_TYPES]],
            "classified": len(t["current"]) - unclassified, "unclassified": unclassified}
    if s.reminders is not None:
        rows = s.reminders.rows
        # a bucket shows a number when a scan ran to its end there, or when writes happened
        # there (even by a scan that later failed); neither ⇒ null ("no scan"), never 0
        shown = s.reminders.scanned | {r["bucket"] for r in rows}
        body["reminders"] = {
            "granularity": "hour" if s.current.hourly else "day",
            "last_run_at": s.reminders.last_run_at,
            "points": [{"at": b, "tickets": len(select(rows, "reminder", b)) if b in shown
                        else None, "failed": len(select(rows, "reminder", b + FAILED_SUFFIX))}
                       for b in s.current.buckets(s.now)]}
    body["approvals"] = {**{k: len(select(a["current"], "approval", k)) for k in APPROVAL_KINDS},
                         "previous": {k: len(select(a["previous"], "approval", k))
                                      for k in APPROVAL_KINDS}}
    return body


__all__ = [
    "DEFAULT_WINDOW", "Department", "InsightsQueryError", "InsightsSourceError", "Period",
    "REASONS", "Reminders", "Scope", "Snapshot", "TZ", "WINDOWS", "approval_rows", "check_value",
    "check_window", "departments", "items", "periods", "periods_for", "public", "reminder_rows",
    "select", "snapshot", "summary_of", "ticket_rows", "ticket_state",
]
