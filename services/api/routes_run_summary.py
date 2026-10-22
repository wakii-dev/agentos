"""``GET /runs/{run_id}/summary`` — the end-of-run summary (spec
teach-recorded-workflow-e2e R-14 / D-12 / D-15, contract ``get_run_summary``).

Same visibility rule as ``GET /runs/{run_id}`` (``routes_runs_views._run_visible_to``:
admin, the run's owner — its initiator, or the workflow owner for a scheduled run —
or an oversight role in the run's tenant) — but a run the
caller may not read is a ``404``, as the contract says, so the route never confirms
that a foreign run exists. ``404`` also while the run has no summary yet.

The row is written by the end-of-run hook (``worker._with_run_summary`` →
``run_summary.finalize``). A finished run whose hook never fired (worker crash between
the status write and the summary) is summarised here on first read — the same
idempotent ``finalize``, numbers only (no narrative is attempted in the request).
"""
from __future__ import annotations

import asyncio
from typing import Any

from fastapi import APIRouter, Depends, HTTPException

from .auth import Principal, current_principal

router = APIRouter(tags=["runs"])


@router.get("/runs/{run_id}/summary")
async def get_run_summary(run_id: str, p: Principal = Depends(current_principal)) -> dict[str, Any]:
    from services.runtime import run_summary

    from .routes_runs import _get_store
    from .routes_runs_views import _run_visible_to

    store = _get_store()
    run = store.get_run(run_id)
    if not run or not _run_visible_to(run, p):
        raise HTTPException(404, "run not found")
    summary = run_summary.load(run_id, store=store)
    if summary is None and run.get("status") in run_summary.SUMMARY_STATUSES:
        # May read a spilled frame from object storage → off the event loop.
        # Numbers only: the optional narrative (a model call + two guard calls) is the
        # worker's job, never a request thread's (review NE-12).
        summary = await asyncio.to_thread(run_summary.finalize, run_id, store=store,
                                          narrate=False)
    if summary is None:
        raise HTTPException(404, "run has no summary yet")
    return summary
