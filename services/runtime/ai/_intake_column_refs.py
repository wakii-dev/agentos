"""Per-kind column-REF extraction + closed-domain VALUE validation (the leaf of the gate).

Split out of ``intake_column_check`` (500-LOC guardrail, rules §6.2) when ``detect`` coverage
landed: that module keeps the PUBLIC contract (``referenced_columns`` / ``produced_columns``
and the re-exports every caller imports), this one holds the per-kind helpers it dispatches
to — the expression parser, the filter/normalize/derive/transform-rule extractors, and the
``detect`` ``checks[]`` extractor.

Two things live here beyond the move:

* :func:`detect_check_columns` — the columns a ``detect`` op's ``checks[]`` READ (TD-0546).
  ``referenced_columns`` did not cover ``detect`` at all, so a check predicate naming a
  column that does not exist sailed past the column gate and only failed at trial — the
  ts_45bb979435d7 session (``abs(so_tien - so_tien_ghi) > 1000 or col['_match'] == 'none'``
  after a rename+reconcile left only ``so_tien_left``/``so_tien_right``/``_match``). It
  reuses the SAME parser the filter predicate uses (:func:`_identifiers_in_expr`) — one
  parser, not a second one — and the same structured ``conditions[].column`` reading.
* :func:`closed_domain_violations` — a comparison against a value the column can NEVER
  hold. A phantom COLUMN fails loud; a phantom VALUE was silently-wrong (``_match ==
  'none'`` is always False, ``!= 'none'`` always True, so the check reports every row or
  none and nobody is told). Deterministic validation, no model involved: the vocabulary is
  the op's own (:data:`RECONCILE_MATCH_VALUES`).

Pure + deterministic, no I/O, no LLM. A leaf: imports stdlib only (``expr_engine`` lazily,
for its function whitelist), so it can never cycle with ``intake_column_check``.
"""
from __future__ import annotations

import ast
import re
from typing import Any

#: TD-0229: a structured-derive operand that is a plain number is a LITERAL, not a column.
_NUMERIC_LITERAL_RE = re.compile(r"^[+-]?\d+(?:\.\d+)?$")


def numeric_literal(value: Any) -> str | None:
    """The canonical text of a plain-number derive operand (``"0"``, ``"1.5"``, ``"-2"``),
    else ``None``. A digits-only header must be referenced via a free ``col['2024']``
    expression; the structured builder reads a bare number as the number (TD-0229)."""
    s = str(value if value is not None else "").strip()
    return s if _NUMERIC_LITERAL_RE.match(s) else None

#: The status values ``reconcile`` puts in its ``_match`` column. SoT:
#: ``services/runtime/operations/reconcile.py::_status`` — the only four strings it can
#: return (``missing_left``/``missing_right`` for a one-sided row, ``mismatch`` past the
#: tolerance, else ``match``). DUPLICATED here deliberately: importing the op module would
#: pull pandas + REGISTER the operation as an import side effect, which this leaf must not
#: do. The duplication is pinned by ``test_detect_column_gate`` running the REAL op and
#: asserting its output values are exactly this tuple, so a drift in the op fails loud.
RECONCILE_MATCH_VALUES: tuple[str, ...] = ("match", "mismatch", "missing_left", "missing_right")

#: column → the CLOSED set of values it can hold. A predicate comparing one of these columns
#: against a string literal OUTSIDE its set is deterministically silent-wrong (always True /
#: always False). Data, not an ``if``: a future column with a known vocabulary is one row.
#: Only columns whose domain the harness knows EXACTLY belong here — a column read from the
#: user's file has an open domain and is never judged.
CLOSED_VALUE_DOMAINS: dict[str, tuple[str, ...]] = {
    "_match": RECONCILE_MATCH_VALUES,
}

#: The ``derive_column`` derivation op that rewrites a text ``column`` from a bound table.
#: SoT: ``services/runtime/operations/_replace_by_table.py::OP`` — duplicated (not imported)
#: for the same reason as :data:`RECONCILE_MATCH_VALUES`: the op module pulls pandas.
_REPLACE_BY_TABLE_OP = "replace_by_table"

# ── expression parsing ───────────────────────────────────────────────────────────────


def _identifiers_in_expr(expr: str) -> set[str]:
    """Parse the column identifiers an expr-engine expression READS.

    The expr engine evaluates Python syntax, so we parse with ``ast`` and collect:
      * every ``ast.Name`` id (a bare column like ``CL`` / ``AF`` / ``Tien_x``), MINUS the
        whitelisted ``SAFE_FUNCTIONS`` names + the ``col`` / ``row`` binding names + the
        JSON-literal aliases (``null`` / ``true`` / ``false``);
      * the string KEY of a ``col['Ký hiệu HĐ']`` Subscript on the ``col`` name (how a
        spaced / Vietnamese header is referenced — ``_intake_filter_rules._col_ref``).

    A function CALL name is excluded (it is in ``SAFE_FUNCTIONS``). A SYNTAX ERROR returns an
    empty set — never raises; a malformed expr is the dry-run/build's concern."""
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
    Py3.9+ bare ``ast.Constant``); ``None`` for a non-string / dynamic key."""
    sl = node.slice
    # Py3.8 wraps the slice in ast.Index; Py3.9+ exposes the Constant directly.
    if isinstance(sl, ast.Index):  # pragma: no cover - only on Python 3.8
        sl = sl.value
    if isinstance(sl, ast.Constant) and isinstance(sl.value, str):
        return sl.value
    return None


def _strip_expr_prefix(predicate: str) -> str:
    """Drop a leading ``expr:`` marker (the free-expression escape hatch) so the residue
    parses as a plain Python expression."""
    s = str(predicate or "").strip()
    if s.lower().startswith("expr:"):
        return s[len("expr:"):].strip()
    return s


def _as_str_list(value: Any) -> list[str]:
    """A param value (scalar / list) → its non-empty string members (column refs)."""
    if isinstance(value, str):
        return [value] if value.strip() else []
    if isinstance(value, (list, tuple)):
        return [str(v) for v in value if isinstance(v, str) and v.strip()]
    return []


# ── per-kind INPUT column refs ───────────────────────────────────────────────────────


def _condition_columns(conditions: Any) -> set[str]:
    """The ``column`` of every structured condition row — the no-predicate shape a guided
    picker emits (``conditions[].column``), shared by a filter op, a lowered
    ``keep_rows``/``drop_rows`` rule and a ``detect`` check."""
    cols: set[str] = set()
    for cond in conditions or []:
        if isinstance(cond, dict):
            c = cond.get("column")
            if isinstance(c, str) and c.strip():
                cols.add(c.strip())
    return cols


def detect_check_columns(params: dict) -> set[str]:
    """The columns a ``detect`` op's ``checks[]`` READ (TD-0546).

    Each check is ``{id, predicate | conditions[]+match, severity, reason}``
    (``operations/detect.py`` + ``operations/_detect_partition.py``), and BOTH readings are
    covered the SAME way the filter op's are: the ``expr:`` predicate through
    :func:`_identifiers_in_expr` (so ``col['_match']`` and a bare ``so_tien`` both surface)
    and the structured rows through :func:`_condition_columns`. ``emit`` / ``severity`` /
    ``reason`` / ``id`` are not columns.

    Before this, ``referenced_columns`` did not cover ``detect`` at all: a check predicate
    naming a column no step produces passed the gate and crashed at trial. Pure."""
    cols: set[str] = set()
    for check in params.get("checks") or []:
        if not isinstance(check, dict):
            continue
        pred = check.get("predicate")
        if isinstance(pred, str) and pred.strip():
            cols |= _identifiers_in_expr(_strip_expr_prefix(pred))
        cols |= _condition_columns(check.get("conditions"))
    return cols


def _filter_normalize_columns(params: dict) -> set[str]:
    """Column refs of a filter/normalize op (intake verb OR lowered ``transform`` op)."""
    cols: set[str] = set()
    # Guided-picker fields (intake verb shape).
    for key in ("column", "field"):
        v = params.get(key)
        if isinstance(v, str) and v.strip():
            cols.add(v.strip())
    cols |= _condition_columns(params.get("conditions"))
    # Raw intake predicate expr (a free-text ``"CL != 0"`` / ``"expr: …"``).
    pred = params.get("predicate")
    if isinstance(pred, str) and pred.strip():
        cols |= _identifiers_in_expr(_strip_expr_prefix(pred))
    # Lowered ``transform`` op rules — cover EVERY rule type that reads a SOURCE column
    # (``operations/transform.py:_apply_rule``) so a raw-``rules`` chain cannot smuggle a
    # phantom column past the gate. Output names (normalize ``as``, derive ``field``, rename
    # map VALUES) are produced, surfaced by ``produced_columns``.
    # ORDER-AWARE: rules run IN SEQUENCE, so a column an EARLIER rule produces (rename
    # target / derive ``field`` / normalize ``as``) that a LATER rule references is an
    # intra-op intermediate, NOT a source column (``rename {VN→Canonical}`` THEN
    # ``normalize``/``cast``/``keep_rows`` on Canonical in ONE op). Subtract the running
    # produced set; a source column referenced BEFORE it is produced still surfaces.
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
        # ``conditions[].column`` (NO predicate string) — collect them so column-existence
        # validation still sees every ref (boundary-shape parity with the executor).
        cols |= _condition_columns(rule.get("conditions"))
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
    and the single ``{field|as, expr}`` shape.

    A ``{"op": "replace_by_table", "column", "table", "from", "to", "as"}`` derivation
    (``column_derive@1.1.0``, ``operations/_replace_by_table.py``) READS its source
    ``column``; ``from``/``to`` name columns of the bound ``table`` input (not the rows), so
    they are not refs here. Any other ``op`` is ignored."""
    cols: set[str] = set()
    explicit = params.get("derivations")
    if not isinstance(explicit, list):
        explicit = params.get("rules")
    if isinstance(explicit, list):
        for d in explicit:
            if not isinstance(d, dict):
                continue
            if isinstance(d.get("expr"), str):
                cols |= _identifiers_in_expr(d["expr"])
            elif d.get("op") == _REPLACE_BY_TABLE_OP:
                src = d.get("column")
                if isinstance(src, str) and src.strip():
                    cols.add(src.strip())
        # The structured/single shapes are mutually exclusive with an explicit list.
        if explicit:
            return cols
    # Structured no-expression builder {as/field, kind, left, right} → left+right ARE cols.
    for key in ("left", "right"):
        v = params.get(key)
        if isinstance(v, str) and v.strip() and numeric_literal(v) is None:
            cols.add(v.strip())
    # Single free-expression {field|as, expr}.
    expr = params.get("expr")
    if isinstance(expr, str) and expr.strip():
        cols |= _identifiers_in_expr(expr)
    return cols


# ── closed-domain VALUE validation ───────────────────────────────────────────────────


def op_predicate_exprs(op: dict) -> list[str]:
    """Every row-level EXPRESSION one op evaluates, in chain order — a ``detect`` check's
    ``predicate``, a filter's ``predicate``, a lowered ``transform`` rule's ``predicate``.

    The reading side of :func:`closed_domain_violations`: those expressions are where a
    comparison against an impossible VALUE hides. Kind-agnostic on purpose (it reads the
    param shapes, not a per-kind branch), so a new op carrying a predicate is covered the
    day it reuses the shape. Pure; never raises."""
    if not isinstance(op, dict):
        return []
    params = op.get("params")
    params = params if isinstance(params, dict) else {}
    out: list[str] = []

    def _add(value: Any) -> None:
        if isinstance(value, str) and value.strip():
            out.append(value)

    _add(params.get("predicate"))
    for check in params.get("checks") or []:
        if isinstance(check, dict):
            _add(check.get("predicate"))
    for rule in params.get("rules") or []:
        if isinstance(rule, dict):
            _add(rule.get("predicate"))
    return out


def _closed_domain_column(node: ast.expr) -> str | None:
    """The closed-vocabulary column one side of a comparison names (a bare ``_match`` or a
    ``col['_match']`` subscript), else ``None``."""
    if isinstance(node, ast.Name) and node.id in CLOSED_VALUE_DOMAINS:
        return node.id
    if (
        isinstance(node, ast.Subscript)
        and isinstance(node.value, ast.Name)
        and node.value.id == "col"
    ):
        key = _subscript_str_key(node)
        if key in CLOSED_VALUE_DOMAINS:
            return key
    return None


def _string_literals(node: ast.expr) -> list[str]:
    """The string literal(s) on the OTHER side of a comparison: a bare ``'none'``, or the
    string members of a literal list/tuple/set (a ``in ('a','b')`` membership test). EMPTY
    when the side is not a pure string literal (another column, a call, a number) — there is
    then nothing to judge, so nothing is reported."""
    if isinstance(node, ast.Constant) and isinstance(node.value, str):
        return [node.value]
    if isinstance(node, (ast.List, ast.Tuple, ast.Set)):
        return [
            e.value for e in node.elts
            if isinstance(e, ast.Constant) and isinstance(e.value, str)
        ]
    return []


def closed_domain_violations(expr: str) -> list[tuple[str, str, tuple[str, ...]]]:
    """Every ``(column, literal, allowed)`` where ``expr`` compares a CLOSED-vocabulary
    column against a string value it can never hold.

    Why this is a gate and not a warning: a phantom COLUMN crashes at run (fail-loud), but a
    phantom VALUE evaluates fine and is silently wrong — ``col['_match'] == 'none'`` matches
    no row (the check reports nothing, ever) and ``!= 'none'`` matches every row (the check
    reports all of them). Both read as a working flow. The session that motivated this wrote
    exactly ``'none'`` for "chỉ có ở một bên", whose real values are ``missing_left`` /
    ``missing_right``.

    Only ``==`` / ``!=`` / ``in`` / ``not in`` carry a vocabulary reading; an ordering
    comparison on a status string has none and is left to the expr engine. DEDUPED by
    ``(column, literal)``, order-stable. Pure; a malformed expr yields ``[]`` (never raises —
    the build/dry-run owns a syntax error)."""
    src = _strip_expr_prefix(expr)
    if not src:
        return []
    try:
        tree = ast.parse(src, mode="eval")
    except SyntaxError:
        return []
    out: list[tuple[str, str, tuple[str, ...]]] = []
    seen: set[tuple[str, str]] = set()
    for node in ast.walk(tree):
        if not isinstance(node, ast.Compare):
            continue
        left = node.left
        for cmp_op, right in zip(node.ops, node.comparators):
            if isinstance(cmp_op, (ast.Eq, ast.NotEq, ast.In, ast.NotIn)):
                # Either side may carry the column (``_match == 'x'`` / ``'x' == _match``).
                for col_side, lit_side in ((left, right), (right, left)):
                    column = _closed_domain_column(col_side)
                    if column is None:
                        continue
                    allowed = CLOSED_VALUE_DOMAINS[column]
                    for literal in _string_literals(lit_side):
                        if literal not in allowed and (column, literal) not in seen:
                            seen.add((column, literal))
                            out.append((column, literal, allowed))
            left = right  # a CHAINED comparison compares each adjacent pair
    return out


__all__ = [
    "CLOSED_VALUE_DOMAINS",
    "RECONCILE_MATCH_VALUES",
    "closed_domain_violations",
    "detect_check_columns",
    "op_predicate_exprs",
    "_as_str_list",
    "_derive_columns",
    "_filter_normalize_columns",
    "_identifiers_in_expr",
    "_strip_expr_prefix",
    "_subscript_str_key",
    "_transform_rule_columns",
    "_transform_rule_produces",
]
