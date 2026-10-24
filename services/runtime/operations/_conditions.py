"""Structured filter-condition → expr-engine composition (NEUTRAL, executor-side).

This is the single, deterministic logic that turns a structured filter condition —
``{column, op, value, ci}`` — into an expr-engine sub-expression, and joins a list of
them with AND/OR (``match`` all/any). It is the run-time evaluation backend for the
``keep_rows``/``drop_rows`` Depth-2 form (``operations/transform.py``) AND the
buildability gate the deterministic intake builder reuses
(``services/runtime/ai/_intake_filter_rules.py``).

WHY this lives under ``operations/`` (not ``ai/``): the EXECUTOR must compose a
condition's row-mask expr at evaluation time, but the executor must NOT depend on the
``ai/`` package (that is the wrong-direction dependency this module fixes — the intake
builder is an ``ai/`` consumer of the run-time op vocabulary, never the other way
round). So the composer is neutral: stdlib only, no pandas, no registry, no LLM, no
``ai/`` import. Both sides import it from here.

Depth-2 contract (teams-wizard-coherence Q3): a structured filter STORES its
``conditions[]`` (the canonical representation); the composed expr is derived at
eval time and NEVER persisted (no lossy compose-then-store predicate artifact). The
op enum here is the executor's accepted set and MUST equal
``operation_kinds.schema.json $defs/filterCondition.op``.

Empty-cell rule (ONE definition, shared with ``_conditions_vectorised``): an ``==`` /
``!=`` condition whose value is EMPTY — the key absent, ``None``, ``""`` (blank after
strip) or the literal ``'null'`` — tests whether the CELL is empty, and a cell is empty
when it is null (``None`` / NaN / NaT, i.e. a missing value) or text that is blank after
strip. So ``{"op": "==", "value": ""}`` matches "", "  ", None and NaN alike (a "missing
field" rule), and ``!=`` keeps exactly the non-empty cells. Before this rule an empty
value compared against the đối-soát ``0`` and never matched an empty cell (silent-wrong).
Ordering comparators (``> >= < <=``) keep the documented default: no value ⇒ ``0``.

Deterministic, pure string composition.
"""
from __future__ import annotations

import json
import re
from typing import Any


def col_ref(name: str) -> str:
    """Reference a column inside a COMPOSED expression. A clean identifier is used bare
    (readable + matches existing specs/tests, e.g. ``CL``, ``Tien_x``); a header the
    parser cannot bind as an identifier — spaces / punctuation / Vietnamese with spaces
    (``"Ký hiệu HĐ"``, ``"Số HĐ Đỏ"``) — is reached via the per-row ``col`` dict that the
    derive/predicate ops bind: ``col['Ký hiệu HĐ']``. So the no-expression builders work
    for real headers, not just identifier-safe ones."""
    s = str(name).strip()
    return s if s.isidentifier() else f"col[{json.dumps(s, ensure_ascii=False)}]"


#: Comparators the structured multi-condition builder accepts. MUST equal the
#: ``operation_kinds.schema.json $defs/filterCondition.op`` enum (the schema is honest
#: about exactly what the executor will run).
MULTI_COND_OPS = frozenset({
    "==", "!=", ">", ">=", "<", "<=", "contains", "not_contains", "startswith", "in",
})


#: Comparators for which an EMPTY value means "the cell is empty" (module docstring).
EMPTINESS_OPS = frozenset({"==", "!="})


def is_empty_value(raw: Any) -> bool:
    """True when a condition's ``value`` is EMPTY: absent/``None``, blank text or the
    literal ``'null'`` (the extractor's spelling of a missing value)."""
    if raw is None:
        return True
    text = str(raw).strip()
    return text == "" or text.lower() == "null"


def quote_filter_value(raw: str, *, force: bool = False) -> str:
    """Quote a guided-filter comparison value for the expr engine: numbers and the
    engine literals (true/false/null) stay bare (unless ``force`` — the ``in`` form
    needs a string); an already-quoted value passes through; everything else is
    single-quoted (the accountant typed a plain text like ``Hủy``)."""
    value = raw.strip()
    if (value.startswith("'") and value.endswith("'") and len(value) >= 2) or (
        value.startswith('"') and value.endswith('"') and len(value) >= 2
    ):
        return value
    if not force:
        if re.match(r"^-?\d+(\.\d+)?$", value) or value.lower() in ("true", "false", "null"):
            return value
    escaped = value.replace("\\", "\\\\").replace("'", "\\'")
    return f"'{escaped}'"


def compose_one(cond: dict[str, Any]) -> str | None:
    """Compose ONE structured condition ``{column, op, value, ci}`` → an expr-engine
    sub-expression, or ``None`` when un-buildable (missing column/value/op). ALL user
    text is escaped before it enters the (sandboxed) expression: a ``contains`` value is
    ``re.escape``-d into a regex literal; comparison values go through
    ``quote_filter_value``. ``ci`` makes contains/not_contains/startswith case-folded."""
    column = str(cond.get("column") or "").strip()
    op = str(cond.get("op") or "").strip().lower()
    raw_val = cond.get("value")
    value = "" if raw_val is None else str(raw_val).strip()
    # ``ci`` defaults to TRUE (case-insensitive) when ABSENT so the composed behaviour
    # matches the FilterPicker, whose checkbox shows checked-by-default (``ci !== false``)
    # and R-3 ("mặc định bật"). An absent flag on an externally-injected (LLM/extractor)
    # condition would otherwise compose case-SENSITIVE while the UI claims case-insensitive
    # — a silent WYSIWYG divergence. Only an EXPLICIT ``ci: false`` turns folding off.
    ci = bool(cond.get("ci", True))
    if not column or op not in MULTI_COND_OPS:
        return None
    # Reference the column so a non-identifier header ("Ký hiệu HĐ") works via col['…'].
    col = col_ref(column)

    if op in ("contains", "not_contains"):
        if not value:
            return None
        if ci:
            pat = quote_filter_value("(?i)" + re.escape(value), force=True)
            expr = f"regex_match({col}, {pat})"
        else:
            expr = f"{quote_filter_value(value, force=True)} in {col}"
        return f"not ({expr})" if op == "not_contains" else expr

    if op == "startswith":
        if not value:
            return None
        if ci:
            pat = quote_filter_value("(?i)^" + re.escape(value), force=True)
            return f"regex_match({col}, {pat})"
        return f"{col}.startswith({quote_filter_value(value, force=True)})"

    if op == "in":
        items = [v.strip() for v in re.split(r"[;,]", value) if v.strip()]
        if not items:
            return None
        quoted = ", ".join(quote_filter_value(v, force=True) for v in items)
        return f"{col} in [{quoted}]"

    if op in EMPTINESS_OPS and is_empty_value(raw_val):
        # Empty-cell rule (module docstring): null OR blank text — ``cell_text`` maps
        # None (NaN/NaT upstream) to "", so one test covers both.
        blank = f"cell_text({col}).strip() == ''"
        return blank if op == "==" else f"not ({blank})"

    # Ordering comparator (> >= < <=); a missing value defaults to the đối-soát 0.
    cmp_val = value if value != "" else "0"
    return f"{col} {op} {quote_filter_value(cmp_val)}"


def compose_conditions(conditions: list[Any], match: str) -> str | None:
    """Join structured conditions with AND (``match=all``, default) / OR (``match=any``).
    Each sub-expression is parenthesised so join precedence is unambiguous. Returns
    ``None`` when no condition is buildable (caller then refuses / fails closed, never
    ships a no-op)."""
    parts: list[str] = []
    for cond in conditions:
        if isinstance(cond, dict):
            sub = compose_one(cond)
            if sub:
                parts.append(f"({sub})")
    if not parts:
        return None
    joiner = " or " if str(match).strip().lower() in ("any", "or", "bất kỳ", "bat ky") else " and "
    return joiner.join(parts)


__all__ = [
    "EMPTINESS_OPS",
    "MULTI_COND_OPS",
    "col_ref",
    "is_empty_value",
    "quote_filter_value",
    "compose_one",
    "compose_conditions",
]
