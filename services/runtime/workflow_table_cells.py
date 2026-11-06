"""Read the cells a step names inside a SPILLED table, before the step runs (#1886).

Harness: **Context** — a step's input is grounded in the table it names, whatever its size.

A large step table crosses the activity boundary as a ``TableRef`` handle
(``perf.table_transport``). The workflow body resolves ``${s.rows.0.col}`` and guards
purely, and must not touch the object store, so a path into the handle's rows had no value:
required ⇒ a false "missing/None" failure, ``|| 0`` ⇒ the fallback silently won, a guard ⇒
GUARD_UNEVALUABLE. Whether a workflow worked depended on its data size.

Here the body asks the ``read_table_cells`` activity for exactly the paths the step names,
and keeps the values on the blackboard (``refs.TABLE_CELLS_KEY``), where the ONE path walk
(``refs.walk_path``, the guard's ``_lookup``) finds them. Every resolver a step uses (inputs,
guard, amount, approval payload, for_each source) therefore needs no change.

DETERMINISM: the plan is a pure function of the step and the blackboard, in sorted order. The
activity is scheduled only on a run that recorded ``refs.TABLE_CELLS_PATCH``; without the
key on the blackboard there is no plan and no command, so an older run replays unchanged.
Pure stdlib + ``temporalio`` so the module is safe in the workflow sandbox.
"""
from __future__ import annotations

import re
from datetime import timedelta
from typing import Any

from temporalio import workflow

from .refs import TABLE_CELLS_KEY, spilled_table_at, table_cell
from .workflow_step_policy import _retry_policy_for

ACTIVITY = "read_table_cells"

#: ``${path}`` / ``${a || b}`` / ``${path?}`` — a value the step asks for.
_REF_RE = re.compile(r"\$\{([^}]+)\}")
#: A bare dotted path, as a guard writes it (same token shape as ``specs.guard``).
_BARE_RE = re.compile(r"[A-Za-z_]\w*(?:\.[\w*]+)+")
#: Not resolved by the body: the skill spec runs inside its activity, on its own inputs.
_NOT_RESOLVED_IN_BODY = frozenset({"config"})


def _strings(value: Any) -> list[str]:
    if isinstance(value, str):
        return [value]
    if isinstance(value, dict):
        return [s for v in value.values() for s in _strings(v)]
    if isinstance(value, (list, tuple)):
        return [s for v in value for s in _strings(v)]
    return []


def _named_paths(step: dict) -> set[str]:
    """Every dotted path ``step`` may resolve. A bare ``table.0`` is left out: a guard asks
    "has a first row", which the handle's row count answers without reading the rows."""
    paths: set[str] = set()
    for text in _strings({k: v for k, v in step.items() if k not in _NOT_RESOLVED_IN_BODY}):
        for inner in _REF_RE.findall(text):
            paths.update(alt.strip().rstrip("?") for alt in inner.split(" || "))
        paths.update(p for p in _BARE_RE.findall(text) if not p.rsplit(".", 1)[-1].isdigit())
    return paths


def plan_table_cell_reads(step: dict, vars_: dict) -> dict[str, dict]:
    """``{table uri: {"table": TableRef, "paths": [row path, …]}}`` still to read for ``step``,
    sorted so the plan is replay-stable. Empty on a run without the patch."""
    if not isinstance(vars_.get(TABLE_CELLS_KEY), dict):
        return {}
    plan: dict[str, dict] = {}
    for path in sorted(_named_paths(step)):
        hit = spilled_table_at(vars_, path)
        if hit is None or table_cell(vars_, *hit)[0]:
            continue
        table, row_path = hit
        entry = plan.setdefault(str(table.get("uri")), {"table": table, "paths": []})
        entry["paths"].append(".".join(row_path))
    return dict(sorted(plan.items()))


async def read_step_table_cells(step: dict, vars_: dict) -> None:
    """Issue the reads of :func:`plan_table_cell_reads`, one activity per table, in plan order."""
    for uri, read in plan_table_cell_reads(step, vars_).items():
        cells = await workflow.execute_activity(
            ACTIVITY,
            {"table": read["table"], "paths": read["paths"]},
            start_to_close_timeout=timedelta(minutes=5),
            retry_policy=_retry_policy_for(ACTIVITY),
        )
        # The dict is shared with every step of a parallel batch (a shallow scratch copy of
        # the blackboard), so a table read once stays read for the rest of the run.
        vars_[TABLE_CELLS_KEY].setdefault(uri, {}).update(cells)


__all__ = ["ACTIVITY", "plan_table_cell_reads", "read_step_table_cells"]
