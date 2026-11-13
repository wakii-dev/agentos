"""Shared blackboard-reference primitives for BOTH execution engines.

The Temporal workflow body (``services.runtime.workflow``) and the in-process dev
executor (``services.runtime.executor``) each resolve ``${ref}`` placeholders against
the run's blackboard (``vars_``). This module holds the ONE shared exception type +
literal-detection helper so the two engines fail IDENTICALLY (MR-M / P3-3 parity) —
a required ``${ref}`` that resolves to ``None`` raises the SAME
``UnresolvedReferenceError`` on both engines, catchable by one ``isinstance`` in a
parity test.

Pure stdlib (no Temporal / no DB import) so it is safe to import from the workflow
module's top level without dragging extra dependencies into the deterministic
workflow sandbox.
"""
from __future__ import annotations

from typing import Any

#: ``workflow.patched`` id of the list-index segment in :func:`walk_path` (S1c-fix D-1).
#: Before it, ``${a.items.0.x}`` on a LIST resolved to ``None`` (``getattr(list, "0")``);
#: a guard on such a path was False and the step SKIPPED. A Temporal run recorded before
#: the change must replay that verdict: the body asks the patch ONCE per run and, for an
#: un-patched run only, marks the blackboard with :data:`NO_LIST_INDEX_KEY`.
LIST_INDEX_PATCH = "ref-list-index-v1"

#: Private blackboard key (``vars_``) of a pre-:data:`LIST_INDEX_PATCH` run. Carried in
#: the data both resolvers already receive — the guard is passed through the Temporal
#: sandbox and the body is not, so module state would not be shared between them.
NO_LIST_INDEX_KEY = "_ref_no_list_index"


#: ``workflow.patched`` id of the spilled-table cell read (#1886). A path INTO a table that
#: crossed the activity boundary as a ``TableRef`` handle (``${s.rows.0.col}``) has no value
#: in the workflow body: the rows are in the object store, which only an activity may read.
#: A patched run reads such cells through the ``read_table_cells`` activity before the step
#: that names them (``workflow_table_cells``); a run recorded before the patch replays
#: without that command, and without :data:`TABLE_CELLS_KEY` on its blackboard.
TABLE_CELLS_PATCH = "ref-spilled-table-cells-v1"

#: Private blackboard key: ``{table uri: {path below the table: value}}``. Keyed by the
#: content-addressed uri, so a re-run step's new table never reads the old table's cells.
TABLE_CELLS_KEY = "_table_cells"

#: ``perf.table_transport.TABLE_REF_KIND`` (literal: ``refs`` stays import-free in the
#: Temporal sandbox; ``test_spilled_table_refs`` pins the two equal).
TABLE_REF_KIND = "agentos.table_ref/v1"


def is_row_path(parts: list[str]) -> bool:
    """``True`` when the segments below a table address its rows (``0.col``, ``*.col``),
    not a field of the handle itself (``uri``, ``rows``, ``columns``)."""
    return bool(parts) and (parts[0].isdigit() or parts[0] == PROJECT_SEGMENT)


def table_cell(vars_: Any, table: Any, parts: list[str]) -> tuple[bool, Any]:
    """The value already read for ``parts`` below the spilled ``table``, as
    ``(found, value)``. ``(True, None)`` is a real empty cell, ``(False, None)`` not read."""
    cells = vars_.get(TABLE_CELLS_KEY) if isinstance(vars_, dict) else None
    if not cells or not isinstance(table, dict) or table.get("__kind__") != TABLE_REF_KIND:
        return False, None
    bucket = cells.get(table.get("uri")) or {}
    key = ".".join(parts)
    return (True, bucket[key]) if key in bucket else (False, None)


def spilled_table_at(vars_: Any, path: str) -> tuple[Any, list[str]] | None:
    """``(table, row path)`` when dotted ``path`` goes INTO the rows of a spilled table on
    the blackboard, else ``None``. Pure: it never reads the rows."""
    parts = path.split(".")
    cur = vars_
    for n, part in enumerate(parts):
        if isinstance(cur, dict) and cur.get("__kind__") == TABLE_REF_KIND:
            return (cur, parts[n:]) if is_row_path(parts[n:]) else None
        cur = walk_path(cur, [part])
        if cur is None:
            return None
    return None


def lists_indexable(vars_: Any) -> bool:
    """``False`` only on a pre-patch Temporal run (:data:`NO_LIST_INDEX_KEY` set)."""
    return not (isinstance(vars_, dict) and vars_.get(NO_LIST_INDEX_KEY) is True)


class UnresolvedReferenceError(Exception):
    """MR-M / P3-3: a REQUIRED full-match ``${ref}`` resolved to ``None``.

    Raised (under the ``fail-loud-missing-ref-v1`` patch in the Temporal body / in
    the dev executor for parity) when a step input is exactly ``${ref}`` — its value
    IS a single reference — and that ref resolves to nothing, AND the ref is neither
    optional (``${ref?}``) nor carries a ``|| fallback``. Surfacing it loudly stops a
    step from silently running with a ``None`` it expected to be real data (the old
    behaviour returned ``None`` and the downstream op operated on nothing). In the
    Temporal body it is mapped to a non_retryable ``ApplicationError`` by the
    run-level except (a missing-ref is deterministic — a retry resolves identically).
    """

    def __init__(self, ref: str, *, spilled: dict | None = None) -> None:
        self.ref = ref
        if spilled is not None:  # #1886: the value exists, this path just cannot reach it
            super().__init__(
                f"unresolved required reference ${{{ref}}} — it reads into a table spilled to "
                f"the object store (TableRef {spilled.get('uri')}, {spilled.get('rows')} rows, "
                f"{spilled.get('bytes')} bytes) whose rows were not read before this step; the "
                f"value is not missing. A run started before patch {TABLE_CELLS_PATCH} never "
                f"reads them, so a new run is needed; on a later run a retry will not help: "
                f"the platform did not plan this read, report it as a defect."
            )
            return
        super().__init__(
            f"unresolved required reference ${{{ref}}} — the step input refers to a "
            f"value that is missing/None. Make it optional (${{{ref}?}}) or supply a "
            f"fallback (${{{ref} || 'default'}}) if absence is acceptable."
        )


#: ``perf.table_transport.FRAME_ENVELOPE_KIND`` (literal here: ``refs`` stays import-free —
#: it runs inside the Temporal sandbox; ``test_s1e_conclusions`` pins the two equal).
FRAME_ENVELOPE_KIND = "agentos.frame_envelope/v1"


def walk_path(cur: Any, parts: list[str], *, index_lists: bool = True) -> Any:
    """Follow a dotted path's segments from ``cur`` — the ONE path walk of every
    ``${ref}`` / guard resolver (Temporal body, dev executor, shared guard).

    A segment is a dict key, then an attribute; on a LIST (or tuple) an all-digit
    segment is a 0-based index (``${a.issues.0.key}``, factory S1c-data). A frame-like
    value (``iloc`` + ``columns``, the in-process engine keeps tables as DataFrames
    where the Temporal engine has ``list[dict]``) indexes to that row as a dict, so
    both engines resolve the same path to the same value. A missing key, an index out
    of range or a ``None`` on the way resolves to ``None``; a frame ENVELOPE indexes its
    ``records`` like the list form — the callers' fail-loud
    rules (``UnresolvedReferenceError``) apply unchanged. ``index_lists=False`` (a
    pre-:data:`LIST_INDEX_PATCH` run) keeps the legacy walk: a digit on a list is ``None``.

    A ``*`` segment on a list / table (S2c, column → list) PROJECTS the rest of the path
    over every row: ``${s01.rows.*.employee_id}`` is the list of that column's values —
    the distinct NON-EMPTY values in first-seen order (a key set for a filter argument:
    an empty cell is not a key; a row repeating a key adds nothing). Nothing to project
    (no rows, every value empty) is ``None``, so a required reference fails loud. Same
    patch gate as the index segment (a pre-patch run resolves ``*`` to ``None``).

    A path into a spilled ``TableRef`` reads the cell the body already fetched
    (:func:`table_cell`, #1886) when ``cur`` is the blackboard; not fetched, it is ``None``."""
    root = cur
    for n, p in enumerate(parts):
        found, cell = table_cell(root, cur, parts[n:])
        if found:
            return cell
        if p == PROJECT_SEGMENT and index_lists:
            return _project(cur, parts[n + 1:])
        if isinstance(cur, dict) and p.isdigit() and index_lists \
                and cur.get("__kind__") == FRAME_ENVELOPE_KIND:
            # A table that crossed the activity boundary as a frame ENVELOPE (it carries
            # column lineage, perf.table_transport.frame_to_inline) indexes its records
            # exactly like the plain list form — else ``${s.rows.0.col}`` silently
            # resolved to None (and a ``|| default`` fallback won) (S1e).
            records = cur.get("records") or []
            i = int(p)
            cur = records[i] if i < len(records) else None
        elif isinstance(cur, dict):
            cur = cur.get(p)
        elif isinstance(cur, (list, tuple)) and p.isdigit() and index_lists:
            i = int(p)
            cur = cur[i] if i < len(cur) else None
        elif p.isdigit() and hasattr(cur, "iloc") and hasattr(cur, "columns") \
                and index_lists:
            i = int(p)
            cur = cur.iloc[i].to_dict() if i < len(cur) else None
        else:
            cur = getattr(cur, p, None)
        if cur is None:
            return None
    return cur


#: The projection segment of :func:`walk_path` (``${a.rows.*.col}``).
PROJECT_SEGMENT = "*"


def _rows_of(cur: Any) -> list | None:
    """The rows of a list / frame envelope / frame-like value, else ``None``."""
    if isinstance(cur, dict) and cur.get("__kind__") == FRAME_ENVELOPE_KIND:
        return list(cur.get("records") or [])
    if isinstance(cur, (list, tuple)):
        return list(cur)
    if hasattr(cur, "iloc") and hasattr(cur, "columns") and hasattr(cur, "to_dict"):
        return cur.to_dict(orient="records")
    return None


def _empty(value: Any) -> bool:
    return value is None or (isinstance(value, float) and value != value) or (
        isinstance(value, str) and not value.strip())


def _project(cur: Any, rest: list[str]) -> list | None:
    rows = _rows_of(cur)
    if rows is None:
        return None
    out: list = []
    for row in rows:
        value = walk_path(row, rest) if rest else row
        if not _empty(value) and value not in out:
            out.append(value)
    return out or None


def maybe_literal(token: str) -> tuple[bool, Any]:
    """If ``token`` is a literal (quoted string / number / bool / null), return
    ``(True, value)``; otherwise ``(False, None)`` — it's a dotted lookup path.

    Lets a ``|| 'default'`` (or ``|| 0`` / ``|| false``) fallback resolve to the
    literal instead of being looked up as a (missing) variable path."""
    t = token.strip()
    if len(t) >= 2 and t[0] == t[-1] and t[0] in ("'", '"'):
        return True, t[1:-1]
    low = t.lower()
    if low in ("true", "false"):
        return True, low == "true"
    if low in ("null", "none"):
        return True, None
    try:
        return True, int(t)
    except ValueError:
        pass
    try:
        return True, float(t)
    except ValueError:
        pass
    return False, None
