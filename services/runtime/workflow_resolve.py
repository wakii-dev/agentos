"""Deterministic ``${ref}`` resolver helpers for the Temporal ``RunWorkflow`` body.

Moved VERBATIM out of ``services/runtime/workflow.py`` (TD-0580, size ratchet) — no
behaviour change. Pure stdlib + ``.refs`` (pure), so the module is safe to import
into the Temporal workflow sandbox the same way ``workflow.py`` imports ``.refs``.
``workflow.py`` re-exports every name so existing imports keep working.
"""

from __future__ import annotations

import json
import logging
import re
from typing import Any

from .refs import UnresolvedReferenceError, maybe_literal as _maybe_literal
from .refs import walk_path as _walk_path
from .refs import lists_indexable as _lists_indexable
from .refs import spilled_table_at as _spilled_table_at
from .refs import table_cell as _table_cell

# Same logger name as workflow.py so the resolver's warnings keep their channel.
logger = logging.getLogger("agentos.workflow")

# ── Tiny resolver (workflow-deterministic) ──────────────────────────────────
_REF_RE = re.compile(r"\$\{([^}]+)\}")


def _lookup(path: str, vars_: dict) -> Any:
    """Lookup a dotted path in vars. Supports || fallback: 'a || b' tries a first,
    then b. A fallback ALTERNATIVE may be a literal ('default', 0, false, null) —
    returned as-is when reached (so ``${missing || 'd'}`` yields ``'d'``)."""
    if " || " in path:
        for alt in path.split(" || "):
            alt = alt.strip()
            is_lit, lit = _maybe_literal(alt)
            if is_lit:
                # A literal alternative ALWAYS resolves (even to None for ``null``) —
                # it is the explicit default, so stop here and return it.
                return lit
            result = _lookup(alt, vars_)
            if result is not None:
                return result
        return None
    return _walk_path(vars_, path.split("."), index_lists=_lists_indexable(vars_))


def _resolve_amount(amount_expr: Any, vars_: dict) -> float | None:
    """Resolve a step's ``amount_expr`` to a number (or None) — deterministic.

    Mirrors ``executor_governance.resolve_amount`` so both engines feed the SAME
    shared policy ``evaluate`` an identical amount. Missing/non-numeric → None
    (the amount-thresholds then don't apply). Never raises (workflow-safe)."""
    if amount_expr is None or amount_expr == "":
        return None
    try:
        val = _resolve(amount_expr, vars_)
    except Exception:
        return None
    if isinstance(val, bool):
        return None
    if isinstance(val, (int, float)):
        return float(val)
    if isinstance(val, str):
        try:
            return float(val.replace(",", "").strip())
        except (TypeError, ValueError):
            return None
    return None






def _legacy_eval_guard(expr: str, vars_: dict) -> bool:
    """LEGACY single-binary guard evaluator — kept VERBATIM for deterministic replay of
    workflows started before the P1-11 shared-evaluator patch. Do NOT change. New runs
    use ``_eval_guard`` (the shared compound-correct evaluator) via the workflow.patched
    gate in ``RunWorkflow.run``."""
    import operator

    ops = {
        ">": operator.gt,
        "<": operator.lt,
        ">=": operator.ge,
        "<=": operator.le,
        "==": operator.eq,
        "!=": operator.ne,
    }
    for sym, fn in ops.items():
        if sym in expr:
            lhs_s, rhs_s = [s.strip() for s in expr.split(sym, 1)]
            lhs = _lookup(lhs_s, vars_)
            # Parse RHS: booleans, numbers, strings
            if rhs_s.lower() == "true":
                rhs: Any = True
            elif rhs_s.lower() == "false":
                rhs = False
            elif rhs_s.lower() in ("null", "none"):
                rhs = None
            else:
                try:
                    rhs = int(rhs_s)
                except ValueError:
                    try:
                        rhs = float(rhs_s)
                    except ValueError:
                        rhs = rhs_s
            if lhs is None:
                return False
            return bool(fn(lhs, rhs))
    return bool(_lookup(expr, vars_))


def _resolve(val: Any, vars_: dict, *, fail_loud: bool = False) -> Any:
    """Resolve ``${ref}`` placeholders against ``vars_`` (the blackboard).

    Namespaced ``${step_id.key}`` is the PREFERRED form (each step's result is
    stored under ``vars_[step_id]`` so dotted lookup never collides across steps);
    the flat ``${key}`` form is still honored for backward compat with existing
    teams (the workflow body also setdefault-flattens each step's keys into vars_).

    ``fail_loud`` (MR-M / P3-3, gated by ``fail-loud-missing-ref-v1`` in the body):
    when True, a FULL-MATCH ``${ref}`` that resolves to ``None`` RAISES
    ``UnresolvedReferenceError`` — UNLESS the ref is optional (``${ref?}``) or
    carries a ``|| fallback``. Embedded refs inside a larger string keep the legacy
    ``str()``/``''`` behaviour (just log a warning on a missing segment), so a
    template string never hard-fails on a missing piece. ``fail_loud=False`` is the
    verbatim legacy behaviour (return ``None`` / ``''``)."""
    if isinstance(val, str):
        m = _REF_RE.fullmatch(val)
        if m:
            inner = m.group(1)
            optional = inner.endswith("?")
            ref = inner[:-1] if optional else inner
            resolved = _lookup(ref, vars_)
            if resolved is None and fail_loud and not optional and " || " not in ref:
                # #1886: name the real cause when the value sits in a spilled table
                # (a cell that WAS read and is empty stays "missing/None").
                hit = _spilled_table_at(vars_, ref)
                unread = hit is not None and not _table_cell(vars_, *hit)[0]
                raise UnresolvedReferenceError(ref, spilled=hit[0] if unread else None)
            return resolved

        def repl(match: "re.Match") -> str:
            inner = match.group(1)
            ref = inner[:-1] if inner.endswith("?") else inner
            v = _lookup(ref, vars_)
            if v is None and fail_loud and not inner.endswith("?"):
                # Embedded (not full-match) missing ref: keep the legacy '' so a
                # template string never hard-fails, but surface the gap in the log.
                logger.warning("unresolved embedded reference ${%s} in %r → ''", ref, val)
            return str(v) if v is not None else ""

        return _REF_RE.sub(repl, val)
    if isinstance(val, dict):
        return {k: _resolve(v, vars_, fail_loud=fail_loud) for k, v in val.items()}
    if isinstance(val, list):
        return [_resolve(v, vars_, fail_loud=fail_loud) for v in val]
    return val


def _json_safe(val: Any) -> Any:
    try:
        json.dumps(val, ensure_ascii=False, default=str)
        return val
    except TypeError:
        return json.loads(json.dumps(val, ensure_ascii=False, default=str))
