"""The ticket dashboard of a department — tab "Tổng quan" of ``/insights`` (spec
insights-ticket-dashboard §Design 1b, 4, 5; R-4, R-5, R-7…R-9, R-12).

Harness component: **Observability** read side, under **Governance**. Paths carry NO ``/api``
prefix (the ingress strips it):

* ``GET /insights/departments``    the departments the caller may open + ``can_pick``
* ``GET /insights/tickets/summary`` every number of the screen
* ``GET /insights/tickets/items``   the rows behind ONE number (paged, cursor)
* ``GET /insights/tickets/export``  ``xlsx``: the numbers of the screen (no ``metric``) or the
  rows of ONE list

Who: ``insights.view_domain`` (lead roles + platform admin, ``permissions.py``), a HUMAN (a
service principal is 403). Which department: admin = every department whose pack declares
``insights`` (any tenant); anyone else = the departments they LEAD in
``authz_evaluator.principal_pairs`` (the one scope, never a role table here), their own tenant
only. Another department ⇒ 403. The numbers, the rows and the file come from the ONE row builder
``runtime.insights_tickets`` (R-5). ``from`` / ``to`` (``YYYY-MM-DD``, both or neither) pick a free
range of days and replace ``window``. An unknown query parameter or value is a 422 naming the
field. The sync DB work runs off the event loop (``asyncio.to_thread``, #2711).
"""
from __future__ import annotations

import asyncio
import logging
import time
from datetime import datetime, timezone
from typing import Any, Callable

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from fastapi.responses import Response
from prometheus_client import Counter, Histogram

from ..runtime import insights_export as ix
from ..runtime import insights_tickets as it
from .auth import Principal, require_permission, tenant_of
from .errors import AppException, permission_denied

logger = logging.getLogger("agentos.api.routes_insights_tickets")

router = APIRouter(tags=["insights"])

PERMISSION = "insights.view_domain"
#: The rank (``legacy_role_map`` skill_type) that opens a department's dashboard.
LEAD_RANK = "lead"
PAGE_DEFAULT, PAGE_MAX = 50, 200

SECONDS = Histogram("agentos_insights_tickets_seconds",
                    "Latency of the ticket dashboard endpoints", ["endpoint"])
TOTAL = Counter("agentos_insights_tickets_total",
                "Ticket dashboard requests by endpoint and outcome", ["endpoint", "outcome"])

_COMMON = frozenset({"department", "window", "from", "to"})
_PARAMS = {"departments": frozenset(), "summary": _COMMON,
           "items": _COMMON | {"metric", "value", "period", "cursor", "limit"},
           "export": _COMMON | {"metric", "value", "period"}}


# ── seams (patched in tests) ─────────────────────────────────────────────────

def _get_store():
    from .app import get_store

    return get_store()


def _pairs(p: Any) -> set[tuple[str, str]]:
    from .authz_evaluator import principal_pairs

    return principal_pairs(p)


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _link(item_key: str) -> str | None:
    """The Jira link of a ticket — the SAME helper as the failed-run rows."""
    from .routes_approval_failed_runs import _ticket_url

    return _ticket_url(item_key)


# ── who sees which department ────────────────────────────────────────────────

def require_viewer(p: Principal = Depends(require_permission(PERMISSION))) -> Principal:
    """A HUMAN holding ``insights.view_domain`` (a service principal is refused)."""
    if p.is_service:
        raise permission_denied(PERMISSION)
    return p


def viewable(p: Principal) -> dict[str, it.Department]:
    """``{id: Department}`` the caller may open: admin = every configured department; a lead =
    every department they lead (``configured=False`` when its pack declares nothing)."""
    known = it.departments()
    if p.is_admin:
        return {d: dep for d, dep in known.items() if dep.configured}
    leads = {str(dom or "").strip().lower() for dom, rank in _pairs(p) if rank == LEAD_RANK}
    return {d: known.get(d) or it.Department(d, d, None) for d in sorted(leads) if d}


def resolve(p: Principal, department: str | None) -> tuple[it.Department, it.Scope]:
    """The department asked for (optional when the caller sees exactly one) and the scope."""
    seen = viewable(p)
    want = (department or "").strip().lower()
    if not want:
        if not seen:
            raise permission_denied(PERMISSION)
        if len(seen) > 1:
            raise HTTPException(422, {"error": "DEPARTMENT_REQUIRED", "field": "department",
                                      "message": "department is required",
                                      "departments": sorted(seen)})
        dept = next(iter(seen.values()))
    else:
        dept = seen.get(want) or (it.departments().get(want) if p.is_admin else None)
        if dept is None:
            raise permission_denied(PERMISSION)
    return dept, it.Scope(dept.id, None if p.is_admin else (tenant_of(p),))


def _check_params(request: Request, endpoint: str) -> None:
    unknown = sorted(set(request.query_params) - _PARAMS[endpoint])
    if unknown:
        raise it.InsightsQueryError(unknown[0], f"unknown query parameter {unknown[0]!r}")


def _span(window: str, date_from: str | None, date_to: str | None
          ) -> tuple[str | None, str | None, str | None]:
    """``(window, from, to)`` for the builders. A ``from`` / ``to`` pair replaces ``window`` (which
    is then not looked at); one of the two alone, a bad date, or ``from`` after ``to`` ⇒ 422
    naming the field — checked here, before any read."""
    if date_from is None and date_to is None:
        return it.check_window(window), None, None
    it.periods_for(None, date_from, date_to, _now())
    return None, date_from, date_to


def _offset(cursor: str | None) -> int:
    if not cursor:
        return 0
    if not cursor.isdigit():
        raise it.InsightsQueryError("cursor", "cursor is not one this endpoint returned")
    return int(cursor)


async def _run(endpoint: str, work: Callable[[], Any]) -> Any:
    """``work`` off the loop, timed and counted; dashboard errors become their HTTP answer."""
    started = time.perf_counter()
    try:
        out = await asyncio.to_thread(work)
    except it.InsightsQueryError as exc:
        TOTAL.labels(endpoint, "invalid").inc()
        raise HTTPException(422, {"error": "INVALID_QUERY", "field": exc.field,
                                  "message": str(exc)}) from exc
    except ix.ExportTooLarge as exc:
        TOTAL.labels(endpoint, "too_large").inc()
        raise HTTPException(422, {
            "error": "INSIGHTS_EXPORT_TOO_LARGE", "sheet": exc.sheet, "rows": exc.rows,
            "max_rows": ix.MAX_ROWS,
            "detail": (f"Sheet {exc.sheet} có {exc.rows} dòng, vượt giới hạn {ix.MAX_ROWS} dòng. "
                       "Hãy chọn kỳ ngắn hơn rồi xuất lại.")}) from exc
    except it.InsightsSourceError as exc:
        TOTAL.labels(endpoint, "source_error").inc()
        logger.error("insights tickets %s: %s source unreadable: %s", endpoint, exc.block, exc)
        raise HTTPException(500, {"error": "INSIGHTS_SOURCE_BROKEN", "block": exc.block,
                                  "message": str(exc)}) from exc
    except (HTTPException, AppException):
        TOTAL.labels(endpoint, "rejected").inc()
        raise
    except Exception:
        TOTAL.labels(endpoint, "error").inc()
        logger.exception("insights tickets %s failed", endpoint)
        raise
    finally:
        SECONDS.labels(endpoint).observe(time.perf_counter() - started)
    TOTAL.labels(endpoint, "ok").inc()
    return out


# ── routes ───────────────────────────────────────────────────────────────────

@router.get("/insights/departments")
async def insights_departments(request: Request,
                               p: Principal = Depends(require_viewer)) -> dict:
    def work() -> dict:
        _check_params(request, "departments")
        depts = sorted(viewable(p).values(), key=lambda d: (d.name, d.id))
        # the department picker (R-12): an admin always has it, a lead only with > 1 department
        return {"can_pick": bool(p.is_admin) or len(depts) > 1,
                "can_all": bool(p.is_admin),   # "Tất cả phòng ban" (platform summary) — admin only
                "items": [{"id": d.id, "name": d.name, "configured": d.configured}
                          for d in depts]}

    return await _run("departments", work)


@router.get("/insights/tickets/summary")
async def tickets_summary(request: Request, department: str | None = None,
                          window: str = it.DEFAULT_WINDOW,
                          date_from: str | None = Query(None, alias="from"),
                          date_to: str | None = Query(None, alias="to"),
                          p: Principal = Depends(require_viewer)) -> dict:
    def work() -> dict:
        _check_params(request, "summary")
        win, first, last = _span(window, date_from, date_to)
        dept, scope = resolve(p, department)
        return it.summary_of(it.snapshot(_get_store(), dept, scope, win, _now(), _link,
                                         date_from=first, date_to=last))

    return await _run("summary", work)


@router.get("/insights/tickets/items")
async def tickets_items(request: Request, department: str | None = None,
                        window: str = it.DEFAULT_WINDOW, metric: str | None = None,
                        value: str | None = None, period: str = "current",
                        cursor: str | None = None, limit: int = PAGE_DEFAULT,
                        date_from: str | None = Query(None, alias="from"),
                        date_to: str | None = Query(None, alias="to"),
                        p: Principal = Depends(require_viewer)) -> dict:
    def work() -> dict:
        _check_params(request, "items")
        win, first, last = _span(window, date_from, date_to)
        if not 1 <= limit <= PAGE_MAX:
            raise it.InsightsQueryError("limit", f"limit must be 1–{PAGE_MAX}")
        offset = _offset(cursor)
        dept, scope = resolve(p, department)
        rows = it.items(_get_store(), dept, scope, win, metric or "", value, period, _now(),
                        _link, date_from=first, date_to=last)
        end = offset + limit
        return {"total": len(rows), "next_cursor": str(end) if end < len(rows) else None,
                "items": [it.public(r) for r in rows[offset:end]]}

    return await _run("items", work)


@router.get("/insights/tickets/export")
async def tickets_export(request: Request, department: str | None = None,
                         window: str = it.DEFAULT_WINDOW, metric: str | None = None,
                         value: str | None = None, period: str | None = None,
                         date_from: str | None = Query(None, alias="from"),
                         date_to: str | None = Query(None, alias="to"),
                         p: Principal = Depends(require_viewer)) -> Response:
    """The whole screen (no ``metric``: the numbers, one sheet) or ONE list (every row), as
    ``xlsx``; a list over the cap ⇒ 422 ``INSIGHTS_EXPORT_TOO_LARGE`` with the row count (never
    a cut file). The file name carries the exported period's first and last day."""
    def work() -> tuple[bytes, str]:
        _check_params(request, "export")
        win, first, last = _span(window, date_from, date_to)
        if metric is None and (value is not None or period is not None):
            raise it.InsightsQueryError("metric", "value and period need a metric")
        dept, scope = resolve(p, department)
        store, now = _get_store(), _now()
        if metric is None:
            snap = it.snapshot(store, dept, scope, win, now, _link, date_from=first, date_to=last)
            body, counts = ix.screen_workbook(snap, it.summary_of(snap))
            name = ix.filename("overview", dept.id, snap.current.first, snap.current.last)
        else:
            which = period or "current"
            rows = it.items(store, dept, scope, win, metric, value, which, now, _link,
                            date_from=first, date_to=last)
            span = it.periods_for(win, first, last, now)[it.PERIODS.index(which)]
            body, counts = ix.list_workbook(
                metric, (value or "").strip(), which, rows, department=dept.name, span=span,
                now=now, timing=bool(dept.config and dept.config.transitions))
            covered = ix.list_span(metric, (value or "").strip(), which, span)
            name = ix.filename(metric, dept.id, covered.first, covered.last)
        # who, which department, which window, how many rows — never a title
        logger.info("insights tickets export actor=%s department=%s window=%s list=%s rows=%s",
                    p.username, dept.id, win or f"{first}..{last}", metric or "screen", counts)
        return body, name

    body, filename = await _run("export", work)
    return Response(content=body, media_type=ix.MEDIA_TYPE, headers={
        "Content-Disposition": f'attachment; filename="{filename}"',
        "Cache-Control": "no-store"})


__all__ = ["PERMISSION", "require_viewer", "resolve", "router", "viewable"]
