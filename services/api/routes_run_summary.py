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

``results`` (spec ams-inc-08-1-aegis T-15) — the tables of the steps the workflow
declares in ``result_steps`` — is added at read time (``run_result_tables``), not stored.
"""
from __future__ import annotations

import asyncio
from typing import Any

from fastapi import APIRouter, Depends, HTTPException

from .auth import Principal, current_principal

router = APIRouter(tags=["runs"])


def _step_titles(store: Any, run: dict, run_id: str) -> dict[str, str]:
    """Step titles of the run's pinned definition, so a step note names its step — only for a
    definition that opts in (``summary_from_results``); ``{}`` keeps the bare notes."""
    from services.runtime import run_step_notes
    from services.runtime.run_result_tables import summary_from_results
    from services.runtime.workflow_versions.runtime_load import definition_for_activity

    definition, _source = definition_for_activity(store, str(run.get("workflow_id") or ""),
                                                  run_id=run_id)
    return run_step_notes.step_titles(definition) if summary_from_results(definition) else {}


@router.get("/runs/{run_id}/activity")
async def get_run_activity(run_id: str, p: Principal = Depends(current_principal)) -> dict[str, Any]:
    """What a live run is doing now, in one line (#3326): the step by its name, the machine,
    what it waits for. A failed run: the step it stopped at and why (#3345). A client that
    follows the run asks again when an event arrives."""
    from services.runtime.ai.chat_stream import _step_progress
    from services.runtime.ai.run_failure import read_failure_sentence
    from services.runtime.devices.step_words import run_step_text

    from .routes_runs import _get_store
    from .routes_runs_views import _run_visible_to

    store = _get_store()

    def read() -> dict[str, Any] | None:
        run = store.get_run(run_id)
        if not run or not _run_visible_to(run, p):
            return None
        phase = str(run.get("status") or "")
        if phase == "failed":
            return {"run_id": run_id, "status": phase, "text": read_failure_sentence(store, run)}
        with store._conn() as c:  # not ``list_steps``: that loads every step's outputs
            steps = [dict(r) for r in store._fetchall(
                c, "SELECT step_id, status FROM run_steps WHERE run_id = ? "
                   "ORDER BY id", (run_id,))]
        _done, current = _step_progress(steps)
        return {"run_id": run_id, "status": phase,
                "text": run_step_text(store, run_id, current) if phase == "running" else ""}

    out = await asyncio.to_thread(read)
    if out is None:
        raise HTTPException(404, "run not found")
    return out


@router.get("/runs/{run_id}/summary")
async def get_run_summary(run_id: str, p: Principal = Depends(current_principal)) -> dict[str, Any]:
    from services.runtime import run_result_tables, run_step_notes, run_summary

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
    # "Kết quả" tables (spec ams-inc-08-1-aegis T-15): read from the run's own step
    # outputs at read time, for both the stored and the just-computed summary; only when
    # the pinned definition declares ``result_steps``. May read a spilled frame → thread.
    results = await asyncio.to_thread(run_result_tables.load_results, run_id, run=run,
                                      store=store)
    if results is not None:
        summary["results"] = results
    # Step notes (spec hr-16 AD-13, #1931): what the steps said they skipped / could not do
    # (`outputs._warnings`), read at request time like `results` — an empty result is never silent.
    titles = await asyncio.to_thread(_step_titles, store, run, run_id)  # hr-07b AD-27
    notes = run_step_notes.collect_notes(store.list_steps(run_id), titles)
    if notes:
        summary["notes"] = notes
    return summary
