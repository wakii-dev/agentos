"""The numbers of ``GET /insights/overview`` (spec portal-topbar-dashboard-overview R-4, R-5).

Harness component: **Observability** (the dashboard measures what waits for a person and what
failed) behind **Governance** (a number is the length of a list THIS viewer may open — never a
second read path). Each figure goes through the rule of the list it links to:

* approvals          ``routes_approvals._visible_rows`` (the /approvals pipeline)
* needs-review/system ``routes_approval_failed_runs._failure_rows`` + ``failed_run_visible``,
                     counted by ``kind`` (the "Cần xử lý" tab)
* runs               ``Store.list_runs`` totals (the /runs list) + the GROUP BYs of
                     ``runtime._runs_overview`` over the same scope/filter fragments
* my tasks           ``routes_tasks.pending_task_rows`` (the "Việc chờ tôi" page), ``None``
                     without ``tasks.manage`` so the screen hides the cell

Only counts, names and codes leave — never the content of an approval. Generic for every
workflow (rules G0 / P1.2).
"""
from __future__ import annotations

from collections import Counter
from datetime import datetime, timedelta, timezone
from typing import Any, Callable
from zoneinfo import ZoneInfo

from .auth import Principal, tenant_of

#: Windows the screen offers (the 7/30/90 picker); anything else is a 422.
WINDOW_DAYS = (7, 30, 90)
DEFAULT_WINDOW_DAYS = 30
#: "Waiting for more than 24 hours" (OQ-1): a fixed threshold, not the approval's own expiry.
PENDING_OVERDUE_HOURS = 24
#: ``runs.status`` sets — the SAME ones the Ca làm tabs ask for (``pages/Runs.tsx``: "Lỗi" =
#: ``["failed"]``, "Đang chờ" = ``WAITING_RUN_STATUSES`` = pending + the parked statuses).
RUN_SUCCEEDED = ("succeeded",)
RUN_FAILED = ("failed",)
TOP_N = 5
TASKS_PERMISSION = "tasks.manage"
_DECIDED_FOR_TIME = ("approved", "rejected")


def run_waiting_statuses() -> tuple[str, ...]:
    from ..runtime.migrations._status_vocab import RUN_PARKED_STATUSES

    return ("pending", *RUN_PARKED_STATUSES)


# ── seams (patched in tests, like ``_approval_scope._allowed``) ──────────────

def _allowed(p: Any, permission: str) -> bool:
    from .authz_evaluator import authorize

    return authorize(p, permission).allow


def _tenant_tz(p: Principal) -> str:
    from . import config as cfg

    return cfg.tenant_timezone(tenant_of(p)) if not p.is_admin else "Asia/Ho_Chi_Minh"


def _instant(value: Any) -> datetime | None:
    from ._approval_filters import instant_of

    return instant_of(value)


# ── approvals ────────────────────────────────────────────────────────────────

def _attention_approvals(store: Any, p: Principal, now: datetime) -> tuple[int, int]:
    from .routes_approvals import _visible_rows

    pending = _visible_rows(store, p, "pending")
    cutoff = now - timedelta(hours=PENDING_OVERDUE_HOURS)
    old = [r for r in pending
           if (at := _instant(r.get("created_at"))) is not None and at < cutoff]
    return len(pending), len(old)


def window_start_day(since: datetime, tz: str) -> datetime:
    """Local midnight (``tz``) of the day holding ``since`` — the SAME bound the decided tabs
    apply when the link carries ``?from=<that day>`` (``created_from``), so the count is the list."""
    local = since.astimezone(ZoneInfo(tz))
    return local.replace(hour=0, minute=0, second=0, microsecond=0)


def _decided_approvals(store: Any, p: Principal, start: datetime) -> dict[str, Any]:
    """Decided approvals CREATED from ``start`` on (the list's ``created_from`` filter)."""
    from .routes_approvals import _visible_rows

    counts: Counter[str] = Counter()
    durations: list[float] = []
    for row in _visible_rows(store, p, None):
        status = str(row.get("status") or "")
        if status not in ("approved", "rejected", "cancelled"):
            continue
        created = _instant(row.get("created_at"))
        if created is None or created < start:
            continue
        counts[status] += 1
        decided = _instant(row.get("decided_at"))
        if status in _DECIDED_FOR_TIME and decided is not None:
            durations.append(max(0.0, (decided - created).total_seconds()))
    avg = round(sum(durations) / len(durations)) if durations else None
    return {"approved": counts["approved"], "rejected": counts["rejected"],
            "cancelled": counts["cancelled"], "avg_decide_seconds": avg}


# ── failed auto runs ("Cần xử lý") ───────────────────────────────────────────

def visible_failed_runs(store: Any, p: Principal) -> list[dict[str, Any]]:
    """The open rows ``GET /approvals/failed-runs`` returns for ``p`` (same filter, same call)."""
    from ._approval_scope import failed_run_visible, member_domains, view_domains
    from .routes_approval_failed_runs import _failure_rows

    domains, members = view_domains(p), member_domains(p)
    return [r for r in _failure_rows(store, p, "f.status = 'open'", ())
            if failed_run_visible(p, r, domains=domains, members=members)]


def _failure_figures(rows: list[dict[str, Any]]) -> tuple[int, int, list[dict[str, Any]]]:
    review = sum(1 for r in rows if (r.get("kind") or "system") == "needs_review")
    system = sum(1 for r in rows if (r.get("kind") or "system") != "needs_review")
    reasons = Counter(str(r["summary_code"]) for r in rows if r.get("summary_code"))
    top = sorted(reasons.items(), key=lambda kv: (-kv[1], kv[0]))[:TOP_N]
    return review, system, [{"code": c, "count": n} for c, n in top]


# ── runs ─────────────────────────────────────────────────────────────────────

def _runs_figures(store: Any, p: Principal, since: datetime, days: int, now: datetime
                  ) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    from ..runtime import _runs_overview as agg

    scope = {"tenant_id": None if p.is_admin else tenant_of(p),
             "initiator": None if p.is_admin else p.username}

    def total(statuses: tuple[str, ...]) -> int:  # the /runs list's own ``total``
        return store.list_runs(page=1, page_size=1, since=since, statuses=list(statuses),
                               **scope)[1]

    ok, bad = total(RUN_SUCCEEDED), total(RUN_FAILED)
    waiting = total(run_waiting_statuses())
    tz = _tenant_tz(p)
    per_day = agg.daily_counts(store, since=since, statuses=[*RUN_SUCCEEDED, *RUN_FAILED],
                               tz=tz, **scope)
    today = now.astimezone(ZoneInfo(tz)).date()
    daily = []  # every local day from the one holding `since` to today ⇒ the days add up to the totals
    for back in range(days, -1, -1):
        day = (today - timedelta(days=back)).isoformat()
        daily.append({"day": day, "succeeded": sum(per_day.get((day, s), 0) for s in RUN_SUCCEEDED),
                      "failed": sum(per_day.get((day, s), 0) for s in RUN_FAILED)})
    finished = ok + bad
    runs = {"succeeded": ok, "failed": bad, "waiting": waiting,
            "success_rate": round(ok / finished, 4) if finished else None, "daily": daily}
    top = agg.top_workflows(store, since=since, statuses=list(RUN_FAILED), limit=TOP_N, **scope)
    return runs, top


# ── my tasks ─────────────────────────────────────────────────────────────────

def _my_tasks(store: Any, p: Principal) -> int | None:
    if not _allowed(p, TASKS_PERMISSION):
        return None
    from .routes_tasks import pending_task_rows

    return len(pending_task_rows(store, tenant_of(p)))


# ── the answer ───────────────────────────────────────────────────────────────

def build_overview(store: Any, p: Principal, days: int, *,
                   now: Callable[[], datetime] | None = None) -> dict[str, Any]:
    """The whole ``/insights/overview`` body for ``p`` over the trailing ``days``."""
    at = (now or (lambda: datetime.now(timezone.utc)))()
    since = at - timedelta(days=days)
    pending, overdue = _attention_approvals(store, p, at)
    review, system, reasons = _failure_figures(visible_failed_runs(store, p))
    runs, top_workflows = _runs_figures(store, p, since, days, at)
    return {
        "window_days": days,
        "attention": {"approvals_pending": pending, "approvals_pending_over_24h": overdue,
                      "needs_review": review, "system_errors": system,
                      "my_tasks": _my_tasks(store, p)},
        "runs": runs,
        "approvals": _decided_approvals(store, p, window_start_day(since, _tenant_tz(p))),
        "window_start": window_start_day(since, _tenant_tz(p)).date().isoformat(),
        "top_failing_workflows": top_workflows,
        "top_failure_reasons": reasons,
    }
