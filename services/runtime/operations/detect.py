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
    if params.get("checks_table"):  # S2-H4: a rule catalogue kept as a reference table
        checks = [*checks, *_table_checks(params, checks, ctx)]
    if params.get("reason_column") is not None and not params.get("emit"):
        raise OperationError("reason_column needs emit 'rows'", kind="detect")
    if params.get("emit"):  # "tách + duyệt": valid rows / exception rows / reconciliation counts
        from ._detect_partition import partition

        return partition(data, list(checks), str(params["emit"]), ctx.expr,
                         check_form=params.get("check_form"),
                         reason_column=params.get("reason_column"))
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


def _table_checks(params: dict, checks: list, ctx: OpContext) -> list[dict]:
    """``checks_table`` names a definition INPUT holding rule rows (``_rule_rows``): folded
    into structured checks, added to the const ``checks``. An absent (unbound optional)
    input adds none; a malformed table, an id clash or a non-partition use fails loud."""
    from ._rule_rows import RuleRowsError, fold_rule_rows, table_records

    name = str(params["checks_table"])
    if not params.get("emit"):
        raise OperationError("checks_table needs emit (partition form)", kind="detect")
    value = (ctx.extra.get("_blackboard") or {}).get(name)
    try:
        rows = table_records(value)
        if rows is None:
            return []
        folded = fold_rule_rows(rows)
    except RuleRowsError as exc:
        raise OperationError(f"bảng luật {name!r}: {exc}", kind="detect") from exc
    clash = sorted({c["id"] for c in folded} & {str(c.get("id")) for c in checks
                                                 if isinstance(c, dict)})
    if clash:
        raise OperationError(f"bảng luật {name!r}: check_id {clash} trùng với checks",
                             kind="detect")
    return folded
