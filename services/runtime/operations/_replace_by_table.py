"""``replace_by_table`` derivation of ``derive_column`` — rewrite phrases of a text column
from a reference table of ``(from, to)`` pairs (spec hr-12-bhxh-decrease-resigned R-17).

Harness: **Context** (the pairs are pack-table DATA a business owner edits — never code).
Generic: nothing here knows an address, a province or a form.

Derivation shape (inside ``derive_column`` ``derivations``)::

    {"op": "replace_by_table", "column": <source col>, "as": <output col, may equal column>,
     "table": <definition input holding the pairs>, "from": <col>, "to": <col>}

``table`` names a definition INPUT (bound by the usage, e.g. ``${table.<name>}``) read from
the interpreter blackboard — the same path ``detect`` ``checks_table`` reads a rule table.

Matching rules (deterministic, one pass, left to right):

* at each position the LONGEST matching ``from`` wins (ties: table order);
* whole phrase only: the character before and after a match is the cell edge or a
  non-letter/digit (Unicode-aware; a combining mark counts as part of a letter, so a
  decomposed Vietnamese letter is never split);
* text a replacement produced is never re-scanned (no chained replacement);
* already-target text is kept: where a pair's ``to`` contains its own ``from`` (an
  expansion, e.g. ``X`` → ``Thành phố X``) and the cell already reads that ``to`` at the
  scan position (whole phrase), the span is copied as-is — so the derivation is idempotent
  for such pairs; a longer ``from`` match at the same position still wins;
* a null / empty / non-text cell, and a text cell with no match, are returned unchanged
  (the same object — byte-identical).

Matching is exact on code points (no case folding, no Unicode normalisation).

A table row whose ``from`` AND ``to`` are both blank (null / empty / spaces) is not a pair
and is skipped — a sheet may hold two pair tables side by side, the shorter one leaving
blank cells under it.

Fail loud (:class:`OperationError` naming the table / column): the named input absent or
not a table, the ``from`` / ``to`` column absent, a blank ``from`` (with a ``to``), a null
``to`` (with a ``from``), the same ``from`` with two different ``to``, the source column
absent from the rows.
"""

from __future__ import annotations

import unicodedata
from typing import Any

import pandas as pd

from .base import OpContext, OperationError

OP = "replace_by_table"
KEYS = ("column", "table", "from", "to")
_KIND = "derive_column"


def _wordish(ch: str) -> bool:
    return ch.isalnum() or unicodedata.category(ch).startswith("M")


def _edge(text: str, start: int, end: int) -> bool:
    """``text[start:end]`` is a whole phrase: bounded by the edges or non-letter/digit."""
    return ((start == 0 or not _wordish(text[start - 1]))
            and (end == len(text) or not _wordish(text[end])))


def _null(value: Any) -> bool:
    if value is None:
        return True
    try:
        return bool(pd.isna(value))
    except (TypeError, ValueError):
        return False


def _blank(value: Any) -> bool:
    return _null(value) or (isinstance(value, str) and not value.strip())


def validate_spec(spec: dict, out_name: str) -> dict:
    """The planned descriptor of one ``replace_by_table`` derivation (fail-closed)."""
    extra = set(spec) - {"op", "as", *KEYS}
    if extra:
        raise OperationError(f"derivation {out_name!r} ({OP}) has unknown keys {sorted(extra)}",
                             kind=_KIND)
    for key in KEYS:
        if not isinstance(spec.get(key), str) or not spec[key].strip():
            raise OperationError(f"derivation {out_name!r} ({OP}) needs a non-empty string "
                                 f"{key!r}", kind=_KIND)
    if spec["from"] == spec["to"]:
        raise OperationError(f"derivation {out_name!r} ({OP}): 'from' and 'to' must be two "
                             "different columns", kind=_KIND)
    return {"op": OP, **{key: spec[key] for key in KEYS}}


def load_pairs(vec: dict, out_name: str, ctx: OpContext) -> list[tuple[str, str]]:
    """The ``(from, to)`` pairs of the named table input, longest ``from`` first."""
    from ._rule_rows import RuleRowsError, table_records

    name, src, dst = vec["table"], vec["from"], vec["to"]
    blackboard = ctx.extra.get("_blackboard") or {}
    if name not in blackboard or blackboard[name] is None:
        raise OperationError(f"derivation {out_name!r} ({OP}): table {name!r} is not bound "
                             f"(bound inputs: {sorted(map(str, blackboard))})", kind=_KIND)
    value = blackboard[name]
    try:
        rows = table_records(value)
    except RuleRowsError as exc:
        raise OperationError(f"derivation {out_name!r} ({OP}): table {name!r} is not a table "
                             f"({type(value).__name__})", kind=_KIND) from exc
    bad = next((pos for pos, row in enumerate(rows, start=1) if not isinstance(row, dict)), None)
    if bad is not None:  # a list input of non-records is not a table
        raise OperationError(f"derivation {out_name!r} ({OP}): table {name!r} row {bad} is not "
                             f"a record ({type(rows[bad - 1]).__name__})", kind=_KIND)
    columns = list(getattr(value, "columns", [])) or sorted({k for r in rows for k in r})
    missing = [c for c in (src, dst) if c not in columns] if rows or columns else [src, dst]
    if missing:
        raise OperationError(f"derivation {out_name!r} ({OP}): table {name!r} has no column(s) "
                             f"{missing} (columns: {columns})", kind=_KIND)
    pairs: dict[str, str] = {}
    for pos, row in enumerate(rows, start=1):
        old, new = row.get(src), row.get(dst)
        if _blank(old) and _blank(new):  # no pair on this row (two tables side by side)
            continue
        if _null(old) or not isinstance(old, str) or not old.strip():
            raise OperationError(f"derivation {out_name!r} ({OP}): table {name!r} row {pos} has "
                                 f"a blank or non-text {src!r}", kind=_KIND)
        if _null(new):
            raise OperationError(f"derivation {out_name!r} ({OP}): table {name!r} row {pos} has "
                                 f"a null {dst!r}", kind=_KIND)
        new = str(new)
        if pairs.get(old, new) != new:
            raise OperationError(f"derivation {out_name!r} ({OP}): table {name!r} maps {old!r} "
                                 f"to both {pairs[old]!r} and {new!r}", kind=_KIND)
        pairs.setdefault(old, new)
    # stable sort: longest first, ties keep table order (deterministic)
    return sorted(pairs.items(), key=lambda kv: -len(kv[0]))


def replace_text(text: str, pairs: list[tuple[str, str]]) -> str:
    """One left-to-right pass of ``pairs`` (longest ``from`` first) over ``text``."""
    if not text:
        return text
    # already-target spans: an expansion pair whose ``to`` contains its own ``from``
    kept = sorted({dst for src, dst in pairs if src in dst and src != dst}, key=len,
                  reverse=True)
    out: list[str] = []
    pos, plain, changed = 0, 0, False
    size = len(text)
    while pos < size:
        if pos and _wordish(text[pos - 1]):  # a phrase cannot start inside a word
            pos += 1
            continue
        hit = next(((src, dst) for src, dst in pairs if text.startswith(src, pos)
                    and _edge(text, pos, pos + len(src))), None)
        keep = next((dst for dst in kept if text.startswith(dst, pos)
                     and _edge(text, pos, pos + len(dst))), None)
        if keep is not None and (hit is None or len(keep) >= len(hit[0])):
            pos += len(keep)  # copied as-is with the plain text around it
            continue
        if hit is None:
            pos += 1
            continue
        out.append(text[plain:pos])
        out.append(hit[1])
        pos += len(hit[0])
        plain, changed = pos, True
    if not changed:
        return text
    out.append(text[plain:])
    return "".join(out)


def apply(df: pd.DataFrame, vec: dict, out_name: str, ctx: OpContext) -> pd.Series:
    """The derived column: ``vec['column']`` with every cell rewritten by the table."""
    column = vec["column"]
    if column not in df.columns:
        raise OperationError(f"derivation {out_name!r} ({OP}) references absent column "
                             f"{column!r} (available columns: {list(df.columns)})", kind=_KIND)
    pairs = load_pairs(vec, out_name, ctx)
    source = df[column]
    values = [replace_text(v, pairs) if isinstance(v, str) else v for v in source.tolist()]
    return pd.Series(values, index=df.index, dtype=source.dtype)


__all__ = ["KEYS", "OP", "apply", "load_pairs", "replace_text", "validate_spec"]
