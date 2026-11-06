"""``read_table_cells`` — the values a step names inside a spilled table (#1886).

The activity half of ``workflow_table_cells``: the object-store read the workflow body may
not do. A cell goes through the same ``jsonsafe_outputs`` as an inline table, so top-level
scalars and list cells keep their shape. Not nested shape: a Parquet round-trip adds null keys
to dicts in a cell and can turn an int inside them into a float (#1891); a pickle spill keeps
it.

Fail-loud: a missing object raises (``table_transport.resolve_ref``). A selection too large
for an activity payload raises non-retryable, naming the table and each path's size, so the
run stops on the real cause instead of a Temporal payload error.
"""
from __future__ import annotations

import asyncio
import json
from typing import Any

from temporalio import activity
from temporalio.exceptions import ApplicationError

from services.runtime.refs import TABLE_CELLS_KEY, walk_path
from services.runtime.workflow_table_cells import plan_table_cell_reads

#: Largest selection (JSON bytes) one read returns. The value travels back through Temporal
#: and into the next step's activity input, and Temporal refuses a payload over 2 MiB. Half
#: of that leaves room for the step's other inputs.
MAX_CELLS_BYTES = 1_000_000


def _columns(paths: list[list[str]], known: list) -> list[str] | None:
    """The columns the paths need, or ``None`` (all) when a path wants a whole row."""
    if any(len(p) < 2 for p in paths):
        return None
    wanted = {p[1] for p in paths} & {str(c) for c in known}
    return sorted(wanted) or None


def read_cells(table: dict, paths: list[str]) -> dict[str, Any]:
    """``{path: value}`` for row ``paths`` (``0.col``, ``*.col``) of a spilled ``table``. A
    row or column that is not there is ``None``: the caller's fail-loud rules apply."""
    from services.runtime.perf import table_transport
    from services.runtime.specs.jsonsafe_outputs import jsonsafe_outputs

    split = [p.split(".") for p in paths]
    frame = table_transport.resolve_ref(table, columns=_columns(split, table.get("columns") or []))
    if not any(p[0] == "*" for p in split):  # only the rows named need converting
        frame = frame.iloc[:max(int(p[0]) for p in split) + 1]
    rows = jsonsafe_outputs({"t": frame})["t"]
    cells = {p: walk_path(rows, parts) for p, parts in zip(paths, split, strict=True)}
    size = len(json.dumps(cells, default=str))
    if size > MAX_CELLS_BYTES:
        sizes = {p: len(json.dumps(v, default=str)) for p, v in cells.items()}
        raise ApplicationError(
            f"cells {sizes} of spilled table {table.get('uri')} total {size} bytes, over the "
            f"{MAX_CELLS_BYTES} a step input can carry; reference the whole table instead",
            type="TableCellsTooLarge", non_retryable=True)
    return cells


@activity.defn(name="read_table_cells")
async def read_table_cells(payload: dict) -> dict[str, Any]:
    return await asyncio.to_thread(read_cells, payload["table"], list(payload["paths"]))


async def blackboard_with_table_cells(step: dict, variables: dict) -> dict:
    """``variables`` with the cells ``step`` names, for a caller already inside an activity
    (the resolution closure re-runs a step on the same blackboard). Input is not mutated."""
    scoped = {**variables, TABLE_CELLS_KEY: {}}
    for uri, read in plan_table_cell_reads(step, scoped).items():
        scoped[TABLE_CELLS_KEY][uri] = await asyncio.to_thread(
            read_cells, read["table"], read["paths"])
    return scoped


__all__ = ["MAX_CELLS_BYTES", "blackboard_with_table_cells", "read_cells", "read_table_cells"]
