"""Header ranking + the EXACT columns an op emits — the column model the composer grounds on.

Split out of ``_synth_params`` (R-6 / G-5): that module sat at **498/500 LOC with no legacy
baseline**, so rules §6.2 ("split BEFORE commit", never grow) makes a split the precondition
for adding any code there. The cut is the one T-1 proposed in
``docs/_handoff/v3-stage3-unblock-T-1-done.md`` §6 IR-3: everything about *which columns
exist where* moves here, while ``_synth_params`` keeps *which params a rule becomes*.

Pure + deterministic, no I/O, no pandas — so it can never cycle with the operations layer.

Two contracts live here and they are deliberately DIFFERENT, which is why they are not
merged:

* :func:`columns_after_op` — **exact**. Used to GENERATE a predicate, so ``None`` ("cannot
  state the columns exactly") is the honest answer for an unmodelled reshape and the caller
  falls back to the scaffold + the activate gate.
* ``intake_column_check.produced_columns`` — **permissive**. Used by a GATE, so it
  over-credits on purpose and a gate can never false-positive.

The token tuples rank REAL headers; they never contribute a name. A column an op references
is therefore always one the data actually has.
"""
from __future__ import annotations

import re
import unicodedata
from typing import Any

#: The status column ``reconcile`` emits per joined row (``operations/reconcile.py``): match /
#: mismatch / missing_left / missing_right. The ONE column a check step downstream of a
#: reconcile can rely on — hence the amount_diff role grounds onto it.
RECONCILE_STATUS_COLUMN = "_match"

#: Suffixes ``reconcile`` gives a column present on BOTH sides (``merge(suffixes=…)``).
_LEFT_SUFFIX = "_left"
_RIGHT_SUFFIX = "_right"

# ── Header token vocabularies (RANKING ONLY) ─────────────────────────────────
# ``reconcile`` requires the same name on BOTH sides, so only shared headers qualify as a
# join key or a compared value; these buckets merely decide WHICH of the real shared headers
# looks most like an identifier / an amount.
_KEY_TOKENS: tuple[str, ...] = (
    "ref", "ma", "id", "code", "so", "sohoadon", "invoice", "txn", "transaction",
    "chungtu", "voucher", "order", "donhang",
)
_AMOUNT_TOKENS: tuple[str, ...] = (
    "sotien", "tien", "amount", "value", "giatri", "thanhtien", "debit", "credit",
    "balance", "sodu", "total", "tongtien",
)


def norm_header(name: str) -> str:
    """Accent-folded alphanumeric form of a header, for TOKEN RANKING only."""
    text = unicodedata.normalize("NFD", str(name or ""))
    text = "".join(c for c in text if unicodedata.category(c) != "Mn")
    return re.sub(r"[^a-z0-9]+", "", text.lower())


def shared_headers(headers: list[list[str]]) -> list[str]:
    """Columns present in EVERY source, in the first source's order (deterministic)."""
    if len(headers) < 2 or not all(headers[:2]):
        return []
    shared = set(headers[0])
    for other in headers[1:]:
        shared &= set(other)
    return [c for c in headers[0] if c in shared]


def rank_by_tokens(columns: list[str], tokens: tuple[str, ...]) -> list[str]:
    """``columns`` ordered by which token they carry (token priority, then position).
    Columns matching no token keep their relative order at the end."""
    def rank(col: str) -> tuple[int, int]:
        norm = norm_header(col)
        for i, token in enumerate(tokens):
            if token in norm:
                return (i, columns.index(col))
        return (len(tokens), columns.index(col))
    return sorted(columns, key=rank)


def is_amount_column(column: str) -> bool:
    """Whether a header READS as money. The SAME test ``grounded_reconcile_columns`` uses to
    pick ``compare_fields``, so anything asking "did the reconcile really compare money?"
    gets the same answer as the decision that produced the op (one vocabulary, no drift)."""
    norm = norm_header(column)
    return any(token in norm for token in _AMOUNT_TOKENS)


def reconciled_pair_bases(columns: list[str] | None) -> list[str]:
    """Base names that appear as BOTH ``<base>_left`` and ``<base>_right`` in ``columns``.

    ``reconcile`` suffixes exactly the columns both sides carry, so a base listed here is a
    column the reconcile could compare — and, conversely, a column it could NOT compare is
    absent. First-appearance order, deduped, so callers are deterministic.
    """
    cols = [c for c in (columns or []) if isinstance(c, str)]
    rights = {c[: -len(_RIGHT_SUFFIX)] for c in cols if c.endswith(_RIGHT_SUFFIX)}
    bases = [c[: -len(_LEFT_SUFFIX)] for c in cols if c.endswith(_LEFT_SUFFIX)]
    return list(dict.fromkeys(b for b in bases if b in rights))


def ordered_union(column_lists: list[list[str]]) -> list[str]:
    """Every column across ``column_lists``, first-appearance order, deduped."""
    return list(dict.fromkeys(c for columns in column_lists for c in columns))


def _reconcile_output_columns(left: list[str], right: list[str], key: list[str]) -> list[str]:
    """The columns a ``reconcile`` really emits: ``left.merge(right, on=key, how='outer',
    suffixes=('_left','_right'))`` plus the status column — a join key appears ONCE under its
    own name, a column shared by both sides becomes the suffixed pair, a one-sided column
    keeps its bare name (mirrors ``operations/reconcile.py``)."""
    keys = [k for k in key if k in left and k in right]
    shared = set(left) & set(right)
    out = [c if c in keys or c not in shared else f"{c}{_LEFT_SUFFIX}" for c in left]
    out += [f"{c}{_RIGHT_SUFFIX}" if c in shared else c for c in right if c not in keys]
    out.append(RECONCILE_STATUS_COLUMN)
    return ordered_union([out])


def _transform_output_columns(columns: list[str], rules: list) -> list[str] | None:
    """Columns after a ``transform``, or ``None`` when a rule's effect is unmodelled. Row
    filters / dedupe / cast / fill keep the header; ``rename`` remaps it; ``derive`` and an
    explicit ``normalize as`` append one column."""
    out = list(columns)
    for rule in rules or []:
        if not isinstance(rule, dict):
            return None
        rtype = str(rule.get("type") or "").strip().lower()
        if rtype in ("drop_rows", "keep_rows", "filter", "dedupe", "cast", "fill"):
            continue
        if rtype == "rename":
            mapping = rule.get("map")
            if not isinstance(mapping, dict):
                return None
            out = [str(mapping.get(c, c)) for c in out]
        elif rtype in ("derive", "normalize"):
            produced = rule.get("field") if rtype == "derive" else rule.get("as")
            if isinstance(produced, str) and produced.strip() and produced not in out:
                out.append(produced.strip())
        else:
            return None
    return out


def _names(value: Any) -> list[str] | None:
    """A list of non-empty strings, else ``None`` (a malformed spec is not modelled)."""
    if not isinstance(value, list) or not all(isinstance(v, str) and v.strip() for v in value):
        return None
    return list(value)


def _aggregate_output_columns(columns: list[str], params: dict) -> list[str] | None:
    """Columns an ``aggregate`` emits (``operations/aggregate.py``): the ``group_by`` keys,
    then each aggregation's ``as``, in declared order. ``None`` when the params are not the
    shape the executor accepts (a key absent from the input, an aggregation without
    ``field``/``as``, a duplicate output) — the executor would refuse it, so no header is
    stated."""
    group = _names(params.get("group_by"))
    aggs = params.get("aggregations")
    if group is None or not isinstance(aggs, list) or not aggs or len(set(group)) != len(group):
        return None
    outs: list[str] = []
    for spec in aggs:
        if not isinstance(spec, dict) or spec.get("field") not in columns:
            return None
        outs.append(spec.get("as"))
    if _names(outs) is None or len(set(group + outs)) != len(group) + len(outs) \
            or any(g not in columns for g in group):
        return None
    return group + outs


def _derive_output_columns(columns: list[str], params: dict) -> list[str] | None:
    """Columns after a ``derive_column`` (``operations/derive_column.py``): the input header,
    each derivation's ``as`` appended (an existing name is overwritten in place). ``None``
    when a derivation has no ``as`` or one repeats (the executor refuses it)."""
    derivations = params.get("derivations")
    if not isinstance(derivations, list):
        derivations = params.get("rules")
    if not isinstance(derivations, list) or not derivations:
        return None
    names = _names([d.get("as") if isinstance(d, dict) else None for d in derivations])
    if names is None or len(set(names)) != len(names):
        return None
    return ordered_union([columns, names])


def _unpivot_output_columns(columns: list[str], params: dict) -> list[str] | None:
    """Columns after an ``unpivot`` (``operations/unpivot.py`` → ``pandas.melt``): the
    ``id_vars`` in their stated order, then ``var_name`` / ``value_name`` (the op's defaults
    ``variable`` / ``value`` when absent); the unfolded columns are gone. ``None`` when an
    identifier is missing from the input or two output names collide (the executor refuses)."""
    id_vars = _names(params.get("id_vars"))
    var_name = params.get("var_name") or "variable"
    value_name = params.get("value_name") or "value"
    if not id_vars or not isinstance(var_name, str) or not isinstance(value_name, str):
        return None
    value_vars = params.get("value_vars")
    unfolded = [c for c in columns if c not in id_vars] if value_vars is None \
        else _names(value_vars)
    out = [*id_vars, var_name, value_name]
    if (not unfolded or any(c not in columns for c in [*id_vars, *unfolded])
            or set(id_vars) & set(unfolded) or len(set(out)) != len(out)):
        return None
    return out


def columns_after_op(
    op: dict[str, Any] | None, input_columns: list[list[str]] | None,
) -> list[str] | None:
    """The EXACT columns ``op`` emits given its inputs' real headers — or ``None`` when they
    cannot be stated exactly (module docstring: generation needs exactness, and ``None`` —
    not a guess — is the answer for an unmodelled reshape)."""
    kind = str((op or {}).get("kind") or "").strip().lower()
    params = (op or {}).get("params")
    params = params if isinstance(params, dict) else {}
    inputs = [[c for c in (cols or []) if isinstance(c, str) and c.strip()]
              for cols in (input_columns or [])]
    inputs = [cols for cols in inputs if cols]
    if not inputs:
        return None
    if kind == "reconcile":
        if len(inputs) < 2:
            return None
        return _reconcile_output_columns(
            inputs[0], inputs[1], [k for k in (params.get("key") or []) if isinstance(k, str)])
    if kind == "merge":
        return ordered_union(inputs)  # concat/union of the parts
    if kind == "transform":
        return _transform_output_columns(inputs[0], params.get("rules") or [])
    if kind == "aggregate":
        return _aggregate_output_columns(inputs[0], params)
    if kind == "derive_column":
        return _derive_output_columns(inputs[0], params)
    if kind == "unpivot":
        return _unpivot_output_columns(inputs[0], params)
    # ``detect`` emits a findings table (row_index/check_id/severity), not the input frame;
    # every other kind is unmodelled. Both are an honest "cannot say".
    return None


__all__ = [
    "RECONCILE_STATUS_COLUMN", "columns_after_op", "is_amount_column", "norm_header",
    "ordered_union", "rank_by_tokens", "reconciled_pair_bases", "shared_headers",
    "_AMOUNT_TOKENS", "_KEY_TOKENS",
]
