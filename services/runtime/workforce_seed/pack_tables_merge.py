"""Three-way per-cell merge of a pack table (spec pack-sync-skip-older R-7…R-10, #3191).

A pack that ships a NEWER version of a table already in the database used to write its
rows verbatim — a Portal edit (``pack_tables_admin.save_version``) was lost on the next
pack bump. :func:`merge3` builds the rows of the new version from three sides:

* **A** — the pack's rows of the version installed before (``pack_rows_json``, carried
  forward by every Portal edit);
* **B** — the new pack's rows;
* **C** — the rows of the newest version in the database.

A row of A missing from B is removed (the pack dropped it) only when the table declares
``row_key``; under the fallback key it may be an edited row, so it is kept.

Per cell of a matched row: ``A ≠ B`` ⇒ B (the pack changed it); ``A == B`` ⇒ C (the Portal
value stays). Both changed (``A ≠ B``, ``C ∉ {A, B}``) ⇒ B, reported in ``overwritten``.
Structure: a new column / new row of B is added; a row only in C (admin added) is kept;
a row of A that B dropped is removed. No stored A (a version installed before this spec)
⇒ A = B: C is kept entirely, nothing overwritten.

Rows are matched by ``row_key`` (the table's declared key columns) or, absent, by every
scalar column of the earlier table (exact match): a row that cannot be matched is only
added, never edited or removed. Pure — no I/O, no use case known here.
"""
from __future__ import annotations

from typing import Any

#: Column types a fallback key is built from (lists are values, not identity).
SCALAR_TYPES = ("string", "number", "integer", "boolean")
_DEFAULTS: dict[str, Any] = {"string": "", "number": 0, "integer": 0, "boolean": False,
                             "array": [], "account_list": []}


def default_for(kind: str) -> Any:
    """The value a new column takes in a row the pack does not carry (admin-added)."""
    value = _DEFAULTS.get(kind)
    return list(value) if isinstance(value, list) else value


def key_columns(table: dict, old_columns: list[dict]) -> list[str]:
    """``row_key`` of the new table, else every scalar column of the earlier one."""
    declared = table.get("row_key")
    if isinstance(declared, list) and declared:
        return [str(c) for c in declared]
    return [str(c["name"]) for c in old_columns if c.get("type") in SCALAR_TYPES]


def _key(row: dict, keys: list[str]) -> tuple:
    return tuple(repr(row.get(k)) for k in keys)


def _index(rows: list[dict], keys: list[str]) -> dict[tuple, list[dict]]:
    out: dict[tuple, list[dict]] = {}
    for row in rows:
        out.setdefault(_key(row, keys), []).append(row)
    return out


def _take(index: dict[tuple, list[dict]], key: tuple) -> dict | None:
    bucket = index.get(key)
    return bucket.pop(0) if bucket else None


def merge3(table: dict, *, base: list[dict] | None, current: list[dict],
           current_columns: list[dict]) -> dict:
    """``{rows, overwritten, no_base}`` — the merged rows of the new version (columns =
    the pack's), the cells where both sides changed (pack won) as ``{table, key, column}``,
    and whether A was missing (``base is None`` ⇒ A = B)."""
    name, columns, pack_rows = table["name"], table["columns"], table["rows"]
    no_base = base is None
    keys = key_columns(table, current_columns)
    a_index = _index(pack_rows if no_base else base, keys)
    c_index = _index(current, keys)
    merged: list[dict] = []
    overwritten: list[dict] = []
    for b in pack_rows:
        key = _key(b, keys)
        a, c = _take(a_index, key), _take(c_index, key)
        if a is None:  # a new row of the pack (a C row of the same key loses to it)
            merged.append(dict(b))
            continue
        if c is None:  # the admin removed it: stays removed unless the pack changed it
            if any(a.get(k) != b.get(k) for k in b):
                merged.append(dict(b))
            continue
        row = {}
        for col in columns:
            cname = col["name"]
            if cname not in a or a[cname] != b[cname]:
                row[cname] = b[cname]
                if cname in a and cname in c and c[cname] not in (a[cname], b[cname]):
                    overwritten.append({"table": name, "key": _label(b, keys),
                                        "column": cname})
            else:
                row[cname] = c.get(cname, b[cname])
        merged.append(row)
    # rows of A the pack removed — only with a declared row_key: under the fallback key an
    # unmatched A row may be a row the pack EDITED, and an unmatched row is never removed
    declared = bool(table.get("row_key"))
    dropped = {k for k, bucket in a_index.items() if bucket} if declared else set()
    for key, bucket in c_index.items():
        if key in dropped:
            continue
        for c in bucket:  # admin-added rows: kept, shaped to the pack's columns
            merged.append({col["name"]: c[col["name"]] if col["name"] in c
                           else default_for(str(col["type"])) for col in columns})
    return {"rows": merged, "overwritten": overwritten, "no_base": no_base}


def _label(row: dict, keys: list[str]) -> str:
    return ", ".join(f"{k}={row.get(k)}" for k in keys)


__all__ = ["SCALAR_TYPES", "default_for", "key_columns", "merge3"]
