"""``detect`` operation — run predicate checks, emit a findings table (spec R-03).

Each check ``{id, predicate, severity}`` is evaluated per row; rows that match
become findings. Returns a findings DataFrame with columns
``[row_index, check_id, severity]`` (empty frame with those columns if nothing
fires — never None, so downstream ops have a stable shape).
"""

from __future__ import annotations

import pandas as pd

from services.runtime.specs.expr_engine import ExprError
from .base import OpContext, OperationError, register
from ._predicate import row_mask

_FINDING_COLUMNS = ["row_index", "check_id", "severity"]


@register("detect")
async def execute(params: dict, data, ctx: OpContext) -> "pd.DataFrame | dict":
    if not isinstance(data, pd.DataFrame):
        raise OperationError(f"detect expects a DataFrame, got {type(data).__name__}", kind="detect")
    checks = params.get("checks") or []
    if params.get("emit"):  # "tách + duyệt": valid rows / exception rows / reconciliation counts
        from ._detect_partition import partition

        return partition(data, list(checks), str(params["emit"]), ctx.expr,
                         check_form=params.get("check_form"))
    findings: list[dict] = []
    for check in checks:
        cid = check.get("id")
        predicate = check.get("predicate")
        severity = check.get("severity", "warn")
        if not cid or not predicate:
            raise OperationError("detect check needs id + predicate", kind="detect")
        try:
            mask = row_mask(data, predicate, ctx.expr)
        except ExprError as exc:
            raise OperationError(f"check {cid!r} predicate failed: {exc}", kind="detect") from exc
        for idx in data.index[mask]:
            findings.append({"row_index": int(idx), "check_id": cid, "severity": severity})

    if not findings:
        return pd.DataFrame(columns=_FINDING_COLUMNS)
    return pd.DataFrame(findings, columns=_FINDING_COLUMNS)
