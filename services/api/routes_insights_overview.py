"""``GET /insights/overview`` — the "Tổng quan" tab of Giá trị & điểm nghẽn (spec
``portal-topbar-dashboard-overview`` R-5).

Harness component: **Observability** read side, under **Governance**: one endpoint of COUNTS, every
count taken through the rule of the list it links to for the CALLING person (``_insights_overview``).
Who may open the page is unchanged (``metrics.read``). No ``/api`` prefix (the ingress strips it).
"""
from __future__ import annotations

import asyncio
import logging
import time
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query
from prometheus_client import Counter, Histogram

from ._insights_overview import DEFAULT_WINDOW_DAYS, WINDOW_DAYS, build_overview
from .auth import Principal, require_permission

logger = logging.getLogger("agentos.api.routes_insights_overview")

router = APIRouter(tags=["insights"])

OVERVIEW_SECONDS = Histogram(
    "agentos_insights_overview_seconds", "Latency of GET /insights/overview")
OVERVIEW_TOTAL = Counter(
    "agentos_insights_overview_total", "GET /insights/overview by outcome", ["outcome"])

DaysQ = Annotated[int, Query(description="Window in days: 7, 30 or 90")]


def _get_store():
    from .app import get_store

    return get_store()


@router.get("/insights/overview")
async def insights_overview(
        days: DaysQ = DEFAULT_WINDOW_DAYS,
        p: Principal = Depends(require_permission("metrics.read"))) -> dict:
    if days not in WINDOW_DAYS:
        raise HTTPException(422, {"error": "INVALID_WINDOW", "field": "days",
                                  "message": f"days must be one of {list(WINDOW_DAYS)}"})
    started = time.perf_counter()
    try:
        body = await asyncio.to_thread(build_overview, _get_store(), p, days)  # sync DB (#2711)
    except HTTPException:
        OVERVIEW_TOTAL.labels(outcome="denied").inc()
        raise
    except Exception:
        OVERVIEW_TOTAL.labels(outcome="error").inc()
        logger.exception("insights overview failed")
        raise
    finally:
        OVERVIEW_SECONDS.observe(time.perf_counter() - started)
    OVERVIEW_TOTAL.labels(outcome="ok").inc()
    return body
