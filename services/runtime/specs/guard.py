"""The ONE shared step-guard evaluator (board P1-11).

Before this, two engines evaluated the SAME ``step.guard`` differently:

* ``workflow.py`` (Temporal, prod) split on the FIRST matching operator and
  evaluated a single binary comparison — so a COMPOUND guard like
  ``"a > 0 and b < 5"`` split on ``>`` and silently produced the wrong answer
  (no boolean composition at all).
* ``executor.py`` (dev) token-rewrote refs then ``eval()``-ed the whole
  expression, supporting compound booleans.

A guard that controls approval AUTO-SKIP could therefore decide OPPOSITELY on
prod vs the pre-activation trial — a real correctness/HITL hazard. This module is
the single evaluator both engines now call, so the verdict is identical.

Design: resolve every dotted-path / known-var token to its value via ``_lookup``
(the executor's proven pre-pass — guards reference nested dict paths such as
``approve_publish.approved`` which ``simpleeval`` would otherwise treat as
attribute access), then evaluate the rewritten, literal-only expression with the
audited ``expr_engine`` (``simpleeval``) which handles compound boolean logic
safely. Pure (no I/O, registry-free) → import-safe inside the Temporal sandbox.

Fail-safe: an empty guard or an evaluation error returns the caller's ``default``
(``workflow`` passes ``False``; the dev ``executor`` passes ``True`` == "no guard
means run"). A malformed guard is additionally rejected up-front at activate-time
(``dag_validator`` → ``ERR_GUARD_INVALID``) so the runtime fail-safe is a backstop,
never the primary defence.
"""
from __future__ import annotations

import logging
import re
from typing import Any

from ..refs import FRAME_ENVELOPE_KIND as _FRAME_ENVELOPE_KIND
from ..refs import PROJECT_SEGMENT as _PROJECT_SEGMENT
from ..refs import TABLE_REF_KIND
from ..refs import table_cell as _table_cell
from ..refs import walk_path as _walk_path
from ..refs import lists_indexable as _lists_indexable

logger = logging.getLogger("agentos.runtime.guard")

# Bind the expr evaluator at MODULE LOAD (not lazily at call time). ``guard`` is
# imported by ``workflow.py`` under ``workflow.unsafe.imports_passed_through()``, so
# this import runs during initial workflow load — the ONLY sandbox-safe time to import
# ``expr_engine`` (a runtime ``from .expr_engine import ...`` inside a workflow is
# blocked: "Cannot access os.path from inside a workflow"). ``eval_guard_tristate``
# then calls the already-bound name, so a CONTROL-barrier guard verdict is computed
# without any runtime import in the Temporal sandbox. Guarded so a genuinely missing
# expr_engine never crashes ``guard`` import (fail-safe, mirrors ``eval_guard``).
try:
    from .expr_engine import ExprError as _ExprError
    from .expr_engine import evaluate_bool as _evaluate_bool
except Exception:  # noqa: BLE001 - expr_engine import must never crash guard import
    _ExprError = None  # type: ignore[assignment,misc]
    _evaluate_bool = None  # type: ignore[assignment]

# Guard evaluation errors are a metric, not only a log line (R-1). Bound at module load
# for the same sandbox reason as above; a missing client never breaks guard import.
try:
    from prometheus_client import Counter as _Counter

    _GUARD_ERRORS = _Counter("agentos_step_guard_errors_total",
                             "Step guards that could not be evaluated", ["kind"])
except Exception:  # noqa: BLE001 - metrics must never crash guard import
    _GUARD_ERRORS = None

# A ``||`` fallback RUN: ``a || b`` (optionally ``a || b || c``), each operand a
# dotted name. ``||`` is the legacy ``_lookup`` "first non-None" operator (NOT Python
# syntax), so it must be collapsed to a single resolved value BEFORE expr_engine ever
# sees the expression — otherwise ``None || 7`` is a SyntaxError. Used by
# ``neutralize_fallbacks`` (the activate-time static check) too.
_FALLBACK_RE = re.compile(
    r"[A-Za-z_][\w.]*(?:\s*\|\|\s*[A-Za-z_][\w.]*)+"
)

# A dotted name with a list-index segment (``a.issues.0.key``): resolved WHOLE by
# ``_lookup`` at run time (``refs.walk_path``) but not Python syntax (``.0``), so the
# static activate-time check sees one placeholder name instead (same as ``||``).
_INDEXED_RE = re.compile(r"[A-Za-z_]\w*(?:\.\w+)*\.\d+(?:\.\w+)*")

# ONE combined token pass (left-to-right, non-overlapping, NOT re-scanning its own
# output): a STRING LITERAL first (kept verbatim — a name token inside a quoted string
# must NOT be resolved, e.g. the ``'active'`` rhs of ``status == 'active'``), then a
# ``||`` fallback run, then a single (dotted) name matched WHOLE (``a``, ``a.b.c`` — so
# a nested path like ``approve_publish.approved`` resolves as ONE ``_lookup``, not three
# fragments). Ordering matters: the string and fallback alternatives are tried before
# the bare-name one. Numeric literals (leading digit) match none of these → left intact.
_STRING_RE = r"'(?:\\.|[^'\\])*'|\"(?:\\.|[^\"\\])*\""
_TOKEN_RE = re.compile(
    rf"(?P<string>{_STRING_RE})"
    rf"|(?P<fallback>[A-Za-z_][\w.]*(?:\s*\|\|\s*[A-Za-z_][\w.]*)+)"
    rf"|(?P<name>[A-Za-z_][\w.]*)"
)

# Boolean/null literals + simpleeval boolean keywords that must NOT be resolved as
# names (they are evaluated by expr_engine itself).
_KEEP = frozenset({
    "true", "false", "null", "True", "False", "None",
    "and", "or", "not", "in", "is",
})


#: ``workflow.patched`` id of the table-aware guard values (#1866, :func:`_guard_value`).
GUARD_TABLE_PATCH = "guard-table-values-v1"


def _lookup(path: str, vars_: dict, *, table_aware: bool = False) -> Any:
    """Look up a dotted path in ``vars_``. Supports ``a || b`` fallback (try ``a``
    first, then ``b``) — byte-identical to the legacy ``workflow._lookup`` so the
    shared evaluator resolves names exactly as both engines did.

    ``table_aware`` (#1866): a step table that crossed the activity boundary SPILLED
    (a ``TableRef`` handle, rows in the object store) answers ``table.0`` — "has a first
    row" — from its row count, and refuses (raise ⇒ unevaluable, fail-loud) a path INTO
    a row it does not carry. Before, ``table.0`` on a handle read ``handle["0"]`` = None:
    a guard on a large table was silently FALSE and the step skipped. A cell the workflow
    body read before this step (``refs.table_cell``, #1886) is known, so it answers."""
    if " || " in path:
        for alt in path.split(" || "):
            result = _lookup(alt.strip(), vars_, table_aware=table_aware)
            if result is not None:
                return result
        return None
    parts = path.split(".")
    index_lists = _lists_indexable(vars_)
    if not table_aware:
        return _walk_path(vars_, parts, index_lists=index_lists)
    cur: Any = vars_
    for n, part in enumerate(parts):
        found, cell = _table_cell(vars_, cur, parts[n:])
        if found:
            return cell
        if _is_table_ref(cur) and index_lists and (part.isdigit() or part == _PROJECT_SEGMENT):
            if part.isdigit() and n == len(parts) - 1:
                return True if int(part) < int(cur.get("rows") or 0) else None
            raise ValueError(f"guard path {path!r} reads into a spilled table (TableRef) — "
                             "only its row count is known to a guard; test 'table.0'")
        if part == _PROJECT_SEGMENT:
            return _walk_path(cur, parts[n:], index_lists=index_lists)
        cur = _walk_path(cur, [part], index_lists=index_lists)
        if cur is None:
            return None
    return cur


def _is_table_ref(value: Any) -> bool:
    return isinstance(value, dict) and value.get("__kind__") == TABLE_REF_KIND


def _guard_value(value: Any) -> Any:
    """A resolved value as a LITERAL ``expr_engine`` can read back (#1866).

    ``repr`` of a step value is not always a literal: a table row that crossed the
    activity boundary carries ``nan`` for a missing cell (JSON keeps NaN), a live frame /
    timestamp reprs as a call. Each made the WHOLE guard unevaluable (GUARD_UNEVALUABLE
    on real log data). Here: NaN/inf ⇒ None (a missing cell), a frame envelope / frame ⇒
    its rows, a spilled TableRef ⇒ its row count (truthy iff it has rows), any other
    non-literal ⇒ its text. Plain scalars, lists and dicts keep their value."""
    if value is None or isinstance(value, (bool, int, str)):
        return value
    if isinstance(value, float):
        return None if value != value or value in (float("inf"), float("-inf")) else value
    if isinstance(value, dict):
        if value.get("__kind__") == TABLE_REF_KIND:
            return int(value.get("rows") or 0)
        if value.get("__kind__") == _FRAME_ENVELOPE_KIND:
            return [_guard_value(r) for r in value.get("records") or []]
        return {k if isinstance(k, (str, int)) else str(k): _guard_value(v)
                for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [_guard_value(v) for v in value]
    if hasattr(value, "iloc") and hasattr(value, "columns") and hasattr(value, "to_dict"):
        return [_guard_value(r) for r in value.to_dict(orient="records")]
    return str(value)


def _rewrite(expr: str, vars_: dict, *, table_aware: bool = False) -> str:
    """Substitute every (dotted) name token with the ``repr`` of its ``_lookup`` value,
    leaving operators, numeric literals, STRING LITERALS and boolean/null keywords
    intact — so the result is a literal-only expression ``expr_engine`` evaluates
    without a names context. A name that resolves to nothing becomes ``None`` (the
    legacy verdict for a missing lhs was falsy).

    ONE simultaneous pass (``re.sub`` never re-scans its own replacements). Ordering
    inside ``_TOKEN_RE``: a quoted string literal is kept verbatim (so a name inside
    a string — e.g. the ``'active'`` rhs of ``status == 'active'`` — is NOT resolved);
    a ``a || b`` fallback run is collapsed to a single ``_lookup`` ("first non-None")
    so the ``||`` operator (not Python syntax) never reaches ``expr_engine``; a bare
    dotted name is resolved (unless it is a boolean/null/keyword in ``_KEEP``)."""
    def _repl(m: "re.Match[str]") -> str:
        if m.lastgroup == "string":
            return m.group(0)  # keep literal verbatim — do NOT resolve names inside it
        if m.lastgroup == "fallback":
            # Canonical ``" || "`` spacing so ``_lookup``'s split matches every operand.
            run = " || ".join(part.strip() for part in m.group(0).split("||"))
            return _literal(_lookup(run, vars_, table_aware=table_aware))
        tok = m.group(0)  # bare (dotted) name
        if tok in _KEEP:
            return tok
        return _literal(_lookup(tok, vars_, table_aware=table_aware))

    def _literal(value: Any) -> str:
        return repr(_guard_value(value) if table_aware else value)

    return _TOKEN_RE.sub(_repl, expr)


def neutralize_fallbacks(expr: str) -> str:
    """Rewrite ``a || b`` fallback runs to a single placeholder name so an expression
    that uses the legacy ``||`` operator still PARSES as Python for static validation
    (``expr_engine.check_expr`` at activate-time). ``||`` is not Python syntax, so a
    valid ``${a || b}``-style guard would otherwise be FALSE-rejected as a syntax
    error. The placeholder preserves the surrounding boolean structure (operators,
    comparisons) so genuine malformations are still caught. The placeholder must be a
    plain (non-underscore) identifier — ``check_expr`` rejects ``_``-prefixed names.
    An index path (``a.issues.0.key``) is neutralised the same way."""
    return _INDEXED_RE.sub("indexedvalue", _FALLBACK_RE.sub("fallbackvalue", expr))


def eval_guard(expr: str | None, vars_: dict, *, default: bool) -> bool:
    """Evaluate a step guard against ``vars_``. The single evaluator both engines use.

    Empty/``None`` guard → ``default`` (the caller's "no guard" verdict). Otherwise
    resolve names then evaluate the (compound-capable) boolean via ``expr_engine``;
    on ANY evaluation error return ``default`` and log a structured warning (parity
    with both engines' prior except→fallback).

    Uses the MODULE-SCOPE ``expr_engine`` binding (imported once at the top, exactly
    like :func:`eval_guard_tristate`). It used to import lazily here, which the
    Temporal workflow sandbox blocks: inside a workflow every guard then logged
    "expr_engine unavailable" and returned ``default=False``, so a guarded step was
    SILENTLY skipped (Golden 2 saw a leave request report "balance insufficient"
    while the balance was 7 of 1 day). A lazy import in sandboxed code is not an
    optimisation, it is a trapdoor."""
    if not expr or not str(expr).strip():
        return default
    if _evaluate_bool is None:  # expr_engine genuinely unavailable
        logger.warning("guard: expr_engine unavailable; expr %r → default %s", expr, default)
        return default
    try:
        rewritten = _rewrite(str(expr), vars_)
        return bool(_evaluate_bool(rewritten))
    except _ExprError as exc:
        logger.warning("guard: invalid/unsafe expr %r → default %s (%s)", expr, default, exc)
        _count_error("invalid")
        return default
    except Exception as exc:  # noqa: BLE001 - any resolution/eval error fails safe
        logger.warning("guard: eval error for %r → default %s (%s)", expr, default, exc)
        _count_error("eval_error")
        return default


#: ``workflow.patched`` id of the P1-11 shared compound-correct evaluator. Spelled
#: here because :func:`select_guard` is now the one place that reads it.
SHARED_GUARD_PATCH = "shared-guard-evaluator-v1"
#: ``workflow.patched`` id of the fail-loud verdict added by :func:`eval_guard_strict`.
GUARD_STRICT_PATCH = "guard-unevaluable-fails-loud-v1"


def select_guard(patched: Any, *, shared: Any, legacy: Any, raise_with: Any) -> Any:
    """Pick the ``(expr, vars_) -> bool`` guard evaluator for ONE run.

    Why this lives here and not in ``workflow.py``: turning an unevaluable guard
    from "skip the step" into "fail the run" CHANGES THE COMMAND STREAM, so it
    needs a ``workflow.patched`` gate like every other such change in the engine
    (``shared-guard-evaluator-v1``, ``fail-loud-missing-ref-v1``,
    ``barrier-guard-failclosed-v1``, ``run-degraded-on-declared-skip-v1``).
    Without the gate, a run that was in flight across the deploy replays a step it
    had SKIPPED and now raises instead — a non-deterministic replay, i.e. the
    hazard the gate exists to prevent. ``workflow.py`` sits exactly on its size
    ratchet (rules.md §6.2), so the decision is expressed here and called in one
    line there — the same shape ``specs/run_terminal.py`` uses for F-2.

    ``patched`` is injected (``workflow.patched``) so this module keeps importing
    nothing from Temporal; ``raise_with`` is the caller's exception factory.
    Order matters: the newest gate is asked FIRST, so a replay that lacks it falls
    back to the verdict its own history recorded.
    """
    table_aware = patched(GUARD_TABLE_PATCH)
    if patched(GUARD_STRICT_PATCH):
        def _strict(expr: str | None, vars_: dict) -> bool:
            return eval_guard_strict(expr, vars_, raise_with=raise_with,
                                     table_aware=table_aware)
        return _strict
    return shared if patched(SHARED_GUARD_PATCH) else legacy


def eval_guard_strict(expr: str | None, vars_: dict, *, raise_with: Any,
                      table_aware: bool = True) -> bool:
    """Evaluate a guard for an EFFECTFUL step: unevaluable ⇒ raise, never "skip".

    Reached only for a run started after :data:`GUARD_STRICT_PATCH` (see
    :func:`select_guard`); an in-flight run keeps the lenient verdict on replay.

    ``eval_guard(default=False)`` is the right answer for an optional branch, but
    the WRONG one for the step that does the work: "I could not tell" became "do
    not file the ticket", and the run reported a business reason that was not
    true. Control barriers already refuse to guess (``eval_guard_tristate`` →
    ``None`` = enforce); this gives the same honesty to the generic branch.

    ``raise_with`` is the exception factory the caller needs (the engine passes
    Temporal's ``ApplicationError``, so the run fails TERMINALLY instead of
    retrying the workflow task forever) — this module stays free of any Temporal
    import.
    """
    verdict = eval_guard_tristate(expr, vars_, table_aware=table_aware)
    if verdict is None:
        raise raise_with(
            f"GUARD_UNEVALUABLE: {expr!r} could not be evaluated — refusing to "
            "skip the step silently",
            type="GuardUnevaluable", non_retryable=True)
    return verdict


def eval_guard_tristate(expr: str | None, vars_: dict, *,
                        table_aware: bool = True) -> bool | None:
    """Evaluate a guard to a THREE-way verdict for CONTROL barriers (governance_gate
    / approval), TD-0159:

      * ``True``  — guard cleanly evaluates truthy;
      * ``False`` — guard cleanly evaluates falsy (a legitimately-disabled control
        still skips — e.g. ``total_flagged > 0`` on a clean run);
      * ``None``  — guard is UNEVALUABLE (empty / invalid / eval error). A control
        barrier treats ``None`` as fail-CLOSED (enforce the gate / require a human),
        never as "skip", so a broken guard cannot silently disable the control.

    Returns a VALUE, never raises — so it is safe to call inside the Temporal
    workflow sandbox (an exception crossing that boundary can fail the workflow task
    because the sandbox may re-import the exception class under a different identity).
    Name resolution is identical to :func:`eval_guard` (same ``_rewrite`` pre-pass),
    so the two agree on every cleanly-evaluable guard. ``table_aware`` (default on; the
    Temporal body asks :data:`GUARD_TABLE_PATCH` so a replay keeps its verdict) reads a
    table value as data, not as its ``repr`` (:func:`_guard_value`, #1866)."""
    return guard_verdict(expr, vars_, table_aware=table_aware)[0]


def guard_verdict(expr: str | None, vars_: dict, *,
                  table_aware: bool = True) -> tuple[bool | None, str | None]:
    """``(verdict, error)`` — :func:`eval_guard_tristate` plus WHY it is ``None``.

    ``error`` is a short sentence when a NON-empty guard could not be evaluated
    (spec ams-w1-auto-access-monitor R-1: a guard error must reach the run's reasons,
    never be a silent skip); ``None`` for a clean verdict or an empty guard. Every
    error is counted (``agentos_step_guard_errors_total{kind}``) and logged."""
    if not expr or not str(expr).strip():
        return None, None
    if _evaluate_bool is None:  # expr_engine genuinely unavailable (should not happen)
        logger.warning("guard(tristate): expr_engine unavailable; %r → None", expr)
        _count_error("unavailable")
        return None, "bộ đánh giá điều kiện không sẵn sàng"
    try:
        return bool(_evaluate_bool(_rewrite(str(expr), vars_, table_aware=table_aware))), None
    except _ExprError as exc:
        logger.warning("guard(tristate): invalid/unsafe expr %r → None (fail-closed) (%s)", expr, exc)
        _count_error("invalid")
        return None, _error_text(exc)
    except Exception as exc:  # noqa: BLE001 - any resolution/eval error → unevaluable
        logger.warning("guard(tristate): eval error for %r → None (fail-closed) (%s)", expr, exc)
        _count_error("eval_error")
        return None, _error_text(exc)


#: Ceiling on a guard error sentence (it lands in ``runs.error`` via the skip reasons).
MAX_GUARD_ERROR_CHARS = 200


def _error_text(exc: BaseException) -> str:
    return (str(exc) or type(exc).__name__)[:MAX_GUARD_ERROR_CHARS]


def _count_error(kind: str) -> None:
    if _GUARD_ERRORS is not None:
        _GUARD_ERRORS.labels(kind=kind).inc()


#: ``workflow.patched`` id of R-1 (ams-w1): a guard skip records ``guard_error``.
GUARD_ERROR_PATCH = "guard-error-skip-reason-v1"
#: The skip-record key carrying the guard's evaluation error (read by ``run_terminal``).
GUARD_ERROR_KEY = "guard_error"


def skip_record(expr: Any, vars_: dict, patched: Any) -> dict[str, Any]:
    """The blackboard entry of a guard-skipped step: ``{"skipped", "guard"}`` and, on a
    run started after :data:`GUARD_ERROR_PATCH`, ``guard_error`` when the guard did not
    evaluate (so "skipped because the condition was false" and "skipped because the
    condition broke" are no longer the same record). ``patched`` is injected
    (``workflow.patched``); asked only on the skip path, deterministic."""
    rec: dict[str, Any] = {"skipped": True, "guard": expr}
    if patched(GUARD_ERROR_PATCH):
        error = guard_verdict(expr, vars_)[1]
        if error:
            rec[GUARD_ERROR_KEY] = error
    return rec


#: ``workflow.patched`` id of TD-0159: an UNEVALUABLE barrier guard enforces.
BARRIER_FAILCLOSED_PATCH = "barrier-guard-failclosed-v1"
#: ``workflow.patched`` id of TD-1216: an ``approval`` with NO guard needs a human.
APPROVAL_NO_GUARD_PATCH = "approval-no-guard-failclosed-v1"


def barrier_skip(expr: str | None, vars_: dict, patched: Any, *, legacy: Any) -> bool:
    """May a CONTROL barrier (``approval`` / ``governance_gate``) be skipped — for an
    approval, decided ``approved`` by ``system`` with no human? Fail-CLOSED:

      * no guard ⇒ NEVER skip (TD-1216). A guardless approval used to auto-approve on
        the Temporal engine while the dev engine (``_guard_verdict(None) is True``)
        asked a human; a taught "Duyệt" or a template ``approve_publish`` was theater.
      * a guard ⇒ skip ONLY when it is cleanly false (TD-0159): true or UNEVALUABLE
        (``None``) enforces; :func:`eval_guard_tristate` never raises in the sandbox.

    Both rules change the command stream, so each is gated (``patched`` injected,
    same shape as :func:`select_guard`); a replayed pre-patch history keeps its own
    verdict — the legacy auto-skip / ``not legacy(expr)`` fail-open."""
    if not expr:
        return not patched(APPROVAL_NO_GUARD_PATCH)
    if patched(BARRIER_FAILCLOSED_PATCH):
        return eval_guard_tristate(expr, vars_,
                                   table_aware=patched(GUARD_TABLE_PATCH)) is False
    try:
        return not legacy(expr, vars_)
    except Exception:  # noqa: BLE001 - legacy fail-safe parity (pre-patch replay only)
        return False


__all__ = ["APPROVAL_NO_GUARD_PATCH", "BARRIER_FAILCLOSED_PATCH", "GUARD_ERROR_KEY",
           "GUARD_ERROR_PATCH", "GUARD_STRICT_PATCH", "GUARD_TABLE_PATCH", "guard_verdict",
           "skip_record", "SHARED_GUARD_PATCH", "TABLE_REF_KIND", "barrier_skip", "eval_guard",
           "eval_guard_strict",
           "eval_guard_tristate", "neutralize_fallbacks", "select_guard"]
