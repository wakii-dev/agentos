"""Offline double of the live capability ``prior_run_table`` for the golden engine (#1851).

On the platform the activity (``activities/prior_run_table.py``) reads the RUN HISTORY in
Postgres: the newest ``succeeded`` run of the same workflow + tenant, other than the current
one, in which the calling step succeeded with the same anchor input and the saved step
succeeded. Offline the run history IS the fake engine's own ``runs`` — the runs earlier
cases of the same golden executed — so a case that reuses saved evidence depends on an
earlier case of the file, exactly as it does on EKS (no seeded rows that the real platform
would not have). Reused from the platform, not re-implemented: the param validation
(``validate_live_config``), the result-step guard (``check_step``) and the table reader
(``table_records``) + the provenance columns. Not modelled (fail loud): ``max_age_days``.
It calls no MCP tool, so a reusing case's evidence is ``no_tools``.
"""
from __future__ import annotations

from typing import Any

ACCESS = "prior_run_table"


def _live_ops(spec: dict) -> list[dict]:
    return [op for op in spec.get("operations") or []
            if op.get("kind") == "fetch" and (op.get("params") or {}).get("source") == "live"]


def _step(run: dict, step_id: str) -> dict | None:
    return next((s for s in run.get("steps") or [] if s.get("step_id") == step_id), None)


def fetch_data(engine: Any, run: dict, definition: dict, step_id: str, spec: dict,
               inputs: dict) -> dict:
    """``{op id: DataFrame}`` for every live fetch op of ``spec`` (``{}`` when none)."""
    import pandas as pd

    from services.runtime.activities import prior_run_table as prt
    from services.runtime.specs.live_capabilities import validate_live_config

    out = {}
    for op in _live_ops(spec):
        access, params = validate_live_config(op["params"].get("access_method"),
                                              op["params"].get("params"))
        if access == 'ticket_agent_comments':
            from services.tests._golden_fake_agent_comments import fetch_data as comments_data

            out[op['id']] = comments_data(engine, run, step_id, op, inputs)
            continue
        if access != ACCESS:
            raise AssertionError(f"step {step_id!r}: no offline double for live {access!r}")
        if params.get("max_age_days") is not None:
            raise AssertionError(f"step {step_id!r}: max_age_days is not modelled offline")
        step_def = prt.check_step(params["step"], definition)
        anchor = str(inputs.get(params["anchor_input"]) or "").strip()
        found = None
        for earlier in engine.runs.values():  # insertion order = start order; newest wins
            mine = _step(earlier, step_id)
            saved = _step(earlier, params["step"])
            if (anchor and earlier["run_id"] != run["run_id"]
                    and earlier["workflow_id"] == run["workflow_id"]
                    and earlier.get("status") == "succeeded"
                    and mine and mine["status"] == "succeeded"
                    and str((engine.step_inputs.get((earlier["run_id"], step_id)) or {})
                            .get(params["anchor_input"]) or "").strip() == anchor
                    and saved and saved["status"] == "succeeded"):
                found = earlier
        rows = []
        if found is not None:
            records = prt.table_records(_step(found, params["step"])["outputs"], step_def,
                                        params.get("output"))
            rows = [{**r, prt.RUN_ID_COLUMN: found["run_id"],
                     prt.FINISHED_COLUMN: found.get("finished_at")} for r in records]
        out[op["id"]] = pd.DataFrame(rows)
    return out


__all__ = ["fetch_data"]
