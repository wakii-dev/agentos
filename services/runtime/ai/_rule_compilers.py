"""Per-type compilers of a structured rule → executor params (split from ``_rule_params``).

One compiler per rule type of the analyzer schema (``_op_grounding.RULE_TYPES``). Each takes
``(raw item, normalised evidence, header)`` and returns ``(executor kind, payload)`` — for
``transform`` the payload is a LIST of transform rules (several evidence items chain in one
op), otherwise the op's params — or ``None`` when the rule does not say everything the
executor needs. ``None`` is the only fallback: the step is then asked
(``_rule_params.unbuilt_question``), never composed with a guessed or placeholder part.

Every compiler builds through the vocabulary the executors already own, never a second one:

* ``filter`` → structured ``keep_rows`` / ``drop_rows`` conditions (``_conditions``
  comparators); a column compared with ANOTHER column → the transform's ``predicate`` built
  from the two column references (``_conditions.col_ref``) — ``num()`` on both sides for an
  ordering, ``cell_text()`` for (in)equality — never text from the person's sentence;
* ``dedupe`` / ``rename`` → the transform rules of the same name;
* ``normalize`` → ``_intake_normalize_rules.normalize_rules_or_issue`` per column, with the
  rule's normalizers, every one of them in ``_key_normalize.KEY_NORMALIZERS`` AND a token
  the transform's normalizer runs (a normalizer it cannot run ⇒ asked, never dropped);
* ``drop_empty`` → ``drop_rows`` on ``cell_text(column) == ''`` (blank or null);
* ``aggregate`` → the ``aggregate`` op (``_intake_agg_rules.aggregations_from_list``):
  group-by columns + measure columns + a function from the executor's own table
  (``operations.aggregate._AGG_FUNCS``);
* ``derive`` → the ``derive_column`` op through the structured derive builder
  (``_intake_build_transforms._normalize_derivations`` ``{as, kind, left, right}``): two
  operands that are columns (or one column and a number), an arithmetic / concat function,
  and the new column's name. An expression written only as text is NOT parsed;
* ``unpivot`` → the ``unpivot`` op (wide → long): the identifier columns, the columns it
  unfolds (none listed = the op's default, every non-id column) and the two created names;
* ``sort`` (no executor) and ``flag`` (a ``detect`` check, not a transform rule) ⇒ ``None``.

Pure + deterministic, no I/O; nothing here names a business process.
"""
from __future__ import annotations

from typing import Any, Callable, Mapping

from services.runtime.operations._conditions import col_ref
from services.runtime.operations._key_normalize import KEY_NORMALIZERS
from services.runtime.operations.aggregate import _AGG_FUNCS  # the executor's own table

from ._intake_agg_rules import aggregations_from_list
from ._intake_build_transforms import _DERIVE_KINDS, _normalize_derivations
from ._intake_column_refs import numeric_literal
from ._intake_column_wildcard import is_wildcard_column
from ._intake_normalize_rules import _NORMALIZE_OP_ALIASES, normalize_rules_or_issue
from ._op_grounding import RUN_DATE, fold
from ._rule_evidence import AS_KEYS, FUNCTION_KEYS, GROUP_KEYS, NORMALIZER_KEYS

TRANSFORM = "transform"
AGGREGATE = "aggregate"
DERIVE = "derive_column"
UNPIVOT = "unpivot"

#: Rule operators → the executor's structured-condition comparators
#: (``operations/_conditions.MULTI_COND_OPS``).
_COMPARATORS = {"eq": "==", "ne": "!=", "gt": ">", "gte": ">=", "lt": "<", "lte": "<=",
                "contains": "contains", "not_contains": "not_contains"}
#: Comparators that also compare two COLUMNS (ordering on numbers, equality on cell text).
_ORDERING = {"gt": ">", "gte": ">=", "lt": "<", "lte": "<="}
_EQUALITY = {"eq": "==", "ne": "!="}
#: The ``normalize`` vocabulary: a key normalizer (``KEY_NORMALIZERS``) the transform's
#: ``_normalize_series`` runs (via the canonical alias table). ``digits_only`` /
#: ``strip_leading_zeros`` have no transform token of that name ⇒ not compiled (asked).
NORMALIZERS: frozenset[str] = frozenset(n for n in KEY_NORMALIZERS if n in _NORMALIZE_OP_ALIASES)
#: The derive builder's canonical function names (``_DERIVE_KINDS`` also maps local spellings).
DERIVE_FUNCTIONS: tuple[str, ...] = tuple(
    k for k in ("add", "sub", "mul", "div", "concat") if k in _DERIVE_KINDS)
#: The ``function`` vocabulary of the rule evidence schema: the aggregate executor's own
#: functions + the derive builder's (imported by ``_job_analyzer_schema_parts``).
RULE_FUNCTIONS: tuple[str, ...] = tuple(sorted(_AGG_FUNCS)) + DERIVE_FUNCTIONS


def _names(value: Any) -> list[str]:
    """A string / list of strings → stripped non-empty names (anything else → ``[]``)."""
    items = value if isinstance(value, (list, tuple)) else [value]
    return [str(x).strip() for x in items if isinstance(x, (str, int, float)) and str(x).strip()]


def _first(raw: Mapping[str, Any], keys: tuple[str, ...]) -> list[str]:
    for key in keys:
        found = _names(raw.get(key))
        if found:
            return found
    return []


def resolve(columns: list[str], header: list[str]) -> list[str]:
    """The header spelling of every named column; a column the header lacks keeps the
    person's spelling (the grounding gate proved it from their words; the executor fails
    loud on an absent column — never a silent no-op)."""
    by_fold = {fold(c): c for c in header or [] if fold(c)}
    return [str(by_fold.get(fold(c), c)) for c in columns]


def _is_column(value: str, header: list[str]) -> bool:
    return bool(fold(value)) and fold(value) in {fold(c) for c in header or []}


def _keep(ev: Mapping[str, Any]) -> bool | None:
    return ev["keep"] if isinstance(ev.get("keep"), bool) else None


def _rows(keep: bool, **body: Any) -> dict[str, Any]:
    return {"type": "keep_rows" if keep else "drop_rows", **body}


def _column_compare(left: str, op: str, right: str) -> str | None:
    """The predicate of "column <op> other column" from two column references."""
    if op in _ORDERING:
        return f"expr: num({col_ref(left)}) {_ORDERING[op]} num({col_ref(right)})"
    if op in _EQUALITY:
        return f"expr: cell_text({col_ref(left)}) {_EQUALITY[op]} cell_text({col_ref(right)})"
    return None


def _filter(raw: Mapping[str, Any], ev: Mapping[str, Any], header: list[str]):
    """``keep_rows`` / ``drop_rows`` by the rule's stated direction (``keep``: true = keep the
    matching rows, false = remove them). No stated direction ⇒ not compiled — "bỏ dòng huỷ"
    can be a condition on the rows to keep OR to remove, and guessing would invert the result
    silently (review Pass 2 REV2-2). A ``RUN_DATE`` operand is asked."""
    keep = _keep(ev)
    columns = resolve(list(ev["columns"]), header)
    values = [str(v).strip() for v in ev["values"]]
    op = ev["operator"]
    if keep is None or not columns or not op or any(not v or v == RUN_DATE for v in values):
        return None
    if len(columns) == 2 and not values:              # column-vs-column (taxonomy "compare")
        predicate = _column_compare(columns[0], op, columns[1])
        return (TRANSFORM, [_rows(keep, predicate=predicate)]) if predicate else None
    if len(columns) != 1:
        return None
    column = columns[0]
    if op in ("is_empty", "not_empty"):
        if values:
            return None
        cmp = "==" if op == "is_empty" else "!="
        return TRANSFORM, [_rows(keep, predicate=f"expr: cell_text({col_ref(column)}) {cmp} ''")]
    if len(values) == 1 and _is_column(values[0], header):
        predicate = _column_compare(column, op, resolve(values, header)[0])
        return (TRANSFORM, [_rows(keep, predicate=predicate)]) if predicate else None
    if any(_is_column(v, header) for v in values):
        return None
    if op == "between" and len(values) == 2:
        conds = [{"column": column, "op": ">=", "value": values[0]},
                 {"column": column, "op": "<=", "value": values[1]}]
    elif op in ("in", "not_in") and values and not any("," in v or ";" in v for v in values):
        conds = [{"column": column, "op": "in", "value": ",".join(values)}]
        keep = keep if op == "in" else not keep       # "not in" keeps = "in" removes
    elif op in _COMPARATORS and len(values) == 1:
        conds = [{"column": column, "op": _COMPARATORS[op], "value": values[0]}]
    else:
        return None
    return TRANSFORM, [_rows(keep, conditions=conds, match="all")]


def _dedupe(raw: Mapping[str, Any], ev: Mapping[str, Any], header: list[str]):
    if not ev["columns"]:
        return TRANSFORM, [{"type": "dedupe"}]                  # whole identical rows
    return TRANSFORM, [{"type": "dedupe", "key": resolve(list(ev["columns"]), header)}]


def _rename(raw: Mapping[str, Any], ev: Mapping[str, Any], header: list[str]):
    """``rename`` column(s) → the new name(s) the person wrote, one value per column."""
    columns, values = list(ev["columns"]), [str(v).strip() for v in ev["values"]]
    if not columns or len(columns) != len(values) or not all(values):
        return None
    return TRANSFORM, [{"type": "rename", "map": dict(zip(resolve(columns, header), values))}]


def _normalize(raw: Mapping[str, Any], ev: Mapping[str, Any], header: list[str]):
    """One ``normalize`` rule per named column with the rule's normalizers (``normalizers``,
    else ``values`` when every value is a normalizer). None stated / one outside
    :data:`NORMALIZERS` ⇒ asked."""
    norms = _first(raw, NORMALIZER_KEYS) or [str(v).strip() for v in ev["values"]]
    norms = [n.lower() for n in norms]
    if not ev["columns"] or not norms or any(n not in NORMALIZERS for n in norms):
        return None
    rules: list[dict[str, Any]] = []
    for column in resolve(list(ev["columns"]), header):
        built, issue = normalize_rules_or_issue({"field": column, "ops": norms})
        if issue or not built:
            return None
        rules += built
    return TRANSFORM, rules


def _drop_empty(raw: Mapping[str, Any], ev: Mapping[str, Any], header: list[str]):
    """Drop the rows whose named column is blank; no column = rows blank in EVERY column of
    a known header. Several columns (all blank? any blank?) are asked."""
    columns = resolve(list(ev["columns"]), header) if ev["columns"] else list(header or [])
    if not columns or (ev["columns"] and len(columns) != 1):
        return None
    predicate = " and ".join(f"cell_text({col_ref(c)}) == ''" for c in columns)
    return TRANSFORM, [{"type": "drop_rows", "predicate": f"expr: {predicate}"}]


def _aggregate(raw: Mapping[str, Any], ev: Mapping[str, Any], header: list[str]):
    """``aggregate`` op: group-by (``group_by``) + measures (the other named columns, or
    operand objects ``{column, func, as}``) + one function per measure (``function``, else
    ``values`` / the operator word when they name functions of the executor). A missing or
    unknown part ⇒ asked."""
    group = resolve(_first(raw, GROUP_KEYS), header)
    grouped = {fold(g) for g in group}
    if not group or len(grouped) != len(group):
        return None
    entries: list[dict[str, Any]] = []
    for operand in raw.get("values") or []:          # operand objects carry their own func
        if isinstance(operand, Mapping):
            field, func = _names(operand.get("column") or operand.get("field")), \
                _first(operand, FUNCTION_KEYS)
            if len(field) != 1 or len(func) != 1:
                return None
            out = _names(operand.get("as"))
            entries.append({"field": resolve(field, header)[0], "func": func[0].lower(),
                            **({"as": out[0]} if out else {})})
    covered = grouped | {fold(e["field"]) for e in entries}
    measures = [c for c in resolve(_names(raw.get("columns")), header) if fold(c) not in covered]
    if measures:
        funcs = [f.lower() for f in _first(raw, FUNCTION_KEYS)]
        if not funcs:
            words = [str(v).strip().lower() for v in ev["values"]]
            if any(w not in _AGG_FUNCS for w in words):
                return None                           # a value that is not a function
            op_word = str(raw.get("operator") or "").strip().lower()
            funcs = words + ([op_word] if op_word in _AGG_FUNCS else [])
        outs = _first(raw, AS_KEYS)
        if len(funcs) == 1:
            funcs = funcs * len(measures)
        if len(funcs) != len(measures) or (outs and len(outs) != len(measures)):
            return None
        entries += [{"field": m, "func": f, **({"as": outs[i]} if outs else {})}
                    for i, (m, f) in enumerate(zip(measures, funcs))]
    if not entries or any(e["func"] not in _AGG_FUNCS or fold(e["field"]) in grouped
                          for e in entries):
        return None
    aggregations = aggregations_from_list(entries)
    names = [a["as"] for a in aggregations]
    if len(set(names)) != len(names) or any(fold(n) in grouped for n in names):
        return None
    return AGGREGATE, {"group_by": group, "aggregations": aggregations}


def _derive(raw: Mapping[str, Any], ev: Mapping[str, Any], header: list[str]):
    """``derive_column`` op from structured operands: two columns (or a column and one
    number in ``values``), a function of the derive builder (``function``) and the new
    column's name (``as``). A text expression is never parsed ⇒ asked."""
    kind = _first(raw, FUNCTION_KEYS)
    out = _first(raw, AS_KEYS)
    if len(kind) != 1 or kind[0].lower() not in _DERIVE_KINDS or len(out) != 1:
        return None
    operands = resolve(list(ev["columns"]), header)
    literals = [v for v in ev["values"] if numeric_literal(v) is not None]
    if len(literals) != len(ev["values"]):
        return None                                   # a non-number value: an expression
    operands += literals
    if len(operands) != 2 or not ev["columns"]:
        return None
    derivations = _normalize_derivations({"as": out[0], "kind": kind[0].lower(),
                                          "left": operands[0], "right": operands[1]})
    return (DERIVE, {"derivations": derivations}) if derivations else None


def _unpivot(raw: Mapping[str, Any], ev: Mapping[str, Any], header: list[str]):
    """``unpivot`` op (wide → long, ``operations/unpivot``): the identifier columns kept as
    they are (``columns``), the columns unfolded (``value_columns`` — a "every other column"
    placeholder or none listed = the op's own default, every non-id column) and the two
    created column names (``var_name`` / ``value_name``; absent = the op's defaults). No
    identifier column, or an unfolded column the known header lacks ⇒ asked."""
    id_vars = resolve(list(ev["columns"]), header)
    if not id_vars or len({fold(c) for c in id_vars}) != len(id_vars):
        return None
    listed = [c for c in ev["value_columns"] if not is_wildcard_column(c)]
    if listed and header and not all(_is_column(c, header) for c in listed):
        return None
    params: dict[str, Any] = {"id_vars": id_vars}
    if listed:
        params["value_vars"] = resolve(listed, header)
    params.update({k: ev[k][0] for k in ("var_name", "value_name") if ev[k]})
    ids = {fold(c) for c in id_vars}
    created = [fold(params.get("var_name", "variable")), fold(params.get("value_name", "value"))]
    if ids & {fold(c) for c in params.get("value_vars", [])} or ids & set(created) \
            or created[0] == created[1]:
        return None                                   # a column in two roles (the op refuses)
    params["dropna"] = True
    return UNPIVOT, params


Compiler = Callable[[Mapping[str, Any], Mapping[str, Any], list[str]],
                    "tuple[str, Any] | None"]
#: Rule type → compiler. ``sort`` / ``flag`` have none (module docstring).
COMPILERS: dict[str, Compiler] = {
    "filter": _filter, "dedupe": _dedupe, "rename": _rename, "normalize": _normalize,
    "drop_empty": _drop_empty, "aggregate": _aggregate, "derive": _derive,
    "unpivot": _unpivot,
}


def compile_item(raw: Mapping[str, Any], ev: Mapping[str, Any],
                 header: list[str]) -> tuple[str, Any] | None:
    """One evidence item → ``(executor kind, payload)`` or ``None``."""
    compiler = COMPILERS.get(str(ev.get("type") or ""))
    return compiler(raw, ev, header) if compiler else None


__all__ = ["AGGREGATE", "COMPILERS", "DERIVE", "DERIVE_FUNCTIONS", "NORMALIZERS", "RULE_FUNCTIONS",
           "TRANSFORM", "UNPIVOT", "compile_item", "resolve"]
