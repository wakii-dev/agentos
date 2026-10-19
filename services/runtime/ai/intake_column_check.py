"""Column-fidelity gate — cross-check an op-chain's column refs vs the REAL sample header.

THE HOLE this closes: nothing else checks that the columns a built/confirmed op-chain
references actually EXIST in the user's sampled file. ``map_intake`` readiness only tracks
op-kind *support* (``ok = not unmapped``); ``contract_validator`` EXPLICITLY DEFERS "a column
that doesn't exist" to "a dry-run concern" — and for a portal/fetch (Mode-B) team the dry-run
never replays the fetch, so that path is unreachable. A chain referencing phantom columns
(the live FAF001 auto-map bound ``derive 'AF & B'`` + ``group by ['AL','A',…]`` — Excel
LETTERS absent from the real Vietnamese header) is told "ready / blocking:0" and only crashes
at RUN time in prod.

This module is the missing seam: given the op-chain (intake-verb shape OR the lowered
run-time shape) + the REAL sampled header, it returns the column refs that do NOT exist. The
caller turns a non-empty result into a BLOCKING readiness/contract issue, ALWAYS-ON wherever
the chain meets the real sample columns. Unlike the FE's deliberately INCOMPLETE
``opChainHelpers.referencedColumns`` (hole #9), :func:`referenced_columns` here is COMPLETE:
it parses derive/predicate expressions via Python ``ast`` (the expr engine uses Python
syntax) and covers every column-bearing param of every op shape.

"Does not exist" is judged PER STEP, not against one chain-wide union: the chain walk lives
in ``intake_column_thread`` and the per-FRAME column model in ``_intake_column_flow``
(TD-0568), so a name an upstream ``rename``/``reconcile`` dropped is reported at the step
that still references it instead of failing at trial.

Pure + deterministic, no I/O, no LLM. Safe to import from the mapper lane, the gate, the
readiness checklist, and the dry-run preview path.
"""
from __future__ import annotations

import logging
import re
from typing import Any
from services.runtime.operations._report_projection import projection_refs
from ._intake_column_refs import (
    _as_str_list,
    _derive_columns,
    _filter_normalize_columns,
    _identifiers_in_expr,  # re-exported: in ``__all__``, imported by the gate's tests
    detect_check_columns,
)
from ._intake_column_wildcard import is_wildcard_column

logger = logging.getLogger("agentos.runtime.intake_column_check")

# A pure A–Z column LETTER (Excel positional ref): 1–3 uppercase letters, nothing else.
# Used by P0-C (excel_col_to_index) and to recognise a letter token as NOT a header name.
_EXCEL_LETTER_RE = re.compile(r"^[A-Z]{1,3}$")


def excel_col_to_index(letters: str) -> int | None:
    """Excel column LETTERS → 0-based positional index (``A``→0, ``AA``→26, ``AF``→31).
    Bijective base-26 (A–Z = 1–26, no zero digit). ``None`` for a non-letter token, so a
    genuine all-caps header like ``VAT`` is left to the CALLER's "only if absent from the
    header" guard. Pure + deterministic."""
    s = str(letters or "").strip()
    if not _EXCEL_LETTER_RE.match(s):
        return None
    idx = 0
    for ch in s:
        idx = idx * 26 + (ord(ch) - ord("A") + 1)
    return idx - 1  # 1-based base-26 → 0-based index


def _params_of(op: dict) -> dict:
    """The op's params dict (both shapes store column refs under ``params``)."""
    p = op.get("params")
    return p if isinstance(p, dict) else {}


def referenced_columns(op: dict) -> set[str]:
    """The COMPLETE set of source-column names ONE op READS (inputs only — a derived
    OUTPUT column like ``derive.field`` / ``aggregation.as`` is EXCLUDED).

    Handles BOTH op shapes:
      * the INTAKE-VERB shape ``{op|kind: 'filter'|'join'|'group'|'derive'|'normalize'|
        'pivot'|'reconcile'|'merge', params: {...}}`` (what the extractor / FE emit);
      * the LOWERED RUN-TIME shape ``{kind: 'transform'|'merge'|'aggregate'|
        'derive_column'|'pivot'|'reconcile', params: {...}}`` (what the builder lowers to).

    Coverage (the FE ``referencedColumns`` is deliberately INCOMPLETE — this is not):
      * filter: ``column`` + ``conditions[].column`` + identifiers inside a ``rules[]``
        ``keep_rows``/``drop_rows`` predicate or a raw ``predicate`` expr (intake verb);
      * normalize: ``field``/``column`` + a lowered ``normalize`` rule's ``field`` (its
        ``as`` is an OUTPUT, excluded);
      * derive: ``derivations[].expr`` / ``rules[].expr`` / structured ``{left,right}`` / a
        single ``{expr}`` → the expr IDENTIFIERS (``field``/``as`` are OUTPUTs);
      * group/aggregate: ``by``/``group_by`` + ``agg`` keys + ``aggregations[].field``;
      * join/merge: ``on``/``join_key``/``left_on``/``right_on``;
      * reconcile: ``key``/``on`` + ``compare_fields`` (``left_ref``/``right_ref`` are DATA
        refs, not columns); pivot: ``index`` + ``columns`` + ``values``;
      * detect: every ``checks[]`` ``predicate`` expr identifier + ``conditions[].column``
        (``detect_check_columns``) — the same two readings the filter op gets, through the
        same parser.

    The per-kind extraction helpers live in ``_intake_column_refs`` (500-LOC guardrail);
    this function is the dispatch table over them.

    Pure; never raises (a malformed op contributes what it can)."""
    if not isinstance(op, dict):
        return set()
    kind = str(op.get("op") or op.get("kind") or "").strip().lower()
    params = _params_of(op)
    cols: set[str] = set()

    # ── filter / lowered transform op (keep_rows/drop_rows/normalize rules) ───────────
    # The lowered op kind is ``transform`` (both filter AND normalize lower to it); the
    # intake verb is ``filter`` or ``normalize``. Inspect rules + the picker fields.
    if kind in ("filter", "normalize", "transform"):
        cols |= _filter_normalize_columns(params)

    # ── derive / derive_column ───────────────────────────────────────────────────────
    if kind in ("derive", "derive_column"):
        cols |= _derive_columns(params)

    # ── group / aggregate ────────────────────────────────────────────────────────────
    if kind in ("group", "aggregate", "groupby", "group_by"):
        cols.update(_as_str_list(params.get("by")))
        cols.update(_as_str_list(params.get("group_by")))
        agg = params.get("agg")
        if isinstance(agg, dict):
            cols.update(str(k) for k in agg if isinstance(k, str) and k.strip())
        for a in params.get("aggregations") or []:
            if isinstance(a, dict):
                field = a.get("field")
                if isinstance(field, str) and field.strip():
                    cols.add(field)
                # ``as`` is an OUTPUT column — excluded.

    # ── join / merge ─────────────────────────────────────────────────────────────────
    if kind in ("join", "merge", "vlookup"):
        cols.update(_as_str_list(params.get("on")))
        cols.update(_as_str_list(params.get("join_key")))
        cols.update(_as_str_list(params.get("left_on")))
        cols.update(_as_str_list(params.get("right_on")))

    # ── reconcile ────────────────────────────────────────────────────────────────────
    if kind == "reconcile":
        cols.update(_as_str_list(params.get("key")))
        cols.update(_as_str_list(params.get("on")))
        cols.update(_as_str_list(params.get("compare_fields")))
        # left_ref / right_ref / left / right are DATA refs (producer outputs), NOT columns.

    # ── pivot ────────────────────────────────────────────────────────────────────────
    if kind in ("pivot", "pivot_table", "crosstab"):
        for key in ("index", "columns", "values"):
            cols.update(_as_str_list(params.get(key)))

    # ── unpivot (pandas melt / wide-to-long) ─────────────────────────────────────────
    # References BOTH the id_vars (kept as identifiers) AND value_vars (the columns
    # UNFOLDED into rows) — a phantom column in either list is a fidelity violation.
    # var_name / value_name are OUTPUT column names (produced_columns handles those),
    # NOT references to source columns.
    if kind in ("unpivot", "melt"):
        cols.update(_as_str_list(params.get("id_vars")))
        cols.update(v for v in _as_str_list(params.get("value_vars")) if not is_wildcard_column(v))

    # ── detect — the predicate / structured conditions of every CHECK (TD-0546) ────────
    # The check step reads columns like any filter does, and it is the step a user edits by
    # words ("đánh dấu dòng lệch quá 1.000") — so an ungrounded predicate lands here most
    # often. Until this branch existed the gate did not look at ``detect`` AT ALL: the
    # ts_45bb979435d7 chain's ``abs(so_tien - so_tien_ghi) > 1000 or col['_match'] == 'none'``
    # (neither money column survives rename+reconcile) was reported READY and only failed at
    # trial. ``checks[].severity``/``reason``/``id`` and ``emit`` are not columns.
    if kind == "detect":
        cols |= detect_check_columns(params)

    # ── report — the ``columns`` PROJECTION must all exist in the frame it consumes ─────
    # (spec intake-naming-report-projection R-1). A report projecting a column NEITHER in the
    # sampled header NOR produced upstream is a fidelity violation — the threaded gate flags
    # it at readiness (fail-loud EARLY) instead of the interpreter crashing at trial. Only
    # the projection is a REF; ``format``/``filename`` are not columns.
    if kind == "report":  # column_map targets are BUILT by the report; their ``from`` is read
        read, produced = projection_refs(params)
        cols.update(read | (set(_as_str_list(params.get("columns"))) - produced))

    return {c for c in cols if c and isinstance(c, str)}


def produced_columns(op: dict) -> set[str]:
    """The NEW columns ONE op EMITS downstream (so a later op may legitimately reference
    them): a derive's output (``MAP`` / ``CL``), an aggregate's group keys + value columns, a
    rename's targets, a normalize's ``as``, a pivot's index/values, a reconcile's ``_match``
    + suffixed compare pairs.

    PERMISSIVE — it only ADDS names, never models a reshape DROP. That bias is deliberate:
    this primitive feeds the chain-wide UNION model, which must never FALSE-POSITIVE on a
    column a prior step genuinely produced (the đối-soát ``derive CL → filter CL`` pattern).
    A ref to a name an upstream reshape DROPPED is caught by the per-FRAME model instead
    (``_intake_column_flow.ColumnFlow`` + ``_synth_params.columns_after_op``, TD-0568), which
    the gate walks alongside this one and falls back FROM, per op, whenever a frame cannot be
    stated exactly. Pure; never raises."""
    if not isinstance(op, dict):
        return set()
    kind = str(op.get("op") or op.get("kind") or "").strip().lower()
    params = _params_of(op)
    out: set[str] = set()

    def _add(v: Any) -> None:
        if isinstance(v, str) and v.strip():
            out.add(v.strip())

    if kind in ("derive", "derive_column"):
        _add(params.get("as"))
        _add(params.get("field"))
        for d in params.get("derivations") or []:
            if isinstance(d, dict):
                _add(d.get("as"))
                _add(d.get("field"))

    if kind in ("group", "aggregate", "groupby", "group_by"):
        out.update(_as_str_list(params.get("by")))
        out.update(_as_str_list(params.get("group_by")))
        agg = params.get("agg")
        if isinstance(agg, dict):
            for k in agg:
                _add(k)  # in-place aggregated value column keeps the source name
        for a in params.get("aggregations") or []:
            if isinstance(a, dict):
                _add(a.get("as"))
                _add(a.get("field"))

    if kind in ("transform", "normalize", "filter"):
        _add(params.get("as"))  # intake normalize verb's optional output column
        for rule in params.get("rules") or []:
            if not isinstance(rule, dict):
                continue
            rtype = str(rule.get("type") or "").strip().lower()
            if rtype == "derive":
                _add(rule.get("field"))
            elif rtype == "normalize":
                _add(rule.get("as"))
            elif rtype == "rename":
                m = rule.get("map")
                if isinstance(m, dict):
                    for v in m.values():
                        _add(v)

    if kind in ("pivot", "pivot_table", "crosstab"):
        out.update(_as_str_list(params.get("index")))
        out.update(_as_str_list(params.get("values")))

    # ── merge / join / union / vlookup — the OUTPUT key column named by ``as`` ──────────
    # ``merge(mode=union, as='Ma_Doi_soat')`` produces a NEW unified key column; a
    # ``merge(mode=join)`` may likewise name a coalesced key. Without this, a downstream op
    # referencing that output (a later join's ``left_on``, a report projection) is
    # FALSE-flagged COLUMN_NOT_IN_SAMPLE (the report_frt ``Ma_Doi_soat`` block). The frames'
    # OTHER columns are already threaded from their producers into ``known``.
    if kind in ("merge", "join", "vlookup"):
        _add(params.get("as"))

    # ── reconcile — the OUTER-JOIN outputs (``operations/reconcile.py``): a ``_match`` status
    # column per row, plus for every ``compare_fields`` entry (present on BOTH sides by
    # contract — the op REFUSES a one-sided compare field) the ``_left``/``_right`` pair.
    # EXACT, not permissive: named by the op's own params, not guessed. Needed by every
    # consumer that uses this primitive WITHOUT the chain-level reconcile fan-out in
    # ``intake_column_thread._thread_known_after_op`` (e.g. ``intake_column_resolve``, whose
    # produced set keeps a produced name from being re-bound to a source column), so a step
    # downstream of a reconcile — the check step reading the verdict (O-1a), a classify step
    # reading ``<col>_left`` — is not FALSE-flagged COLUMN_NOT_IN_SAMPLE.
    if kind == "reconcile":
        out.add("_match")
        key_cols = set(_as_str_list(params.get("key")) + _as_str_list(params.get("on")))
        for field in _as_str_list(params.get("compare_fields")):
            if field not in key_cols:  # a key is joined ON → bare name, no suffix pair
                out.add(f"{field}_left")
                out.add(f"{field}_right")

    if kind in ("unpivot", "melt"):
        # unpivot produces: id_vars (unchanged) + var_name (default "variable") +
        # value_name (default "value"). A downstream op referencing any of these keeps
        # thread integrity through the wide-to-long reshape.
        out.update(_as_str_list(params.get("id_vars")))
        var_name = params.get("var_name") or params.get("var_col")
        if isinstance(var_name, str) and var_name.strip():
            out.add(var_name.strip())
        else:
            out.add("variable")  # unpivot op default
        value_name = params.get("value_name") or params.get("value_col")
        if isinstance(value_name, str) and value_name.strip():
            out.add(value_name.strip())
        else:
            out.add("value")  # unpivot op default

    return out


# P0-C letter-resolution moved to ``intake_letter_refs.py`` (500-LOC guardrail), re-exported
# here so existing importers keep working UNCHANGED — at the module END (after
# excel_col_to_index + _EXCEL_LETTER_RE are bound) so letter_refs→THIS never cycles.
from .intake_letter_refs import (  # noqa: E402  (deliberate end-of-module re-export)
    resolve_letter_ref,
    resolve_letter_columns_in_transforms,
    resolve_transform_columns,
    _remap_expr_letters,
)

# Phantom-column THREADING moved to ``intake_column_thread.py`` (500-LOC guardrail). Same
# end-of-module re-export: it imports the two primitives from HERE, so importing it after
# they are bound never cycles. Existing importers unchanged.
from .intake_column_thread import (  # noqa: E402  (deliberate end-of-module re-export)
    column_fidelity_contract_issues,
    unresolved_columns,
)

__all__ = [
    "excel_col_to_index",
    "referenced_columns",
    "produced_columns",
    "unresolved_columns",
    "column_fidelity_contract_issues",
    "resolve_letter_ref",
    "resolve_letter_columns_in_transforms",
    "resolve_transform_columns",
    "_remap_expr_letters",
    "_identifiers_in_expr",
]
