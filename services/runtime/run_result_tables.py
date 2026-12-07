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
* ``column_sources`` (optional, aligned with ``columns``): ``"page"`` for a column read
  from a web page on the person's machine, else ``null``; absent when unknown
  (:func:`_column_sources`, spec cowork-untrusted-page-content R-5).

Generic on purpose (rules P1.2): no column, domain or use-case name appears here.
"""
from __future__ import annotations

import json
import logging
from dataclasses import dataclass
from typing import Any, Callable

logger = logging.getLogger("agentos.runtime.run_result_tables")

#: Definition-level key: the ordered step ids whose table output is the run's result.
RESULT_STEPS_KEY = "result_steps"
#: Object form of a ``result_steps`` item: ``{"step": id, "columns": [display order]}``.
RESULT_STEP_ID_KEY = "step"
RESULT_COLUMNS_KEY = "columns"
#: Display metadata of an object item (spec chat-run-result-tables §1). ``headline`` and
#: ``key_columns`` are valid on the FIRST item only (the conclusion table).
RESULT_LABELS_KEY = "labels"
RESULT_VALUE_LABELS_KEY = "value_labels"
RESULT_HEADLINE_KEY = "headline"
RESULT_KEY_COLUMNS_KEY = "key_columns"
RESULT_METADATA_KEYS = (RESULT_LABELS_KEY, RESULT_VALUE_LABELS_KEY, RESULT_HEADLINE_KEY,
                        RESULT_KEY_COLUMNS_KEY)
#: Optional bool: show ONLY the declared ``columns`` (undeclared stored columns hidden).
RESULT_COLUMNS_ONLY_KEY = "columns_only"
RESULT_ITEM_KEYS = frozenset({RESULT_STEP_ID_KEY, RESULT_COLUMNS_KEY, RESULT_COLUMNS_ONLY_KEY,
                              *RESULT_METADATA_KEYS})
#: Longest column / value label (characters) — same cap in worker-pack.schema.json.
RESULT_LABEL_MAX_CHARS = 80
#: Most key fields the conclusion table may declare — same cap in the schemas.
RESULT_KEY_COLUMNS_MAX = 8
#: Rows served per table (the full table stays in the step output / report file).
RESULT_MAX_ROWS = 200
NOT_RUN = "not_run"
NO_TABLE = "no_table"
UNREADABLE = "unreadable"
SUCCEEDED = "succeeded"


@dataclass(frozen=True)
class ResultEntry:
    """One ``result_steps`` item as the runtime reads it. ``None`` = not declared (or, for
    a metadata key, declared but invalid — dropped and logged, AD-8)."""

    step_id: str
    columns: list[str] | None = None
    labels: dict[str, str] | None = None
    value_labels: dict[str, dict[str, str]] | None = None
    headline: str | None = None
    key_columns: list[str] | None = None
    columns_only: bool = False


def _is_label(value: Any) -> bool:
    return isinstance(value, str) and bool(value.strip()) \
        and len(value) <= RESULT_LABEL_MAX_CHARS


def _unknown(names: Any, columns: list) -> list:
    return [n for n in names if n not in columns]


def metadata_problems(item: dict, *, first: bool) -> dict[str, str]:
    """``{metadata key: why it is invalid}`` for one object ``result_steps`` item (``{}``
    = all valid). The ONE rule set: the install check raises the first problem, the
    runtime drops exactly the keys named here. ``first`` = the item is ``result_steps[0]``
    (``headline`` / ``key_columns`` belong to the conclusion table only)."""
    present = [k for k in (*RESULT_METADATA_KEYS, RESULT_COLUMNS_ONLY_KEY) if k in item]
    if not present:
        return {}
    columns = item.get(RESULT_COLUMNS_KEY)
    if not isinstance(columns, list) or not columns:
        return {k: f"{k} needs the item's {RESULT_COLUMNS_KEY}" for k in present}
    out: dict[str, str] = {}
    if RESULT_COLUMNS_ONLY_KEY in item and not isinstance(item[RESULT_COLUMNS_ONLY_KEY], bool):
        out[RESULT_COLUMNS_ONLY_KEY] = f"{RESULT_COLUMNS_ONLY_KEY} must be true or false"
    labels = item.get(RESULT_LABELS_KEY)
    if RESULT_LABELS_KEY in item:
        if not isinstance(labels, dict) or not labels \
                or not all(_is_label(v) for v in labels.values()):
            out[RESULT_LABELS_KEY] = (f"{RESULT_LABELS_KEY} must be a non-empty "
                                      f"{{column: label}} (1..{RESULT_LABEL_MAX_CHARS} chars)")
        elif _unknown(labels, columns):
            out[RESULT_LABELS_KEY] = (f"{RESULT_LABELS_KEY} names column(s) "
                                      f"{_unknown(labels, columns)} that "
                                      f"{RESULT_COLUMNS_KEY} does not list")
    values = item.get(RESULT_VALUE_LABELS_KEY)
    if RESULT_VALUE_LABELS_KEY in item:
        if not isinstance(values, dict) or not values or not all(
                isinstance(m, dict) and m and all(isinstance(raw, str) and raw
                                                  and _is_label(v) for raw, v in m.items())
                for m in values.values()):
            out[RESULT_VALUE_LABELS_KEY] = (
                f"{RESULT_VALUE_LABELS_KEY} must be a non-empty {{column: {{raw value: "
                f"label}}}} (non-empty values, labels 1..{RESULT_LABEL_MAX_CHARS} chars)")
        elif _unknown(values, columns):
            out[RESULT_VALUE_LABELS_KEY] = (f"{RESULT_VALUE_LABELS_KEY} names column(s) "
                                            f"{_unknown(values, columns)} that "
                                            f"{RESULT_COLUMNS_KEY} does not list")
    headline = item.get(RESULT_HEADLINE_KEY)
    if RESULT_HEADLINE_KEY in item:
        if not first:
            out[RESULT_HEADLINE_KEY] = f"{RESULT_HEADLINE_KEY} is valid on the first item only"
        elif not isinstance(headline, str) or headline not in columns:
            out[RESULT_HEADLINE_KEY] = (f"{RESULT_HEADLINE_KEY} names column {headline!r} "
                                        f"that {RESULT_COLUMNS_KEY} does not list")
    keys = item.get(RESULT_KEY_COLUMNS_KEY)
    if RESULT_KEY_COLUMNS_KEY in item:
        if not first:
            out[RESULT_KEY_COLUMNS_KEY] = (f"{RESULT_KEY_COLUMNS_KEY} is valid on the first "
                                           "item only")
        elif RESULT_HEADLINE_KEY not in item or RESULT_HEADLINE_KEY in out:
            out[RESULT_KEY_COLUMNS_KEY] = (f"{RESULT_KEY_COLUMNS_KEY} needs a valid "
                                           f"{RESULT_HEADLINE_KEY}")
        elif (not isinstance(keys, list) or not keys or len(keys) > RESULT_KEY_COLUMNS_MAX
              or len(set(map(str, keys))) != len(keys)
              or not all(isinstance(k, str) and k for k in keys)):
            out[RESULT_KEY_COLUMNS_KEY] = (f"{RESULT_KEY_COLUMNS_KEY} must be 1..."
                                           f"{RESULT_KEY_COLUMNS_MAX} distinct column names")
        elif _unknown(keys, columns):
            out[RESULT_KEY_COLUMNS_KEY] = (f"{RESULT_KEY_COLUMNS_KEY} names column(s) "
                                           f"{_unknown(keys, columns)} that "
                                           f"{RESULT_COLUMNS_KEY} does not list")
    return out


def _entry(item: dict, *, first: bool) -> ResultEntry:
    step_id = item[RESULT_STEP_ID_KEY]
    columns = item.get(RESULT_COLUMNS_KEY)
    problems = metadata_problems(item, first=first)
    if problems:  # AD-8: drop the bad keys alone; never log a label / cell value
        logger.warning("result step %r: ignoring invalid display metadata %s",
                       step_id, sorted(problems))

    def ok(key: str) -> Any:
        return item.get(key) if key in item and key not in problems else None

    labels, values, keys = ok(RESULT_LABELS_KEY), ok(RESULT_VALUE_LABELS_KEY), \
        ok(RESULT_KEY_COLUMNS_KEY)
    return ResultEntry(
        step_id=step_id,
        columns=[str(c) for c in columns] if isinstance(columns, list) else None,
        labels=dict(labels) if labels else None,
        value_labels={c: dict(m) for c, m in values.items()} if values else None,
        headline=ok(RESULT_HEADLINE_KEY), key_columns=list(keys) if keys else None,
        columns_only=ok(RESULT_COLUMNS_ONLY_KEY) is True)


def declared_result_entries(definition: dict | None) -> list[ResultEntry]:
    """One :class:`ResultEntry` per ``result_steps`` item, in order (``[]`` when the
    definition declares none). An item is a step id or ``{"step": id, "columns": [..],
    …display metadata}``; malformed items are skipped here, invalid metadata keys dropped
    (the install check ``pack_checks.check_result_steps`` refuses both)."""
    declared = (definition or {}).get(RESULT_STEPS_KEY)
    if not isinstance(declared, list):
        return []
    out: list[ResultEntry] = []
    for index, item in enumerate(declared):
        if isinstance(item, str) and item:
            out.append(ResultEntry(step_id=item))
        elif isinstance(item, dict) and isinstance(item.get(RESULT_STEP_ID_KEY), str) \
                and item[RESULT_STEP_ID_KEY]:
            out.append(_entry(item, first=index == 0))
    return out


def declared_result_steps(definition: dict | None) -> list[str]:
    """The step ids ``result_steps`` declares (``[]`` when it declares none)."""
    return [entry.step_id for entry in declared_result_entries(definition)]


def _metadata(entry: ResultEntry, columns: list[str]) -> dict[str, Any]:
    """The contract's optional display fields — present ONLY when declared (R-8)."""
    out: dict[str, Any] = {}
    if entry.labels:
        out["column_labels"] = [entry.labels.get(c) for c in columns]
    if entry.value_labels:
        out["value_labels"] = entry.value_labels
    if entry.headline:
        out["headline_column"] = entry.headline
    if entry.key_columns:
        out["key_columns"] = entry.key_columns
    return out


#: ``column_sources`` value of a column read from a web page on the person's machine
#: (spec cowork-untrusted-page-content R-5); any other column is ``None``.
PAGE_SOURCE = "page"


def _step_specs(step: dict) -> list[dict]:
    """The skill specs a step runs: its own ``config.skill_spec`` and, for a ``map``, the
    body's ``skill.config.skill_spec`` (P2-09: row-enrich reads pages inside a map)."""
    def spec_of(node: Any) -> Any:
        config = node.get("config") if isinstance(node, dict) else None
        return config.get("skill_spec") if isinstance(config, dict) else None

    body = (step.get("map") or {}).get("body") if isinstance(step.get("map"), dict) else None
    found = (spec_of(step), spec_of(body.get("skill") if isinstance(body, dict) else None))
    return [s for s in found if isinstance(s, dict)]


def _column_sources(definition: dict | None, step_id: str,
                    columns: list[str]) -> list[str | None] | None:
    """``column_sources`` of a result table (spec cowork-untrusted-page-content §Design G):
    ``"page"`` for a column a page reader of the step or of a step in its static lineage
    fills (a profile ``fields[*].name`` or ``__final_url``), else ``None``. ``None`` (send
    no field) when no column is a page column, or a reader profile cannot be loaded —
    never a guess. Name match only: a merge that renames a page column gives ``None``."""
    from . import page_readers
    from .ai.device_step import device_fetch_ops
    from .page_readers.frame import FINAL_URL_COL
    from .tools.mcp_provenance import _lineage

    steps = [s for s in (definition or {}).get("steps") or [] if isinstance(s, dict)]
    wanted = _lineage(steps, step_id) | {step_id}
    readers = {str(op["params"]["page_reader"])
               for step in steps if str(step.get("id")) in wanted
               for spec in _step_specs(step) for op in device_fetch_ops(spec)
               if isinstance(op.get("params"), dict) and op["params"].get("page_reader")}
    if not readers:
        return None
    page_columns = {FINAL_URL_COL}
    for reader in sorted(readers):
        try:
            profile = page_readers.load_profile(reader)
        except (KeyError, ValueError):
            logger.warning("result step %r: page reader %r unreadable, no column_sources",
                           step_id, reader)
            return None
        page_columns.update(str(f.get("name")) for f in profile.get("fields") or []
                            if isinstance(f, dict) and f.get("name"))
    sources = [PAGE_SOURCE if c in page_columns else None for c in columns]
    return sources if PAGE_SOURCE in sources else None


def _ordered_columns(step_id: str, stored: list[str], declared: list[str] | None,
                     columns_only: bool = False) -> list[str]:
    """Display order: the declared columns first (listed even when the table lacks them —
    logged, cells null), then the table's undeclared columns in stored order — unless
    ``columns_only``, which shows the declared columns alone."""
    if not declared:
        return stored
    missing = [c for c in declared if c not in stored]
    if missing:
        logger.warning("result step %r declares column(s) %r its table does not have",
                       step_id, missing)
    if columns_only:
        return list(declared)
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
    for result_entry in declared:
        step_id, declared_columns = result_entry.step_id, result_entry.columns
        step_def = step_defs.get(step_id) or {}
        if not step_def:
            logger.warning("result_steps names %r, which the definition does not have",
                           step_id)
        row = rows_by_id.get(step_id)
        entry: dict[str, Any] = {
            "step_id": step_id, "title": str(step_def.get("title") or step_id),
            "status": str(row.get("status") or NOT_RUN) if row else NOT_RUN,
            "columns": [], "rows": [], "row_count": 0, "truncated": False,
            **_metadata(result_entry, []),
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
        columns = _ordered_columns(step_id, columns, declared_columns,
                                   result_entry.columns_only)
        entry.update(columns=columns, row_count=total, truncated=total > len(records),
                     rows=[[r.get(c) for c in columns] for r in records],
                     **_metadata(result_entry, columns))
        sources = _column_sources(definition, step_id, columns)
        if sources is not None:
            entry["column_sources"] = sources
    return out


#: Definition key (opt-in, hr-07b AD-27): ``true`` ⇒ the run summary counts the rows of each
#: declared result table and a step note names its steps. Absent ⇒ every other workflow keeps
#: its summary exactly as before.
SUMMARY_FROM_RESULTS_KEY = "summary_from_results"


def summary_from_results(definition: dict | None) -> bool:
    return (definition or {}).get(SUMMARY_FROM_RESULTS_KEY) is True


#: Result-table statuses whose ``row_count`` is a fact: a skipped step (its guard said there
#: was nothing to do) truly has 0 rows; a failed / unread / not-run one is left out, never 0.
_COUNTED_STATUSES = frozenset({SUCCEEDED, "skipped"})


def result_counts(steps: list[dict], definition: dict | None) -> dict[str, int]:
    """``{table title: row count}`` of the declared result tables (spec hr-07b AD-27) — the
    run summary's numbers for a workflow with no reconcile / report output, so the person
    sees how many rows each table holds. Reads no spilled rows (the TableRef carries its
    count). A duplicate title gets its step id appended."""
    out: dict[str, int] = {}
    for table in result_tables(steps, definition, max_rows=0,
                               read_spilled=lambda _ref, _limit: []):
        if table["status"] not in _COUNTED_STATUSES:
            continue
        name = table["title"] if table["title"] not in out \
            else f"{table['title']} ({table['step_id']})"
        out[name] = int(table["row_count"])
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


__all__ = ["RESULT_COLUMNS_KEY", "RESULT_COLUMNS_ONLY_KEY", "RESULT_HEADLINE_KEY",
           "RESULT_ITEM_KEYS", "RESULT_KEY_COLUMNS_KEY", "RESULT_KEY_COLUMNS_MAX",
           "RESULT_LABELS_KEY",
           "PAGE_SOURCE", "RESULT_LABEL_MAX_CHARS", "RESULT_MAX_ROWS", "RESULT_METADATA_KEYS",
           "RESULT_STEPS_KEY", "RESULT_STEP_ID_KEY", "RESULT_VALUE_LABELS_KEY",
           "ResultEntry", "declared_result_entries", "declared_result_steps",
           "SUMMARY_FROM_RESULTS_KEY", "load_results", "metadata_problems", "result_counts",
           "result_tables", "summary_from_results"]
