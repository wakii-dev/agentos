"""``detect`` partition — split a frame into DELIVERABLE rows and EXCEPTION rows a human
must confirm, plus the reconciliation counts (spec harness exceptions: "tách + duyệt").

A business process names rules whose violations must be LISTED for a person — never
silently dropped by a filter nor silently shipped (a missing employee code ⇒ wrong pay).
Each check is ``{id, conditions[]+match | predicate, severity, reason}``; a row that fires
ANY check is an exception (with every firing id + reason); a row that fires an ``error``
check (the default here) is withheld from the deliverable, a ``warn``/``info`` check keeps it.

``emit`` picks the output of ONE op (a worker declares three ops over the same input, one
output each): ``valid`` · ``exceptions`` · ``summary`` (``{total, valid, exceptions,
by_check}`` — the reconciliation table AND the approval guard's scalar) · ``rows`` (every
input row, same count and order — spec hr-12-bhxh-decrease-resigned R-13).

``reason_column`` (``rows`` only): that column of each row = the reasons of every check the
row violates, in check order, joined by ``"; "`` (a check without a reason contributes its
id, so a violated row is never blank); ``""`` on a clean row. A column of that name already
in the input fails loud — a row note is never silently overwritten.
"""

from __future__ import annotations

from typing import Any

import pandas as pd

from services.runtime.specs.expr_engine import ExprError

from ._conditions_vectorised import ConditionError, conditions_mask
from ._predicate import row_mask
from .base import OperationError

EMITS = ("valid", "exceptions", "summary", "rows")
REASON_SEPARATOR = "; "
EXCEPTION_COLUMNS = ("check_id", "reason", "severity")


def _mask(df: pd.DataFrame, check: dict[str, Any], expr) -> pd.Series:
    cid = check.get("id")
    try:
        if check.get("conditions"):
            return conditions_mask(df, check["conditions"], str(check.get("match") or "all"))
        if check.get("predicate"):
            return pd.Series(row_mask(df, check["predicate"], expr), index=df.index)
    except (ConditionError, ExprError) as exc:
        raise OperationError(f"check {cid!r} failed: {exc}", kind="detect") from exc
    raise OperationError(f"detect check {cid!r} needs conditions or predicate", kind="detect")


#: ``check_form`` values: ``conditions`` = structured checks only (a rule-table definition).
CHECK_FORMS = ("conditions",)


def partition(df: pd.DataFrame, checks: list[dict[str, Any]], emit: str, expr,
              check_form: str | None = None, reason_column: str | None = None) -> Any:
    """The ``emit`` view of ``df`` under ``checks`` (fail-closed on a malformed check).

    ``check_form="conditions"`` (pinned by the rule-table library definitions, S1c-fix
    F-2): a check MUST be structured ``conditions[]`` — emptiness is then judged by the
    ONE empty-cell rule (``_conditions.is_empty_cell_test``: null, blank and an absent
    value alike), never by a predicate's own ``== ''`` (which misses ``null`` and crashed
    on ``None in …``). A predicate check is refused, fail-loud."""
    if emit not in EMITS:
        raise OperationError(f"detect emit must be one of {list(EMITS)}", kind="detect")
    if reason_column is not None:
        _check_reason_column(df, emit, reason_column)
    if check_form is not None and check_form not in CHECK_FORMS:
        raise OperationError(f"detect check_form must be one of {list(CHECK_FORMS)}",
                             kind="detect")
    if check_form == "conditions":
        free = [str(c.get("id")) for c in checks if isinstance(c, dict) and c.get("predicate")]
        if free:
            raise OperationError(f"checks {free} use a predicate — this rule table takes "
                                 "conditions[] only (one empty-cell rule)", kind="detect")
    fired: list[tuple[dict[str, Any], pd.Series]] = []
    for check in checks:
        if not isinstance(check, dict) or not check.get("id"):
            raise OperationError("detect check needs an id", kind="detect")
        fired.append((check, _mask(df, check, expr).reindex(df.index, fill_value=False)))
    any_hit = pd.Series(False, index=df.index)
    block = pd.Series(False, index=df.index)
    for check, m in fired:
        any_hit |= m
        if str(check.get("severity") or "error") not in ("warn", "info"):
            block |= m

    if emit == "valid":
        return df[~block].reset_index(drop=True)
    if emit == "rows":
        out = df.copy()
        if reason_column is not None:
            # positional, not ``.loc[label]``: a duplicated index label would yield a Series
            hits = [(str(c.get("reason") or c["id"]), m.to_numpy(dtype=bool)) for c, m in fired]
            out[reason_column] = [
                REASON_SEPARATOR.join(reason for reason, mask in hits if mask[pos])
                for pos in range(len(out))
            ]
        return out.reset_index(drop=True)
    if emit == "summary":
        return {
            "total": int(len(df)),
            "valid": int((~block).sum()),
            "exceptions": int(any_hit.sum()),
            "blocked": int(block.sum()),
            "by_check": {str(c["id"]): int(m.sum()) for c, m in fired},
            # Human-readable reasons of the checks that actually fired (count > 0), in
            # declaration order, de-duplicated. A template can surface WHY to a person
            # without dumping the raw by_check map (§0 Context: ground the message in the
            # verdict, don't leak the counter dict). Empty when nothing fired.
            "reasons": list(dict.fromkeys(
                str(c.get("reason") or c.get("id"))
                for c, m in fired if int(m.sum()) > 0)),
            # The same reasons joined for direct use in a message template (the embedded
            # ${...} resolver stringifies a list as its Python repr — unusable in prose).
            "reasons_text": "; ".join(dict.fromkeys(
                str(c.get("reason") or c.get("id"))
                for c, m in fired if int(m.sum()) > 0)),
        }
    rows = df[any_hit].copy()
    for col, key, default in (("check_id", "id", ""), ("reason", "reason", ""),
                              ("severity", "severity", "error")):
        rows[col] = [
            "; ".join(str(c.get(key) or default) for c, m in fired if bool(m.loc[i]))
            for i in rows.index
        ]
    return rows.reset_index(drop=True)


def _check_reason_column(df: pd.DataFrame, emit: str, reason_column: Any) -> None:
    if emit != "rows":
        raise OperationError("detect reason_column needs emit 'rows' (every row kept)",
                             kind="detect")
    if not isinstance(reason_column, str) or not reason_column.strip():
        raise OperationError("detect reason_column must be a non-empty column name",
                             kind="detect")
    if reason_column in df.columns:
        raise OperationError(f"detect reason_column {reason_column!r} already exists in the "
                             "input — choose another name (never overwritten)", kind="detect")


__all__ = ["CHECK_FORMS", "EMITS", "EXCEPTION_COLUMNS", "REASON_SEPARATOR", "partition"]
