"""Excel-LETTER column-ref resolution by POSITION (P0-C).

The real đối-soát BRDs name columns by Excel LETTERS in prose (``=AF&B``, ``Group by AL,
A, …``) which are VALID POSITIONAL refs into the source (A=index0, B=1, …, AF=31) — but a
real export header carries Vietnamese NAMES (``'Ký hiệu HĐ'``, ``'Số Hóa Đơn Đỏ'``), not
the letters. The live FAF001 auto-map bound those letters verbatim → a phantom-column chain
that crashed at run time. This module RESOLVES a letter ref to the real header name by
position instead of discarding it.

Conservative by construction (:func:`resolve_letter_ref`): a token is remapped ONLY when it
is a pure A–Z letter sequence, is ABSENT from the header (a genuine all-caps header like
``VAT`` is never touched), AND its position is in range. Split out of ``intake_column_check``
to hold both files under the 500-LOC guardrail. Pure + deterministic, no I/O, no LLM.
"""
from __future__ import annotations

import json
from typing import Any

from .intake_column_check import _EXCEL_LETTER_RE, excel_col_to_index


def resolve_letter_ref(token: str, header: list[str]) -> str | None:
    """Resolve a pure Excel-LETTER column token to the REAL header name by POSITION
    (P0-C). Conservative — returns the resolved name ONLY when ALL hold:

      (a) ``token`` is a pure A–Z letter sequence (``^[A-Z]{1,3}$``); AND
      (b) ``token`` is NOT itself a real column name in ``header`` (a genuine all-caps
          header like ``VAT`` is a real column, never remapped); AND
      (c) ``excel_col_to_index(token)`` is in range of ``header``.

    Returns ``None`` (leave the token untouched) when any guard fails — so a real column,
    a non-letter token, or an out-of-range letter is never rewritten. Pure + deterministic.
    """
    if not _EXCEL_LETTER_RE.match(str(token or "")):
        return None
    if token in header:
        return None  # a genuine all-caps header — never remap
    idx = excel_col_to_index(token)
    if idx is None or idx < 0 or idx >= len(header):
        return None
    return header[idx]


def _remap_token(token: Any, header: list[str]) -> Any:
    """A single column token → its positional header name when it is a pure-letter ref
    absent from the header (else unchanged). Non-string passes through."""
    if not isinstance(token, str):
        return token
    resolved = resolve_letter_ref(token, header)
    return resolved if resolved is not None else token


def _remap_list(value: Any, header: list[str]) -> Any:
    """Remap each string member of a column list (e.g. group ``by`` / pivot ``index``)."""
    if isinstance(value, list):
        return [_remap_token(v, header) for v in value]
    return value


def _remap_expr_letters(expr: str, header: list[str], skip: frozenset[str] = frozenset()) -> str:
    """Rewrite pure-letter NAME identifiers in an expr-engine expression to their
    positional header names (``AF & B`` → ``col['Ký hiệu HĐ'] & col['Số Hóa Đơn Đỏ']``).

    Only ``ast.Name`` tokens that are pure-letter refs ABSENT from the header are
    rewritten; a ``col['…']`` subscript, a function name, a literal, or a real column
    identifier is left untouched. ``skip`` names an extra set NEVER rewritten — the
    columns an UPSTREAM transform PRODUCED (so a downstream ``expr: CL != 0`` never
    positionally rebinds the produced ``CL`` to a source letter on a wide header, RC-2).
    The resolved name is emitted via ``col['…']`` (the spaced/Vietnamese-safe reference
    form) so the composed expr binds at run time. On a syntax error the expr is returned
    UNCHANGED (never raise). Pure + deterministic."""
    import ast

    src = str(expr or "")
    if not src.strip():
        return src
    try:
        tree = ast.parse(src, mode="eval")
    except SyntaxError:
        return src
    try:
        from services.runtime.specs.expr_engine import SAFE_FUNCTIONS

        reserved = set(SAFE_FUNCTIONS) | {"col", "row", "null", "true", "false"} | set(skip)
    except Exception:  # noqa: BLE001
        reserved = {"col", "row", "null", "true", "false"} | set(skip)

    # Collect (start, end, replacement) edits for pure-letter Names, applied right-to-left
    # so earlier offsets stay valid (never clobbers a same-named token elsewhere).
    edits: list[tuple[int, int, str]] = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Name) and node.id not in reserved:
            resolved = resolve_letter_ref(node.id, header)
            if resolved is not None and hasattr(node, "col_offset"):
                start, end = node.col_offset, getattr(node, "end_col_offset", None)
                if end is not None:
                    repl = f"col[{json.dumps(resolved, ensure_ascii=False)}]"
                    edits.append((start, end, repl))
    if not edits:
        return src
    out = src
    for start, end, repl in sorted(edits, key=lambda e: e[0], reverse=True):
        out = out[:start] + repl + out[end:]
    return out


def resolve_letter_columns_in_transforms(
    transforms: list[dict], header: list[str]
) -> list[dict]:
    """Rewrite Excel-LETTER column refs across an INTAKE-VERB transform chain to the REAL
    header names by POSITION (P0-C), returning a NEW list (never mutates the input).

    Binds the live FAF001 auto-map's ``derive 'AF & B'`` + ``group by ['AL','A',…]`` to the
    real Vietnamese columns so the chain runs on the real export instead of crashing on
    phantom letters. Conservative (:func:`resolve_letter_ref`): only a pure A–Z token that
    is ABSENT from the header AND in positional range is remapped — a genuine all-caps
    header (``VAT``) is never touched. An empty header → the input unchanged (cannot
    resolve without the sampled columns). Pure + deterministic."""
    if not header or not isinstance(transforms, list):
        return transforms if isinstance(transforms, list) else []
    out: list[dict] = []
    for tr in transforms:
        if not isinstance(tr, dict):
            out.append(tr)
            continue
        out.append(_remap_one_transform(tr, header))
    return out


def _remap_one_transform(tr: dict, header: list[str]) -> dict:
    """One intake-verb transform → a copy with its column-bearing params' Excel-LETTER
    refs resolved by position. A thin caller of the shared :func:`resolve_transform_columns`
    site-walker (the SINGLE place that knows WHICH params carry column refs), passing the
    POSITIONAL letter resolver as the scalar token resolver + the expr letter-rewriter.
    The fuzzy-name resolver (``intake_column_resolve``) reuses the SAME walker so the two
    resolution passes can never drift on which sites they touch (DRY)."""
    return resolve_transform_columns(
        tr,
        # ``extra_skip`` carries the intra-op produced columns the shared walker threads
        # through a lowered ``transform`` op's rules (RC-2) — merged into the letter
        # rewriter's skip so a produced name is never positionally rebound to a source letter.
        scalar_fn=lambda token, *, extra_skip=frozenset():
            token if token in extra_skip else _remap_token(token, header),
        expr_fn=lambda body, *, extra_skip=frozenset():
            _remap_expr_letters(body, header, skip=frozenset(extra_skip)),
    )


def resolve_transform_columns(
    tr: dict,
    *,
    scalar_fn,
    expr_fn,
) -> dict:
    """Apply column-ref resolvers across EVERY column-bearing param of ONE intake-verb
    transform, returning a NEW dict (never mutates ``tr``). This is the SINGLE source of
    truth for "which params hold column references", shared by the POSITIONAL letter
    resolver (:func:`_remap_one_transform`) and the fuzzy NAME resolver
    (``intake_column_resolve.resolve_column_refs_in_transforms``) so the two passes can
    never disagree on coverage.

    ``scalar_fn(token) -> token`` is applied to every SCALAR / list-member column token
    (filter ``column``/``conditions[].column``, derive ``left``/``right``, group ``by``/
    ``agg`` keys/``aggregations[].field``, join ``on``/``left_on``/``right_on``, reconcile
    ``key``/``compare_fields``, pivot ``index``/``columns``/``values``, unpivot
    ``id_vars``/``value_vars``, normalize ``field``).
    ``expr_fn(body) -> body`` is applied to every EXPRESSION string (filter ``predicate``,
    derive ``expr``/``derivations[].expr``/``rules[].expr``) — the ``expr:`` prefix is split
    off + restored. A non-string token / absent key passes through untouched. Pure.

    The ``rules``/``derivations`` list ALSO covers the LOWERED ``transform`` op shape
    (``{type, value|predicate|conditions|field|map|key}`` — what ``filter``/``normalize``/
    ``cast`` verbs lower to at build time): each such rule's type-specific INPUT column refs
    are resolved via :func:`_resolve_rule_columns`, so a portal team's run-time op-chain is
    grounded the SAME way as the top-level intake-verb params (no op-kind blind spot)."""
    new = dict(tr)
    params = dict(tr.get("params") or {})

    def _scalar(value):
        return scalar_fn(value) if isinstance(value, str) else value

    def _resolved_list(values: list[Any]) -> list[Any]:
        """Resolve then stable-dedupe a column list.

        Two authored aliases can legitimately converge on one sampled header during
        grounding (for example ``Thứ 2`` and ``Thứ 2 06/07/2026``). Keeping both makes
        schema ``uniqueItems`` fail even though the user's column choice is unambiguous.
        """
        out: list[Any] = []
        for value in values:
            resolved = _scalar(value)
            if resolved not in out:
                out.append(resolved)
        return out

    # Scalar column fields (filter column/field, derive structured left/right, normalize field).
    for key in ("column", "field", "left", "right"):
        if isinstance(params.get(key), str):
            params[key] = _scalar(params[key])
    # List column fields.
    for key in ("by", "group_by", "on", "join_key", "left_on", "right_on",
                "key", "compare_fields", "index", "columns", "values",
                "id_vars", "value_vars"):
        if isinstance(params.get(key), list):
            params[key] = _resolved_list(params[key])
    # filter conditions[].column.
    if isinstance(params.get("conditions"), list):
        params["conditions"] = [
            {**c, "column": _scalar(c.get("column"))}
            if isinstance(c, dict) and isinstance(c.get("column"), str) else c
            for c in params["conditions"]
        ]
    # filter raw predicate expr.
    if isinstance(params.get("predicate"), str):
        pred = params["predicate"]
        prefix, body = "", pred
        if pred.strip().lower().startswith("expr:"):
            prefix, body = "expr: ", pred.strip()[len("expr:"):].strip()
        params["predicate"] = prefix + expr_fn(body)
    # group agg: a ``{col: func}`` map (resolve KEYS) OR a ``[{column|field, func}]`` list
    # (resolve each item's ``column``/``field``) — both spellings carry the aggregated
    # column refs (the extractor emits the array; the FE/canonical form is the map, RC-3).
    agg_val = params.get("agg")
    if isinstance(agg_val, dict):
        params["agg"] = {
            (_scalar(k) if isinstance(k, str) else k): v
            for k, v in agg_val.items()
        }
    elif isinstance(agg_val, list):
        params["agg"] = [
            {**a, **{k: _scalar(a[k]) for k in ("column", "field") if isinstance(a.get(k), str)}}
            if isinstance(a, dict) else a
            for a in agg_val
        ]
    # group aggregations[].field.
    if isinstance(params.get("aggregations"), list):
        params["aggregations"] = [
            {**a, "field": _scalar(a.get("field"))}
            if isinstance(a, dict) and isinstance(a.get("field"), str) else a
            for a in params["aggregations"]
        ]
    # derive expressions (single + list shapes).
    if isinstance(params.get("expr"), str):
        params["expr"] = expr_fn(params["expr"])
    for list_key in ("derivations", "rules"):
        if isinstance(params.get(list_key), list):
            # Rules run IN DECLARED ORDER, so a column an EARLIER rule PRODUCES (rename
            # target / derive ``field`` / normalize ``as``) is an intra-op intermediate a
            # LATER rule may reference — it must NEVER be positionally/fuzzy-remapped to a
            # source column (the RC-2 silent-wrong class: a short produced name like ``CL``
            # would otherwise rebind to Excel-letter ``header[89]`` on a wide export). Thread
            # the running produced set and SKIP it, mirroring the cross-op ``upstream`` guard.
            grounded_rules: list[Any] = []
            produced_within: set[str] = set()
            for d in params[list_key]:
                grounded_rules.append(_resolve_rule_columns(
                    d, scalar_fn=scalar_fn, expr_fn=expr_fn,
                    intra_op_produced=frozenset(produced_within),
                ))
                produced_within |= _rule_produced_columns(d)
            params[list_key] = grounded_rules
    new["params"] = params
    return new


def _rule_produced_columns(rule: Any) -> set[str]:
    """OUTPUT column name(s) ONE ``rules``/``derivations`` entry EMITS — the intra-op
    intermediates a LATER rule in the SAME op may reference without them being source
    columns: a derive_column ``{as}`` / lowered derive ``{field}``, a normalize ``as``, a
    rename ``map`` VALUES. Pure (mirrors ``intake_column_check._transform_rule_produces``,
    plus the derive_column ``as`` shape this list also carries)."""
    if not isinstance(rule, dict):
        return set()
    out: set[str] = set()

    def _add(v: Any) -> None:
        if isinstance(v, str) and v.strip():
            out.add(v.strip())

    rtype = str(rule.get("type") or "").strip().lower()
    if not rtype:
        # derive_column ``{as, expr}`` entry.
        _add(rule.get("as"))
        _add(rule.get("field"))
        return out
    if rtype == "rename":
        m = rule.get("map")
        if isinstance(m, dict):
            for v in m.values():
                _add(v)
    elif rtype == "derive":
        _add(rule.get("field"))
    elif rtype == "normalize":
        _add(rule.get("as"))  # an explicit ``as`` writes a NEW column; absent → in-place
    return out


def _resolve_rule_columns(rule: Any, *, scalar_fn, expr_fn,
                          intra_op_produced: frozenset[str] = frozenset()) -> Any:
    """Resolve the column refs of ONE list-entry under ``derivations``/``rules``.

    Two shapes share this list key and must BOTH be grounded (else a portal team's
    LLM-guessed abbreviated column survives into a run-time op and crashes — the same
    ``'Số HĐ Đỏ' is not defined`` class as the top-level params, one op-kind over):

      * a derive_column ``{as, expr}`` entry → resolve its ``expr`` (unchanged behaviour);
      * a LOWERED ``transform`` op rule ``{type, …}`` (what ``filter``/``normalize``/``cast``
        verbs lower to — ``operations/transform.py::_apply_rule``) → resolve its
        type-specific INPUT column refs:
          - ``keep_rows``/``drop_rows`` → ``predicate`` expr + ``conditions[].column``;
          - ``derive`` → ``value`` expr (``field`` is the OUTPUT — never remapped);
          - ``normalize``/``cast``/``fill`` → ``field`` (``as`` is the OUTPUT);
          - ``dedupe`` → ``key`` subset;
          - ``rename`` → ``map`` KEYS (source columns; values are OUTPUT names).

    A non-dict / unknown-shape entry passes through untouched. Pure (returns a new dict).

    ``intra_op_produced`` names columns an EARLIER rule in this SAME op produced; they are
    SKIPPED (left verbatim) so a later rule's ref to one is never positionally/fuzzy-remapped
    to a source column (RC-2). It is passed to ``scalar_fn``/``expr_fn`` via their ``extra_skip``
    keyword (both closure factories accept it) AND short-circuited here for the scalar path."""
    if not isinstance(rule, dict):
        return rule

    def _scalar(value):
        if not isinstance(value, str):
            return value
        if value in intra_op_produced:
            return value  # an intra-op-produced column — never a positional/fuzzy source ref
        return scalar_fn(value, extra_skip=intra_op_produced)

    def _expr_with_prefix(body: str) -> str:
        prefix, inner = "", body
        if body.strip().lower().startswith("expr:"):
            prefix, inner = "expr: ", body.strip()[len("expr:"):].strip()
        return prefix + expr_fn(inner, extra_skip=intra_op_produced)

    # derive_column ``{as, expr}`` entry (no rule ``type``) — resolve the expr only.
    if isinstance(rule.get("expr"), str) and "type" not in rule:
        return {**rule, "expr": _expr_with_prefix(rule["expr"])}

    rtype = str(rule.get("type") or "").strip().lower()
    if not rtype:
        return rule

    out = dict(rule)
    if rtype in ("keep_rows", "drop_rows"):
        if isinstance(out.get("predicate"), str):
            out["predicate"] = _expr_with_prefix(out["predicate"])
        if isinstance(out.get("conditions"), list):
            out["conditions"] = [
                {**c, "column": _scalar(c.get("column"))}
                if isinstance(c, dict) and isinstance(c.get("column"), str) else c
                for c in out["conditions"]
            ]
    elif rtype == "derive":
        # ``value`` carries the expr (NOT ``expr`` — the lowered shape); ``field`` is OUTPUT.
        if isinstance(out.get("value"), str):
            out["value"] = _expr_with_prefix(out["value"])
    elif rtype in ("normalize", "cast", "fill"):
        if isinstance(out.get("field"), str):
            out["field"] = _scalar(out["field"])  # ``as`` is OUTPUT — never remapped
    elif rtype == "dedupe":
        if isinstance(out.get("key"), list):
            out["key"] = [_scalar(v) for v in out["key"]]
    elif rtype == "rename":
        # The map KEYS are SOURCE column names; the VALUES are OUTPUT names (kept as-is).
        m = out.get("map")
        if isinstance(m, dict):
            out["map"] = {(_scalar(k) if isinstance(k, str) else k): v for k, v in m.items()}
    return out


__all__ = [
    "resolve_letter_ref",
    "resolve_letter_columns_in_transforms",
    "resolve_transform_columns",
]
