"""DataFrame-fixture synthesis internals for ``sample_data_generator``.

Split out of ``sample_data_generator.py`` (file-size guardrail). These helpers
build REAL pandas frames from a validated ``agent_spec`` so the live ``/trial``
endpoint runs an HONEST contract trial through the interpreter:

- ``_collect_columns`` — the columns the spec's operations actually touch
  (dedupe keys, rename sources, cast targets, predicate columns, declared schema);
- ``_synthesize_input`` — a frame (or ``file[]`` list) carrying clean rows PLUS a
  deliberately-dirty row (null in the dropped column, a droppable status literal,
  a duplicate key) so cleaning + dedupe have work and the acceptance criteria
  (``nulls==0``, ``max_count==1``) are NON-vacuously asserted.

No fixture is fabricated when the pipeline has nothing to clean: a dirty row is
injected only when a null-drop or a status-literal drop will actually remove it,
so an unrelated output-schema check can't be falsely tripped.
"""
from __future__ import annotations

import re
from typing import Any

import pandas as pd

# Identifier token in an `expr:` predicate (column reference). Engine forbids
# leading-underscore names, so the bare-word grab is safe for column discovery.
_IDENT_RE = re.compile(r"[A-Za-z][A-Za-z0-9_]*")
# Quoted string literals inside a predicate — their CONTENTS are values, not
# column references (e.g. ``status == 'CANCELLED'`` must not mint a ``CANCELLED``
# column). Stripped before tokenizing.
_STR_LITERAL_RE = re.compile(r"'[^']*'|\"[^\"]*\"")
# Leading ``expr:`` prefix on a predicate — a marker, not a column. Mirrors
# ``operations._predicate.strip_expr_prefix`` so the two stay in lock-step.
_EXPR_PREFIX = "expr:"
# expr helpers / keywords that are NOT column references.
_EXPR_NON_COLUMNS = frozenset(
    {"null", "None", "True", "False", "and", "or", "not", "in",
     "nulls", "max_count", "n_unique", "n_rows", "min_val", "max_val",
     "sum_val", "mean_val", "count", "len", "expr"}
)
# ``<col> == '<value>'`` (or ``==`` reversed) — extract the dropped literal for a
# status/state column so the dirty row carries the exact value the spec drops.
_EQ_LITERAL_RE = re.compile(
    r"\b([A-Za-z][A-Za-z0-9_]*)\s*==\s*'([^']*)'"
    r"|'([^']*)'\s*==\s*\b([A-Za-z][A-Za-z0-9_]*)"
)


def _predicate_columns(predicate: Any) -> list[str]:
    """Column references in a row predicate, excluding the ``expr:`` marker,
    keywords/helpers, and the CONTENTS of quoted string literals."""
    text = str(predicate or "").strip()
    if text.startswith(_EXPR_PREFIX):
        text = text[len(_EXPR_PREFIX):]
    # Drop string-literal contents so a value like 'CANCELLED' is not mistaken
    # for a column. (Replace with a space to keep surrounding tokens separated.)
    text = _STR_LITERAL_RE.sub(" ", text)
    cols: list[str] = []
    for ident in _IDENT_RE.findall(text):
        if ident not in _EXPR_NON_COLUMNS and ident not in cols:
            cols.append(ident)
    return cols


#: Per-column synthesizer. Each returns a list of length ``n`` (clean values),
#: keyed by a lowercase column-name hint. Falls back to a string column.
def _clean_values(col: str, n: int) -> list[Any]:
    c = col.lower()
    if c.endswith("_id") or c in ("id", "txn_id", "key"):
        return [f"T{i:04d}" for i in range(1, n + 1)]
    if "amount" in c or "amt" in c or "total" in c or "sum" in c or "value" in c:
        return [round(100.0 + i * 13.5, 2) for i in range(n)]
    if "date" in c or "ngay" in c:
        return [f"{((i % 28) + 1):02d}/0{(i % 9) + 1}/2026" for i in range(n)]
    if "status" in c or "state" in c:
        cycle = ["OK", "OK", "PENDING"]
        return [cycle[i % len(cycle)] for i in range(n)]
    if "email" in c:
        return [f"user{i}@example.com" for i in range(n)]
    return [f"{col}_{i}" for i in range(n)]


def _collect_columns(spec: dict, input_name: str) -> tuple[list[str], dict[str, str]]:
    """Discover the columns a spec's operations expect on ``input_name``.

    Returns ``(columns, rename_back)`` where ``rename_back`` maps a renamed
    TARGET column to its SOURCE name, so a ``rename`` op's source columns are
    materialised in the input frame (the op then renames them as designed).
    """
    # Columns required by an op BEFORE any rename touches them — these MUST exist
    # in the raw input under their own name (e.g. a ``merge`` dedupe_key, a
    # ``cast`` field, a predicate column). Ordering matters: a rename that targets
    # an already-required column would collide (pandas duplicate column), so we do
    # NOT materialise that rename's source — the required column is fed directly
    # and the rename becomes a no-op (its source absent), which is honest.
    required: list[str] = []          # columns fed under their own name
    rename_back: dict[str, str] = {}  # target -> source (rename map, reversed)

    def _add(col: Any) -> None:
        # Tolerant of the shapes the op params carry (a missing ``field`` is None, a numeric
        # column label is an int) — coerce once here so every branch below can stay terse.
        if not isinstance(col, str):
            col = str(col) if col not in (None, "") else ""
        if col and col not in required:
            required.append(col)

    for op in spec.get("operations", []) or []:
        kind = op.get("kind")
        params = op.get("params") or {}
        if kind == "merge":
            for k in params.get("dedupe_key") or []:
                _add(k)
            for k in params.get("join_key") or []:
                _add(k)
        elif kind == "transform":
            for rule in params.get("rules") or []:
                rtype = rule.get("type")
                if rtype == "rename":
                    for src, tgt in (rule.get("map") or {}).items():
                        rename_back.setdefault(tgt, src)
                elif rtype in ("cast", "fill"):
                    _add(rule.get("field"))
                elif rtype in ("drop_rows", "keep_rows"):
                    for ident in _predicate_columns(rule.get("predicate")):
                        _add(ident)
                    # Q3 Depth-2: a structured filter rule references columns via
                    # conditions[].column (no predicate) — include them so the
                    # synthesized input frame carries every column the executor reads.
                    for c in rule.get("conditions") or []:
                        if isinstance(c, dict) and isinstance(c.get("column"), str) and c["column"].strip():
                            _add(c["column"].strip())
                elif rtype == "dedupe":
                    for k in rule.get("key") or []:
                        _add(k)
        elif kind == "reconcile":
            for k in params.get("key") or []:
                _add(k)
            for f in params.get("compare_fields") or []:
                _add(f)
        # spec trial-sample-grounding R-3: every op that READS a column must contribute it,
        # else the synthesized frame silently lacks it and the op fails with "column absent"
        # — an error that blames the user's (correct) mapping. ``aggregate`` was the miss that
        # surfaced the bug; the rest are the same shape and would have failed next.
        elif kind == "aggregate":
            for k in params.get("group_by") or []:
                _add(k)
            for agg in params.get("aggregations") or []:
                if isinstance(agg, dict):
                    _add(agg.get("field"))
        elif kind == "pivot":
            for role in ("index", "columns", "values"):
                for k in params.get(role) or []:
                    _add(k)
        elif kind == "unpivot":
            for role in ("id_vars", "value_vars"):
                for k in params.get(role) or []:
                    _add(k)
        elif kind == "derive_column":
            for k in params.get("group_key") or params.get("group_by") or []:
                _add(k)
            # ``derivations`` (alias ``rules``) — the expr reads existing columns; the ``as``
            # target is PRODUCED by the op, so it must never be fed as an input column.
            derivations = params.get("derivations") or params.get("rules") or []
            produced = {
                str(d.get("as")) for d in derivations
                if isinstance(d, dict) and d.get("as")
            }
            for d in derivations:
                if not isinstance(d, dict):
                    continue
                for ident in _predicate_columns(d.get("expr")):
                    if ident not in produced:
                        _add(ident)
                # A lookup derivation names its source column directly.
                if isinstance(d.get("column"), str) and d["column"] not in produced:
                    _add(d["column"])

    # Declared output-schema columns are the FINAL (post-transform) targets. A
    # schema column that is the target of a rename is produced by that rename, so
    # we feed its source; otherwise it must exist in the input directly.
    schema_cols: list[str] = []
    for out in spec.get("outputs", []) or []:
        for col in (out.get("schema") or {}).keys():
            if col not in schema_cols:
                schema_cols.append(col)

    materialised: list[str] = list(required)
    # Add rename SOURCES only when the target is not already a required column
    # (avoids the duplicate-column collision described above).
    for tgt, src in rename_back.items():
        if tgt in required:
            continue  # required directly; rename stays a no-op
        if src not in materialised:
            materialised.append(src)
    # Schema columns not yet covered (directly required, or supplied via a rename
    # source) must be present in the raw input.
    for col in schema_cols:
        if col in materialised:
            continue
        if col in rename_back and rename_back[col] not in required:
            continue  # produced by a rename whose source we already added
        materialised.append(col)

    # spec trial-sample-grounding R-3 / OQ-2 = 2-B: an EMPTY result is the honest answer and
    # is returned as such. The previous fallback here invented ``["txn_id", "amount"]`` —
    # columns unrelated to the op-chain — which made the very next op fail with "column
    # absent" and blamed the user's mapping for missing input data. The refusal is raised by
    # :func:`synthesize_input` (the point where a frame would actually be fabricated), so this
    # discovery helper stays pure and its callers/tests keep a stable contract.
    return materialised, rename_back


def _build_frame(columns: list[str], n: int) -> pd.DataFrame:
    return pd.DataFrame({c: _clean_values(c, n) for c in columns})


def _dirty_row(
    columns: list[str],
    null_col: str | None,
    status_drop: tuple[str, str] | None = None,
) -> dict[str, Any]:
    """A row engineered to be dropped by a clean pipeline:

    - a null in ``null_col`` (drop_rows on ``col == null``);
    - a droppable status literal (drop_rows on ``status == '<value>'``), supplied
      as ``status_drop = (column, value)`` extracted from the actual predicate so
      the dirty value matches whatever the spec drops (not a hard-coded guess).

    ``null_col`` is the column the pipeline checks for null (a merge dedupe key
    or a ``drop_rows`` predicate column). When BOTH are None, no dirty signal is
    injected — the caller must only request a dirty row when there IS cleaning
    work, so the no_nulls/invariant acceptance is non-vacuously asserted.
    """
    drop_col, drop_val = status_drop if status_drop else (None, None)
    row: dict[str, Any] = {}
    for c in columns:
        if null_col is not None and c == null_col:
            row[c] = None
        elif drop_col is not None and c == drop_col:
            row[c] = drop_val
        else:
            vals = _clean_values(c, 1)
            row[c] = vals[0]
    return row


def _key_columns(spec: dict) -> set[str]:
    """Merge dedupe keys — the columns a null-in-key drop targets (used to pick
    where a NULL dirty value goes; kept separate from dedupe-key discovery so we
    never null a key the pipeline does not null-drop)."""
    keys: set[str] = set()
    for op in spec.get("operations", []) or []:
        params = op.get("params") or {}
        if op.get("kind") == "merge":
            for k in params.get("dedupe_key") or []:
                keys.add(k)
    return keys


def _dedupe_keys(spec: dict) -> list[str]:
    """Every column the pipeline deduplicates on — a merge ``dedupe_key`` OR a
    transform ``dedupe`` rule ``key``. Order-preserving. Used to inject a
    DUPLICATE row so a ``max_count(key) == 1`` invariant is asserted
    non-vacuously even when the dedup is a transform-level rule (not a merge).
    A duplicate of a clean key is collapsed by dedup leaving one clean value, so
    — unlike a null — it can never falsely trip a no_nulls/schema check."""
    keys: list[str] = []
    for op in spec.get("operations", []) or []:
        params = op.get("params") or {}
        kind = op.get("kind")
        if kind == "merge":
            for k in params.get("dedupe_key") or []:
                if k not in keys:
                    keys.append(k)
        elif kind == "transform":
            for rule in params.get("rules") or []:
                if rule.get("type") == "dedupe":
                    for k in rule.get("key") or []:
                        if k not in keys:
                            keys.append(k)
    return keys


def _null_drop_columns(spec: dict) -> list[str]:
    """Columns the cleaning pipeline checks against null in a ``drop_rows`` /
    ``keep_rows`` predicate (e.g. ``txn_id == null``). Order-preserving so the
    dirty row can null the FIRST such column — giving the ``no_nulls`` / invariant
    acceptance real work even when the spec has no merge dedupe key."""
    cols: list[str] = []
    for op in spec.get("operations", []) or []:
        if op.get("kind") != "transform":
            continue
        for rule in (op.get("params") or {}).get("rules") or []:
            if rule.get("type") not in ("drop_rows", "keep_rows"):
                continue
            predicate = str(rule.get("predicate") or "")
            # Only treat a predicate column as null-targetable when the predicate
            # actually references ``null`` (so we don't null a column the spec
            # never null-filters, which could falsely fail an output-schema check).
            if "null" not in predicate.lower():
                continue
            for pc in _predicate_columns(predicate):
                if pc not in cols:
                    cols.append(pc)
    return cols


def _dirty_null_column(spec: dict, columns: list[str], key_cols: set[str]) -> str | None:
    """Pick the column whose null/cancelled row the pipeline will actually drop:
    a merge dedupe key first, else a ``drop_rows`` null-checked column. Returns
    None when neither exists (no cleaning work → no point injecting a null)."""
    if key_cols:
        kc = next(iter(key_cols))
        if kc in columns:
            return kc
    for c in _null_drop_columns(spec):
        if c in columns:
            return c
    return None


def _status_drop_value(spec: dict, columns: list[str]) -> tuple[str, str] | None:
    """Return ``(column, value)`` for a ``drop_rows: <status_col> == '<value>'``
    predicate so a dirty row can carry the EXACT droppable literal (not a guessed
    'CANCELLED'). Only ``drop_rows`` is honoured — a ``keep_rows`` literal is the
    KEEP value, not a drop value, so injecting it would survive into the output."""
    status_cols = {c for c in columns if c.lower() in ("status", "state")}
    if not status_cols:
        return None
    for op in spec.get("operations", []) or []:
        if op.get("kind") != "transform":
            continue
        for rule in (op.get("params") or {}).get("rules") or []:
            if rule.get("type") != "drop_rows":
                continue
            predicate = str(rule.get("predicate") or "")
            if predicate.strip().startswith(_EXPR_PREFIX):
                predicate = predicate.strip()[len(_EXPR_PREFIX):]
            for m in _EQ_LITERAL_RE.finditer(predicate):
                col = m.group(1) or m.group(4)
                val = m.group(2) if m.group(2) is not None else m.group(3)
                if col in status_cols:
                    return col, val
    return None


def _merge_expected_parts(spec: dict) -> int | None:
    for op in spec.get("operations", []) or []:
        if op.get("kind") == "merge":
            ep = (op.get("params") or {}).get("expected_parts")
            if isinstance(ep, int) and ep > 0:
                return ep
    return None


def synthesize_input(
    spec: dict, inp: dict, *, rows: int, required_columns: "list[str] | None" = None,
) -> Any:
    """Build a DataFrame (or list of DataFrames for ``file[]``/``table[]``).

    ``required_columns`` (spec trial-sample-grounding OQ-3 = 3-A) are columns a DOWNSTREAM
    consumer will read off this input's output. They are ESSENTIAL for a source agent: an
    ingest agent's only op is an identity ``merge/concat``, so it can never discover a column
    on its own — every column its consumer needs (a group key, an aggregation field) lives in
    the consumer's spec. Without this the frame is column-less and the consumer fails with
    "column absent", pointing the user at their own correct configuration.

    Raises :class:`FixtureSynthUnavailable` when no column can be derived at all. Fabricating
    placeholder columns instead (the old behaviour) produced a misleading downstream error.
    """
    name = inp.get("name", "input")
    itype = (inp.get("type") or "table").lower()
    columns, _rename_back = _collect_columns(spec, name)
    # Consumer-required columns are appended (order-preserving, no duplicates) so a column the
    # agent already discovered keeps its position — a duplicate label would make pandas build
    # a two-column frame under one name, the same collision ``rename_back`` guards against.
    for col in required_columns or []:
        if isinstance(col, str) and col and col not in columns:
            columns.append(col)
    if not columns:
        from .trial_input_errors import FixtureSynthUnavailable

        raise FixtureSynthUnavailable.for_input(
            str(name), agent_name=str(spec.get("name") or spec.get("agent_id") or ""),
        )
    key_cols = _key_columns(spec)
    # Columns the pipeline dedups on (merge dedupe_key OR transform dedupe rule) —
    # drives the DUPLICATE row so max_count(key)==1 is non-vacuous even for a
    # transform-level dedupe; restricted to columns actually present in the input.
    dedupe_keys = [k for k in _dedupe_keys(spec) if k in columns]
    # Column the pipeline will null-drop (merge key or drop_rows null-checked col).
    null_col = _dirty_null_column(spec, columns, key_cols)
    # (column, value) the pipeline drops by status literal, if any.
    status_drop = _status_drop_value(spec, columns)
    # A dirty row is worth injecting only when the pipeline will actually act on
    # it — a null-drop or a status-literal drop — so that the no_nulls / invariant
    # acceptance is non-vacuously asserted. (Dedupe work is covered by the dup row.)
    inject_dirty = null_col is not None or status_drop is not None

    is_multi = itype.endswith("[]") or itype in ("file[]", "files", "table[]")
    if is_multi:
        parts = _merge_expected_parts(spec) or 2
        frames: list[pd.DataFrame] = []
        # Distribute clean rows across parts; seed a duplicate key + dirty rows so
        # dedupe AND cleaning both have something to do.
        per = max(1, rows // parts)
        running = 0
        for p in range(parts):
            frame = _build_frame(columns, per)
            # Re-key so ids are globally unique except for one deliberate dup.
            if dedupe_keys:
                kc = dedupe_keys[0]
                if kc in frame.columns:
                    frame[kc] = [f"T{running + i:04d}" for i in range(1, per + 1)]
            running += per
            # First part gets a duplicate-of-previous key (if dedupe) + a dirty row.
            if p == 0:
                extras: list[pd.DataFrame] = []
                if dedupe_keys:
                    dup = _build_frame(columns, 1)
                    kc = dedupe_keys[0]
                    if kc in dup.columns:
                        dup[kc] = ["T0001"]  # duplicates first clean key
                    extras.append(dup)
                if inject_dirty:
                    extras.append(pd.DataFrame([_dirty_row(columns, null_col, status_drop)]))
                if extras:
                    frame = pd.concat([frame, *extras], ignore_index=True)
            frames.append(frame)
        return frames

    # Single table input.
    frame = _build_frame(columns, rows)
    extras: list[pd.DataFrame] = []
    if dedupe_keys:
        extras.append(frame.iloc[[0]].copy())  # duplicate key → dedupe has work
    if inject_dirty:
        extras.append(pd.DataFrame([_dirty_row(columns, null_col, status_drop)]))
    if extras:
        frame = pd.concat([frame, *extras], ignore_index=True)
    return frame


__all__ = [
    "synthesize_input",
    "_collect_columns",
    "_status_drop_value",
    "_predicate_columns",
    "_clean_values",
    "_dirty_row",
    "_key_columns",
    "_dedupe_keys",
    "_merge_expected_parts",
]
