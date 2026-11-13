"""``prior_run_table`` — reuse the result table of an earlier run of the SAME workflow for the
SAME anchor (GitLab #1851, spec ams-log-trace-worker R-14).

A live capability (``specs/live_capabilities.py``), resolved by the generic live resolver
into ``fetch_data[op_id]`` — no new op kind, no new storage: the table is the earlier run's
own persisted step output (``run_steps.outputs_json``: inline records, a frame-envelope or a
spilled TableRef, ``perf/table_transport``), read the way the "Kết quả" card reads it
(``run_result_tables``). Re-running after the source data expired still has evidence.

Which run: the newest ``succeeded`` run of the current run's workflow, in the current run's
tenant, other than the current run, in which (a) THIS step (the one carrying the fetch op)
succeeded with the same value for its input ``anchor_input`` and (b) the saved step
``step`` succeeded; optional ``max_age_days`` bounds its ``finished_at``.

Guards (fail-closed — every refusal raises, nothing is guessed):
* no tenant, an unknown current run, or a run of another tenant ⇒ raise (tenancy);
* ``step`` must be one of the declared ``result_steps`` of BOTH the current run's and the
  saved run's pinned definition — only a table the workflow already shows as its result
  (its redacted output), never a raw tool output (an older version is checked too);
* an empty anchor ⇒ no lookup (never "every run with an empty anchor").
No saved run ⇒ ``[]`` (the capability declares ``allow_empty``): the workflow decides on
its own guard (search the source vs use the saved table). Each row gets the provenance
columns ``_saved_run_id`` / ``_saved_finished_at``. A hit is audited
(``workflow.prior_table_reused``). Harness: **Context** (grounded in the platform's own
record) · **Security** (tenant + workflow scope, result steps only) · **Observability**.
"""
from __future__ import annotations

import logging
from typing import Any

from . import register
from ._db_uow import activity_audit, activity_connection

logger = logging.getLogger(__name__)

ACCESS_METHOD = "prior_run_table"
AUDIT_EVENT = "workflow.prior_table_reused"
#: Most rows a reused table may carry (larger ⇒ refuse, never truncate).
MAX_ROWS = 50_000
RUN_ID_COLUMN, FINISHED_COLUMN = "_saved_run_id", "_saved_finished_at"

_FIND_SQL = (
    "SELECT r.run_id, r.finished_at, s.outputs_json FROM runs r "
    "JOIN run_steps a ON a.run_id = r.run_id AND a.step_id = %s AND a.status = 'succeeded' "
    "JOIN run_steps s ON s.run_id = r.run_id AND s.step_id = %s AND s.status = 'succeeded' "
    "WHERE r.tenant_id = %s AND r.workflow_id = %s AND r.run_id <> %s "
    "AND r.status = 'succeeded' AND a.inputs_json ->> %s = %s{age} "
    "ORDER BY r.finished_at DESC NULLS LAST, r.run_id DESC LIMIT 1"
)
_AGE_SQL = " AND r.finished_at >= NOW() - make_interval(days => %s)"


class PriorRunTableError(ValueError):
    """The saved table cannot be read (bad config / tenancy / an oversized table)."""


def check_step(step: str, definition: dict | None) -> dict:
    """The definition of ``step`` — refused unless the workflow declares it a result step."""
    from ..run_result_tables import declared_result_steps

    if step not in declared_result_steps(definition):
        raise PriorRunTableError(
            f"{ACCESS_METHOD}: bước {step!r} không thuộc result_steps của quy trình — chỉ "
            "dùng lại bảng kết quả quy trình đã khai báo")
    steps = [s for s in (definition or {}).get("steps") or [] if isinstance(s, dict)]
    return next((s for s in steps if s.get("id") == step), {})


def table_records(outputs: Any, step_def: dict, output: str | None) -> list[dict]:
    """The step's table (persisted form → records): ``output`` when named, else the
    "Kết quả" pick (``run_result_tables``). No table ⇒ raise."""
    import json

    from ..perf import table_transport as tt
    from ..run_result_tables import _pick_table, _table_outputs

    if output:
        value = outputs.get(output) if isinstance(outputs, dict) else None
    else:
        value = _pick_table(outputs, _table_outputs(step_def))
    if tt.is_table_ref(value):
        if int(value.get("rows") or 0) > MAX_ROWS:
            raise PriorRunTableError(f"{ACCESS_METHOD}: bảng đã lưu vượt {MAX_ROWS} dòng")
        frame = tt.resolve_ref(value)  # fail-loud: an expired / missing spill raises
        return json.loads(frame.to_json(orient="records", date_format="iso"))
    if tt.is_frame_envelope(value):
        value = value.get("records") or []
    if not isinstance(value, list) or not all(isinstance(r, dict) for r in value):
        raise PriorRunTableError(f"{ACCESS_METHOD}: lượt trước không có bảng ở bước đã lưu")
    if len(value) > MAX_ROWS:
        raise PriorRunTableError(f"{ACCESS_METHOD}: bảng đã lưu vượt {MAX_ROWS} dòng")
    return [dict(r) for r in value]


def _scope(ctx: dict, store: Any, connection: Any, run_id: str) -> str:
    """The current run's workflow id, refusing a missing tenant or another tenant's run."""
    tenant_id = str(ctx.get("tenant_id") or "").strip()
    if not tenant_id:
        raise PriorRunTableError(f"{ACCESS_METHOD}: thiếu tenant của lượt chạy")
    row = store._fetchone(connection, "SELECT workflow_id, tenant_id FROM runs WHERE run_id = %s",
                          (run_id,))
    if not row or str(dict(row).get("tenant_id") or "") != tenant_id:
        raise PriorRunTableError(f"{ACCESS_METHOD}: không thấy lượt chạy {run_id!r} của tenant")
    return str(dict(row)["workflow_id"])


@register(ACCESS_METHOD)
async def prior_run_table(ctx: dict, *, run_id: str | None = None,
                          fetch: dict | None = None, **_: Any) -> dict[str, Any]:
    """``{"records": [...]}`` — the saved table, or ``[]`` when no earlier run has one."""
    from ..specs.live_capabilities import validate_live_config
    from ..workflow_versions.runtime_load import definition_for_activity

    _, params = validate_live_config(ACCESS_METHOD, (fetch or {}).get("params"))
    store, task_id = ctx.get("store"), str(ctx.get("task_id") or "")
    if store is None or not run_id or not task_id:
        raise PriorRunTableError(f"{ACCESS_METHOD}: thiếu lượt chạy / bước hiện tại")
    anchor = (ctx.get("inputs") or {}).get(params["anchor_input"])
    anchor = "" if anchor is None else str(anchor).strip()
    with activity_connection(ctx, store) as connection:
        workflow_id = _scope(ctx, store, connection, run_id)
        definition, _src = definition_for_activity(store, workflow_id, run_id=run_id)
        check_step(params["step"], definition)  # refused before any lookup
        if not anchor:
            return {"records": []}
        age = params.get("max_age_days")
        if age is not None and (int(age) != age or age < 1):
            raise PriorRunTableError(f"{ACCESS_METHOD}: max_age_days phải là số nguyên ≥ 1")
        sql = _FIND_SQL.format(age=_AGE_SQL if age is not None else "")
        args = (task_id, params["step"], str(ctx["tenant_id"]).strip(), workflow_id, run_id,
                params["anchor_input"], anchor, *(() if age is None else (int(age),)))
        found = store._fetchone(connection, sql, args)
    if not found:
        logger.info("%s: no saved run (run=%s step=%s)", ACCESS_METHOD, run_id, task_id)
        return {"records": []}
    saved = store._row(found, json_cols=["outputs_json"])  # JSONB parsed, datetimes → ISO
    # The SAVED run's own pinned definition must ALSO declare the step a result step: an
    # older version where that step id held a raw (unredacted) table is never read.
    saved_def, _src = definition_for_activity(store, workflow_id, run_id=saved["run_id"])
    step_def = check_step(params["step"], saved_def)
    records = table_records(saved.get("outputs"), step_def, params.get("output"))
    rows = [{**r, RUN_ID_COLUMN: saved["run_id"], FINISHED_COLUMN: saved.get("finished_at")}
            for r in records]
    activity_audit(ctx, store, run_id=run_id, event_type=AUDIT_EVENT, payload={
        "step_id": task_id, "saved_step": params["step"], "saved_run_id": saved["run_id"],
        "rows": len(rows)})
    return {"records": rows}


__all__ = ["ACCESS_METHOD", "MAX_ROWS", "PriorRunTableError", "check_step",
           "prior_run_table", "table_records"]
