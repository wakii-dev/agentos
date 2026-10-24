"""Filter-predicate composition for the deterministic intake builder.

Split out of ``_intake_build_parts.py`` to keep that module under the 500-LOC code
guardrail. This is the self-contained, deterministic logic that turns an intake
``filter`` transform's params — the FE FilterPicker's guided ``{column, predicate}``
shape, a full ``expr:`` predicate, or an explicit ``rules`` list — into the run-time
``transform`` op's ``keep_rows`` rule(s).

WHY this exists as its own module: the composition must be EXACTLY right or the filter
silently misbehaves — an empty/bare predicate becomes a no-op that keeps EVERY row (the
reported "result was unfiltered, CL=0 rows still present" defect), while a mis-quoted
value crashes the expr engine. The composition normalizes the comparator spellings an
extractor / accountant actually emits (``<>``/``=``/``khác``/``bằng``…) to the engine
operator, anchors the column the picker stores separately, and — critically — returns
an honest ISSUE (map-or-refuse) when NOTHING usable is present rather than emitting an
empty/no-op op.

Deterministic, no I/O. Pure string composition — no pandas, no registry, no LLM.
"""
from __future__ import annotations

import re
from typing import Any

# Depth-2 (Q3): the structured-condition → expr composition is the NEUTRAL,
# executor-side composer (no ai/ dependency — the executor must not import from ai/).
# Both the run-time op (operations/transform.py) AND this intake builder import it from
# there. Aliased to the historical underscore names so existing importers
# (``_intake_build_transforms``, tests) that read ``_intake_filter_rules._col_ref`` keep
# working unchanged. ``compose_one`` gates buildability; ``quote_filter_value`` is reused
# by the guided ``{column, predicate}`` composer below.
from services.runtime.operations._conditions import (
    col_ref as _col_ref,
    compose_one as _compose_one,
    quote_filter_value as _quote_filter_value,
    is_empty_cell_test as _is_empty_cell_test,
)
from ._intake_column_refs import numeric_literal


def _operand_ref(value: str) -> str:
    """Structured-derive operand → expr text: a plain number stays a literal (TD-0229 — a
    ``right: "0"`` used to become ``col["0"]``), anything else is a column ref."""
    lit = numeric_literal(value)
    return lit if lit is not None else _col_ref(value)


#: A guided-filter comparator → the expr-engine operator it composes to. Accepts the
#: natural-language / spreadsheet spellings an extractor or accountant emits (``<>``,
#: ``=``, ``khác``, ``bằng``…) and normalizes to the engine's Python comparator. Ordered
#: longest-first at match time so ``!=``/``>=`` win over the bare ``=``/``>``.
_FILTER_CMP_ALIASES: dict[str, str] = {
    "==": "==", "=": "==", "!=": "!=", "<>": "!=", "≠": "!=",
    ">=": ">=", "≥": ">=", "<=": "<=", "≤": "<=", ">": ">", "<": "<",
    # Vietnamese / English word forms the đối-soát extractor commonly emits.
    "khác": "!=", "khac": "!=", "bằng": "==", "bang": "==",
    "lớn hơn": ">", "lon hon": ">", "nhỏ hơn": "<", "nho hon": "<",
    "không bằng": "!=", "khong bang": "!=",
}

#: Comparator tokens tried longest-first so a 2-char op (``!=``) is matched before the
#: 1-char prefix (``!``/``=``) and a multi-word VI form before its first word.
_FILTER_CMP_TOKENS: tuple[str, ...] = tuple(
    sorted(_FILTER_CMP_ALIASES, key=len, reverse=True)
)


def filter_rules_or_issue(
    params: dict[str, Any],
) -> tuple[list[dict[str, Any]], str | None]:
    """An intake ``filter`` → ``(keep_rows rules, None)`` or ``([], issue)``.

    Four accepted shapes (most→least explicit):
      * an explicit ``rules`` list → pass through unchanged (advanced authoring);
      * a FULL expr predicate (``"expr: CL != 0"`` / ``"CL != 0"``) → keep_rows as-is;
      * the guided-picker shape ``{column, predicate: "<cmp> <value>"}`` (the FE's
        FilterPicker stores the column SEPARATELY and a comparator-only predicate) →
        COMPOSED here into the full expression the engine evaluates (``"CL != 0"`` /
        ``"Trang_thai == 'Hủy'"`` …; ``contains v`` → ``"'v' in col"``). Comparator
        aliases (``<>``/``=``/``khác``/``bằng``…) normalize to the engine operator;
      * a column-only ``{column}`` / ``{column, predicate: ""}`` (no comparator at all) →
        the đối-soát default ``<column> != 0`` (a discrepancy filter keeps the non-zero
        rows) — the single most common intake. A comparator WITH an empty value
        (``"!="``, ``"== ''"``, ``"khác null"``) is a condition, not this default: it
        follows the ONE empty-cell rule (``operations/_conditions.is_empty_cell_test``).

    Returns ``([], issue)`` ONLY when NOTHING usable is present (no rules, no column,
    no predicate) so the caller can REFUSE honestly (map-or-refuse) instead of emitting
    an empty/no-op filter that the schema gate would later reject OR that would silently
    keep every row at run (the exact unfiltered-output defect). Deterministic, pure."""
    if isinstance(params.get("rules"), list) and params["rules"]:
        return list(params["rules"]), None

    # ``mode`` (Giữ/Xóa toggle) selects the rule type for EVERY non-passthrough shape, so
    # the user never has to negate a keep-filter by hand (the un-intuitive ``not(...)``).
    rtype = _rule_type(params)

    # Structured multi-condition form {mode, match, conditions[]} — the no-expression
    # builder. Depth-2 (Q3): EMIT the STRUCTURED conditions as the run-time
    # representation the executor evaluates directly — NOT a composed predicate string
    # (kill the lossy one-way compose-then-store). Buildability is still gated by the
    # shared composer (``compose_one``): a condition that cannot compose (no column /
    # bad op / a text op with no value) is dropped, and if NOTHING is buildable we
    # REFUSE honestly instead of shipping a no-op filter.
    conditions = params.get("conditions")
    if isinstance(conditions, list) and conditions:
        buildable = [
            _clean_condition(c)
            for c in conditions
            if isinstance(c, dict) and _compose_one(c) is not None
        ]
        if buildable:
            return [{
                "type": rtype,
                "conditions": buildable,
                "match": _match_mode(params.get("match")),
            }], None
        return [], (
            "Bước lọc chưa có điều kiện hợp lệ — mỗi điều kiện cần chọn cột, "
            "phép so sánh và giá trị."
        )

    raw_pred = params.get("predicate")
    predicate = raw_pred.strip() if isinstance(raw_pred, str) else ""
    column = str(params.get("column") or "").strip()

    # A full expr (``expr: …`` or an already-composed comparison) → keep verbatim.
    if predicate.startswith("expr:"):
        return [{"type": rtype, "predicate": predicate}], None

    if column:
        composed = _compose_filter_predicate(column, predicate)
        if composed is None:
            # Un-composable boolean/parenthesised/function-call predicate → REFUSE
            # instead of the silent string-equality wipe. Route to the structured
            # multi-condition builder (which composes "chứa CẢ X VÀ Y" correctly).
            return [], (
                "Điều kiện lọc quá phức tạp để tự dịch (có NOT/AND/OR/contains…). "
                "Hãy dùng bộ điều kiện có cấu trúc — chọn cột, phép so sánh và giá trị "
                "cho từng điều kiện, và Giữ/Xóa — ví dụ: Xóa dòng có cột TenSP CHỨA "
                "'vật phẩm' VÀ CHỨA 'cục nóng'."
            )
        return [{"type": rtype, "predicate": composed}], None

    # No column to anchor on: a bare predicate is taken as the full expression (it must
    # already reference its column); an empty everything is the only un-buildable case.
    if predicate:
        return [{"type": rtype, "predicate": predicate}], None

    return [], (
        "Bước lọc chưa có điều kiện — hãy chọn cột và điều kiện lọc "
        "(vd: giữ các dòng có chênh lệch khác 0)."
    )


def filter_rules(params: dict[str, Any]) -> list[dict[str, Any]]:
    """The rules-only view of :func:`filter_rules_or_issue` (an un-buildable filter
    degrades to ``[]`` here, as the historical callers expect; the builder uses
    :func:`filter_rules_or_issue` to REFUSE instead of shipping ``[]``)."""
    rules, _issue = filter_rules_or_issue(params)
    return rules


#: A predicate that survived EVERY guided form (contains/startswith/in/comparator) and
#: still carries expression structure — parentheses, a boolean keyword, or a function
#: call like ``contains(…)`` — cannot be faithfully reduced to a single column
#: comparison. The OLD fallback wrapped the whole prose as ``column == '<60 chars>'``,
#: which SILENTLY keeps 0 rows (the live FAF001 ``NOT (contains('vật phẩm') AND
#: contains('cục nóng'))`` data-wipe — succeeded run, empty .xlsx, no error). Detecting
#: it lets the composer REFUSE and route the user to the structured multi-condition
#: builder, which DOES compose "drop rows containing BOTH X and Y".
_COMPLEX_PREDICATE_RE = re.compile(
    r"[()]|\b(?:not|and|or|contains|matches|regex|startswith|in)\b|&&|\|\|", re.IGNORECASE
)


def _compose_filter_predicate(column: str, predicate: str) -> str | None:
    """Compose a guided ``{column, predicate}`` into a full expr-engine predicate.

    ``predicate`` may be: empty (``""``) → the đối-soát default ``<column> != 0``;
    ``==``/``!=`` with an EMPTY value (``"!="``, ``"== ''"``, ``"khác null"``) or a bare
    empty literal (``"''"``/``"null"``) → the shared empty-cell test (composed by
    ``compose_one``, never a second spelling); an ordering comparator with no value →
    ``<column> <op> 0``; ``"<cmp> <value>"`` → ``<column> <op> <value>`` with the
    value quoted as needed; ``"contains v"`` → ``"'v' in <column>"``; or already a full
    expression that names the column → kept as-is. Never drops the column choice (the
    silent-drop defect) and never emits a bare comparator the engine cannot parse.

    Returns ``None`` (REFUSE) for a leftover predicate that still looks like an
    EXPRESSION the guided path could not parse (boolean/parenthesised/function-call) —
    so the caller maps-or-refuses instead of the silent string-equality fallback."""
    pred = predicate.strip()

    contains_match = re.match(r"^contains\s+(.+)$", pred, flags=re.IGNORECASE)
    if contains_match:
        return f"{_quote_filter_value(contains_match.group(1), force=True)} in {column}"

    startswith_match = re.match(r"^startswith\s+(.+)$", pred, flags=re.IGNORECASE)
    if startswith_match:
        return f"{column}.startswith({_quote_filter_value(startswith_match.group(1), force=True)})"

    # Membership ("in a, b, c") → ``column in ['a','b','c']`` — the in-set / lookup-set filter
    # (the validated BR-05 Tích-hợp case: keep rows whose key is in a fixed value set the
    # user/extractor lists). Values are comma/semicolon-separated.
    inset_match = re.match(r"^in\s+(.+)$", pred, flags=re.IGNORECASE)
    if inset_match:
        items = [v.strip() for v in re.split(r"[;,]", inset_match.group(1)) if v.strip()]
        quoted = ", ".join(_quote_filter_value(v, force=True) for v in items)
        return f"{column} in [{quoted}]"

    # Empty predicate → the đối-soát default: keep the discrepancy (non-zero) rows.
    if not pred:
        return f"{column} != 0"

    op, rest = _split_comparator(pred)
    if op is not None:
        value = rest.strip()
        if _is_empty_cell_test(op, value):
            # ONE empty-cell rule (``operations/_conditions``): the same condition the
            # structured form stores, composed by the same composer.
            return _compose_one({"column": column, "op": op, "value": value})
        # An ordering comparator with no value → the đối-soát 0 (compose_one's default).
        if not value:
            value = "0"
        return f"{column} {op} {_quote_filter_value(value)}"

    # No recognizable comparator/form. A predicate that already NAMES the column is a
    # deliberate full expression (the free-text escape hatch) → keep it. A leftover that
    # still carries expression STRUCTURE (parens / NOT·AND·OR / a ``contains(…)`` call)
    # is something the guided path failed to parse — REFUSE (return None) so the caller
    # routes to the structured builder, instead of the old ``column == '<whole prose>'``
    # fallback that SILENTLY keeps 0 rows. Only a plain literal value (``'Hủy'``) is safe
    # to keep-equal.
    if re.search(rf"\b{re.escape(column)}\b", pred):
        return pred
    if _is_empty_cell_test("==", pred):
        # A bare empty literal (``''`` / ``null``) is "cell is empty" — the shared rule.
        return _compose_one({"column": column, "op": "==", "value": pred})
    if _COMPLEX_PREDICATE_RE.search(pred):
        return None
    return f"{column} == {_quote_filter_value(pred)}"


def _split_comparator(pred: str) -> tuple[str | None, str]:
    """Split a predicate into (normalized engine operator, remainder), longest-first.

    Recognizes symbolic (``!=``/``<>``/``>=``…) and VI/EN word (``khác``/``bằng``…)
    comparators at the START of the predicate. Returns ``(None, pred)`` when none lead
    the string (the caller then treats it as a full expression or an equality value)."""
    low = pred.casefold()
    for token in _FILTER_CMP_TOKENS:
        tok = token.casefold()
        if low.startswith(tok):
            # A word-form token must be followed by a boundary (space/end) so "bằng" does
            # not swallow a column name like "bangGiá"; a symbolic token has no such risk.
            rest = pred[len(token):]
            if token[0].isalpha() and rest[:1].strip() != "" and rest[:1].isalnum():
                continue
            return _FILTER_CMP_ALIASES[token], rest
    return None, pred


def _rule_type(params: dict[str, Any]) -> str:
    """``mode`` → the transform rule type. ``drop`` (xóa dòng khớp) → ``drop_rows``;
    anything else (default ``keep`` — backward-compatible with the historical keep-only
    filter) → ``keep_rows``. One Giữ/Xóa toggle then drives every filter shape."""
    mode = str(params.get("mode") or "keep").strip().lower()
    return "drop_rows" if mode in ("drop", "remove", "xoa", "xóa") else "keep_rows"


#: Structured-filter match selector → the schema's all/any enum. Mirrors the shared
#: composer's join choice (any/or/bất kỳ → OR → "any"; else AND → "all") so the STORED
#: ``match`` and the run-time AND/OR are guaranteed consistent.
def _match_mode(match: Any) -> str:
    return "any" if str(match or "").strip().lower() in ("any", "or", "bất kỳ", "bat ky") else "all"


def _clean_condition(cond: dict[str, Any]) -> dict[str, Any]:
    """Project a structured condition to the schema's ``filterCondition`` shape
    (``{column, op, value?, ci?}``) so the STORED op validates
    (``additionalProperties: false``) and round-trips cleanly to the editor. ``op`` is
    lower-cased to the enum spelling; ``column`` keeps its case (column names are
    case-sensitive); ``value`` is preserved verbatim (any JSON type) and ``ci`` only
    when explicitly present (absence → the composer's case-insensitive default)."""
    out: dict[str, Any] = {
        "column": str(cond.get("column") or "").strip(),
        "op": str(cond.get("op") or "").strip().lower(),
    }
    if "value" in cond and cond.get("value") is not None:
        out["value"] = cond["value"]
    if "ci" in cond:
        out["ci"] = bool(cond["ci"])
    return out


__all__ = ["filter_rules_or_issue", "filter_rules", "_col_ref", "_operand_ref"]
