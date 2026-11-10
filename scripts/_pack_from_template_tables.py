"""Authored tables of a pack overlay (``--finish`` of ``scripts/pack_from_template.py``).

A table the overlay names is new, or, with ``"extends": true``, author data on top of a table
the generator owns (spec ams-inc-08-1-aegis R-10): new columns with the ``default`` the generated
rows take, new rows filling every column, at the author's version. The generated rows stay as
generated, so the draft stays reproducible from the template. Anything else fails loud.
"""
from __future__ import annotations

import copy

_EXTENSION_KEYS = {"name", "extends", "version", "columns", "rows"}


def _extend(table: dict, entry: dict, where: str, error: type[Exception]) -> dict:
    extra = sorted(set(entry) - _EXTENSION_KEYS)
    if extra:
        raise error(f"{where}: {extra} is not an authored value; allowed "
                    f"{sorted(_EXTENSION_KEYS)}")
    added = copy.deepcopy(entry.get("columns") or [])
    if not entry.get("version") or any("default" not in c for c in added):
        raise error(f"{where}: an extension needs a version and a default per new column")
    defaults = {c["name"]: c.pop("default") for c in added}
    columns = [*table["columns"], *added]
    names = {c["name"] for c in columns}
    rows = [{**r, **copy.deepcopy(defaults)} for r in table["rows"]]
    for row in entry.get("rows") or []:
        if set(row) != names:
            raise error(f"{where}: row {row!r} must fill exactly {sorted(names)}")
        rows.append(copy.deepcopy(row))
    return {**table, "version": entry["version"], "columns": columns, "rows": rows}


def author_tables(generated: list, authored: list, stem: str, error: type[Exception]) -> list:
    """The generated tables (extended where the overlay says so) + the new authored ones."""
    by_name = {t["name"]: t for t in generated}
    extensions = {t["name"]: t for t in authored if t.get("extends")}
    clash = sorted(t["name"] for t in authored if t["name"] in by_name and not t.get("extends"))
    if clash:
        raise error(f"{stem}.pack.tables: {clash} is a generated table")
    stray = sorted(set(extensions) - set(by_name))
    if stray:
        raise error(f"{stem}.pack.tables: {stray} extends no generated table")
    out = [_extend(t, extensions[t["name"]], f"{stem}.pack.tables.{t['name']}", error)
           if t["name"] in extensions else t for t in generated]
    return [*out, *(copy.deepcopy(t) for t in authored if t["name"] not in by_name)]


__all__ = ["author_tables"]
