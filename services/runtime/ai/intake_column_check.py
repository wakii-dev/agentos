"""Column-fidelity gate — cross-check an op-chain's column refs vs the REAL sample header.

THE HOLE this closes: nothing today checks that the columns a built/confirmed op-chain
references actually EXIST in the user's sampled file. ``map_intake`` readiness only tracks
op-kind *support* (``ok = not unmapped``); ``contract_validator`` EXPLICITLY DEFERS "a
column that doesn't exist" to "a dry-run concern" — and for a portal/fetch (Mode-B) team
the dry-run never replays the fetch, so the column-validating path is unreachable. A chain
referencing phantom columns (e.g. the live FAF001 auto-map that bound ``derive 'AF & B'``
and ``group by ['AL','A',…]`` — Excel LETTERS, absent from the real Vietnamese header) is
told "ready / blocking:0" and only crashes at RUN time in prod.

This module is the missing seam: given the op-chain (intake-verb shape OR the lowered
run-time shape) + the REAL sampled header, it returns the column refs that do NOT exist.
The caller turns a non-empty result into a BLOCKING readiness/contract issue, ALWAYS-ON
(independent of any publish/flag) wherever the chain meets the real sample columns.

Completeness vs the FE: ``opChainHelpers.referencedColumns`` is deliberately INCOMPLETE
(it skips derive-expr identifiers, agg ``field`` keys, normalize ``field`` — that gap is
hole #9). :func:`referenced_columns` here is COMPLETE — it parses derive/predicate
expressions via Python ``ast`` (the expr engine uses Python syntax) and covers every
column-bearing param of every op shape.

Pure + deterministic, no I/O, no LLM. Safe to import from the mapper lane, the gate, the
readiness checklist, and the dry-run preview path.
"""
from __future__ import annotations

import ast
import logging
import re
from typing import Any
from services.runtime.operations._report_projection import projection_refs
from ._intake_column_wildcard import is_wildcard_column

logger = logging.getLogger("agentops.runtime.intake_column_check")

# A pure A–Z column LETTER (Excel positional ref): 1–3 uppercase letters, nothing else.
# Used by P0-C (excel_col_to_index) and to recognise a letter token as NOT a header name.
_EXCEL_LETTER_RE = re.compile(r"^[A-Z]{1,3}$")


def excel_col_to_index(letters: str) -> int | None:
    """Excel column LETTERS → 0-based positional index (``A``→0, ``Z``→25, ``AA``→26,
    ``AF``→31). Bijective base-26 (A–Z = 1–26, no zero digit). Returns ``None`` for a
    non-letter token (so a real column name like ``VAT`` that happens to be all-caps but is
    a genuine header is handled by the CALLER's "only if absent from the header" guard, not
    here). Pure + deterministic."""
    s = str(letters or "").strip()
    if not _EXCEL_LETTER_RE.match(s):
        return None
    idx = 0
    for ch in s:
        idx = idx * 26 + (ord(ch) - ord("A") + 1)
    return idx - 1  # 1-based base-26 → 0-based index


def _identifiers_in_expr(expr: str) -> set[str]:
    """Parse the column identifiers an expr-engine expression READS.

    The expr engine evaluates Python syntax, so we parse with ``ast`` and collect:
      * every ``ast.Name`` id (a bare column like ``CL`` / ``AF`` / ``Tien_x``), MINUS the
        whitelisted ``SAFE_FUNCTIONS`` names + the ``col`` / ``row`` binding names +
        the JSON-literal aliases (``null`` / ``true`` / ``false``);
      * the string KEY of a ``col['Ký hiệu HĐ']`` Subscript on the ``col`` name (how a
        spaced / Vietnamese header is referenced — ``_intake_filter_rules._col_ref``).

    A function CALL name (``cell_text(...)`` / ``regex_match(...)``) is excluded because it
    is in ``SAFE_FUNCTIONS``. On a SYNTAX ERROR returns an empty set (never raises — this
    rides the best-effort gate path; a malformed expr is the dry-run/build's concern)."""
    src = str(expr or "").strip()
    if not src:
        return set()
    try:
        tree = ast.parse(src, mode="eval")
    except SyntaxError:
        return set()

    # Lazy import to avoid a hard dependency cycle at module load (expr_engine pulls in
    # simpleeval); the whitelist is the SoT for "names that are NOT columns".
    try:
        from services.runtime.specs.expr_engine import SAFE_FUNCTIONS

        func_names = set(SAFE_FUNCTIONS)
    except Exception:  # noqa: BLE001 - never let an import break the gate
        func_names = set()
    # The row-cell binding names + JSON-literal aliases the engine injects — NOT columns.
    reserved = func_names | {"col", "row", "null", "true", "false", "None", "True", "False"}

    idents: set[str] = set()
    for node in ast.walk(tree):
        # col['Header With Spaces'] → the subscript string key IS a column reference.
        if (
            isinstance(node, ast.Subscript)
            and isinstance(node.value, ast.Name)
            and node.value.id == "col"
        ):
            key = _subscript_str_key(node)
            if key:
                idents.add(key)
        elif isinstance(node, ast.Name):
            if node.id not in reserved:
                idents.add(node.id)
    return idents


def _subscript_str_key(node: ast.Subscript) -> str | None:
    """The string key of a ``col['Header']`` subscript (Py3.8 ``ast.Index`` wrapper +
    Py3.9+ bare ``ast.Constant``). Returns ``None`` for a non-string / dynamic key."""
    sl = node.slice
    # Py3.8 wraps the slice in ast.Index; Py3.9+ exposes the Constant directly.
    if isinstance(sl, ast.Index):  # pragma: no cover - only on Python 3.8
        sl = sl.value
    if isinstance(sl, ast.Constant) and isinstance(sl.value, str):
        return sl.value
    return None


def _as_str_list(value: Any) -> list[str]:
    """A param value (scalar / list) → its non-empty string members (column refs)."""
    if isinstance(value, str):
        return [value] if value.strip() else []
    if isinstance(value, (list, tuple)):
        return [str(v) for v in value if isinstance(v, str) and v.strip()]
    return []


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
      * filter: ``column`` + ``conditions[].column`` + the identifiers inside a ``rules[]``
        ``keep_rows``/``drop_rows`` predicate (lowered ``transform`` op) or a raw
        ``predicate`` expr (intake verb);
      * normalize: ``field``/``column`` + a lowered ``rules[]`` ``normalize`` rule's
        ``field`` (its ``as`` is an OUTPUT, excluded);
      * derive: ``derivations[].expr`` / ``rules[].expr`` / the structured ``{left,right}``
        / a single ``{expr}`` → the expr IDENTIFIERS (``derive.field``/``.as`` are OUTPUTs);
      * group/aggregate: ``by``/``group_by`` + ``agg`` map keys + ``aggregations[].field``
        (``aggregations[].as`` is an OUTPUT, excluded);
      * join/merge: ``on``/``join_key``/``left_on``/``right_on``;
      * reconcile: ``key``/``on`` + ``compare_fields`` (``left_ref``/``right_ref`` are DATA
        refs, not columns — excluded);
      * pivot: ``index`` + ``columns`` + ``values``.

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

    # ── report — the ``columns`` PROJECTION must all exist in the frame it consumes ─────
    # (spec intake-naming-report-projection R-1). A report projecting a column NEITHER in the
    # sampled header NOR produced upstream (e.g. a business name ``Thu_Bravo`` the plan meant
    # to derive but no op materialised) is a fidelity violation — the threaded gate then flags
    # it at readiness (fail-loud EARLY) instead of the interpreter crashing at trial. Only the
    # projection is a REF; ``format``/``filename`` are not columns.
    if kind == "report":  # column_map targets are BUILT by the report; their ``from`` is read
        read, produced = projection_refs(params)
        cols.update(read | (set(_as_str_list(params.get("columns"))) - produced))

    return {c for c in cols if c and isinstance(c, str)}


def _filter_normalize_columns(params: dict) -> set[str]:
    """Column refs of a filter/normalize op (intake verb OR lowered ``transform`` op)."""
    cols: set[str] = set()
    # Guided-picker fields (intake verb shape).
    for key in ("column", "field"):
        v = params.get(key)
        if isinstance(v, str) and v.strip():
            cols.add(v.strip())
    for cond in params.get("conditions") or []:
        if isinstance(cond, dict):
            c = cond.get("column")
            if isinstance(c, str) and c.strip():
                cols.add(c.strip())
    # Raw intake predicate expr (a free-text ``"CL != 0"`` / ``"expr: …"``).
    pred = params.get("predicate")
    if isinstance(pred, str) and pred.strip():
        cols |= _identifiers_in_expr(_strip_expr_prefix(pred))
    # Lowered ``transform`` op rules — cover EVERY rule type that reads a SOURCE column
    # (``operations/transform.py:_apply_rule``) so a raw-``rules`` chain cannot smuggle a
    # phantom column past the gate. Output names (normalize ``as``, derive ``field``,
    # rename map VALUES) are produced, surfaced by :func:`produced_columns`.
    #
    # ORDER-AWARE: rules run IN SEQUENCE, so a column an EARLIER rule produces (rename
    # target / derive ``field`` / normalize ``as``) that a LATER rule references is an
    # intra-op intermediate, NOT a source column — the canonical reconciliation shape
    # (``rename {VN→Canonical}`` THEN ``normalize``/``cast``/``keep_rows`` on Canonical in
    # ONE op). Subtract the running produced set; a source column referenced BEFORE it is
    # produced still surfaces (fail-loud preserved).
    produced_within: set[str] = set()
    for rule in params.get("rules") or []:
        if not isinstance(rule, dict):
            continue
        cols |= _transform_rule_columns(rule) - produced_within
        produced_within |= _transform_rule_produces(rule)
    return cols


def _transform_rule_produces(rule: dict) -> set[str]:
    """OUTPUT column name(s) ONE lowered ``transform`` rule EMITS (a ``rename`` map's
    VALUES, a ``derive`` ``field``, a ``normalize`` ``as``) — the intra-op intermediates a
    LATER rule in the same op may reference without them being source columns. Pure."""
    out: set[str] = set()
    rtype = str(rule.get("type") or "").strip().lower()
    if rtype == "rename":
        m = rule.get("map")
        if isinstance(m, dict):
            out.update(str(v).strip() for v in m.values() if isinstance(v, str) and v.strip())
    elif rtype == "derive":
        f = rule.get("field")
        if isinstance(f, str) and f.strip():
            out.add(f.strip())
    elif rtype == "normalize":
        a = rule.get("as")
        if isinstance(a, str) and a.strip():
            out.add(a.strip())
    return out


def _transform_rule_columns(rule: dict) -> set[str]:
    """INPUT column refs of ONE lowered ``transform`` rule, per its ``type`` (mirrors
    ``operations/transform.py:_apply_rule``):

      * keep_rows / drop_rows → the ``predicate`` expr identifiers;
      * normalize / cast / fill → the in-place ``field`` (normalize's ``as`` is OUTPUT);
      * derive → the ``value`` (NOT ``expr``) expr identifiers (``field`` is the OUTPUT);
      * dedupe → the ``key`` subset columns;
      * rename → the ``map`` KEYS (source names; the values are OUTPUT names);
      * an unknown rule with a bare ``predicate`` → its identifiers (best-effort)."""
    cols: set[str] = set()
    rtype = str(rule.get("type") or "").strip().lower()

    def _add_field(key: str) -> None:
        v = rule.get(key)
        if isinstance(v, str) and v.strip():
            cols.add(v.strip())

    if rtype in ("keep_rows", "drop_rows"):
        rp = rule.get("predicate")
        if isinstance(rp, str) and rp.strip():
            cols |= _identifiers_in_expr(_strip_expr_prefix(rp))
        # Q3 Depth-2: a structured row-filter rule carries its column refs in
        # ``conditions[].column`` (NO predicate string). Collect them so column-existence
        # validation still sees every referenced column (boundary-shape parity with the
        # executor, which evaluates the same conditions natively).
        for c in rule.get("conditions") or []:
            if isinstance(c, dict):
                cc = c.get("column")
                if isinstance(cc, str) and cc.strip():
                    cols.add(cc.strip())
    elif rtype in ("normalize", "cast", "fill"):
        _add_field("field")  # ``as`` (normalize) is an OUTPUT — excluded.
    elif rtype == "derive":
        # The transform ``derive`` rule's expression lives under ``value`` (not ``expr``);
        # ``field`` is the OUTPUT name (excluded).
        body = rule.get("value")
        if isinstance(body, str) and body.strip():
            cols |= _identifiers_in_expr(_strip_expr_prefix(body))
    elif rtype == "dedupe":
        cols.update(_as_str_list(rule.get("key")))
    elif rtype == "rename":
        m = rule.get("map")
        if isinstance(m, dict):
            cols.update(str(k) for k in m if isinstance(k, str) and k.strip())
            # map VALUES are OUTPUT names — excluded (surfaced by produced_columns).
    else:
        rp = rule.get("predicate")
        if isinstance(rp, str) and rp.strip():
            cols |= _identifiers_in_expr(_strip_expr_prefix(rp))
    return cols


def _derive_columns(params: dict) -> set[str]:
    """INPUT column refs of a derive/derive_column op — the expr IDENTIFIERS only; the
    derived OUTPUT name (``field``/``as``) is EXCLUDED. Covers the explicit
    ``derivations``/``rules`` list, the structured no-expression ``{left,right}`` builder,
    and the single ``{field|as, expr}`` shape."""
    cols: set[str] = set()
    explicit = params.get("derivations")
    if not isinstance(explicit, list):
        explicit = params.get("rules")
    if isinstance(explicit, list):
        for d in explicit:
            if isinstance(d, dict) and isinstance(d.get("expr"), str):
                cols |= _identifiers_in_expr(d["expr"])
        # The structured/single shapes are mutually exclusive with an explicit list.
        if explicit:
            return cols
    # Structured no-expression builder {as/field, kind, left, right} → left+right ARE cols.
    for key in ("left", "right"):
        v = params.get(key)
        if isinstance(v, str) and v.strip():
            cols.add(v.strip())
    # Single free-expression {field|as, expr}.
    expr = params.get("expr")
    if isinstance(expr, str) and expr.strip():
        cols |= _identifiers_in_expr(expr)
    return cols


def _strip_expr_prefix(predicate: str) -> str:
    """Drop a leading ``expr:`` marker (the free-expression escape hatch) so the residue
    parses as a plain Python expression."""
    s = predicate.strip()
    if s.lower().startswith("expr:"):
        return s[len("expr:"):].strip()
    return s


def produced_columns(op: dict) -> set[str]:
    """The NEW columns ONE op EMITS downstream (so a later op may legitimately reference
    them): a derive's output (``MAP`` / ``CL``), an aggregate's group keys + value
    columns, a rename's targets, a normalize's ``as``, a pivot's index/values.

    PERMISSIVE — it only ADDS names, never models a reshape DROP. That bias is deliberate:
    the gate must never FALSE-POSITIVE on a column a prior step genuinely produced (the
    đối-soát ``derive CL → filter CL`` / ``derive MAP → group by MAP`` pattern); a rarer
    miss (a ref to a column an upstream group/pivot dropped) is caught by the run engine.
    Pure; never raises."""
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
    # A ``merge(mode=union, union_columns=[…], as='Ma_Doi_soat')`` produces a NEW unified
    # key column (``as``); a ``merge(mode=join)`` may likewise name a coalesced key. Without
    # this, a downstream op referencing that output (a later join's ``left_on``, a report
    # ``columns`` projection) is FALSE-flagged COLUMN_NOT_IN_SAMPLE — the report_frt
    # ``Ma_Doi_soat`` block. The two frames' OTHER columns are already threaded from their
    # producers (group/derive) into ``known``; only the merge's ``as`` output is new here.
    # PERMISSIVE (only ADDs), consistent with the rest of this function.
    if kind in ("merge", "join", "vlookup"):
        _add(params.get("as"))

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


# P0-C letter-resolution functions moved to ``intake_letter_refs.py`` (500-LOC guardrail).
# Re-exported here so existing importers keep working UNCHANGED — placed at the module END
# (after excel_col_to_index + _EXCEL_LETTER_RE are bound) so the one-way import letter_refs→
# THIS module never cycles.
from .intake_letter_refs import (  # noqa: E402  (deliberate end-of-module re-export)
    resolve_letter_ref,
    resolve_letter_columns_in_transforms,
    resolve_transform_columns,
    _remap_expr_letters,
)

# Phantom-column THREADING (``unresolved_columns`` / ``column_fidelity_contract_issues``)
# moved to ``intake_column_thread.py`` (500-LOC guardrail). Same end-of-module re-export
# pattern: thread imports referenced_columns/produced_columns from HERE (defined above), so
# importing it here AFTER those are bound never cycles. Existing importers unchanged.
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
