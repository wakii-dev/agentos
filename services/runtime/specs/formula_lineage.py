"""Generic, branch-safe column lineage for live-formula Excel exports.

Lineage is interpreter-owned and follows the same ``input_ref`` edges as values.
Operations never mutate ``OpContext.extra``.  Unknown/ambiguous transformations
degrade to ``VALUE_ONLY`` so stale provenance can never become a plausible but
wrong spreadsheet formula.
"""

from __future__ import annotations

import ast
import math
from dataclasses import dataclass, field
from types import MappingProxyType
from typing import Any, Iterable, Mapping


@dataclass(frozen=True)
class FormulaSpec:
    """A row-wise formula descriptor derived from trusted operation parameters."""

    kind: str
    op: str | None = None
    operands: tuple[str, ...] = ()
    func: str | None = None
    args: tuple[Any, ...] = ()


@dataclass(frozen=True)
class FormulaColumnRef:
    """Unambiguous column reference inside a nested row-wise formula."""

    name: str


@dataclass(frozen=True)
class ValueOnly:
    """Tombstone proving that a column must not reuse older formula metadata."""

    reason: str


LineageValue = FormulaSpec | ValueOnly
LINEAGE_KEY = "_column_lineage"
FRAME_ATTR = "agentops_column_lineage"


@dataclass(frozen=True)
class ColumnLineage:
    """Immutable snapshot of formula-relevant provenance for one table output."""

    entries: Mapping[str, LineageValue] = field(default_factory=dict)

    def __post_init__(self) -> None:
        object.__setattr__(self, "entries", MappingProxyType(dict(self.entries)))

    def selected(self, columns: Iterable[str]) -> "ColumnLineage":
        wanted = set(columns)
        return ColumnLineage({k: v for k, v in self.entries.items() if k in wanted})


def value_only(reason: str) -> ValueOnly:
    return ValueOnly(reason=reason)


def _arg_to_dict(value: Any) -> Any:
    if isinstance(value, FormulaColumnRef):
        return {"type": "column", "name": value.name}
    if isinstance(value, FormulaSpec):
        return {
            "type": "formula_arg",
            "kind": value.kind,
            "op": value.op,
            "operands": list(value.operands),
            "func": value.func,
            "args": [_arg_to_dict(arg) for arg in value.args],
        }
    return value


def _arg_from_dict(value: Any) -> Any:
    if not isinstance(value, Mapping):
        return value
    if value.get("type") == "column":
        name = value.get("name")
        return FormulaColumnRef(str(name)) if isinstance(name, str) and name else value
    if value.get("type") == "formula_arg":
        return FormulaSpec(
            kind=str(value.get("kind") or ""),
            op=value.get("op"),
            operands=tuple(str(x) for x in (value.get("operands") or [])),
            func=value.get("func"),
            args=tuple(_arg_from_dict(arg) for arg in (value.get("args") or [])),
        )
    return value


def lineage_to_dict(lineage: ColumnLineage) -> dict[str, dict[str, Any]]:
    serialized: dict[str, dict[str, Any]] = {}
    for column, value in lineage.entries.items():
        if isinstance(value, FormulaSpec):
            serialized[column] = {
                "type": "formula",
                "kind": value.kind,
                "op": value.op,
                "operands": list(value.operands),
                "func": value.func,
                "args": [_arg_to_dict(arg) for arg in value.args],
            }
        else:
            serialized[column] = {"type": "value_only", "reason": value.reason}
    return serialized


def lineage_from_dict(value: Any) -> ColumnLineage:
    if not isinstance(value, Mapping):
        return ColumnLineage()
    entries: dict[str, LineageValue] = {}
    for column, item in value.items():
        if not isinstance(item, Mapping):
            continue
        if item.get("type") == "formula":
            entries[str(column)] = FormulaSpec(
                kind=str(item.get("kind") or ""),
                op=item.get("op"),
                operands=tuple(str(x) for x in (item.get("operands") or [])),
                func=item.get("func"),
                args=tuple(_arg_from_dict(arg) for arg in (item.get("args") or [])),
            )
        elif item.get("type") == "value_only":
            entries[str(column)] = value_only(str(item.get("reason") or "value-only"))
    return ColumnLineage(entries)


def lineage_payload(value: Any) -> dict[str, dict[str, Any]] | None:
    """Normalize a carried sidecar to its JSON form, or ``None`` when it is EMPTY.

    An empty snapshot means "this table has no formula provenance", which MUST be
    indistinguishable from "no sidecar at all". Writing ``{}`` instead would flip the
    transport shape (and the persisted ``outputs_json``) of EVERY lineage-free table
    purely because the interpreter now tracks lineage — breaking R-6 backward-safety.
    Accepts a ``ColumnLineage`` or an already-serialized mapping so every carrier
    (frame ``attrs``, frame-envelope, TableRef) shares ONE emptiness rule.
    """
    if isinstance(value, ColumnLineage):
        value = lineage_to_dict(value)
    if isinstance(value, Mapping) and value:
        return dict(value)
    return None


def attach_lineage(value: Any, lineage: ColumnLineage) -> None:
    """Attach lineage to an in-process DataFrame or JSON-native TableRef.

    An EMPTY snapshot REMOVES the carrier rather than writing ``{}``: pandas
    propagates ``attrs`` across column selection/copy, so leaving an inherited
    upstream sidecar in place would resurrect stale provenance (R-13), while writing
    ``{}`` would change the wire shape of every lineage-free table (R-6).
    """
    payload = lineage_payload(lineage)
    attrs = getattr(value, "attrs", None)
    if isinstance(attrs, dict):
        # pandas deep-copies ``attrs`` during column selection/copy. Keep the attr
        # JSON-native; MappingProxy-backed ColumnLineage itself is intentionally not
        # pickleable/deepcopyable.
        if payload is None:
            attrs.pop(FRAME_ATTR, None)
        else:
            attrs[FRAME_ATTR] = payload
    elif isinstance(value, dict):
        if payload is None:
            value.pop(LINEAGE_KEY, None)
        else:
            value[LINEAGE_KEY] = payload


def detach_lineage(value: Any) -> None:
    """Remove the generic TRANSPORT carrier from a frame / JSON-native handle.

    Used where provenance has moved to a dedicated field and the transport sidecar
    would be nothing but dead metadata in persisted public JSON — the TERMINAL
    ``ReportArtifact``, whose materializer reads ``artifact.column_lineage``.

    Zero-copy and safe on a 516MB-class frame: pandas gives every derived frame its
    OWN ``attrs`` dict (a report's column selection included), so clearing the
    report frame's carrier cannot reach the upstream output the interpreter keeps in
    its namespace.
    """
    attrs = getattr(value, "attrs", None)
    if isinstance(attrs, dict):
        attrs.pop(FRAME_ATTR, None)
    elif isinstance(value, dict):
        value.pop(LINEAGE_KEY, None)


def lineage_from_value(value: Any) -> ColumnLineage:
    attrs = getattr(value, "attrs", None)
    if isinstance(attrs, dict) and attrs.get(FRAME_ATTR) is not None:
        return lineage_from_dict(attrs.get(FRAME_ATTR))
    if isinstance(value, Mapping):
        return lineage_from_dict(value.get(LINEAGE_KEY))
    return ColumnLineage()


def _output_columns(output: Any) -> list[str]:
    frame = getattr(output, "frame", output)
    columns = getattr(frame, "columns", None)
    if columns is None and isinstance(frame, Mapping):
        columns = frame.get("columns")
    return [str(c) for c in columns] if columns is not None else []


_BINARY_OPS = {ast.Add: "+", ast.Sub: "-", ast.Mult: "*"}
_COMPARE_OPS = {
    ast.Eq: "=",
    ast.NotEq: "<>",
    ast.Lt: "<",
    ast.LtE: "<=",
    ast.Gt: ">",
    ast.GtE: ">=",
}
_FUNC_NAMES = {
    "abs": "ABS",
    "round": "ROUND",
    "min": "MIN",
    "max": "MAX",
    "sum": "SUM",
    "num": "NUM",
}


def _literal(node: ast.AST) -> Any:
    if not isinstance(node, ast.Constant):
        raise ValueError("not a literal")
    value = node.value
    if value is None or isinstance(value, (str, bool, int)):
        return value
    if isinstance(value, float) and math.isfinite(value):
        return value
    raise ValueError("unsupported literal")


def _expr_arg(node: ast.AST) -> Any:
    if isinstance(node, ast.Constant):
        return _literal(node)
    if isinstance(node, ast.Name):
        if node.id == "null":
            return None
        if node.id in {"true", "false"}:
            return node.id == "true"
        return FormulaColumnRef(node.id)
    if (
        isinstance(node, ast.Subscript)
        and isinstance(node.value, ast.Name)
        and node.value.id == "col"
        and isinstance(node.slice, ast.Constant)
        and isinstance(node.slice.value, str)
        and node.slice.value
    ):
        return FormulaColumnRef(node.slice.value)
    if isinstance(node, ast.BinOp) and type(node.op) in _BINARY_OPS:
        return FormulaSpec(
            kind="arith",
            op=_BINARY_OPS[type(node.op)],
            args=(_expr_arg(node.left), _expr_arg(node.right)),
        )
    if isinstance(node, ast.UnaryOp) and isinstance(node.op, (ast.USub, ast.UAdd)):
        arg = _expr_arg(node.operand)
        if isinstance(arg, (int, float)) and not isinstance(arg, bool):
            return -arg if isinstance(node.op, ast.USub) else arg
        if isinstance(node.op, ast.UAdd):
            return arg
        return FormulaSpec(kind="arith", op="-", args=(0, arg))
    if isinstance(node, ast.Compare) and len(node.ops) == len(node.comparators) == 1:
        op = _COMPARE_OPS.get(type(node.ops[0]))
        if op is None:
            raise ValueError("comparison outside whitelist")
        return FormulaSpec(
            kind="func",
            func="COMPARE",
            op=op,
            args=(_expr_arg(node.left), _expr_arg(node.comparators[0])),
        )
    if isinstance(node, ast.IfExp):
        return FormulaSpec(
            kind="func",
            func="IF",
            args=(_expr_arg(node.test), _expr_arg(node.body), _expr_arg(node.orelse)),
        )
    if isinstance(node, ast.Call):
        if node.keywords or not isinstance(node.func, ast.Name):
            raise ValueError("call outside whitelist")
        func = _FUNC_NAMES.get(node.func.id)
        if func is None:
            raise ValueError("function outside whitelist")
        args: list[Any] = []
        for arg in node.args:
            if func in {"MIN", "MAX", "SUM"} and isinstance(arg, (ast.List, ast.Tuple)):
                args.extend(_expr_arg(item) for item in arg.elts)
            else:
                args.append(_expr_arg(arg))
        return FormulaSpec(kind="func", func=func, args=tuple(args))
    raise ValueError(f"expression node outside whitelist: {type(node).__name__}")


def formula_spec_from_expr(expr: Any) -> FormulaSpec | None:
    """Translate the closed row-wise AST subset; return ``None`` fail-safe."""

    if not isinstance(expr, str) or not expr.strip():
        return None
    source = expr.strip()
    if source.lower().startswith("expr:"):
        source = source[5:].strip()
    try:
        root = _expr_arg(ast.parse(source, mode="eval").body)
    except (SyntaxError, ValueError, TypeError):
        return None
    return root if isinstance(root, FormulaSpec) else None


def formula_dependencies(spec: FormulaSpec) -> tuple[str, ...]:
    """Return all column references in a formula, preserving first-use order."""

    ordered: dict[str, None] = {name: None for name in spec.operands}

    def collect(value: Any) -> None:
        if isinstance(value, FormulaColumnRef):
            ordered.setdefault(value.name, None)
        elif isinstance(value, FormulaSpec):
            for operand in value.operands:
                ordered.setdefault(operand, None)
            for arg in value.args:
                collect(arg)

    for arg in spec.args:
        collect(arg)
    return tuple(ordered)


def _same_lineage(values: list[LineageValue | None]) -> LineageValue | None:
    first = values[0] if values else None
    return first if all(value == first for value in values) else None


def _merge_lineage(
    inputs: list[ColumnLineage], output_columns: list[str], params: Mapping[str, Any]
) -> ColumnLineage:
    mode = str(params.get("mode") or "concat")
    result: dict[str, LineageValue] = {}
    # ``concat`` and ``union`` both STACK rows: one output column is fed by every
    # input, so a formula may only survive when ALL sides agree on it. Inheriting one
    # side's formula would attach it to rows that were never computed that way.
    if mode in {"concat", "union"}:
        for column in output_columns:
            values = [lineage.entries.get(column) for lineage in inputs]
            agreed = _same_lineage(values)
            if agreed is not None:
                result[column] = agreed
            elif any(value is not None for value in values):
                result[column] = value_only(f"{mode} inputs disagree on column lineage")
        return ColumnLineage(result)

    # pandas' two-frame merge uses _x/_y for overlapping non-key columns. Preserve
    # an exact unambiguous name; otherwise map the standard suffix back to its side.
    for column in output_columns:
        exact = [lineage.entries.get(column) for lineage in inputs]
        present = [value for value in exact if value is not None]
        if len(present) == 1:
            result[column] = present[0]
            continue
        if len(present) > 1:
            agreed = _same_lineage(present)
            result[column] = agreed or value_only("merge inputs disagree on shared column lineage")
            continue
        side = None
        base = column
        if column.endswith("_x"):
            side, base = 0, column[:-2]
        elif column.endswith("_y"):
            side, base = 1, column[:-2]
        if side is not None and side < len(inputs) and base in inputs[side].entries:
            result[column] = inputs[side].entries[base]
    return ColumnLineage(result)


def _transform_lineage(
    source: ColumnLineage, params: Mapping[str, Any], output_columns: list[str]
) -> ColumnLineage:
    entries = dict(source.entries)
    for rule in params.get("rules") or []:
        if not isinstance(rule, dict):
            continue
        kind = rule.get("type")
        if kind == "rename":
            mapping = rule.get("map") or {}
            entries = {str(mapping.get(k, k)): v for k, v in entries.items()}
        elif kind in {"cast", "fill"}:
            field_name = rule.get("field")
            if field_name:
                entries[str(field_name)] = value_only(f"transform {kind} changed cell values")
        elif kind == "normalize":
            target = rule.get("as") or rule.get("field")
            if target:
                entries[str(target)] = value_only("transform normalize changed cell values")
        elif kind == "derive":
            target = rule.get("field")
            if target:
                entries[str(target)] = value_only("free transform derive is not translatable")
        elif kind not in {"drop_rows", "keep_rows", "dedupe"}:
            # The runtime would normally reject unknown rules; keeping this fail-safe
            # also protects future rule kinds until they get an explicit transfer rule.
            for column in output_columns:
                if column in entries:
                    entries[column] = value_only(f"no lineage transfer rule for transform {kind!r}")
    return ColumnLineage({k: v for k, v in entries.items() if k in set(output_columns)})


def transfer_lineage(
    kind: str,
    params: Mapping[str, Any],
    input_lineages: list[ColumnLineage],
    output: Any,
) -> ColumnLineage:
    """Return the lineage snapshot for one completed operation output."""

    columns = _output_columns(output)
    source = input_lineages[0] if input_lineages else ColumnLineage()
    if kind == "derive_column":
        entries = dict(source.entries)
        derivations = params.get("derivations", params.get("rules", [])) or []
        for derivation in derivations:
            if not isinstance(derivation, dict):
                continue
            target = str(derivation.get("as") or "")
            vec = derivation.get("_vec")
            if not target:
                continue
            if isinstance(vec, dict) and vec.get("op") in {"+", "-", "*"}:
                operands = (str(vec.get("left") or ""), str(vec.get("right") or ""))
                if all(operands) and target not in operands:
                    entries[target] = FormulaSpec(
                        kind="arith", op=str(vec["op"]), operands=operands
                    )
                else:
                    entries[target] = value_only("derive target directly depends on itself")
            else:
                translated = formula_spec_from_expr(derivation.get("expr"))
                if translated is None:
                    entries[target] = value_only(
                        "derive expression is outside the row-wise formula whitelist"
                    )
                elif target in formula_dependencies(translated):
                    entries[target] = value_only("derive target directly depends on itself")
                else:
                    entries[target] = translated
        return ColumnLineage({k: v for k, v in entries.items() if k in set(columns)})
    if kind == "aggregate":
        return ColumnLineage(
            {column: value_only("aggregate output is value-only") for column in columns}
        )
    if kind == "transform":
        return _transform_lineage(source, params, columns)
    if kind == "merge":
        return _merge_lineage(input_lineages, columns, params)
    if kind == "report":
        return source.selected(columns)
    # NOTE: ``filter``/``join`` are INTAKE verbs, not runtime kinds — ``work_chain``
    # lowers them (filter→transform, join→merge) via ``TRANSFORM_OP_TO_PRIMITIVE``
    # before a spec reaches the interpreter, so they need no branch of their own.
    # A new operation must opt into lineage preservation explicitly. Invalidating
    # formula-bearing columns is safer than leaking metadata across a shape change.
    return ColumnLineage(
        {
            column: value_only(f"no lineage transfer rule for operation {kind!r}")
            for column in columns
            if column in source.entries
        }
    )


__all__ = [
    "ColumnLineage",
    "FormulaColumnRef",
    "FormulaSpec",
    "FRAME_ATTR",
    "LINEAGE_KEY",
    "LineageValue",
    "formula_dependencies",
    "formula_spec_from_expr",
    "ValueOnly",
    "attach_lineage",
    "detach_lineage",
    "lineage_from_dict",
    "lineage_from_value",
    "lineage_payload",
    "lineage_to_dict",
    "transfer_lineage",
    "value_only",
]
