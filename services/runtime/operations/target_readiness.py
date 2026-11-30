"""``target_readiness`` operation — can the workflow a lookup row names run in THIS tenant?

Context/Validation step (rules §0, issue #2559): a lookup (``merge`` join of the rows to a
reference table) names a target workflow per row, but whether that workflow can run in the
run's tenant was first examined at the hand-off, after every step in between had treated the
route as valid. This op answers it as DATA, with THE rule of the hand-off gate
(``triggers.targets.unrunnable`` — tenant, then status), so a skill can degrade to a human
choice instead of failing later.

Inputs (``input_ref`` = ``[lookup, rows]``): the joined table, then the left table it was
joined from. Params: ``workflow_column`` (required) — the lookup column holding the workflow id.

Per row it writes (ALWAYS, never a missing column):

- ``target_cause``      — ``''`` when the id is blank or the target is runnable in the run's
                          tenant, ``not_published`` (a row read in this tenant whose status is
                          not ``published``) or ``not_found`` (no row in this tenant: not
                          installed, or it lives in another tenant) — ``targets.CAUSE_OF_CODE``;
- ``target_unready_id`` — the original id when ``target_cause`` is set, else ``''``.

When ``target_cause`` is set the row becomes an exact LEFT-ONLY row: every lookup column that is
not a column of ``rows`` (the join's right-side columns, derived from the data — incl. the
workflow id) is set to null, and the join indicator (``_join_status`` or its suffixed variant)
is ``left_only``. Left columns are never touched; a column both sides carry (pandas ``_x``/``_y``
pair) is split by suffix: ``_x`` is the left value, ``_y`` the right one.

Tenant = the run's (``ctx.extra['tenant_id'|'tenant_of']``) and nothing else — never a param, never
a column. Fail-closed: no store/tenant, a missing column, a wrong input shape or ANY store error
raises :class:`OperationError` (unreadable is not evidence of "not ready"). Generic: nothing here
names a use case, a tenant or a project.
"""

from __future__ import annotations

import re

import pandas as pd

from ..triggers.targets import target_cause
from .base import OpContext, OperationError, register

KIND = "target_readiness"

CAUSE_COLUMN = "target_cause"
UNREADY_ID_COLUMN = "target_unready_id"
#: The merge indicator: ``_join_status`` or the ``_free_indicator_name`` suffixed form.
_INDICATOR = re.compile(r"^_join_status(_\d+)?$")
LEFT_ONLY = "left_only"


def _clean(value: object) -> str:
    if value is None or (isinstance(value, float) and pd.isna(value)):
        return ""
    return str(value).strip()


def right_side_columns(lookup: pd.DataFrame, rows: pd.DataFrame) -> tuple[list[str], list[str]]:
    """``(data_columns, indicator_columns)`` of ``lookup`` that came from the join's right side."""
    left = set(map(str, rows.columns))
    names = [str(c) for c in lookup.columns]
    present = set(names)
    data, indicator = [], []
    for name in names:
        if name in left:
            continue
        if _INDICATOR.match(name):
            indicator.append(name)
        elif name.endswith("_x") and name[:-2] in left and name[:-2] + "_y" in present:
            continue  # the LEFT value of a colliding column
        else:
            data.append(name)
    return data, indicator


@register(KIND)
async def execute(params: dict, data, ctx: OpContext) -> pd.DataFrame:
    if (not isinstance(data, (list, tuple)) or len(data) != 2
            or not all(isinstance(d, pd.DataFrame) for d in data)):
        raise OperationError(f"{KIND} expects exactly two tables [lookup, rows]", kind=KIND)
    lookup, rows = data
    column = str(params.get("workflow_column") or "").strip()
    if not column:
        raise OperationError(f"{KIND} requires 'workflow_column' (the column naming the "
                             "target workflow id)", kind=KIND)
    if column not in lookup.columns:
        raise OperationError(f"{KIND}: column {column!r} is not in the lookup table", kind=KIND)
    extra = ctx.extra or {}
    store = extra.get("store")
    tenant_id = str(extra.get("tenant_id") or extra.get("tenant_of") or "").strip()
    if store is None or not tenant_id:
        raise OperationError(f"{KIND} needs the workflow store and the run's tenant to read "
                             "a target", kind=KIND)

    ids = [_clean(v) for v in lookup[column].tolist()]
    cause_of: dict[str, str] = {}   # one read per DISTINCT id (pure: same tenant, same store)
    try:
        for target_id in dict.fromkeys(i for i in ids if i):
            cause_of[target_id] = target_cause(store, target_id, tenant_id)[2]
    except Exception as exc:  # noqa: BLE001 - any store fault: fail closed, loud
        # the type only: a driver message can carry a host / DSN (kept on __cause__)
        raise OperationError(f"{KIND}: cannot read the target workflow ({type(exc).__name__})",
                             kind=KIND) from exc
    causes = [cause_of.get(i, "") for i in ids]

    out = lookup.copy()
    unready = pd.Series([c != "" for c in causes], index=out.index, dtype=bool)
    data_cols, indicator_cols = right_side_columns(lookup, rows)
    for name in data_cols:
        out[name] = pd.Series([None if u else v for u, v in zip(unready, out[name].tolist())],
                              index=out.index, dtype=object)
    for name in indicator_cols:
        out[name] = pd.Series([LEFT_ONLY if u else v for u, v in zip(unready, out[name].tolist())],
                              index=out.index, dtype=object)
    out[CAUSE_COLUMN] = causes
    out[UNREADY_ID_COLUMN] = [i if c else "" for i, c in zip(ids, causes)]
    return out


__all__ = ["CAUSE_COLUMN", "KIND", "UNREADY_ID_COLUMN", "execute", "right_side_columns"]
