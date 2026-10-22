"""The structured evidence of a RULE op — its vocabulary and its ONE reader (split from
``_op_grounding``, which sat at its 500-LOC budget; no behaviour change for the fields it
already read).

Harness mapping (rules §0): **Context** — what a rule op names (type, columns, operator,
operands, direction, and the reshape parts: group-by, function, output name, normalizers)
read the same way by every consumer: the op grounding gate (``_op_grounding``), the
consensus key (``_analysis_consensus``), the column ownership pass and the rule compiler
(``_rule_params`` / ``_rule_compilers``). One normaliser, so a vote, a gate verdict and a
compiled step can never read a rule differently.

The analyzer tool schema (``_job_analyzer_schema_parts.RULE_EVIDENCE_SCHEMA``) imports the
closed vocabularies below; the reshape parts are read under the field names that schema
declares (plus the alias spellings the executors' own builders accept). Typed fields are read
through the schema (``_job_analyzer_output.coerce_rule_evidence`` — ``"keep": "true"`` is
``True``). Pure + deterministic; nothing here names a business process.
"""
from __future__ import annotations

from typing import Any, Mapping

from ._job_analyzer_output import coerce_rule_evidence

#: Comparison operators of the ``rule`` evidence object (schema vocabulary — the tool
#: schema ``_job_analyzer_schema_parts.RULE_EVIDENCE_SCHEMA`` imports this list).
OPERATORS: tuple[str, ...] = ("eq", "ne", "gt", "gte", "lt", "lte", "contains", "not_contains",
                              "in", "not_in", "between", "is_empty", "not_empty")
#: Operators with no operand (the column alone is tested).
UNARY = frozenset({"is_empty", "not_empty"})

#: OPERATOR TAXONOMY — what a rule of each type must name to be built (golden round 3).
#: The requirement classes:
#:
#: * ``compare``          — keeps / flags rows by comparing a column: ≥ 1 grounded column, an
#:   operator from :data:`OPERATORS`, and (unless unary) a grounded OPERAND — every value a
#:   literal of the quote / a sample value of that column / a known column / ``RUN_DATE``,
#:   or, with no value, a second grounded column (column-vs-column comparison).
#: * ``columns``          — acts on named columns: ≥ 1 column, every one grounded.
#: * ``columns_if_named`` — a deterministic WHOLE-ROW op when it names no column (drop exact
#:   duplicate rows / fully empty rows — the tool schema's own contract); the columns it
#:   names are grounded.
#:
#: A ``normalize`` / ``aggregate`` naming no column is NOT a whole-table rule (golden round
#: 5, orchestrator decision): "normalise the data" / "sum it" says neither what nor which
#: column — not deterministic (R-9), and it composes a step that does nothing asked — so it
#: needs its columns (``columns``) and is otherwise asked back.
#: * ``derive``           — a new column from an expression: the input columns it names are
#:   grounded; naming none, it needs the expression (``values``) — a constant / literal
#:   expression is grounded by the op's quote, which the evidence check already verified.
#:
#: Values of non-``compare`` rules are not operands (an aggregate's function, a rename's new
#: name, a derive's expression) and are never checked as literals.
RULE_REQUIREMENTS: dict[str, str] = {
    "filter": "compare", "flag": "compare",
    "dedupe": "columns_if_named", "drop_empty": "columns_if_named",
    "rename": "columns", "derive": "derive",
    "normalize": "columns", "aggregate": "columns",
    "sort": "columns",
}
#: Rule types of the ``rule`` evidence object (schema vocabulary — imported by the schema).
RULE_TYPES: tuple[str, ...] = tuple(RULE_REQUIREMENTS)
#: An op KIND that names its rule type by itself (an ``aggregate`` op with no structured
#: items is still an aggregate; a ``transform`` / ``detect`` with none says nothing).
KIND_RULE_TYPE = {"aggregate": "aggregate"}

#: Keys of the reshape parts (schema field first, then the alias spellings the executors'
#: builders accept). ``as`` NAMES a column the op creates — never grounded as an input.
GROUP_KEYS: tuple[str, ...] = ("group_by", "by")
FUNCTION_KEYS: tuple[str, ...] = ("function", "func", "aggregation", "agg", "arithmetic")
AS_KEYS: tuple[str, ...] = ("as", "output_column", "new_name", "target_column")
NORMALIZER_KEYS: tuple[str, ...] = ("normalizers", "normalize", "ops")
#: ``params_sketch`` / ``rule`` keys whose values NAME the columns an op creates (shared with
#: the placement pass, ``_column_ownership``).
CREATE_KEYS: frozenset[str] = frozenset(AS_KEYS)

_COLUMN_KEYS = ("column", "columns", "column_role", "group_by", "old_name", "field", "by")


def strings(v: Any) -> list[str]:
    """A string / number / list of them → the non-blank strings (anything else → ``[]``)."""
    if isinstance(v, (list, tuple)):
        return [str(x) for x in v if isinstance(x, (str, int, float)) and str(x).strip()]
    return [str(v)] if isinstance(v, (str, int, float)) and str(v).strip() else []


def _first(item: Mapping[str, Any], keys: tuple[str, ...]) -> list[str]:
    for key in keys:
        found = [s.strip() for s in strings(item.get(key))]
        if found:
            return found
    return []


def _from_mapping(item: Mapping[str, Any], default_type: str = "") -> dict[str, Any]:
    """Normalise one evidence item (``rule`` or a ``params_sketch`` item), its typed fields
    read by the rule evidence schema (``"keep": "true"`` is ``True``; A1). An operator counts
    only when it is in :data:`OPERATORS`; a rule-type word in the operator field names the
    type. A column named inside an operand OBJECT is a column the rule names. The reshape
    parts (``group_by`` — also counted among ``columns``, ``function``, ``as``,
    ``normalizers``) are read as written, lower-cased where they are vocabulary words."""
    item, cols = coerce_rule_evidence(item), []
    operands = [x for k in ("values", "value") for x in (
        item.get(k) if isinstance(item.get(k), list) else [item.get(k)])
        if isinstance(x, Mapping)]
    for source in (item, *operands):
        for key in _COLUMN_KEYS:
            cols += strings(source.get(key))
    rtype = str(item.get("type") or "").strip().lower()
    word = str(item.get("operator") or item.get("op") or "").strip().lower()
    if rtype not in RULE_REQUIREMENTS and word in RULE_REQUIREMENTS:
        rtype = word
    return {"type": rtype or default_type,
            "columns": cols,
            "operator": word if word in OPERATORS else "",
            "values": strings(item.get("values")) + strings(item.get("value")),
            "keep": item.get("keep") if isinstance(item.get("keep"), bool) else None,
            "group_by": _first(item, GROUP_KEYS),
            "function": [f.lower() for f in _first(item, FUNCTION_KEYS)],
            "as": _first(item, AS_KEYS),
            "normalizers": [n.lower() for n in _first(item, NORMALIZER_KEYS)]}


def requirement(ev: Mapping[str, Any]) -> str:
    """The requirement class of one evidence item (:data:`RULE_REQUIREMENTS`). A type outside
    the taxonomy compares when it carries an operator, else it must name its columns."""
    if ev["type"] in RULE_REQUIREMENTS:
        return RULE_REQUIREMENTS[ev["type"]]
    return "compare" if ev["operator"] else "columns"


def says_something(ev: Mapping[str, Any]) -> bool:
    """An evidence item counts when it names a column, an operator, a value or a known type."""
    return bool(ev["columns"] or ev["operator"] or ev["values"]
                or ev["type"] in RULE_REQUIREMENTS)


def rule_evidence(op: Mapping[str, Any]) -> list[dict[str, Any]]:
    """The rule's structured evidence: the ``rule`` object, else the structured items of
    ``params_sketch`` (``rules[]`` / ``checks[]`` / the sketch itself). An item counts when
    :func:`says_something`. ``[]`` = none (an ``aggregate`` op is then judged as a bare
    aggregate — :data:`KIND_RULE_TYPE`)."""
    default = KIND_RULE_TYPE.get(str(op.get("kind") or "").strip().lower(), "")
    rule = op.get("rule")
    if isinstance(rule, Mapping):
        return [_from_mapping(rule, default)]
    sketch = op.get("params_sketch")
    items: list[Mapping[str, Any]] = []
    if isinstance(sketch, Mapping):
        items = [x for k in ("rules", "checks") for x in (sketch.get(k) or [])
                 if isinstance(x, Mapping)] or [sketch]
    found = [e for e in (_from_mapping(x, default) for x in items) if says_something(e)]
    if not found and default:
        found = [_from_mapping({}, default)]
    return found


__all__ = ["AS_KEYS", "CREATE_KEYS", "FUNCTION_KEYS", "GROUP_KEYS", "KIND_RULE_TYPE",
           "NORMALIZER_KEYS", "OPERATORS", "RULE_REQUIREMENTS", "RULE_TYPES", "UNARY",
           "requirement", "rule_evidence", "says_something", "strings"]
