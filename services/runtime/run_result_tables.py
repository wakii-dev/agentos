"""The "Kết quả" tables of a finished run — spec ams-inc-08-1-aegis T-15 / OQ-11.

Harness components: **Context** (a workflow definition DECLARES which steps are its
result, ``result_steps: [step_id | {"step": step_id, "columns": [..]}, …]``; nothing is
inferred) and **Validation** (the
declaration is checked where definitions enter the platform —
``workforce_seed.pack_checks.check_result_steps`` — and the tables are the steps' own
persisted outputs, never computed or reworded here).

Shape (contract ``RunSummaryResultTable``, served by ``GET /runs/{id}/summary``)::

    {"step_id", "title", "status", "columns": [..], "rows": [[cell, ..], ..],
     "row_count", "truncated"}

* one entry per declared step, in DECLARED order;
* ``status`` = the step's own run status (``succeeded`` / ``skipped`` / ``failed`` …),
  ``not_run`` when the run has no row for it, ``no_table`` when it succeeded without a
  table output, ``unreadable`` when its spilled table could not be read back — only a
  ``succeeded`` entry carries rows;
* which output is "the table" (:func:`_pick_table`): the first ``type: table`` output
  the step's skill spec declares that holds a frame (or ``[]``, an empty one); else the first direct output that
  is a frame, by output name (JSONB does not keep key order, so name order is the
  stable rule); a step whose whole output is a frame uses it;
* column order (F-4, AD-26): an entry that declares ``columns`` is shown in THAT order;
  a declared column the table lacks is still listed (cells ``null``) and logged; the
  table's undeclared columns follow in their stored order (never dropped). No declared
  ``columns`` ⇒ the stored order (JSONB object keys come back sorted — hence the
  declaration);
* ``rows`` are aligned with ``columns`` (a missing key is ``null``), at most
  :data:`RESULT_MAX_ROWS`; ``row_count`` is the table's full size and ``truncated``
  says rows were cut. Cell values are passed through RAW (JSON scalars, or the nested
  list/object the step produced) — the client formats; nothing is invented.

Generic on purpose (rules P1.2): no column, domain or use-case name appears here.
"""
from __future__ import annotations

import json
import logging
from typing import Any, Callable

logger = logging.getLogger("agentos.runtime.run_result_tables")

#: Definition-level key: the ordered step ids whose table output is the run's result.
RESULT_STEPS_KEY = "result_steps"
#: Object form of a ``result_steps`` item: ``{"step": id, "columns": [display order]}``.
RESULT_STEP_ID_KEY = "step"
RESULT_COLUMNS_KEY = "columns"
#: Rows served per table (the full table stays in the step output / report file).
RESULT_MAX_ROWS = 200
NOT_RUN = "not_run"
NO_TABLE = "no_table"
UNREADABLE = "unreadable"
SUCCEEDED = "succeeded"


def declared_result_entries(definition: dict | None) -> list[tuple[str, list[str] | None]]:
    """``(step id, declared column order or None)`` per ``result_steps`` item, in order
    (``[]`` when the definition declares none). An item is a step id or
    ``{"step": id, "columns": [..]}``; malformed items are skipped here (the install check
    ``pack_checks.check_result_steps`` refuses them)."""
    declared = (definition or {}).get(RESULT_STEPS_KEY)
    if not isinstance(declared, list):
        return []
    out: list[tuple[str, list[str] | None]] = []
    for item in declared:
        if isinstance(item, str) and item:
            out.append((item, None))
        elif isinstance(item, dict) and isinstance(item.get(RESULT_STEP_ID_KEY), str) \
                and item[RESULT_STEP_ID_KEY]:
            columns = item.get(RESULT_COLUMNS_KEY)
            out.append((item[RESULT_STEP_ID_KEY],
                        [str(c) for c in columns] if isinstance(columns, list) else None))
    return out


def declared_result_steps(definition: dict | None) -> list[str]:
    """The step ids ``result_steps`` declares (``[]`` when it declares none)."""
    return [step_id for step_id, _columns in declared_result_entries(definition)]


def _ordered_columns(step_id: str, stored: list[str], declared: list[str] | None
                     ) -> list[str]:
    """Display order: the declared columns first (listed even when the table lacks them —
    logged, cells null), then the table's undeclared columns in stored order."""
    if not declared:
        return stored
    missing = [c for c in declared if c not in stored]
    if missing:
        logger.warning("result step %r declares column(s) %r its table does not have",
                       step_id, missing)
    return [*declared, *(c for c in stored if c not in declared)]


def _table_outputs(step_def: dict) -> list[str]:
    """Names of the ``type: table`` outputs the step's skill spec declares, in order."""
    config = step_def.get("config") if isinstance(step_def.get("config"), dict) else {}
    spec = config.get("skill_spec") if isinstance(config.get("skill_spec"), dict) else {}
    return [str(o["name"]) for o in spec.get("outputs") or []
            if isinstance(o, dict) and o.get("type") == "table" and o.get("name")]


def _pick_table(outputs: Any, declared: list[str]) -> Any | None:
    from .run_summary import _frame_shape

    if _frame_shape(outputs) is not None:
        return outputs
    if not isinstance(outputs, dict):
        return None
    for name in declared:  # a declared table may be EMPTY: a 0-row frame persists as []
        if outputs.get(name) == [] or _frame_shape(outputs.get(name)) is not None:
            return outputs[name]
    for name in sorted(outputs):
        if _frame_shape(outputs[name]) is not None:
            return outputs[name]
    return None


def _read_spilled(ref: dict, limit: int) -> list[dict]:
    """The first ``limit`` records of a spilled frame (TableRef) as JSON-native values."""
    from .perf.table_transport import resolve_ref

    frame = resolve_ref(ref).head(limit)
    return json.loads(frame.to_json(orient="records", date_format="iso"))


def _table(value: Any, limit: int, read_spilled: Callable[[dict, int], list[dict]]
           ) -> tuple[list[str], list[dict], int]:
    """``(columns, first records, full row count)`` of a frame in its persisted form."""
    from .perf import table_transport as tt

    if tt.is_table_ref(value):
        columns = [str(c) for c in value.get("columns") or []]
        return columns, read_spilled(value, limit), int(value.get("rows") or 0)
    if tt.is_frame_envelope(value):
        records = [r for r in value.get("records") or [] if isinstance(r, dict)]
        return [str(c) for c in value.get("columns") or []], records[:limit], len(records)
    columns: dict[str, None] = {}
    for record in value[:limit]:
        columns.update((str(k), None) for k in record)
    return list(columns), value[:limit], len(value)


def result_tables(steps: list[dict], definition: dict | None, *,
                  max_rows: int = RESULT_MAX_ROWS,
                  read_spilled: Callable[[dict, int], list[dict]] = _read_spilled,
                  ) -> list[dict[str, Any]]:
    """The result tables of a run from its ``run_steps`` rows (``list_steps`` order — the
    LAST row of a step id wins) and its pinned definition. Pure apart from
    ``read_spilled`` (reading a spilled frame back from object storage)."""
    declared = declared_result_entries(definition)
    if not declared:
        return []
    step_defs = {str(s.get("id")): s for s in (definition or {}).get("steps") or []
                 if isinstance(s, dict)}
    rows_by_id = {str(r.get("step_id")): r for r in steps}
    out: list[dict[str, Any]] = []
    for step_id, declared_columns in declared:
        step_def = step_defs.get(step_id) or {}
        if not step_def:
            logger.warning("result_steps names %r, which the definition does not have",
                           step_id)
        row = rows_by_id.get(step_id)
        entry: dict[str, Any] = {
            "step_id": step_id, "title": str(step_def.get("title") or step_id),
            "status": str(row.get("status") or NOT_RUN) if row else NOT_RUN,
            "columns": [], "rows": [], "row_count": 0, "truncated": False,
        }
        out.append(entry)
        if entry["status"] != SUCCEEDED:
            continue
        table = _pick_table(row.get("outputs_json"), _table_outputs(step_def))
        if table is None:
            logger.warning("result step %r succeeded without a table output", step_id)
            entry["status"] = NO_TABLE
            continue
        try:
            columns, records, total = _table(table, max_rows, read_spilled)
        except Exception:  # noqa: BLE001 - one unreadable spill must not hide the others
            logger.warning("result step %r: spilled table unreadable", step_id, exc_info=True)
            entry["status"] = UNREADABLE
            continue
        columns = _ordered_columns(step_id, columns, declared_columns)
        entry.update(columns=columns, row_count=total, truncated=total > len(records),
                     rows=[[r.get(c) for c in columns] for r in records])
    return out


def load_results(run_id: str, *, run: dict, store: Any) -> list[dict[str, Any]] | None:
    """The result tables of a stored run, or ``None`` when its pinned definition declares
    no ``result_steps`` (the client then shows no "Kết quả" card)."""
    from .workflow_versions.runtime_load import definition_for_activity

    definition, _source = definition_for_activity(store, str(run.get("workflow_id") or ""),
                                                  run_id=run_id)
    if not declared_result_steps(definition):
        return None
    return result_tables(store.list_steps(run_id), definition)


__all__ = ["RESULT_COLUMNS_KEY", "RESULT_MAX_ROWS", "RESULT_STEPS_KEY", "RESULT_STEP_ID_KEY",
           "declared_result_entries", "declared_result_steps", "load_results",
           "result_tables"]
