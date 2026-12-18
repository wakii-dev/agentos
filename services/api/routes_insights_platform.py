"""The platform summary of the "Tất cả phòng ban" view — tab "Tổng quan" of ``/insights`` (spec
platform-overview-dashboard §Design, R-2, R-11).

Harness component: **Observability** read side, under **Governance**. The path carries NO ``/api``
prefix (the ingress strips it):

* ``GET /insights/platform/summary``   every number of the screen, across all departments
* ``GET /insights/platform/export``    the same numbers as an ``xlsx`` file (four sheets; same
  params, same admin gate, same tenant rule — they share ``_summary_for``; file name
  ``<tenant|all>-platform-<YYYYMMDD>-<YYYYMMDD>.xlsx``)

Who: a platform admin that is a HUMAN. A lead (who sees their own departments only) and a service
principal are 403. Tenant (the hard isolation boundary, ``Principal.tenant_id`` from the token's
``chain`` claim): an admin WITH a tenant is locked to it — no ``tenant`` param means their own, a
different one is 403 (before any read), and ``tenants`` of the body lists only theirs; only an admin
with NO tenant sees every tenant or picks any. Params: ``window`` | ``from`` + ``to`` (the ticket
dashboard's rule of periods, ``insights_tickets_period.periods_for``) and ``tenant`` (empty = the
caller's scope, else a slug of the ``tenants`` table). An unknown query parameter or value is a 422
naming the field. The numbers come from ``runtime.insights_platform``; the sync DB work runs off the
event loop (``asyncio.to_thread``, #2711). A statement past the 20 s timeout is a 503
``INSIGHTS_TIMEOUT`` (counted ``timeout``, #3398).
"""
from __future__ import annotations

import asyncio
import logging
import time
from datetime import date, datetime, timezone
from typing import Any, Callable

from fastapi import APIRouter, Depends, HTTPException, Query, Request, Response
from prometheus_client import Counter, Histogram

from ..runtime import insights_export as ix
from ..runtime import insights_platform as ip
from ..runtime import insights_tickets as it
from .auth import Principal
from .errors import permission_denied
from .routes_insights_tickets import PERMISSION, require_viewer

logger = logging.getLogger("agentos.api.routes_insights_platform")

router = APIRouter(tags=["insights"])

SECONDS = Histogram("agentos_insights_platform_seconds",
                    "Latency of the platform summary endpoint")
TOTAL = Counter("agentos_insights_platform_total",
                "Platform summary requests by outcome", ["outcome"])

_PARAMS = frozenset({"window", "from", "to", "tenant"})


# ── seams (patched in tests) ─────────────────────────────────────────────────

def _get_store():
    from .app import get_store

    return get_store()


def _now() -> datetime:
    return datetime.now(timezone.utc)


# ── who ──────────────────────────────────────────────────────────────────────

def require_admin(p: Principal = Depends(require_viewer)) -> Principal:
    """A HUMAN platform admin (``require_viewer`` already refused a service principal)."""
    if not p.is_admin:
        TOTAL.labels("forbidden").inc()
        raise permission_denied(PERMISSION)
    return p


def _scope(p: Principal, tenant: str | None) -> tuple[str | None, bool]:
    """``(tenant, locked)`` for the summary. An admin that carries a tenant is locked to it: an
    empty ``tenant`` means theirs, another one is 403 (counted ``forbidden``). An admin with no
    tenant is not locked: ``tenant`` (or ``None`` = every tenant) as asked."""
    own = (p.tenant_id or "").strip()
    asked = (tenant or "").strip()
    if not own:
        return asked or None, False
    if asked and asked != own:
        TOTAL.labels("forbidden").inc()
        raise permission_denied(PERMISSION)
    return own, True


def _check_params(request: Request) -> None:
    unknown = sorted(set(request.query_params) - _PARAMS)
    if unknown:
        raise it.InsightsQueryError(unknown[0], f"unknown query parameter {unknown[0]!r}")


def _span(window: str, date_from: str | date | None, date_to: str | date | None, now: datetime
          ) -> tuple[str | None, str | None, str | None]:
    """``(window, from, to)`` for the builder. A ``from`` / ``to`` pair replaces ``window`` (then
    not looked at); one of the two alone, a bad date, or ``from`` after ``to`` ⇒ 422 naming the
    field — checked here, before any read."""
    if date_from is None and date_to is None:
        return it.check_window(window), None, None
    it.periods_for(None, date_from, date_to, now)
    return None, date_from, date_to    # type: ignore[return-value]


async def _run(work: Callable[[], Any]) -> Any:
    """``work`` off the loop, timed and counted; dashboard errors become their HTTP answer."""
    started = time.perf_counter()
    try:
        out = await asyncio.to_thread(work)
    except it.InsightsQueryError as exc:
        TOTAL.labels("invalid").inc()
        raise HTTPException(422, {"error": "INVALID_QUERY", "field": exc.field,
                                  "message": str(exc)}) from exc
    except it.InsightsSourceError as exc:
        TOTAL.labels("source_error").inc()
        logger.error("insights platform: %s source unreadable: %s", exc.block, exc)
        raise HTTPException(500, {"error": "INSIGHTS_SOURCE_BROKEN", "block": exc.block,
                                  "message": str(exc)}) from exc
    except ip.InsightsTimeoutError as exc:
        TOTAL.labels("timeout").inc()
        logger.error("insights platform: statement timeout: %s", exc)
        raise HTTPException(503, {"error": "INSIGHTS_TIMEOUT"}) from exc
    except HTTPException:
        TOTAL.labels("rejected").inc()
        raise
    except Exception:
        TOTAL.labels("error").inc()
        logger.exception("insights platform summary failed")
        raise
    finally:
        SECONDS.observe(time.perf_counter() - started)
    TOTAL.labels("ok").inc()
    return out


# ── routes ───────────────────────────────────────────────────────────────────

def _summary_for(request: Request, p: Principal, window: str, tenant: str | None,
                 date_from: str | None, date_to: str | None) -> Callable[[], dict]:
    """The ONE place the summary of a request is decided, for the screen and for its Excel file:
    the tenant rule (:func:`_scope`) runs NOW, in the caller's thread — a foreign tenant is 403
    (counted ``forbidden``) before anything is read, and not counted again by ``_run`` — and the
    returned ``work`` (params check, period, ``ip.summary``) runs off the loop inside ``_run``."""
    scope, locked = _scope(p, tenant)

    def work() -> dict:
        _check_params(request)
        now = _now()
        win, first, last = _span(window, date_from, date_to, now)
        return ip.summary(_get_store(), scope, win, first, last, now, locked)

    return work


@router.get("/insights/platform/summary")
async def platform_summary(request: Request, window: str = it.DEFAULT_WINDOW,
                           tenant: str | None = None,
                           date_from: str | None = Query(None, alias="from"),
                           date_to: str | None = Query(None, alias="to"),
                           p: Principal = Depends(require_admin)) -> dict:
    return await _run(_summary_for(request, p, window, tenant, date_from, date_to))


@router.get("/insights/platform/export")
async def platform_export(request: Request, window: str = it.DEFAULT_WINDOW,
                          tenant: str | None = None,
                          date_from: str | None = Query(None, alias="from"),
                          date_to: str | None = Query(None, alias="to"),
                          p: Principal = Depends(require_admin)) -> Response:
    """The summary of the screen as ``xlsx`` (four sheets). Same params, same admin gate and same
    tenant rule as the summary — one helper, :func:`_summary_for` — and the numbers are the
    summary's own. The file name carries the EFFECTIVE tenant (the locked one for an admin of a
    tenant, ``all`` for none) and the first and last day of the period."""
    summary_of = _summary_for(request, p, window, tenant, date_from, date_to)

    def work() -> tuple[bytes, str]:
        from ..runtime import insights_export_platform as xp    # needs openpyxl

        summary = summary_of()
        body, counts = xp.platform_workbook(summary)
        first = date.fromisoformat(summary["period"]["from"][:10])
        last = date.fromisoformat(summary["period"]["to"][:10])
        name = ix.filename("platform", summary["tenant"] or "all", first, last)
        # who, which tenant, which window, how many rows — never a process name
        logger.info("insights platform export actor=%s tenant=%s window=%s rows=%s",
                    p.username, summary["tenant"] or "all",
                    summary["window"] or f"{first}..{last}", counts)
        return body, name

    body, filename = await _run(work)
    return Response(content=body, media_type=ix.MEDIA_TYPE, headers={
        "Content-Disposition": f'attachment; filename="{filename}"',
        "Cache-Control": "no-store"})


__all__ = ["require_admin", "router"]
