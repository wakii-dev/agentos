"""Temporal parity for the in-process dev :class:`~services.runtime.executor.Executor`.

The Temporal engine (``workflow.py``, the production path) is the reference. Three seams of
the dev engine used to diverge from it:

* **Live fetch** — the ``run_skill_spec`` activity (``workflow.py``) resolves every
  ``source == "live"`` fetch op through the generic live-capability registry
  (``activities.live_resolver.resolve_live_fetch_data``) before it calls the shared
  interpreter. The dev engine never did, so a live op (e.g. ``ticket_agent_comments``)
  fail-closed with ``FetchNotAvailable`` in-process and ran on Temporal.
  :func:`resolve_live_fetch` runs the SAME resolver with the SAME arguments.
* **Run inputs** — Temporal threads the run inputs into every ``ai_generated`` step under
  ``_inputs``; the dev engine did not, so an op reading the run's frozen clock failed loud
  in-process only (:func:`ai_step_inputs`).
* **Tables inside a row cell** — the Temporal blackboard holds a step's outputs after
  ``jsonsafe_outputs`` (a DataFrame → ``list[dict]`` records, or a frame envelope), so
  ``rows: [{x: ${s.rows_mapped}}]`` puts that wire form in the cell. The dev blackboard keeps
  the live DataFrame, and an expression over the cell (``col['x'] or []``) raised "truth
  value of a DataFrame is ambiguous". :func:`wire_cells` hands the cell the wire form.
  A table bound as a WHOLE input (``rows: ${s.rows}``) stays a frame on dev: the
  interpreter's table coercion already makes both engines agree there.
"""
from __future__ import annotations

from typing import Any


async def resolve_live_fetch(spec: dict | None, fetch: dict | None, *, run_id: str,
                             step_id: str, inputs: dict, store: Any,
                             tenant_id: str | None) -> dict:
    """``fetch`` with every generically-resolvable live op threaded into ``fetch_data`` —
    the call ``workflow.py`` makes before ``execute_skill_spec_step``. A bare interpreter-only
    Executor (no store, unit tests) has no run to read for: ``fetch`` is returned unchanged
    and a live op fail-closes downstream as before."""
    if store is None:
        return dict(fetch or {})
    from .activities.live_resolver import resolve_live_fetch_data

    return await resolve_live_fetch_data(spec or {}, fetch, run_id=run_id, task_id=step_id,
                                         inputs=inputs, store=store, tenant_id=tenant_id)


def _is_frame(value: Any) -> bool:
    try:
        import pandas as pd
    except ImportError:  # pragma: no cover - pandas ships in the service image
        return False
    return isinstance(value, pd.DataFrame)


def _wire(value: Any, *, in_cell: bool) -> Any:
    if in_cell and _is_frame(value):
        from .specs.jsonsafe_outputs import jsonsafe_outputs

        return jsonsafe_outputs(value)  # records, or the envelope Temporal carries
    if isinstance(value, dict):
        return {k: _wire(v, in_cell=True) for k, v in value.items()}
    if isinstance(value, list):
        return [_wire(v, in_cell=in_cell) for v in value]  # a list inside a cell is cell data
    return value


def ai_step_inputs(resolved: dict, run_inputs: dict | None) -> dict:
    """An ``ai_generated`` step's inputs as ``workflow.py`` hands them to ``run_skill_spec``:
    cells in wire form (:func:`wire_cells`) plus the FULL run inputs under ``_inputs``
    (``resolved.setdefault("_inputs", inputs)``). The interpreter reads ``_inputs`` as the run
    inputs (``extra["run_inputs"]``): the frozen ``_param_clock`` a clock-reading op
    (``comment_staleness``, ``transform`` run_date) needs, the run-start bindings."""
    out = wire_cells(resolved)
    if run_inputs is not None:
        out.setdefault("_inputs", run_inputs)
    return out


def wire_cells(inputs: Any) -> Any:
    """Resolved step ``inputs`` with every DataFrame that sits in a dict BELOW the top level
    (a row cell, a tool argument) replaced by its Temporal wire form. Top-level values and
    top-level list elements (a table input, a ``file[]`` fan-in) keep their live frames."""
    if not isinstance(inputs, dict):
        return inputs
    return {k: _wire(v, in_cell=False) for k, v in inputs.items()}


__all__ = ["ai_step_inputs", "resolve_live_fetch", "wire_cells"]
