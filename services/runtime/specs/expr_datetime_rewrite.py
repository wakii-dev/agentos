"""Rewrite forbidden Python datetime idioms in a derive expression → safe ``dt_*`` calls.

Spec: ``docs/specs/derive-date-format.html`` (R-9). Applied at BUILD time to every derive
expression, so the sandbox-forbidden idioms an LLM naturally writes (``.hour``,
``(a-b).total_seconds()``, ``.replace(hour=…)``, ``.normalize()``, ``+ Timedelta(…)``)
become the whitelisted ``dt_*`` vocabulary the engine accepts.

Principles (do NOT relax):
- **Deterministic, fixed mapping table** — NOT per-case, NOT LLM-driven. This is the
  generic-tier fix (harness engineering), not "make the LLM write it right".
- **Semantics-preserving or leave it alone.** Every rule below maps to an EXACTLY
  equivalent ``dt_*`` form. Anything the table cannot map safely is left UNCHANGED so the
  sandbox rejects it loudly (fail-loud) — we never rewrite into a different meaning.
- Pure + deterministic (stdlib ``ast`` only). Never raises: an unparseable expression is
  returned unchanged (the expression engine reports the real syntax error).

Mapping table:
    X.hour / .minute / .second / .year / .month / .day   → dt_hour(X) / …
    (A - B).total_seconds()                              → dt_seconds_between(B, A)
    X.normalize()                                        → dt_at_time(X, 0, 0, 0)
    X.replace(hour=h, minute=m, second=s)                → dt_at_time(X, h, m, s)  (all three)
    X + <Timedelta literal>                              → dt_add(X, days=…, hours=…, …)
    X - <Timedelta literal>                              → dt_add(X, days=-…, …)

Deliberately NOT mapped (left to fail-loud): ``.weekday()`` / ``.isoweekday()`` (the Mon=0
vs Mon=1 offset plus None-safety would need a dedicated None-safe primitive — safer to
refuse than risk an off-by-one), ``.date()`` / ``.time()``, a non-literal Timedelta
argument, and a **PARTIAL** ``.replace`` (e.g. ``.replace(hour=10)`` or ``.replace(minute=0)``):
Python's ``.replace`` KEEPS the clock fields it is not given, which ``dt_at_time`` cannot
express (it zeroes minute/second), so only the full ``hour, minute, second`` triple maps
semantics-preserving — anything partial or carrying an extra keyword is left as-is for the
sandbox to reject loudly rather than silently shifting the moment (R-9).
"""

from __future__ import annotations

import ast

# datetime component attributes that map 1:1 to a dt_* extractor.
_COMPONENT_ATTRS = {
    "hour": "dt_hour",
    "minute": "dt_minute",
    "second": "dt_second",
    "year": "dt_year",
    "month": "dt_month",
    "day": "dt_day",
}
_TIMEDELTA_KW = {"days", "hours", "minutes", "seconds", "weeks"}


def _is_timedelta_call(node: ast.AST) -> bool:
    """True when *node* is a ``timedelta(...)`` / ``*.Timedelta(...)`` construction."""
    if not isinstance(node, ast.Call):
        return False
    func = node.func
    if isinstance(func, ast.Name):
        return func.id in {"timedelta", "Timedelta"}
    if isinstance(func, ast.Attribute):
        return func.attr in {"timedelta", "Timedelta"}
    return False


def _timedelta_kwargs(node: ast.Call, *, negate: bool) -> "list[ast.keyword] | None":
    """Extract literal-int day/hour/… kwargs from a Timedelta call → dt_add kwargs.

    Returns ``None`` when the call carries anything non-literal or unsupported (a positional
    arg, a computed value, ``microseconds`` …) — the caller then leaves the idiom for the
    sandbox to reject rather than guessing."""
    if node.args:
        return None  # positional timedelta args are ambiguous → refuse
    out: dict[str, int] = {"days": 0, "hours": 0, "minutes": 0, "seconds": 0}
    for kw in node.keywords:
        if kw.arg not in _TIMEDELTA_KW:
            return None
        if not (isinstance(kw.value, ast.Constant) and isinstance(kw.value.value, int)
                and not isinstance(kw.value.value, bool)):
            return None
        value = kw.value.value
        if kw.arg == "weeks":
            out["days"] += value * 7
        else:
            out[kw.arg] += value
    kwargs = [
        ast.keyword(arg=name, value=ast.Constant(-val if negate else val))
        for name, val in out.items()
        if val != 0
    ]
    return kwargs or [ast.keyword(arg="days", value=ast.Constant(0))]


def _call(name: str, *args: ast.expr, keywords: "list[ast.keyword] | None" = None) -> ast.Call:
    return ast.Call(func=ast.Name(id=name, ctx=ast.Load()), args=list(args), keywords=keywords or [])


class _Rewriter(ast.NodeTransformer):
    def __init__(self, known_time_columns: set[str] | None = None) -> None:
        super().__init__()
        self.known_time_columns = known_time_columns or set()

    @staticmethod
    def _column(node: ast.AST) -> str | None:
        if isinstance(node, ast.Name):
            return node.id
        if (isinstance(node, ast.Subscript) and isinstance(node.value, ast.Name)
                and node.value.id in {"col", "row"} and isinstance(node.slice, ast.Constant)
                and isinstance(node.slice.value, str)):
            return node.slice.value
        return None

    def visit_Compare(self, node: ast.Compare) -> ast.AST:
        self.generic_visit(node)
        if len(node.ops) != 1 or len(node.comparators) != 1:
            return node
        left, right = node.left, node.comparators[0]
        if not ({self._column(left), self._column(right)} - {None}) & self.known_time_columns:
            return node
        mapping = {
            ast.Lt: "dt_lt", ast.LtE: "dt_le", ast.Gt: "dt_gt",
            ast.GtE: "dt_ge", ast.Eq: "dt_eq",
        }
        name = mapping.get(type(node.ops[0]))
        if name:
            return _call(name, left, right)
        if isinstance(node.ops[0], ast.NotEq):
            return ast.UnaryOp(op=ast.Not(), operand=_call("dt_eq", left, right))
        return node

    def visit_Call(self, node: ast.Call) -> ast.AST:
        self.generic_visit(node)
        func = node.func
        if isinstance(func, ast.Attribute):
            base, attr = func.value, func.attr
            if attr == "total_seconds" and not node.args and not node.keywords:
                # (A - B).total_seconds() → dt_seconds_between(B, A):
                # dt_seconds_between(x, y) == (y - x), so passing (B, A) yields exactly (A - B).
                if isinstance(base, ast.BinOp) and isinstance(base.op, ast.Sub):
                    return _call("dt_seconds_between", base.right, base.left)
            elif attr == "normalize" and not node.args and not node.keywords:
                return _call("dt_at_time", base, ast.Constant(0), ast.Constant(0), ast.Constant(0))
            elif attr == "replace" and not node.args:
                # ONLY the full hour+minute+second triple is semantics-preserving: a partial
                # ``.replace(hour=10)`` keeps the original minute/second (and ``.replace(minute=0)``
                # keeps the hour), which dt_at_time cannot express — it would zero them and shift
                # the moment. So a partial or extra-keyword replace is left UNCHANGED for the
                # sandbox to reject loudly (R-9: preserve exactly or leave alone).
                kw = {k.arg: k.value for k in node.keywords}
                if set(kw) == {"hour", "minute", "second"}:
                    return _call("dt_at_time", base, kw["hour"], kw["minute"], kw["second"])
        return node

    def visit_Attribute(self, node: ast.Attribute) -> ast.AST:
        self.generic_visit(node)
        if node.attr in _COMPONENT_ATTRS and isinstance(node.ctx, ast.Load):
            return _call(_COMPONENT_ATTRS[node.attr], node.value)
        return node

    def visit_BinOp(self, node: ast.BinOp) -> ast.AST:
        self.generic_visit(node)
        if isinstance(node.op, (ast.Add, ast.Sub)):
            # moment ± Timedelta(...)  (Timedelta on either side for Add; RHS only for Sub)
            if _is_timedelta_call(node.right):
                kwargs = _timedelta_kwargs(node.right, negate=isinstance(node.op, ast.Sub))
                if kwargs is not None:
                    return _call("dt_add", node.left, keywords=kwargs)
            elif isinstance(node.op, ast.Add) and _is_timedelta_call(node.left):
                kwargs = _timedelta_kwargs(node.left, negate=False)
                if kwargs is not None:
                    return _call("dt_add", node.right, keywords=kwargs)
        return node


def rewrite_datetime_idioms(expr: str, known_time_columns: set[str] | None = None) -> str:
    """Return *expr* with sandbox-forbidden datetime idioms rewritten to ``dt_*`` calls.

    Returns the input unchanged on any parse/transform failure (fail-safe: the engine then
    reports the real error). Idempotent — an expression already using ``dt_*`` is untouched.
    """
    if not isinstance(expr, str) or not expr.strip():
        return expr
    try:
        tree = ast.parse(expr.strip(), mode="eval")
        before = ast.dump(tree, include_attributes=False)
        new = ast.fix_missing_locations(_Rewriter(known_time_columns).visit(tree))
        if ast.dump(new, include_attributes=False) == before:
            return expr
        return ast.unparse(new)
    except (SyntaxError, ValueError, TypeError):
        return expr


__all__ = ["rewrite_datetime_idioms"]
