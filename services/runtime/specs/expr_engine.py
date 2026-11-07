"""Hardened sandboxed expression engine (skill-fidelity spec, R-04).

The single approved path for evaluating *untrusted* expressions authored by the
LLM or by a human editing a skill spec — operation parameters, step guards,
derived fields, and acceptance-criteria predicates. It replaces the raw
``eval(safe_expr, {"__builtins__": {}}, ns)`` in ``executor.py`` (see
``_eval_guard``), which is brittle and not a real sandbox.

Built on **simpleeval** (Context7-verified, High reputation), which by default forbids
``import``/module access, lambdas and function definitions, ``_``/``func_``-prefixed
(dunder/private) attributes and a denylist of dangerous builtins, and caps exponentiation
(``MAX_POWER``), string/iterable growth (``MAX_STRING_LENGTH``) and comprehension length
(``MAX_COMPREHENSION_LENGTH``). On top of that, this module tightens those limits to
conservative values; exposes **only** an explicit whitelist of pure, deterministic helper
functions (no clock, no randomness, no I/O); allows attribute/method access only via
simpleeval's ``BASIC_ALLOWED_ATTRS`` (safe ``str``/``list``/``dict``/number methods); caps
the raw expression length; and normalises every failure into a small, typed exception
hierarchy so callers can distinguish *syntax* vs *security* vs *resource-limit* errors.

Determinism note: code that runs as part of a skill step must be reproducible (no
wall-clock / no randomness), so the engine exposes no time/random helpers. "Now" arrives
only as a run-scoped name bound by the caller: :data:`RUN_DATE` (``run_date``, spec
teach-compose-v2 R-2) is the run's calendar date taken from its frozen parameter clock
(``run_param_check.PARAM_CLOCK_KEY``) and bound with :meth:`ExprEngine.with_names`.
"""

from __future__ import annotations

import ast
import copy
import datetime as _datetime
import logging
import operator as _op
import re
import warnings
from typing import Any, Callable, Mapping

import simpleeval
from services.runtime.datetime_util import friendly_to_strftime
from .expr_text import (_cell_text, _clock_span_hours, _first_text, _join_text,
                        _pick_stable, _regex_extract, _regex_match,
                        _text_replace)
from .expr_rows import ROW_CALL_SHAPES, ROW_FUNCTIONS, ROW_VOCAB, limit_message
from .expr_language import (
    ExpressionAnalysisError,
    CallShape,
    VocabEntry,
    analyze_expression,
    has_ambiguous_concat_truthiness,
    language_artifact,
)
from simpleeval import (
    DEFAULT_OPERATORS,
    BASIC_ALLOWED_ATTRS,
    AssignmentAttempted,
    EvalWithCompoundTypes,
    FeatureNotAvailable,
    InvalidExpression,
    IterableTooLong,
    MultipleExpressions,
    NameNotDefined,
)

logger = logging.getLogger(__name__)

# --- Conservative resource limits -------------------------------------------
# simpleeval reads these as module globals at eval time. We are the only
# consumer of simpleeval in-process, and tightening them is always safe.
# Defaults are 4_000_000 / 100_000 / 10_000 / 10_000 respectively.
simpleeval.MAX_POWER = 1_000  # exponent ceiling — finance math never needs more
simpleeval.MAX_STRING_LENGTH = 50_000  # built-string / iterable-repeat ceiling
simpleeval.MAX_COMPREHENSION_LENGTH = 5_000  # comprehension element ceiling
simpleeval.MAX_SHIFT = 1_000  # bit-shift ceiling — `1 << n` bigint bomb guard

#: Maximum length of the raw expression source we will even attempt to parse.
MAX_EXPRESSION_LENGTH = 4_000

#: Maximum size of a string produced by the ``%`` (printf-style) format operator.
#: simpleeval guards ``*`` (repeat) and ``+`` (concat) via ``safe_mult`` /
#: ``safe_add`` against ``MAX_STRING_LENGTH``, but maps ``ast.Mod`` straight to
#: ``operator.mod`` with NO guard. ``'%9999999999d' % 1`` would therefore
#: allocate a ~10 GB string and OOM the worker. We override ``Mod`` below with a
#: length-checked variant. We re-read ``simpleeval.MAX_STRING_LENGTH`` at call
#: time so the two limits stay in lockstep.


#: A printf-style conversion specifier: ``%`` then flags/width/precision then a
#: conversion char. We only look at the *width* and *precision* numbers (and the
#: ``*`` placeholders supplied via the args), never at literal digits elsewhere
#: in the format string — so ``'invoice 99999999 %d' % 5`` is fine but
#: ``'%9999999d' % 1`` is rejected before the giant string is ever built.
_PRINTF_SPEC = re.compile(
    r"%[-+ #0]*(?P<width>\*|\d+)?(?:\.(?P<prec>\*|\d+))?[hlL]?[diouxXeEfFgGcrsab%]"
)


def _safe_mod(a: Any, b: Any) -> Any:
    """``%`` operator, but reject oversized string formatting (DoS guard).

    ``simpleeval`` leaves ``operator.mod`` unguarded, so pre-scan real format
    fields' width/precision and bound the materialised result as a backstop.
    """
    limit = simpleeval.MAX_STRING_LENGTH
    if isinstance(a, (str, bytes)):
        fmt = a if isinstance(a, str) else a.decode("latin-1", "ignore")
        star_args = list(b) if isinstance(b, tuple) else [b]
        star_i = 0
        for m in _PRINTF_SPEC.finditer(fmt):
            for group in ("width", "prec"):
                tok = m.group(group)
                if tok is None:
                    continue
                if tok == "*":
                    # width/precision supplied dynamically via the args tuple.
                    val = star_args[star_i] if star_i < len(star_args) else 0
                    star_i += 1
                    size = val if isinstance(val, int) else 0
                else:
                    size = int(tok)
                if size > limit:
                    raise IterableTooLong(
                        f"Sorry, refusing to format a field of width {size} "
                        f"(limit {limit})."
                    )
    result = _op.mod(a, b)
    if isinstance(result, (str, bytes)) and len(result) > limit:
        raise IterableTooLong("Sorry, I will not evaluate something that long.")
    return result


def _excel_concat(left: Any, right: Any) -> str:
    """Excel concat using the structured builder's NULL/float-safe cell text."""
    return _cell_text(left) + _cell_text(right)


def _null_propagating(fn: Callable[[Any, Any], Any]) -> Callable[[Any, Any], Any]:
    """SQL-like null contract for binary arithmetic and ordering."""
    def apply(left: Any, right: Any) -> Any:
        if left is None or right is None:
            return None
        return fn(left, right)
    return apply


def _null_eq(left: Any, right: Any) -> bool:
    if left is None or right is None:
        return left is None and right is None
    return left == right


def _null_ne(left: Any, right: Any) -> bool:
    return not _null_eq(left, right)


#: Operator table: simpleeval defaults with a length-guarded ``%`` and an Excel-faithful
#: ``&`` (string concat, not bitwise-AND).
_SAFE_OPERATORS = dict(DEFAULT_OPERATORS)
_SAFE_OPERATORS[ast.Mod] = _safe_mod
_SAFE_OPERATORS[ast.BitAnd] = _excel_concat
for _node in (ast.Add, ast.Sub, ast.Mult, ast.Div, ast.FloorDiv,
              ast.Lt, ast.LtE, ast.Gt, ast.GtE):
    # Wrap simpleeval's guarded implementations (safe_add/safe_mult/etc.), not
    # raw operator.* — resource limits remain part of the language contract.
    _SAFE_OPERATORS[_node] = _null_propagating(_SAFE_OPERATORS[_node])
_SAFE_OPERATORS[ast.Eq] = _null_eq
_SAFE_OPERATORS[ast.NotEq] = _null_ne


class ExprError(Exception):
    """Base class for every expression-engine failure."""


class ExprSyntaxError(ExprError):
    """The expression is malformed / not a valid (sub)expression."""


class ExprSecurityError(ExprError):
    """The expression tried to do something the sandbox forbids.

    Examples: accessing a private/dunder attribute, calling a method that is not
    on the safe-attr whitelist, referencing an unknown name/function, or using a
    forbidden builtin.
    """


class ExprLimitError(ExprError):
    """The expression exceeded a resource limit (length, power, iterable size)."""


class _NullAwareEvaluator(EvalWithCompoundTypes):
    """Preserve unknown/null through conditional control-flow."""

    def _eval_ifexp(self, node: ast.IfExp) -> Any:
        condition = self._eval(node.test)
        if condition is None:
            return None
        return self._eval(node.body) if condition else self._eval(node.orelse)


#: Null-consuming numeric builtins propagate ``None`` BY CONSTRUCTION (spec R-5 / clause
#: 2.6): a valid null cell flowing into ``abs/round/int/float/len`` (and the ``min/max/sum``
#: reducers below) yields ``None`` — the same SQL-like null contract the arithmetic/ordering
#: operators already have — instead of raising a ``TypeError`` that would abort the whole op.
#: Reliability is engineered here, not recovered by a downstream ``"none" in str(exc)`` heuristic.
def _safe_len(x: Any) -> "int | None":
    return None if x is None else len(x)


def _safe_round(x: Any, ndigits: int = 0) -> Any:
    return None if x is None else round(x, ndigits)


def _safe_abs(x: Any) -> Any:
    return None if x is None else abs(x)


def _safe_int(x: Any = 0, *args: Any) -> Any:
    return None if x is None else int(x, *args)


def _safe_float(x: Any = 0.0) -> Any:
    return None if x is None else float(x)


def _reduce_operands(args: "tuple[Any, ...]") -> list:
    """The elements a ``min/max`` call reduces over — the scalar varargs form ``min(a, b)``
    OR the single-iterable form ``min([a, b])`` — so the null check sees both."""
    if len(args) == 1 and isinstance(args[0], (list, tuple, set, frozenset)):
        return list(args[0])
    return list(args)


def _safe_min(*args: Any, **kwargs: Any) -> Any:
    return None if any(x is None for x in _reduce_operands(args)) else min(*args, **kwargs)


def _safe_max(*args: Any, **kwargs: Any) -> Any:
    return None if any(x is None for x in _reduce_operands(args)) else max(*args, **kwargs)


def _safe_sum(iterable: Any, *args: Any) -> Any:
    items = list(iterable)
    return None if any(x is None for x in items) else sum(items, *args)


def _safe_range(*args: int) -> list[int]:
    # Materialise a bounded range so it can't be used as an unbounded iterator;
    # the comprehension/string limits still apply downstream.
    r = range(*args)
    if len(r) > simpleeval.MAX_COMPREHENSION_LENGTH:
        raise ExprLimitError(
            f"range() of length {len(r)} exceeds limit "
            f"{simpleeval.MAX_COMPREHENSION_LENGTH}"
        )
    return list(r)


#: The ONLY callables an expression may invoke. Pure + deterministic. No I/O,
#: no clock, no randomness, no reflection. Keep this list small and audited —
#: every addition widens the trusted surface.
#: A comma acting as a THOUSANDS separator (between digits, exactly three digits + a
#: boundary following). Strict so a decimal-comma ("1,5") / prose ("Hà Nội, VN") are NOT
#: touched. Mirrors ``operations/_numeric._THOUSANDS_SEP`` (kept local — expr_engine must
#: NOT import the operations layer, the wrong dependency direction).
_THOUSANDS_SEP = re.compile(r"(?<=\d),(?=\d{3}(?:\D|$))")

# Date helpers come from the leaf SoT module (stdlib-only, no pandas import here) so the
# engine, the boundary parse and any other caller share ONE parse/format policy (R-8).
from datetime import timedelta as _timedelta  # noqa: E402

from services.runtime.datetime_util import (  # noqa: E402
    coerce_scalar as _coerce_moment,
    friendly_to_strftime as _friendly_to_strftime,
)


def _safe_num(value: Any) -> float:
    """Locale-tolerant scalar → float — the arithmetic-derive operand primitive.

    Real exports write numbers with thousand separators as STRINGS ("4,428.57", "34,000"),
    so a per-row arithmetic derive (gross = revenue − cost) over the raw column would do
    string-minus-string and raise. ``num()`` coerces an operand first: a number passes
    through (NaN → 0.0); a thousands-grouped numeric string is parsed; a blank / null /
    non-numeric cell → 0.0 (Excel treats a blank as 0 in arithmetic). Pure + deterministic.
    """
    if value is None:
        return 0.0
    if isinstance(value, bool):
        return float(value)
    if isinstance(value, (int, float)):
        return 0.0 if (isinstance(value, float) and value != value) else float(value)  # NaN→0
    s = str(value).strip()
    if not s:
        return 0.0
    try:
        return float(_THOUSANDS_SEP.sub("", s))
    except ValueError:
        return 0.0


# ── Date/time primitives (spec derive-date-format · R-2) ─────────────────────────
# The sandbox forbids attribute access on a datetime (``BASIC_ALLOWED_ATTRS`` covers only
# str/list/dict/number methods), so ``.hour`` / ``.total_seconds()`` / ``timedelta`` can
# never work in an expression. These pure FUNCTIONS are the supported way to compute with
# time inside a free expression — same shape as ``num()`` / ``cell_text()`` above.
#
# NAMING RULE (do not break): every primitive is prefixed ``dt_``. simpleeval resolves
# ``names`` (which carry EVERY column of the row) BEFORE ``functions``, so a bare name like
# ``hour`` would be shadowed by a column of the same name and stop being callable.
#
# Values arrive ALREADY parsed: a text date column is parsed once at the boundary with the
# user's declared format (R-8). ``coerce_scalar`` therefore returns ``None`` for a string —
# it never guesses a format. ``None`` in ⇒ ``None`` out for every helper (no raise), so a
# row with a missing/unparseable moment yields a null cell instead of aborting the run.

def _dt_part(value: Any, part: str) -> "int | None":
    """One calendar/clock component of *value*, or ``None`` when it is not a moment."""
    moment = _coerce_moment(value)
    if moment is None:
        return None
    if part == "weekday":
        return moment.isoweekday()  # ISO: Mon=1 … Sun=7 (documented)
    return int(getattr(moment, part))


def _dt_between(start: Any, end: Any, divisor: float) -> "float | None":
    """Signed ``end - start`` in a unit given by *divisor* (seconds per unit)."""
    a, b = _coerce_moment(start), _coerce_moment(end)
    if a is None or b is None:
        return None
    return (b - a).total_seconds() / divisor


def _dt_add_days(value: Any, days: Any) -> Any:
    """*value* shifted by *days* (may be negative / fractional-free). ``None``-safe."""
    moment = _coerce_moment(value)
    if moment is None:
        return None
    try:
        n = int(days)
    except (TypeError, ValueError):
        return None
    return moment + _timedelta(days=n)


def _dt_add(value: Any, days: Any = 0, hours: Any = 0, minutes: Any = 0, seconds: Any = 0) -> Any:
    """*value* shifted by an offset. The general form the idiom rewrite maps ``+ Timedelta(
    days=…, hours=…)`` onto (``dt_add_days`` covers only whole days). ``None``-safe."""
    moment = _coerce_moment(value)
    if moment is None:
        return None
    try:
        return moment + _timedelta(
            days=int(days), hours=int(hours), minutes=int(minutes), seconds=int(seconds)
        )
    except (TypeError, ValueError):
        return None


def _dt_at_time(value: Any, hour: Any = 0, minute: Any = 0, second: Any = 0) -> Any:
    """The same day at ``HH:MM:SS`` or at legacy numeric ``hour, minute, second``."""
    moment = _coerce_moment(value)
    if moment is None:
        return None
    if isinstance(hour, str):
        if minute != 0 or second != 0:
            raise ExprSyntaxError(
                "dt_at_time accepts either (value, 'HH:MM:SS') or "
                "(value, hour, minute, second), not a mixture"
            )
        try:
            clock = _datetime.datetime.strptime(hour, "%H:%M:%S").time()
        except ValueError as exc:
            raise ExprSyntaxError(
                f"dt_at_time invalid clock {hour!r}; expected HH:MM:SS"
            ) from exc
        return moment.replace(
            hour=clock.hour, minute=clock.minute, second=clock.second, microsecond=0
        )
    try:
        h, m, s = int(hour), int(minute), int(second)
    except (TypeError, ValueError):
        raise ExprSyntaxError(
            "dt_at_time expects (value, 'HH:MM:SS') or (value, hour, minute, second)"
        )
    if not (0 <= h <= 23 and 0 <= m <= 59 and 0 <= s <= 59):
        raise ExprSyntaxError("dt_at_time hour/minute/second is outside the valid range")
    return moment.replace(hour=h, minute=m, second=s, microsecond=0)


def _dt_compare(left: Any, right: Any, op: str) -> bool:
    """Explicit dt_* comparison keeps its established false-on-missing contract."""
    a, b = _coerce_moment(left), _coerce_moment(right)
    if a is None or b is None:
        return False
    if op == "le":
        return a <= b
    if op == "lt":
        return a < b
    if op == "ge":
        return a >= b
    if op == "gt":
        return a > b
    return a == b


def _parse_clock_literal(value: Any) -> int:
    """Return microseconds since midnight for a strict ``HH:MM:SS`` literal."""
    if not isinstance(value, str):
        raise ExprSyntaxError("time-window boundaries must use HH:MM:SS text literals")
    try:
        parsed = _datetime.datetime.strptime(value, "%H:%M:%S").time()
    except ValueError as exc:
        raise ExprSyntaxError(f"invalid time-window boundary {value!r}; expected HH:MM:SS") from exc
    return ((parsed.hour * 60 + parsed.minute) * 60 + parsed.second) * 1_000_000


def _dt_time_in_window(
    value: Any, start: Any, end: Any, start_inclusive: Any, end_inclusive: Any,
) -> "bool | None":
    """Precise time-of-day predicate for normal and overnight windows."""
    moment = _coerce_moment(value)
    if moment is None:
        return None
    if not isinstance(start_inclusive, bool) or not isinstance(end_inclusive, bool):
        raise ExprSyntaxError("time-window inclusivity flags must be booleans")
    start_tick, end_tick = _parse_clock_literal(start), _parse_clock_literal(end)
    if start_tick == end_tick:
        raise ExprSyntaxError("time-window start and end must differ")
    tick = ((moment.hour * 60 + moment.minute) * 60 + moment.second) * 1_000_000 + moment.microsecond
    after_start = tick >= start_tick if start_inclusive else tick > start_tick
    before_end = tick <= end_tick if end_inclusive else tick < end_tick
    return after_start and before_end if start_tick < end_tick else after_start or before_end


def _is_null(value: Any) -> bool:
    return value is None


def _not_null(value: Any) -> bool:
    return value is not None


def _dt_of(text: Any, fmt: Any) -> Any:
    """Parse an explicitly-formatted literal; authoring mistakes fail loudly."""
    if text is None:
        return None
    if not isinstance(text, str) or not isinstance(fmt, str) or not fmt.strip():
        raise ExprSyntaxError("dt_of requires a text literal and a non-empty format literal")
    try:
        strftime_fmt = friendly_to_strftime(fmt)
    except (TypeError, ValueError) as exc:
        raise ExprSyntaxError(f"dt_of invalid format {fmt!r}: {exc}") from exc
    try:
        moment = _datetime.datetime.strptime(text, strftime_fmt)
    except ValueError:
        raise ExprSyntaxError(f"dt_of literal {text!r} does not match format {fmt!r}")
    return moment


def _dt_text(value: Any, fmt: str) -> str:
    """Render *value* with an explicit format (``dd/MM/yyyy HH:mm``). Not a moment → ""."""
    moment = _coerce_moment(value)
    if moment is None:
        return ""
    try:
        return moment.strftime(_friendly_to_strftime(fmt))
    except (ValueError, TypeError):
        return ""


def _map_value(value: Any, table: Any, default: Any = None) -> Any:
    """Lookup table (`{'Ca 1': 'BO_0815', …}`) — the vocabulary form of `table.get(v, d)`."""
    return table.get(value, default) if isinstance(table, dict) else default


SAFE_FUNCTIONS: dict[str, Callable[..., Any]] = {
    # numeric — abs/round/int/float/len + min/max/sum null-propagate (None → None).
    "abs": _safe_abs,
    "round": _safe_round,
    "min": _safe_min,
    "max": _safe_max,
    "sum": _safe_sum,
    "len": _safe_len,
    "int": _safe_int,
    "float": _safe_float,
    # locale-tolerant numeric coercion — the arithmetic-derive operand primitive (parses
    # thousand-separated numeric strings like "4,428.57"; blank/null → 0.0).
    "num": _safe_num,
    # logic
    "any": any,
    "all": all,
    "bool": bool,
    "is_null": _is_null,
    "not_null": _not_null,
    # collections / strings
    "str": str,
    "sorted": sorted,
    "set": set,
    "list": list,
    "dict": dict,
    "tuple": tuple,
    "range": _safe_range,
    "enumerate": enumerate,
    "zip": zip,
    # regex (ReDoS-bounded) — extract a code from free-text / match a pattern in a filter
    "regex_extract": _regex_extract,
    "map_value": _map_value,
    "regex_match": _regex_match,
    # Excel `&`-faithful cell text (null → "", `12.0` → "12") so a composed key matches.
    "cell_text": _cell_text,
    "first_text": _first_text,  # first non-blank text of a maybe-list cell (#1876)
    "text_replace": _text_replace,
    "join_text": _join_text, **ROW_FUNCTIONS,
    # "15h-19h30" clock-range cell → decimal hours (None when unreadable / end ≤ start).
    # Deliberately NOT ``dt_``-prefixed: it reads TEXT, not a date column.
    "clock_span_hours": _clock_span_hours,
    "pick_stable": _pick_stable,  # sha256(str(seed)) → one list item; deterministic, no RNG
    # date/time (spec derive-date-format R-2) — ALL prefixed ``dt_`` so a column of the
    # same name cannot shadow them. None-safe: a missing moment yields None/False/"".
    "dt_parse": _coerce_moment,
    "dt_of": _dt_of,
    "dt_year": lambda v: _dt_part(v, "year"),
    "dt_month": lambda v: _dt_part(v, "month"),
    "dt_day": lambda v: _dt_part(v, "day"),
    "dt_hour": lambda v: _dt_part(v, "hour"),
    "dt_minute": lambda v: _dt_part(v, "minute"),
    "dt_second": lambda v: _dt_part(v, "second"),
    "dt_weekday": lambda v: _dt_part(v, "weekday"),  # ISO: Mon=1 … Sun=7
    "dt_seconds_between": lambda a, b: _dt_between(a, b, 1.0),
    "dt_minutes_between": lambda a, b: _dt_between(a, b, 60.0),
    "dt_hours_between": lambda a, b: _dt_between(a, b, 3600.0),
    "dt_days_between": lambda a, b: _dt_between(a, b, 86400.0),
    "dt_add_days": _dt_add_days,
    "dt_add": _dt_add,
    "dt_at_time": _dt_at_time,
    "dt_time_in_window": _dt_time_in_window,
    "dt_le": lambda a, b: _dt_compare(a, b, "le"),
    "dt_lt": lambda a, b: _dt_compare(a, b, "lt"),
    "dt_ge": lambda a, b: _dt_compare(a, b, "ge"),
    "dt_gt": lambda a, b: _dt_compare(a, b, "gt"),
    "dt_eq": lambda a, b: _dt_compare(a, b, "eq"),
    "dt_text": _dt_text,
}

# Executable call contract: the validator, prompt metadata and FE artifact all consume
# these shapes.  Do not reflect Python builtins at validation time (several valid builtins
# intentionally expose no inspect.signature on CPython).
_C = CallShape
_CALL_SHAPES: dict[str, tuple[CallShape, ...]] = {
    "abs": (_C(1, 1),), "round": (_C(1, 2, allowed_keywords=("ndigits",)),),
    "min": (_C(1, None),), "max": (_C(1, None),), "sum": (_C(1, 2),),
    "len": (_C(1, 1),), "int": (_C(0, 2),), "float": (_C(0, 1),),
    "num": (_C(1, 1),), "any": (_C(1, 1),), "all": (_C(1, 1),),
    "bool": (_C(0, 1),), "is_null": (_C(1, 1),), "not_null": (_C(1, 1),),
    "str": (_C(0, 1),), "sorted": (_C(1, 1, allowed_keywords=("key", "reverse")),),
    "set": (_C(0, 1),), "list": (_C(0, 1),), "dict": (_C(0, 1),),
    "tuple": (_C(0, 1),), "range": (_C(1, 3),),
    "enumerate": (_C(1, 2, allowed_keywords=("start",)),), "zip": (_C(0, None),),
    "regex_extract": (_C(2, 3, allowed_keywords=("group",)),),
    "regex_match": (_C(2, 2),), "cell_text": (_C(1, 1),), "map_value": (_C(2, 3),),
    "clock_span_hours": (_C(1, 1),), "first_text": (_C(1, 1),),
    "pick_stable": (_C(2, 2),), **ROW_CALL_SHAPES,
    "text_replace": (_C(3, 4, allowed_keywords=("count",)),),
    "join_text": (_C(1, 2, allowed_keywords=("sep",)),),
    "dt_parse": (_C(1, 1),), "dt_of": (_C(2, 2),),
    "dt_year": (_C(1, 1),), "dt_month": (_C(1, 1),), "dt_day": (_C(1, 1),),
    "dt_hour": (_C(1, 1),), "dt_minute": (_C(1, 1),), "dt_second": (_C(1, 1),),
    "dt_weekday": (_C(1, 1),), "dt_seconds_between": (_C(2, 2),),
    "dt_minutes_between": (_C(2, 2),), "dt_hours_between": (_C(2, 2),),
    "dt_days_between": (_C(2, 2),), "dt_add_days": (_C(2, 2),),
    "dt_add": (_C(1, 5, allowed_keywords=("days", "hours", "minutes", "seconds")),),
    "dt_at_time": (_C(2, 2, clock_literals=(1,)), _C(4, 4, integer_literals=(1, 2, 3))),
    "dt_time_in_window": (_C(5, 5, clock_literals=(1, 2), boolean_literals=(3, 4)),),
    "dt_le": (_C(2, 2),), "dt_lt": (_C(2, 2),), "dt_ge": (_C(2, 2),),
    "dt_gt": (_C(2, 2),), "dt_eq": (_C(2, 2),), "dt_text": (_C(2, 2),),
}
assert set(_CALL_SHAPES) == set(SAFE_FUNCTIONS)

# Complete metadata projection.  Defaults keep every audited function represented;
# user-facing primitives override the generic description below.
SAFE_FUNCTION_DOCS: dict[str, VocabEntry] = {
    name: VocabEntry(
        signature=f"{name}(…)", group="general", null_policy="function-defined",
        description_vi=f"Hàm an toàn {name}.", description_en=f"Safe function {name}.",
        example=f"{name}(…)", call_shapes=_CALL_SHAPES[name]
    ) for name in SAFE_FUNCTIONS
}
SAFE_FUNCTION_DOCS.update({
    "is_null": VocabEntry("is_null(x)", "null", "consume", "Kiểm tra ô rỗng.",
                          "Test whether a cell is null.", "is_null(col['x'])", _CALL_SHAPES["is_null"]),
    "not_null": VocabEntry("not_null(x)", "null", "consume", "Kiểm tra ô có giá trị.",
                           "Test whether a cell is non-null.", "not_null(col['x'])", _CALL_SHAPES["not_null"]),
    "text_replace": VocabEntry(
        "text_replace(value, old, new, count=-1)", "text", "propagate",
        "Thay chuỗi con trong một giá trị văn bản.",
        "Replace a substring in a text value.",
        "text_replace(col['Mã'], '-', '')", _CALL_SHAPES["text_replace"],
    ),
    "join_text": VocabEntry(
        "join_text(items, sep=', ')", "text", "propagate",
        "Nối danh sách giá trị thành một chuỗi (bỏ ô rỗng, phẳng 1 cấp).",
        "Join a list of values into one text (skips blanks, flattens one level).",
        "join_text([m['name'] for m in col['methods']], ' + ')", _CALL_SHAPES["join_text"],
    ),
    "dt_of": VocabEntry("dt_of(text_literal, fmt_literal)", "datetime", "refuse",
                        "Đọc literal thời gian với định dạng tường minh.",
                        "Parse a datetime literal with an explicit format.",
                        "dt_of('12/08/2026', 'dd/MM/yyyy')", _CALL_SHAPES["dt_of"]),
    "dt_at_time": VocabEntry(
        "dt_at_time(value, clock='HH:MM:SS')", "datetime", "propagate",
        "Đặt giờ trong ngày bằng literal HH:MM:SS; vẫn tương thích dạng số cũ.",
        "Set the time of day with an HH:MM:SS literal; legacy numeric form remains supported.",
        "dt_at_time(col['Requested time'], '10:00:00')", _CALL_SHAPES["dt_at_time"],
    ),
    "dt_time_in_window": VocabEntry(
        "dt_time_in_window(value, start, end, start_inclusive, end_inclusive)",
        "datetime", "propagate", "Kiểm tra một thời điểm thuộc khung giờ chính xác tới giây.",
        "Test whether a moment is inside a second-precise time-of-day window.",
        "dt_time_in_window(col['ts'], '22:00:01', '07:59:59', true, true)",
        _CALL_SHAPES["dt_time_in_window"],
    ),
})

# Real (hand-written) metadata for the datetime group (§Design 10 headline) + the numeric
# and text primitives — replaces the auto-filled "Hàm an toàn …" placeholders so the
# published vocabulary (FE help + prompt grounding) carries a real signature/description/
# example + accurate null policy for every user-facing function.
def _dt_part_entry(name: str, vi: str, en: str) -> VocabEntry:
    return VocabEntry(f"{name}(value)", "datetime", "propagate",
                      f"{vi} của một thời điểm; không phải thời điểm → null.",
                      f"{en} of a moment; non-moment → null.",
                      f"{name}(col['Ngày'])", _CALL_SHAPES[name])


def _dt_between_entry(name: str, unit_vi: str, unit_en: str) -> VocabEntry:
    return VocabEntry(f"{name}(a, b)", "datetime", "propagate",
                      f"Số {unit_vi} từ a đến b (b − a); thiếu một vế → null.",
                      f"{unit_en} from a to b (b − a); a missing side → null.",
                      f"{name}(col['Bắt đầu'], col['Kết thúc'])", _CALL_SHAPES[name])


def _dt_compare_entry(name: str, op_vi: str) -> VocabEntry:
    return VocabEntry(f"{name}(a, b)", "datetime", "false-on-missing",
                      f"So sánh a {op_vi} b theo thời điểm; thiếu một vế → false (hợp đồng legacy).",
                      f"Compare two moments (a {op_vi} b); a missing side → false (legacy contract).",
                      f"{name}(col['Bắt đầu'], col['Hạn'])", _CALL_SHAPES[name])


SAFE_FUNCTION_DOCS.update({
    # numeric — null-propagate (None → None)
    "num": VocabEntry("num(x)", "numeric", "zero-on-missing",
                      "Ép giá trị về số (đọc được cả chuỗi có phân tách nghìn); ô rỗng → 0.",
                      "Coerce a value to a number (thousand-separated strings too); blank → 0.",
                      "num(col['Doanh thu']) - num(col['Chi phí'])", _CALL_SHAPES["num"]),
    "abs": VocabEntry("abs(x)", "numeric", "propagate", "Giá trị tuyệt đối; null → null.",
                      "Absolute value; null → null.", "abs(col['Chênh lệch'])", _CALL_SHAPES["abs"]),
    "round": VocabEntry("round(x, ndigits=0)", "numeric", "propagate",
                        "Làm tròn tới ndigits chữ số; null → null.",
                        "Round to ndigits; null → null.", "round(col['Tỉ lệ'], 2)", _CALL_SHAPES["round"]),
    "int": VocabEntry("int(x)", "numeric", "propagate", "Ép về số nguyên; null → null.",
                      "Coerce to an integer; null → null.", "int(col['Số lượng'])", _CALL_SHAPES["int"]),
    "float": VocabEntry("float(x)", "numeric", "propagate", "Ép về số thực; null → null.",
                        "Coerce to a float; null → null.", "float(col['Giá'])", _CALL_SHAPES["float"]),
    "len": VocabEntry("len(x)", "numeric", "propagate", "Độ dài chuỗi/danh sách; null → null.",
                      "Length of a string/list; null → null.", "len(col['Mã'])", _CALL_SHAPES["len"]),
    "min": VocabEntry("min(a, b, …)", "numeric", "propagate",
                      "Giá trị nhỏ nhất; nếu có một vế null → null (không bỏ qua null).",
                      "The minimum; any null operand → null (nulls are not skipped).",
                      "min(col['a'], col['b'])", _CALL_SHAPES["min"]),
    "max": VocabEntry("max(a, b, …)", "numeric", "propagate",
                      "Giá trị lớn nhất; nếu có một vế null → null (không bỏ qua null).",
                      "The maximum; any null operand → null (nulls are not skipped).",
                      "max(col['a'], col['b'])", _CALL_SHAPES["max"]),
    "sum": VocabEntry("sum(iterable)", "numeric", "propagate",
                      "Tổng các phần tử; nếu có phần tử null → null.",
                      "Sum of the items; any null item → null.",
                      "sum([col['a'], col['b'], col['c']])", _CALL_SHAPES["sum"]),
    **ROW_VOCAB,  # whole-table primitives; text below
    "cell_text": VocabEntry("cell_text(x)", "text", "empty-on-missing",
                            "Đổi một ô sang chuỗi kiểu Excel (rỗng → \"\", 12.0 → \"12\").",
                            "Excel-faithful cell text (blank → \"\", 12.0 → \"12\").",
                            "cell_text(col['Mã']) & cell_text(col['Kỳ'])", _CALL_SHAPES["cell_text"]),
    "first_text": VocabEntry("first_text(x)", "text", "empty-on-missing",
                             "Chữ đầu tiên không rỗng của ô có thể là danh sách (rỗng → \"\").",
                             "First non-blank text of a maybe-list cell (blank → \"\").",
                             "first_text(map_value('trace_id', col, ''))", _CALL_SHAPES["first_text"]),
    "regex_extract": VocabEntry("regex_extract(text, pattern, group=0)", "text", "empty-on-missing",
                                "Trích khớp đầu của biểu thức chính quy (hoặc nhóm bắt); không khớp → \"\".",
                                "First regex match in the text (or a capture group); no match → \"\".",
                                "regex_extract(col['Diễn giải'], '58[0-9]{21}')", _CALL_SHAPES["regex_extract"]),
    "map_value": VocabEntry("map_value(x, {'a': 'b', …}, default)", "text", "default-on-missing",
                            "Tra bảng: đổi giá trị theo bảng ánh xạ; không có → mặc định.",
                            "Lookup table: map a value; missing → default.",
                            "map_value(col['Ca gốc'], {'Ca 1': 'BO_0815'}, None)", (_C(2, 3),)),
    "regex_match": VocabEntry("regex_match(text, pattern)", "text", "false-on-missing",
                              "Đúng nếu biểu thức chính quy khớp bất kỳ đâu trong văn bản.",
                              "True if the regex matches anywhere in the text.",
                              "regex_match(col['Diễn giải'], '^58[0-9]{21}$')", _CALL_SHAPES["regex_match"]),
    "clock_span_hours": VocabEntry("clock_span_hours(text)", "numeric", "null-on-missing",
                                   "Số giờ của một khung giờ \"bắt đầu-kết thúc\" (15h-19h30 → 4.5); "
                                   "không đọc được hoặc giờ kết thúc ≤ giờ bắt đầu → null.",
                                   "Hours in a \"start-end\" clock range (15h-19h30 → 4.5); unreadable "
                                   "or end ≤ start → null.",
                                   "clock_span_hours(col['Khung giờ'])", _CALL_SHAPES["clock_span_hours"]),
    "pick_stable": VocabEntry("pick_stable(items, seed)", "text", "null-on-missing",
                              "Chọn ổn định 1 phần tử theo băm sha256 của seed; danh sách rỗng → null.",
                              "Stable pick of one item by sha256 of the seed; empty list → null.",
                              "pick_stable([r['username'] for r in col['monitors']], col['key'])", _CALL_SHAPES["pick_stable"]),
    # datetime — extractors, spans, shifts, comparisons, parse/format
    "dt_parse": VocabEntry("dt_parse(value)", "datetime", "propagate",
                           "Đọc một thời điểm đã là ngày thật; chuỗi chưa parse → null (không đoán định dạng).",
                           "Read an already-real moment; an unparsed string → null (no format guessing).",
                           "dt_parse(col['Thời gian'])", _CALL_SHAPES["dt_parse"]),
    "dt_year": _dt_part_entry("dt_year", "Năm", "Year"),
    "dt_month": _dt_part_entry("dt_month", "Tháng", "Month"),
    "dt_day": _dt_part_entry("dt_day", "Ngày", "Day"),
    "dt_hour": _dt_part_entry("dt_hour", "Giờ", "Hour"),
    "dt_minute": _dt_part_entry("dt_minute", "Phút", "Minute"),
    "dt_second": _dt_part_entry("dt_second", "Giây", "Second"),
    "dt_weekday": VocabEntry("dt_weekday(value)", "datetime", "propagate",
                             "Thứ trong tuần theo ISO (Thứ 2 = 1 … Chủ nhật = 7); không phải thời điểm → null.",
                             "ISO weekday (Mon = 1 … Sun = 7); non-moment → null.",
                             "dt_weekday(col['Ngày'])", _CALL_SHAPES["dt_weekday"]),
    "dt_seconds_between": _dt_between_entry("dt_seconds_between", "giây", "Seconds"),
    "dt_minutes_between": _dt_between_entry("dt_minutes_between", "phút", "Minutes"),
    "dt_hours_between": _dt_between_entry("dt_hours_between", "giờ", "Hours"),
    "dt_days_between": _dt_between_entry("dt_days_between", "ngày", "Days"),
    "dt_add_days": VocabEntry("dt_add_days(value, days)", "datetime", "propagate",
                              "Dời một thời điểm đi số ngày (âm hoặc dương); null → null.",
                              "Shift a moment by a number of days (may be negative); null → null.",
                              "dt_add_days(col['Ngày'], 1)", _CALL_SHAPES["dt_add_days"]),
    "dt_add": VocabEntry("dt_add(value, days=0, hours=0, minutes=0, seconds=0)", "datetime", "propagate",
                         "Dời một thời điểm theo ngày/giờ/phút/giây; null → null.",
                         "Shift a moment by days/hours/minutes/seconds; null → null.",
                         "dt_add(col['Mốc'], hours=2)", _CALL_SHAPES["dt_add"]),
    "dt_text": VocabEntry("dt_text(value, fmt)", "datetime", "empty-on-missing",
                          "Định dạng một thời điểm ra chuỗi (dd/MM/yyyy HH:mm); không phải thời điểm → \"\".",
                          "Format a moment to text (dd/MM/yyyy HH:mm); non-moment → \"\".",
                          "dt_text(col['Ngày'], 'dd/MM/yyyy')", _CALL_SHAPES["dt_text"]),
    "dt_le": _dt_compare_entry("dt_le", "≤"),
    "dt_lt": _dt_compare_entry("dt_lt", "<"),
    "dt_ge": _dt_compare_entry("dt_ge", "≥"),
    "dt_gt": _dt_compare_entry("dt_gt", ">"),
    "dt_eq": _dt_compare_entry("dt_eq", "="),
})

EXPRESSION_LANGUAGE_ARTIFACT = language_artifact(
    SAFE_FUNCTION_DOCS,
    operators={"arithmetic_ordering": "propagate", "equality": "explicit-null-contract",
               "ternary_boolean": "short-circuit"},
    limits={"expression_length": MAX_EXPRESSION_LENGTH,
            "string_length": simpleeval.MAX_STRING_LENGTH,
            "comprehension_length": simpleeval.MAX_COMPREHENSION_LENGTH},
)

#: JSON-literal aliases. Skill specs are authored as JSON and predicates are
#: written by an LLM / human against that JSON, so they use the JSON spelling of
#: the constants (``null``/``true``/``false``) — e.g. ``expr: txn_id == null``
#: in the An Khoa fixture. These are *constants*, not names the caller can
#: shadow with a dangerous value: they are merged UNDER the per-call context so
#: a caller-supplied ``null`` (should one ever exist) wins, but they are never
#: callable and never expose attributes. This keeps the engine a strict superset
#: of the old ``_eval_guard`` (which injected the same three) while every other
#: hardening still applies.
_JSON_LITERALS: dict[str, Any] = {"null": None, "true": True, "false": False}
#: Run-scoped name (R-2): the run's calendar date (naive midnight) from its frozen clock.
RUN_DATE = "run_date"


class ExprEngine:
    """Reusable, configured evaluator.

    Holds the immutable whitelist (functions + allowed attributes). Names (the
    evaluation context) are supplied per call, so a single engine instance is
    safe to share across tenants/requests — no per-call state leaks between
    evaluations.
    """

    def __init__(
        self,
        *,
        extra_functions: Mapping[str, Callable[..., Any]] | None = None,
    ) -> None:
        self._functions: dict[str, Callable[..., Any]] = dict(SAFE_FUNCTIONS)
        if extra_functions:
            for name, fn in extra_functions.items():
                if name.startswith("_"):
                    raise ValueError(f"refusing underscore-prefixed function: {name!r}")
                if not callable(fn):
                    raise ValueError(f"extra function {name!r} is not callable")
                self._functions[name] = fn
        self._run_names: dict[str, Any] = {}

    def with_names(self, names: Mapping[str, Any]) -> "ExprEngine":
        """A copy binding run-scoped constants (e.g. :data:`RUN_DATE`) ABOVE every per-call
        context: a row column of the same name cannot shadow them (reach it via ``col[…]``)."""
        bound = copy.copy(self)
        bound._run_names = {**self._run_names, **names}
        return bound

    def _build(self, context: Mapping[str, Any] | None) -> EvalWithCompoundTypes:
        # JSON-literal aliases sit UNDER the caller context (an explicit context value of
        # the same name wins); run-scoped names (:meth:`with_names`) sit ABOVE it.
        names = {**_JSON_LITERALS, **(context or {}), **self._run_names}
        # Restrict attribute access to the audited safe set (str/list/dict/number
        # methods). simpleeval still blocks `_`/dunder access on top of this.
        # `operators` is a per-instance copy with a length-guarded `%` (Mod).
        return _NullAwareEvaluator(
            operators=dict(_SAFE_OPERATORS), functions=dict(self._functions),
            names=names, allowed_attrs=dict(BASIC_ALLOWED_ATTRS),
        )

    def evaluate(self, expr: str, context: Mapping[str, Any] | None = None) -> Any:
        """Evaluate ``expr`` against ``context`` and return the Python value.

        Raises an :class:`ExprError` subclass on any failure — never the raw
        simpleeval exceptions, and never a bare ``eval`` traceback.
        """
        if not isinstance(expr, str):
            raise ExprSyntaxError(f"expression must be str, got {type(expr).__name__}")
        if len(expr) > MAX_EXPRESSION_LENGTH:
            raise ExprLimitError(
                f"expression length {len(expr)} exceeds {MAX_EXPRESSION_LENGTH}"
            )
        ev = self._build(context)
        try:
            # simpleeval signals "assignment ignored" / "multiple expressions"
            # via UserWarning (AssignmentAttempted / MultipleExpressions) rather
            # than raising. check_expr() already rejects both at save time
            # (ast mode="eval"); promote them to errors here too so a runtime
            # eval is never a silent no-op and never warns into shared logs.
            with warnings.catch_warnings():
                warnings.simplefilter("error", AssignmentAttempted)
                warnings.simplefilter("error", MultipleExpressions)
                return ev.eval(expr)
        except (AssignmentAttempted, MultipleExpressions) as exc:
            raise ExprSyntaxError(str(exc)) from exc
        except FeatureNotAvailable as exc:
            raise ExprSecurityError(str(exc)) from exc
        except NameNotDefined as exc:
            # Unknown name/function — treat as a security/whitelist failure so a
            # typo can't silently fall through to anything dangerous.
            raise ExprSecurityError(str(exc)) from exc
        except (simpleeval.IterableTooLong, simpleeval.NumberTooHigh) as exc:
            raise ExprLimitError(limit_message(exc)) from exc
        except SyntaxError as exc:
            raise ExprSyntaxError(str(exc)) from exc
        except InvalidExpression as exc:
            # Base simpleeval error not matched above (e.g. operator not allowed).
            raise ExprSecurityError(str(exc)) from exc
        except ExprError:
            raise
        except RecursionError as exc:
            raise ExprLimitError("expression nesting too deep") from exc
        except (ValueError, TypeError, KeyError, IndexError, ZeroDivisionError, OverflowError) as exc:
            # Genuine evaluation errors (bad cast, missing key, /0). These are the
            # author's logic errors, not sandbox escapes — surface as syntax-ish.
            raise ExprSyntaxError(f"{type(exc).__name__}: {exc}") from exc

    def evaluate_bool(self, expr: str, context: Mapping[str, Any] | None = None) -> bool:
        """Evaluate a predicate, rejecting Excel concat used as truthiness."""
        check_bool_expr(expr)
        return bool(self.evaluate(expr, context))


#: AST node types that are never permitted, even at validation time (no names
#: are bound yet, so we can't fully eval — but we can reject the obvious escapes).
_FORBIDDEN_NODES = (
    ast.Import,
    ast.ImportFrom,
    ast.Lambda,
    ast.FunctionDef,
    ast.AsyncFunctionDef,
    ast.ClassDef,
    ast.Await,
    ast.Yield,
    ast.YieldFrom,
    ast.Global,
    ast.Nonlocal,
    getattr(ast, "NamedExpr", ast.AST),  # walrus
)


def check_expr(expr: str, *, strict_vocabulary: bool = False) -> None:
    """Validate an expression *without* a context (parse + static safety).

    Used by the spec validator to reject malformed or obviously-unsafe
    expressions at author/save time, before any names are known. Raises an
    :class:`ExprError` subclass; returns ``None`` if the expression is
    structurally acceptable. A clean ``check_expr`` is necessary but not
    sufficient — the runtime sandbox in :meth:`ExprEngine.evaluate` is still the
    authority when the expression actually runs.
    """
    if not isinstance(expr, str):
        raise ExprSyntaxError(f"expression must be str, got {type(expr).__name__}")
    if len(expr) > MAX_EXPRESSION_LENGTH:
        raise ExprLimitError(f"expression length {len(expr)} exceeds {MAX_EXPRESSION_LENGTH}")
    try:
        tree = ast.parse(expr, mode="eval")
    except SyntaxError as exc:
        raise ExprSyntaxError(str(exc)) from exc
    for node in ast.walk(tree):
        if isinstance(node, _FORBIDDEN_NODES):
            raise ExprSecurityError(f"construct not allowed: {type(node).__name__}")
        if isinstance(node, ast.Attribute) and (
            node.attr.startswith("_") or node.attr.startswith("func_")
        ):
            raise ExprSecurityError(f"private/dunder attribute not allowed: {node.attr!r}")
        # No legitimate expression references an underscore-prefixed name; this
        # catches `__import__`, `__builtins__`, etc. at validation time (when no
        # names are bound, the runtime whitelist can't yet reject them).
        if isinstance(node, ast.Name) and (
            node.id.startswith("_") or node.id.startswith("func_")
        ):
            raise ExprSecurityError(f"private/dunder name not allowed: {node.id!r}")
    try:
        analyze_expression(
            expr, function_names=SAFE_FUNCTIONS,
            strict_vocabulary=strict_vocabulary,
        )
    except ExpressionAnalysisError as exc:
        diag = exc.diagnostic
        if diag.code == "ERR_EXPR_SYNTAX":
            raise ExprSyntaxError(diag.message) from exc
        raise ExprSecurityError(diag.message) from exc
    if strict_vocabulary:
        # Generic harness check against the executable vocabulary contract (not Python
        # reflection, which rejects valid builtins such as min/max/int on CPython).
        for node in ast.walk(tree):
            if not isinstance(node, ast.Call) or not isinstance(node.func, ast.Name):
                continue
            entry = SAFE_FUNCTION_DOCS.get(node.func.id)
            if entry is None:
                continue
            keyword_names = {kw.arg for kw in node.keywords if kw.arg is not None}
            shapes = [shape for shape in entry.call_shapes
                      if len(node.args) >= shape.min_args
                      and (shape.max_args is None or len(node.args) <= shape.max_args)
                      and keyword_names <= set(shape.allowed_keywords)]
            if not shapes:
                raise ExprSyntaxError(
                    f"Invalid call to {node.func.id}. Use {entry.signature}."
                )
            literal_errors: list[str] = []
            for shape in shapes:
                current: list[str] = []
                for position in shape.clock_literals:
                    value = node.args[position] if position < len(node.args) else None
                    if not isinstance(value, ast.Constant) or not isinstance(value.value, str):
                        current.append(f"argument {position + 1} must be an HH:MM:SS literal")
                        continue
                    try:
                        _datetime.datetime.strptime(value.value, "%H:%M:%S")
                    except ValueError:
                        current.append(
                            f"argument {position + 1} is {value.value!r}; expected HH:MM:SS"
                        )
                for position in shape.boolean_literals:
                    flag = node.args[position] if position < len(node.args) else None
                    if not isinstance(flag, ast.Name) or flag.id not in {"true", "false"}:
                        current.append(
                            f"argument {position + 1} must be literal true or false "
                            "(do not use a placeholder name)"
                        )
                for position in shape.integer_literals:
                    value = node.args[position] if position < len(node.args) else None
                    if (not isinstance(value, ast.Constant) or isinstance(value.value, bool)
                            or not isinstance(value.value, int)):
                        current.append(f"argument {position + 1} must be an integer literal")
                if not current:
                    break
                literal_errors = current
            else:
                raise ExprSyntaxError(
                    f"Invalid call to {node.func.id}: {'; '.join(literal_errors)}. "
                    f"Use {entry.signature}."
                )


def check_bool_expr(expr: str, *, strict_vocabulary: bool = False) -> None:
    """Validate an expression that will be consumed as a boolean predicate."""
    check_expr(expr, strict_vocabulary=strict_vocabulary)
    if has_ambiguous_concat_truthiness(expr):
        raise ExprSyntaxError("operator '&' is Excel text concatenation, not boolean AND; "
                              "use 'and' or compare the concatenated value explicitly")


#: Process-wide default engine. Stateless w.r.t. context, so sharing is safe.
_DEFAULT_ENGINE = ExprEngine()


def evaluate(expr: str, context: Mapping[str, Any] | None = None) -> Any:
    """Module-level convenience around the default :class:`ExprEngine`."""
    return _DEFAULT_ENGINE.evaluate(expr, context)


def evaluate_bool(expr: str, context: Mapping[str, Any] | None = None) -> bool:
    """Module-level convenience for boolean guards."""
    return _DEFAULT_ENGINE.evaluate_bool(expr, context)


__all__ = [
    "ExprEngine", "RUN_DATE",
    "ExprError",
    "ExprSyntaxError",
    "ExprSecurityError",
    "ExprLimitError",
    "SAFE_FUNCTIONS",
    "SAFE_FUNCTION_DOCS",
    "EXPRESSION_LANGUAGE_ARTIFACT",
    "MAX_EXPRESSION_LENGTH",
    "check_expr",
    "check_bool_expr",
    "evaluate",
    "evaluate_bool",
]
