"""Rule IR → executor ops (spec teach-compose-v2 R-2, D-4).

Harness mapping (rules §0): **Validation + Tool** — the closed Rule IR a model filled is
lowered DETERMINISTICALLY onto the executors' vocabulary (no prose, no model); a rule that
cannot be lowered faithfully raises :class:`RuleNotCompilable` with a D-6 reason (pending).

Lowering (D-4):

* ``keep_rows`` / ``drop_rows`` — a single comparison, or a flat ``and`` / ``or`` of them,
  between a column and a plain literal ⇒ the transform's structured ``conditions[]`` +
  ``match`` (vectorised, no row cap); anything else (nesting, ``not``, column-vs-column,
  arithmetic, dates, ``run_date``) ⇒ a ``predicate`` expression built from the IR nodes.
* ``derive`` ⇒ transform ``derive`` (``field`` + expression value); ``select_columns`` ⇒
  ``select``; ``rename`` / ``normalize`` / ``dedupe`` ⇒ the transform rules of the same
  name; ``aggregate`` ⇒ the ``aggregate`` op. Row steps keep their order: consecutive
  transform rules share one ``transform`` op, an ``aggregate`` starts a new op.
* Expressions: a column is ``_conditions.col_ref`` (``col['…']`` for a non-identifier
  header), ``run_date`` the run-scoped name the transform binds from the frozen run clock,
  ``date_add`` ⇒ ``dt_add_days``, ``min``/``max``/``if`` ⇒ the engine's null-safe forms.
* Dates are typed, never guessed: a TEXT column is date-capable only when EVERY sample value
  reads in exactly one format of :data:`DATE_FORMATS`; when a date-capable column takes part
  in date arithmetic / an ordered date comparison it is ``cast`` to a real date (with that
  format) right before the rule that needs it. Date − date ⇒ ``dt_days_between``; date ±
  number ⇒ ``dt_add_days``; date comparisons ⇒ the null-safe ``dt_*`` comparators. A date
  operation on a column whose format is unknown ⇒ ``rule_needs_values``.
* Numbers likewise (AD-ORCH-5): an all-number TEXT column (``"0000123"``) stays TEXT and is
  ``cast`` only right before a rule using it as a number (compare, arithmetic, min/max).

Columns are checked against the known stream header (``column_missing``); header + types are
tracked through every row step. Pure + deterministic (same input ⇒ identical output), no I/O.
"""
from __future__ import annotations

import datetime as _dt
import json
import re
from dataclasses import dataclass, field
from typing import Any, Mapping, Sequence

from services.runtime.datetime_util import friendly_to_strftime
from services.runtime.operations._conditions import col_ref
from services.runtime.operations.aggregate import _AGG_FUNCS  # the executor's own table

from . import metrics as ir_metrics
from .enums import KEY_NORMALIZERS, PendingReason, RuleCompileResult, transform_normalizer

#: Column value types tracked through the rule steps.
NUMBER, TEXT, BOOL, DATE, DATECAP, UNKNOWN, LIST, NUMCAP = (
    "number", "text", "bool", "date", "date_text", "unknown", "list", "number_text")
_PLAIN_NUMBER = re.compile(r"-?\d+(\.\d+)?\Z")

#: The closed set of TEXT date formats a sample column may be read in (user tokens, the
#: ``dt_of`` / ``friendly_to_strftime`` vocabulary). Day-first only (the VN convention) — a
#: month-first reading is never tried, so a value is never re-interpreted.
DATE_FORMATS: tuple[str, ...] = (
    "yyyy-MM-dd", "dd/MM/yyyy", "yyyy-MM-dd HH:mm:ss", "dd/MM/yyyy HH:mm:ss")

_CMP_PY = {"eq": "==", "ne": "!=", "gt": ">", "ge": ">=", "lt": "<", "le": "<="}
_CMP_DT = {"gt": "dt_gt", "ge": "dt_ge", "lt": "dt_lt", "le": "dt_le"}
_ORDERED = frozenset({"gt", "ge", "lt", "le"})
_ARITH_PY = {"add": "+", "sub": "-", "mul": "*", "div": "/"}
_ROW_KINDS = ("keep_rows", "drop_rows", "select_columns", "rename", "derive", "normalize",
              "dedupe", "aggregate")


class RuleNotCompilable(Exception):
    """A Rule IR the executor vocabulary cannot run as stated (D-6 reason + detail)."""
    def __init__(self, reason: PendingReason, detail: str, *, step_index: int | None = None,
                 node_kind: str | None = None) -> None:
        super().__init__(detail)
        self.reason = PendingReason(reason)
        self.detail = detail
        self.step_index = step_index
        self.node_kind = node_kind


@dataclass
class Schema:
    """The stream a rule runs on: header (``None`` = unknown) + column types + the TEXT date
    format of each date-capable column."""

    columns: list[str] | None = None
    types: dict[str, str] = field(default_factory=dict)
    formats: dict[str, str] = field(default_factory=dict)

    def copy(self) -> "Schema":
        return Schema(None if self.columns is None else list(self.columns),
                      dict(self.types), dict(self.formats))


@dataclass
class CompiledRule:
    """``ops`` = ``[(executor kind, params)]`` in run order; ``schema`` = the stream after."""

    ops: list[tuple[str, dict[str, Any]]]
    schema: Schema


# ── sample typing ────────────────────────────────────────────────────────────────────
def _date_format_of(values: list[str]) -> str | None:
    """The ONE format of :data:`DATE_FORMATS` every value parses in, else ``None``."""
    hits = []
    for friendly in DATE_FORMATS:
        pattern = friendly_to_strftime(friendly)
        try:
            for v in values:
                _dt.datetime.strptime(v.strip(), pattern)
        except ValueError:
            continue
        hits.append(friendly)
    return hits[0] if len(hits) == 1 else None


def schema_from_sample(columns: Sequence[str] | None,
                       rows: Sequence[Sequence[Any]] | None = None) -> Schema:
    """Type each column from its sample cells (no rows ⇒ every type ``unknown``)."""
    if columns is None:
        return Schema()
    cols = [str(c) for c in columns]
    schema = Schema(columns=cols)
    for i, name in enumerate(cols):
        cells = [r[i] for r in rows or [] if isinstance(r, (list, tuple)) and i < len(r)
                 and r[i] is not None and not (isinstance(r[i], str) and not r[i].strip())]
        if not cells:
            schema.types[name] = UNKNOWN
        elif all(isinstance(c, bool) for c in cells):
            schema.types[name] = BOOL
        elif all(isinstance(c, (int, float)) and not isinstance(c, bool) for c in cells):
            schema.types[name] = NUMBER
        elif all(isinstance(c, (_dt.date, _dt.datetime)) for c in cells):
            schema.types[name] = DATE
        elif all(isinstance(c, str) for c in cells) and _date_format_of(cells):
            schema.types[name] = DATECAP
            schema.formats[name] = _date_format_of(cells)  # type: ignore[assignment]
        elif all(isinstance(c, str) and _PLAIN_NUMBER.match(c.strip()) for c in cells):
            schema.types[name] = NUMCAP
        else:
            schema.types[name] = TEXT
    return schema


def _is_date(t: str) -> bool:
    return t in (DATE, DATECAP)


def _numeric_text(value: str) -> bool:
    try:
        float(value)
    except ValueError:
        return False
    return True


# ── expression lowering ──────────────────────────────────────────────────────────────
class _Lowerer:
    """Lowers ONE row step's expressions; collects the columns that must be ``cast``."""

    def __init__(self, schema: Schema) -> None:
        self.schema = schema
        self.casts: list[tuple[str, str]] = []  # (column, "date" | "number")

    def _col_type(self, name: str) -> str:
        cols = self.schema.columns
        if cols is not None and name not in cols:
            raise RuleNotCompilable(PendingReason.COLUMN_MISSING,
                                    f"cột {name!r} không có trong bảng (có: {cols})")
        return self.schema.types.get(name, UNKNOWN)

    def type_of(self, e: Mapping[str, Any]) -> str:
        if "col" in e:
            return self._col_type(str(e["col"]))
        if "lit" in e:
            v = e["lit"]
            return (BOOL if isinstance(v, bool) else NUMBER if isinstance(v, (int, float))
                    else LIST if isinstance(v, list) else TEXT)
        if "run_date" in e or "date_add" in e:
            return DATE
        if "op" in e:
            types = [self.type_of(a) for a in e["args"]]
            if not any(_is_date(t) for t in types):
                return NUMBER
            acc = types[0]
            for t in types[1:]:
                if e["op"] == "sub" and _is_date(acc) and _is_date(t):
                    acc = NUMBER
                elif e["op"] in ("add", "sub") and _is_date(acc) and not _is_date(t):
                    acc = DATE
                else:
                    raise RuleNotCompilable(PendingReason.RULE_NOT_EXPRESSIBLE,
                                            f"phép {e['op']} không áp được cho ngày")
            return acc
        if "fn" in e:
            types = [self.type_of(a) for a in e["args"]]
            return DATE if any(_is_date(t) for t in types) else NUMBER
        if "if" in e:
            then = self.type_of(e["then"])
            return self.type_of(e["else"]) if then == UNKNOWN else then
        raise RuleNotCompilable(PendingReason.SCHEMA_INVALID, f"biểu thức lạ: {sorted(e)}")

    def _as_date_col(self, name: str) -> str:
        t = self._col_type(name)
        if t == DATECAP and (name, "date") not in self.casts:
            self.casts.append((name, "date"))
        elif t not in (DATE, DATECAP):
            raise RuleNotCompilable(
                PendingReason.RULE_NEEDS_VALUES,
                f"cột {name!r} được dùng như ngày nhưng chưa biết định dạng ngày của nó")
        return col_ref(name)

    def _date_lit(self, value: Any) -> str:
        fmt = _date_format_of([value]) if isinstance(value, str) else None
        if fmt is None:
            raise RuleNotCompilable(PendingReason.RULE_NOT_EXPRESSIBLE,
                                    f"giá trị {value!r} không đọc được là một ngày")
        return f"dt_of({json.dumps(value, ensure_ascii=False)}, {json.dumps(fmt)})"

    def expr(self, e: Mapping[str, Any], *, as_date: bool = False, as_number: bool = False
             ) -> str:
        if "col" in e:
            name = str(e["col"])
            if as_date:
                return self._as_date_col(name)
            if self._col_type(name) == NUMCAP and as_number and (name, "number") not in self.casts:
                self.casts.append((name, "number"))  # used as a number: cast right before
            return col_ref(name)
        if "lit" in e:
            if as_date:
                return self._date_lit(e["lit"])
            return _literal(e["lit"])
        if "run_date" in e:
            return "run_date"
        if "date_add" in e:
            spec = e["date_add"]
            return f"dt_add_days({self.expr(spec['x'], as_date=True)}, {int(spec['days'])})"
        if "op" in e:
            return self._arith(e)
        if "fn" in e:
            dated = any(_is_date(self.type_of(a)) for a in e["args"])
            args = ", ".join(self.expr(a, as_date=dated, as_number=not dated) for a in e["args"])
            return f"{e['fn']}({args})"
        if "if" in e:
            dated = _is_date(self.type_of(e))
            return (f"({self.expr(e['then'], as_date=dated)} if {self.cond(e['if'])} "
                    f"else {self.expr(e['else'], as_date=dated)})")
        raise RuleNotCompilable(PendingReason.SCHEMA_INVALID, f"biểu thức lạ: {sorted(e)}")

    def _arith(self, e: Mapping[str, Any]) -> str:
        args = list(e["args"])
        acc_t = self.type_of(args[0])
        dated = any(_is_date(self.type_of(a)) for a in args)
        if not dated:
            return "(" + f" {_ARITH_PY[e['op']]} ".join(self.expr(a, as_number=True)
                                                          for a in args) + ")"
        self.type_of(e)  # refuses a date operation the executor cannot run
        acc = self.expr(args[0], as_date=_is_date(acc_t))
        for a in args[1:]:
            t = self.type_of(a)
            if _is_date(acc_t) and _is_date(t):  # date − date ⇒ whole days
                acc, acc_t = f"dt_days_between({self.expr(a, as_date=True)}, {acc})", NUMBER
            else:  # date ± number
                days = self.expr(a)
                acc = f"dt_add_days({acc}, {days if e['op'] == 'add' else f'-({days})'})"
        return acc

    def cond(self, c: Mapping[str, Any]) -> str:
        if "and" in c or "or" in c:
            key = "and" if "and" in c else "or"
            return "(" + f" {key} ".join(self.cond(x) for x in c[key]) + ")"
        if "not" in c:
            return f"(not {self.cond(c['not'])})"
        if "test" in c:
            op = "==" if c["test"] == "is_empty" else "!="
            return f"(cell_text({self.expr(c['arg'])}) {op} \"\")"
        return self._cmp(c)

    def _cmp(self, c: Mapping[str, Any]) -> str:
        op, left, right = c["cmp"], c["left"], c["right"]
        if op == "contains":
            return f"({self._text(right)} in cell_text({self.expr(left)}))"
        if op == "in":
            if "lit" not in right or not isinstance(right["lit"], list):
                raise RuleNotCompilable(PendingReason.SCHEMA_INVALID,
                                        "phép 'in' cần một danh sách giá trị")
            return f"({self.expr(left)} in {_literal(right['lit'])})"
        lt, rt = self.type_of(left), self.type_of(right)
        text_lit = {"left": "lit" in left and lt == TEXT, "right": "lit" in right and rt == TEXT}
        dated = (DATE in (lt, rt) or (lt == DATECAP and rt == DATECAP)
                 or (op in _ORDERED and DATECAP in (lt, rt) and (text_lit["left"] or text_lit["right"])))
        if not dated:  # a number on either side, or an order of two number texts ⇒ numbers
            num = NUMBER in (lt, rt) or (op in _ORDERED and NUMCAP in (lt, rt)
                                         and not (text_lit["left"] or text_lit["right"]))
            return (f"({self.expr(left, as_number=num)} {_CMP_PY[op]} "
                    f"{self.expr(right, as_number=num)})")
        a, b = self.expr(left, as_date=True), self.expr(right, as_date=True)
        if op == "eq":
            return f"dt_eq({a}, {b})"
        if op == "ne":
            return f"(not dt_eq({a}, {b}))"
        return f"{_CMP_DT[op]}({a}, {b})"

    def _text(self, e: Mapping[str, Any]) -> str:
        if "lit" in e:
            return json.dumps(str(e["lit"]), ensure_ascii=False)
        return f"cell_text({self.expr(e)})"


def _literal(value: Any) -> str:
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, (int, float)):
        return repr(value)
    if isinstance(value, list):
        return "[" + ", ".join(_literal(v) for v in value) + "]"
    return json.dumps(str(value), ensure_ascii=False)


# ── structured conditions (the vectorised fast path) ─────────────────────────────────
def _simple_condition(c: Mapping[str, Any], schema: Schema) -> dict[str, Any] | None:
    """``{column, op, value}`` when the executor's vectorised conditions run ``c`` EXACTLY
    as the predicate would (plain column vs plain literal), else ``None``."""
    if "cmp" not in c or "col" not in c["left"] or "lit" not in c["right"]:
        return None
    column, value, op = str(c["left"]["col"]), c["right"]["lit"], c["cmp"]
    ctype = schema.types.get(column, UNKNOWN)
    if schema.columns is not None and column not in schema.columns:
        return None  # the predicate path reports column_missing, named
    if _is_date(ctype) and (op in _ORDERED or ctype == DATE):
        return None
    if op in ("contains",):
        ok = isinstance(value, str) and value != "" and ctype != DATE
        return {"column": column, "op": "contains", "value": value, "ci": False} if ok else None
    if op == "in":
        items = value if isinstance(value, list) else None
        if not items or any(not isinstance(v, str) or not v.strip() or v != v.strip()
                            or "," in v or ";" in v or _numeric_text(v) for v in items):
            return None
        return {"column": column, "op": "in", "value": ",".join(items)}
    if isinstance(value, bool) or op not in _CMP_PY:
        return None
    if isinstance(value, (int, float)):
        return ({"column": column, "op": _CMP_PY[op], "value": repr(value)}
                if ctype in (NUMBER, UNKNOWN, NUMCAP) else None)  # executor compares numbers
    if (not isinstance(value, str) or op in _ORDERED or not value or value != value.strip()
            or value.lower() == "null" or _numeric_text(value) or ctype == NUMBER):
        return None
    return {"column": column, "op": _CMP_PY[op], "value": value}


def _row_filter(kind: str, cond: Mapping[str, Any], low: _Lowerer) -> dict[str, Any]:
    parts = (cond.get("and") or cond.get("or")) if ("and" in cond or "or" in cond) else [cond]
    simple = [_simple_condition(p, low.schema) for p in parts]
    if all(s is not None for s in simple):
        return {"type": kind, "conditions": simple, "match": "any" if "or" in cond else "all"}
    return {"type": kind, "predicate": f"expr: {low.cond(cond)}"}


# ── row steps ────────────────────────────────────────────────────────────────────────
def _need(schema: Schema, names: Sequence[str]) -> None:
    if schema.columns is None:
        return
    missing = [n for n in names if n not in schema.columns]
    if missing:
        raise RuleNotCompilable(PendingReason.COLUMN_MISSING,
                                f"cột {missing} không có trong bảng (có: {schema.columns})")


def _cast_rules(low: _Lowerer) -> list[dict[str, Any]]:
    rules: list[dict[str, Any]] = []
    for name, to in low.casts:
        rules.append({"type": "cast", "field": name, "to_type": "number"} if to == "number" else
                     {"type": "cast", "field": name, "to_type": "date",
                      "format": friendly_to_strftime(low.schema.formats[name])})
        low.schema.types[name] = NUMBER if to == "number" else DATE
        low.schema.formats.pop(name, None)
    return rules


def _set_column(schema: Schema, name: str, ctype: str) -> None:
    if schema.columns is not None and name not in schema.columns:
        schema.columns.append(name)
    schema.types[name] = ctype
    schema.formats.pop(name, None)


def _lower_step(step: Mapping[str, Any], schema: Schema) -> tuple[str, list[dict[str, Any]] | dict]:
    """One row step → ``("transform", [rules])`` or ``("aggregate", params)``; mutates
    ``schema`` to the stream after the step."""
    kind = next(k for k in _ROW_KINDS if k in step)
    body = step[kind]
    low = _Lowerer(schema)
    if kind in ("keep_rows", "drop_rows"):
        rule = _row_filter(kind, body, low)
        return "transform", [*_cast_rules(low), rule]
    if kind == "derive":
        target = str(body["as"])
        value = low.expr(body["expr"], as_date=False)
        out_type = low.type_of(body["expr"])
        rules = [*_cast_rules(low), {"type": "derive", "field": target, "value": f"expr: {value}"}]
        copied = str(body["expr"]["col"]) if "col" in body["expr"] else None
        fmt = schema.formats.get(copied) if copied else None
        _set_column(schema, target, out_type if fmt or out_type != DATECAP else DATE)
        if fmt:  # a plain copy of a TEXT date column stays TEXT in the same format
            schema.formats[target] = fmt
        return "transform", rules
    if kind == "select_columns":
        cols = [str(c) for c in body]
        _need(schema, cols)
        schema.columns = list(cols)
        return "transform", [{"type": "select", "columns": cols}]
    if kind == "rename":
        mapping = {str(p["from"]): str(p["to"]) for p in body}
        _need(schema, list(mapping))
        if schema.columns is not None:
            schema.columns = [mapping.get(c, c) for c in schema.columns]
        for old, new in mapping.items():
            if old in schema.types:
                schema.types[new] = schema.types.pop(old)
            if old in schema.formats:
                schema.formats[new] = schema.formats.pop(old)
        return "transform", [{"type": "rename", "map": mapping}]
    if kind == "normalize":
        column, name = str(body["column"]), str(body["normalizer"])
        _need(schema, [column])
        token = transform_normalizer(name)  # any other non-transform name is refused, named
        if token is None:
            why = ("chỉ dùng cho khoá đối soát/ghép bảng" if name in KEY_NORMALIZERS
                   else "không có trong bộ chuẩn hoá")
            raise RuleNotCompilable(PendingReason.RULE_NOT_EXPRESSIBLE,
                                    f"cách chuẩn hoá {name!r} {why}, bước làm sạch không chạy được")
        rule: dict[str, Any] = {"type": "normalize", "field": column, "ops": [token]}
        target = str(body.get("as") or column)
        if body.get("as"):
            rule["as"] = target
        _set_column(schema, target, TEXT)
        return "transform", [rule]
    if kind == "dedupe":
        keys = [str(k) for k in body.get("keys") or []]
        _need(schema, keys)
        # "whole row" = the stream's known header, explicit: a column the stream carries
        # beyond it (lineage, a hidden explain row) never changes what a duplicate is
        keys = keys or list(schema.columns or [])
        return "transform", [{"type": "dedupe", "key": keys or None,
                              "strategy": "keep_last" if body.get("keep") == "last" else "keep_first"}]
    # aggregate
    group_by = [str(c) for c in body.get("group_by") or []]
    measures = list(body.get("measures") or [])
    _need(schema, group_by + [str(m["col"]) for m in measures])
    unknown = [m["fn"] for m in measures if m["fn"] not in _AGG_FUNCS]
    if unknown:
        raise RuleNotCompilable(PendingReason.RULE_NOT_EXPRESSIBLE, f"hàm gộp {unknown} không có")
    params = {"group_by": group_by, "aggregations": [
        {"field": str(m["col"]), "func": m["fn"], "as": str(m["as"])} for m in measures]}
    old_types = dict(schema.types)
    schema.columns = group_by + [str(m["as"]) for m in measures]
    schema.types = {c: old_types.get(c, UNKNOWN) for c in group_by}
    for m in measures:
        old = old_types.get(str(m["col"]), UNKNOWN)
        schema.types[str(m["as"])] = (NUMBER if m["fn"] in ("sum", "count", "mean", "nunique")
                                      or old == NUMCAP else old)  # the executor coerces
    schema.formats = {c: f for c, f in schema.formats.items() if c in schema.columns}
    return "aggregate", params


def compile_rule_ir(rule: Mapping[str, Any], schema: Schema | None = None) -> CompiledRule:
    """Lower a Rule IR (``{"steps": [...]}``) onto ``[(kind, params)]`` executor ops.

    Raises :class:`RuleNotCompilable` (reason + the failing ``step_index``) — every row step
    up to the failure is counted ``compiled``, the failing one ``refused`` (D-14)."""
    out_schema = (schema or Schema()).copy()
    ops: list[tuple[str, dict[str, Any]]] = []
    steps = rule.get("steps") if isinstance(rule, Mapping) else None
    if not isinstance(steps, list) or not steps:
        raise RuleNotCompilable(PendingReason.SCHEMA_INVALID, "quy tắc không có bước nào")
    for i, step in enumerate(steps):
        kind = next((k for k in _ROW_KINDS if isinstance(step, Mapping) and k in step), None)
        if kind is None:
            raise RuleNotCompilable(PendingReason.SCHEMA_INVALID, f"bước {i} không hợp lệ",
                                    step_index=i)
        try:
            op_kind, payload = _lower_step(step, out_schema)
        except RuleNotCompilable as exc:
            ir_metrics.record_rule_compile(kind, RuleCompileResult.REFUSED)
            exc.step_index, exc.node_kind = i, kind
            raise
        except (KeyError, TypeError, ValueError) as exc:  # malformed node the schema forbids
            ir_metrics.record_rule_compile(kind, RuleCompileResult.REFUSED)
            raise RuleNotCompilable(PendingReason.SCHEMA_INVALID, f"bước {i} ({kind}): {exc}",
                                    step_index=i, node_kind=kind) from exc
        ir_metrics.record_rule_compile(kind, RuleCompileResult.COMPILED)
        if op_kind == "transform" and ops and ops[-1][0] == "transform":
            ops[-1][1]["rules"].extend(payload)
        elif op_kind == "transform":
            ops.append(("transform", {"rules": list(payload)}))
        else:
            ops.append(("aggregate", payload))  # type: ignore[arg-type]
    return CompiledRule(ops=ops, schema=out_schema)


__all__ = ["DATE_FORMATS", "CompiledRule", "RuleNotCompilable", "Schema", "compile_rule_ir",
           "schema_from_sample"]
