"""Reference rewriting through the id map + the dangling-in-source rule (kb-v2-port S4).

Moved out of :mod:`idmap` (file budget) unchanged, except for one generic rule:

**Dangling in the source.** v2 keeps soft references with no FK, and hard-deletes
parents (re-ingest re-creates ``kb_table`` rows under new ids while
``kb_applicability`` still names the old ``table:<id>``). A reference that cannot be
NULLed (FK or NOT NULL) and whose target id does NOT EXIST in the whole v2 table cannot
be migrated by any pass. Such a row is marked :data:`DANGLING`, skipped, and counted per
column (``dangling_in_source`` in the report). The writer, the reconciliation and the
verifier all skip it the same way (one translation, three consumers), so it is never a
mismatch and never a silent drop. A target that DOES exist in v2 but is unmapped is
still an ordering/window bug and fails loud (``MissingParentError``). Existence is
asked of the read-only source connection, batched per target entity; without one (no
``src_conn``) nothing is ever classified dangling — the old fail-loud behaviour.
"""
from __future__ import annotations

from services.runtime.etl_v2.translate import MissingParentError, canonical_value

#: Row marker: a reference of this row names a v2 row that no longer exists in v2.
DANGLING = "\x00etl:dangling-in-source"
#: Ids shown in one error message before truncation (the count is always exact).
_SHOW = 20


class _Unresolved:
    def __repr__(self) -> str:
        return "<unresolved>"


UNRESOLVED = _Unresolved()


def live_rows(rows: list[dict]) -> list[dict]:
    """Rows not marked :data:`DANGLING` (the ones that are migrated / expected)."""
    return [row for row in rows if not row.get(DANGLING)]


def drop_dangling(raw: list, translated: list[dict]) -> tuple[list, list[dict]]:
    """The writer's view: source/translated pairs minus rows marked :data:`DANGLING`."""
    keep = [i for i, row in enumerate(translated) if not row.get(DANGLING)]
    if len(keep) == len(translated):
        return raw, translated
    return [raw[i] for i in keep], [translated[i] for i in keep]


def _settle_hard(spec, maps, rows, column: str, items, stats, label: str) -> None:
    """``items``: ``(row index, target entity, v2 value, failure label, setter)``.

    Dangling in v2 ⇒ mark + count; otherwise the mode decides (check: provisional
    value; write/dry: fail loud) exactly as before."""
    gone: dict[str, set[str]] = {}
    cut: dict[str, set[str]] = {}
    for target in {t for _, t, _, _, _ in items}:
        values = {canonical_value(v) for _, t, v, _, _ in items if t == target}
        cut[target] = maps.excluded(target, values)  # skipped by a v3 requirement
        gone[target] = maps.dangling(target, values - cut[target])
    failed: list[str] = []
    for i, target, value, text, setter in items:
        if canonical_value(value) in cut[target]:
            rows[i][DANGLING] = True
            stats.excluded[column] = stats.excluded.get(column, 0) + 1
            continue
        if canonical_value(value) in gone[target]:
            rows[i][DANGLING] = True
            stats.dangling[column] = stats.dangling.get(column, 0) + 1
            continue
        resolved = maps.unresolved_hard(target, value)
        if resolved is UNRESOLVED:
            failed.append(text)
        else:
            setter(rows[i], resolved)
    if failed:
        _fail(spec, column, label, failed)


def _set(column):
    def setter(row, value):
        row[column] = value
    return setter


def resolve_plain(spec, rows, maps, refs, dst_cols, references, stats) -> None:
    for column, target in refs.items():
        hard = []
        for i, row in enumerate(rows):
            if column not in row or row.get(DANGLING):
                continue
            value = maps.ref(target, row[column], own_entity=spec.entity)
            if value is UNRESOLVED and (column in references or dst_cols[column].not_null):
                hard.append((i, target, row[column], canonical_value(row[column]),
                             _set(column)))
                continue
            if value is UNRESOLVED:
                stats.add_unresolved(column)
                value = None
            row[column] = value
        if hard:
            _settle_hard(spec, maps, rows, column, hard, stats, target)


def resolve_poly(spec, rows, maps, dst_cols, stats) -> None:
    for column, (kind_column, targets) in spec.poly_refs.items():
        hard = []
        for i, row in enumerate(rows):
            target = targets.get(row.get(kind_column))
            if target is None or row.get(column) is None or row.get(DANGLING):
                continue
            value = maps.ref(target, row[column], own_entity=spec.entity)
            if value is UNRESOLVED and dst_cols[column].not_null:
                hard.append((i, target, row[column],
                             f"{row.get(kind_column)}:{canonical_value(row[column])}",
                             _set(column)))
                continue
            if value is UNRESOLVED:
                stats.add_unresolved(column)
                value = None
            row[column] = value
        if hard:
            _settle_hard(spec, maps, rows, column, hard, stats,
                         "/".join(sorted(set(targets.values()))))


def resolve_tokens(spec, rows, maps, stats) -> None:
    """``"<kind>:<digits>"`` subject tokens. An unmapped token fails loud: keeping it
    would name an unrelated v3 row with the same number (silent-wrong)."""
    for column, targets in spec.token_refs.items():
        hard = []
        for i, row in enumerate(rows):
            token = row.get(column)
            if not isinstance(token, str) or ":" not in token or row.get(DANGLING):
                continue
            kind, _, ident = token.partition(":")
            target = targets.get(kind)
            if target is None or not ident.isdigit():
                continue
            value = maps.ref(target, int(ident), own_entity=spec.entity)
            if value is UNRESOLVED:
                hard.append((i, target, int(ident), token, _token_setter(column, kind)))
                continue
            row[column] = f"{kind}:{value}"
        if hard:
            _settle_hard(spec, maps, rows, column, hard, stats,
                         "/".join(sorted(set(targets.values()))))


def _token_setter(column, kind):
    def setter(row, value):
        row[column] = f"{kind}:{value}"
    return setter


def resolve_json(spec, rows, maps, stats) -> None:
    """Ids inside a JSON list of objects (``kb_message.citations``). Unmapped ⇒ null."""
    for column, keys in spec.json_refs.items():
        for row in rows:
            items = row.get(column)
            if not isinstance(items, list):
                continue
            out = []
            for item in items:
                if not isinstance(item, dict):
                    out.append(item)
                    continue
                item = dict(item)
                for key, target in keys.items():
                    if item.get(key) is None:
                        continue
                    value = maps.ref(target, item[key], own_entity=spec.entity)
                    if value is UNRESOLVED:
                        stats.add_unresolved(f"{column}.{key}")
                        value = None
                    item[key] = value
                out.append(item)
            row[column] = out


def _fail(spec, column: str, target: str, values: list[str]) -> None:
    shown = ", ".join(sorted(set(values), key=lambda v: (len(v), v))[:_SHOW])
    raise MissingParentError(
        f"{spec.entity}: {spec.dst_table}.{column} references {target} v2 id(s) that "
        f"were never migrated ({len(values)} row(s): {shown}). Migrate "
        f"the parent first (run its group in the same pass) — the ETL will not keep a v2 "
        f"id that could name an unrelated v3 row."
    )


__all__ = ["DANGLING", "UNRESOLVED", "drop_dangling", "live_rows", "resolve_json", "resolve_plain",
           "resolve_poly", "resolve_tokens"]
