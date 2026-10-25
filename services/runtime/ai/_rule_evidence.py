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

from services.runtime.operations.aggregate import _AGG_FUNCS  # the executor's own table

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
#: ``unpivot`` (wide → long: one row per value column) is a ``columns`` rule: its
#: ``columns`` are the IDENTIFIER columns kept as they are, every one grounded. The columns
#: it unfolds (``value_columns`` — omitted = every other column) and the two columns it
#: creates (``var_name`` / ``value_name``) are not inputs and are never grounded as such.
#:
#: Values of non-``compare`` rules are not operands (an aggregate's function, a rename's new
#: name, a derive's expression) and are never checked as literals.
RULE_REQUIREMENTS: dict[str, str] = {
    "filter": "compare", "flag": "compare",
    "dedupe": "columns_if_named", "drop_empty": "columns_if_named",
    "rename": "columns", "derive": "derive",
    "normalize": "columns", "aggregate": "columns",
    "sort": "columns", "unpivot": "columns",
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
#: ``unpivot`` parts: the columns it unfolds, and the names of the two columns it creates
#: (the header a value came from / the value) — schema field first, then the intake builder's
#: spellings (``_intake_build_transforms``).
VALUE_COLUMN_KEYS: tuple[str, ...] = ("value_columns", "value_vars")
VAR_NAME_KEYS: tuple[str, ...] = ("var_name", "var_col")
VALUE_NAME_KEYS: tuple[str, ...] = ("value_name", "value_col")
#: ``params_sketch`` / ``rule`` keys whose values NAME the columns an op creates (shared with
#: the placement pass, ``_column_ownership``).
CREATE_KEYS: frozenset[str] = frozenset(AS_KEYS + VAR_NAME_KEYS + VALUE_NAME_KEYS)
#: The reshape parts a ``params_sketch`` may state ONCE for all its items (``{"rules": [...],
#: "group_by": [...]}``) — each part group is inherited by an item that names no key of it
#: (:func:`rule_entries`). ``as`` included: one name stated for several measures then
#: collides and is asked by the compiler, never silently shared.
INHERITED_PARTS: tuple[tuple[str, ...], ...] = (GROUP_KEYS, FUNCTION_KEYS, AS_KEYS,
                                                NORMALIZER_KEYS)
#: The rule types that READ each inheritable part. A sketch-level part reaches only an item of
#: such a type, or an untyped item without an operator (its parts then name its type —
#: :func:`implied_type`): a group-by stated for the aggregate is never a filter's second
#: column, a dedupe key or a derive operand (review Pass 3 REV3-1 — that would compile a
#: rule nobody stated).
PART_READERS: dict[tuple[str, ...], frozenset[str]] = {
    GROUP_KEYS: frozenset({"aggregate"}), FUNCTION_KEYS: frozenset({"aggregate", "derive"}),
    AS_KEYS: frozenset({"aggregate", "derive"}), NORMALIZER_KEYS: frozenset({"normalize"})}

_COLUMN_KEYS = ("column", "columns", "column_role", "group_by", "old_name", "field", "by",
                "id_vars")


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
    ev = {"type": rtype,
          "columns": cols,
          "operator": word if word in OPERATORS else "",
          "values": strings(item.get("values")) + strings(item.get("value")),
          "keep": item.get("keep") if isinstance(item.get("keep"), bool) else None,
          "group_by": _first(item, GROUP_KEYS),
          "function": [f.lower() for f in _first(item, FUNCTION_KEYS)],
          "as": _first(item, AS_KEYS),
          "normalizers": [n.lower() for n in _first(item, NORMALIZER_KEYS)],
          "value_columns": _first(item, VALUE_COLUMN_KEYS),
          "var_name": _first(item, VAR_NAME_KEYS)[:1],
          "value_name": _first(item, VALUE_NAME_KEYS)[:1]}
    ev["type"] = rtype or default_type or implied_type(ev)
    return ev


def implied_type(ev: Mapping[str, Any]) -> str:
    """The rule type an UNTYPED item's own parts name 1:1, else ``""`` (then asked). Only
    ``aggregate`` has a group-by: an item with a group-by, every function one of the
    aggregate executor's (``operations.aggregate._AGG_FUNCS``) and no comparison operator
    can be no other type. Anything else (a derive function, an operator, no function) is
    not guessed."""
    if (ev["group_by"] and ev["function"] and not ev["operator"]
            and all(f in _AGG_FUNCS for f in ev["function"])):
        return "aggregate"
    return ""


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


def _inherit(item: Mapping[str, Any], sketch: Mapping[str, Any],
             own: Mapping[str, Any]) -> Mapping[str, Any]:
    """``item`` with every reshape part group (:data:`INHERITED_PARTS`) it names no key of
    taken from the sketch level — only a part its type reads (:data:`PART_READERS`; ``own``
    = the item's evidence before inheritance). The item's own part always wins."""
    extra: dict[str, Any] = {}
    for keys in INHERITED_PARTS:
        reads = own["type"] in PART_READERS[keys] or (not own["type"] and not own["operator"])
        if not reads or _first(item, keys):
            continue
        key = next((k for k in keys if strings(sketch.get(k))), None)
        if key is not None:
            extra[key] = sketch[key]
    return {**item, **extra} if extra else item


def rule_entries(op: Mapping[str, Any]) -> list[tuple[Mapping[str, Any], dict[str, Any]]]:
    """``[(raw item, normalised evidence)]`` of ``op``'s rule — THE reader every consumer
    pairs from: the ``rule`` object, else the structured items of ``params_sketch``
    (``rules[]`` / ``checks[]``, each inheriting the sketch-level reshape parts it lacks —
    :func:`_inherit`; else the sketch itself). An item counts when :func:`says_something`
    on its OWN parts (a blank item never becomes a rule by inheritance).
    The raw item carries the parts a compiler reads as written (operand objects, aliases).
    ``[]`` = none (an ``aggregate`` op is then judged as a bare aggregate —
    :data:`KIND_RULE_TYPE`)."""
    default = KIND_RULE_TYPE.get(str(op.get("kind") or "").strip().lower(), "")
    rule = op.get("rule")
    if isinstance(rule, Mapping):
        return [(rule, _from_mapping(rule, default))]
    sketch = op.get("params_sketch")
    items: list[Mapping[str, Any]] = []
    if isinstance(sketch, Mapping):
        listed = [x for k in ("rules", "checks") for x in (sketch.get(k) or [])
                  if isinstance(x, Mapping)]
        # an item counts by what IT says; only then does it inherit the sketch-level parts
        items = [_inherit(x, sketch, ev) for x, ev in ((x, _from_mapping(x, default))
                                                       for x in listed) if says_something(ev)] \
            or ([] if listed else [sketch])
    found = [(x, e) for x, e in ((x, _from_mapping(x, default)) for x in items)
             if says_something(e)]
    if not found and default:
        found = [({}, _from_mapping({}, default))]
    return found


def rule_evidence(op: Mapping[str, Any]) -> list[dict[str, Any]]:
    """The rule's normalised evidence items (:func:`rule_entries`, evidence side)."""
    return [ev for _, ev in rule_entries(op)]


__all__ = ["AS_KEYS", "CREATE_KEYS", "FUNCTION_KEYS", "GROUP_KEYS", "INHERITED_PARTS",
           "KIND_RULE_TYPE", "NORMALIZER_KEYS", "OPERATORS", "PART_READERS", "RULE_REQUIREMENTS",
           "RULE_TYPES",
           "UNARY", "VALUE_COLUMN_KEYS", "VALUE_NAME_KEYS", "VAR_NAME_KEYS", "implied_type",
           "requirement", "rule_entries", "rule_evidence",
           "says_something", "strings"]
