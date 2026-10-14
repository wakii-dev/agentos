"""P1-11 — the ONE shared guard evaluator gives IDENTICAL, compound-correct verdicts
on both engines (the Temporal body via ``_eval_guard`` and the dev Executor via its
``_eval_guard``), and the legacy single-binary evaluator is proven WRONG on the exact
compound cases the fix addresses. Plus: fail-safe on a malformed guard, and the
activate-time ``ERR_GUARD_INVALID`` gate.
"""
from __future__ import annotations

import pytest

from services.runtime.executor import _eval_guard as _executor_guard
from services.runtime.specs.guard import eval_guard
from services.runtime.workflow import _eval_guard as _shared_guard
from services.runtime.workflow import _legacy_eval_guard

# (guard, vars, expected) — includes COMPOUND expressions the legacy single-binary
# evaluator cannot handle. Dotted paths exercise the name-resolution pre-pass.
_CASES = [
    ("amount > 1000", {"amount": 2000}, True),
    ("amount > 1000", {"amount": 500}, False),
    ("approve_publish.approved == true", {"approve_publish": {"approved": True}}, True),
    ("logic_result.total_flagged > 0", {"logic_result": {"total_flagged": 3}}, True),
    ("logic_result.total_flagged > 0", {"logic_result": {"total_flagged": 0}}, False),
    # COMPOUND — the P1-11 bug: legacy split-on-first-operator gets these wrong.
    ("a > 0 and b < 5", {"a": 3, "b": 2}, True),
    ("a > 0 and b < 5", {"a": 3, "b": 9}, False),
    ("x == 1 or y == 2", {"x": 0, "y": 2}, True),
    ("not flag", {"flag": False}, True),
    ("amount >= 1000 and approved == true", {"amount": 1000, "approved": True}, True),
    ("amount >= 1000 and approved == true", {"amount": 1000, "approved": False}, False),
]

# The compound subset the legacy evaluator MUST get wrong (locks in the bug fixed).
_COMPOUND = [
    ("a > 0 and b < 5", {"a": 3, "b": 9}, False),
    ("x == 1 or y == 2", {"x": 0, "y": 2}, True),
    ("amount >= 1000 and approved == true", {"amount": 1000, "approved": False}, False),
]


@pytest.mark.parametrize("expr,vars_,expected", _CASES)
def test_shared_evaluator_correct(expr, vars_, expected):
    assert eval_guard(expr, vars_, default=False) is expected


@pytest.mark.parametrize("expr,vars_,expected", _CASES)
def test_both_engines_agree(expr, vars_, expected):
    """Engine parity: the Temporal body's shared ``_eval_guard`` and the dev
    Executor's ``_eval_guard`` reach the SAME verdict for every case."""
    assert _shared_guard(expr, vars_) is expected
    assert _executor_guard(expr, vars_) is expected


@pytest.mark.parametrize("expr,vars_,correct", _COMPOUND)
def test_legacy_evaluator_was_wrong_on_compound(expr, vars_, correct):
    """Regression lock: the LEGACY single-binary evaluator is BROKEN on these compound
    guards — it either returns the wrong answer or raises (split-on-first-operator
    leaves a non-numeric rhs) — proving the bug the shared evaluator fixes."""
    try:
        broken = _legacy_eval_guard(expr, vars_) != correct
    except Exception:
        broken = True  # raising on a valid compound guard is equally "wrong"
    assert broken


def test_empty_guard_uses_caller_default():
    assert eval_guard("", {}, default=True) is True
    assert eval_guard(None, {}, default=False) is False
    # Executor: no guard means run.
    assert _executor_guard("", {}) is True
    assert _executor_guard(None, {}) is True


def test_malformed_guard_fails_safe():
    """A malformed guard returns the caller default (never raises into the engine)."""
    assert eval_guard("a > ", {"a": 1}, default=False) is False
    assert eval_guard("a > ", {"a": 1}, default=True) is True
    # both engine wrappers fail safe (workflow→False, executor→False on eval error)
    assert _shared_guard("a > ", {"a": 1}) is False
    assert _executor_guard("a > ", {"a": 1}) is False


def test_excel_concat_cannot_silently_act_as_boolean_guard():
    assert eval_guard("a & b", {"a": "A", "b": "B"}, default=False) is False
    assert _shared_guard("a & b", {"a": "A", "b": "B"}) is False
    assert _executor_guard("a & b", {"a": "A", "b": "B"}) is False


# ── TD-0159 fail-CLOSED tri-state evaluator for control barriers ─────────────

def test_eval_guard_tristate_returns_clean_bool_like_eval_guard():
    """A cleanly-evaluable guard returns the SAME True/False as ``eval_guard`` — the
    tri-state only differs on the UNEVALUABLE case (None)."""
    from services.runtime.specs.guard import eval_guard_tristate

    assert eval_guard_tristate("amount > 1000", {"amount": 2000}) is True
    assert eval_guard_tristate("logic_result.total_flagged > 0",
                               {"logic_result": {"total_flagged": 0}}) is False


@pytest.mark.parametrize("expr", ["a & b", "amount > ", ""])
def test_eval_guard_tristate_returns_none_on_unevaluable_guard(expr):
    """Empty / invalid / concat-as-boolean guards return ``None`` (unevaluable) instead
    of swallowing to a default — so a control barrier can fail CLOSED (enforce) rather
    than silently disable itself. ``None`` is returned as a VALUE (never raises), so
    the evaluator is safe to call inside the Temporal workflow sandbox."""
    from services.runtime.specs.guard import eval_guard_tristate

    assert eval_guard_tristate(expr, {"a": "A", "b": "B", "amount": 1}) is None


def test_activate_rejects_malformed_guard():
    """Activate-time ERR_GUARD_INVALID gate: a built definition carrying a malformed
    step guard is GRAPH_INVALID; a valid (incl. dotted) guard passes."""
    from services.runtime.ai.activate_flow import _invalid_guards
    assert _invalid_guards({"steps": [{"id": "s1", "guard": "approve.ok == true"}]}) == []
    assert _invalid_guards({"steps": [{"id": "s1"}]}) == []  # no guard → ok
    bad = _invalid_guards({"steps": [{"id": "s1", "guard": "a > "}]})
    assert len(bad) == 1 and bad[0][0] == "s1"
    concat = _invalid_guards({"steps": [{"id": "s2", "guard": "a & b"}]})
    assert len(concat) == 1 and concat[0][0] == "s2"


# ``a || b`` is the legacy ``_lookup`` "first non-None" fallback operator (NOT Python
# syntax). The shared evaluator must (a) resolve it at runtime exactly as the legacy
# workflow did, and (b) NOT false-reject it at activate-time. (regression lock for the
# senior-review fix.)
_FALLBACK_CASES = [
    ("a || b", {"a": None, "b": 7}, True),          # first None → take b (truthy)
    ("a || b", {"a": 0, "b": 7}, False),            # a resolves (0) → 0 is falsy
    ("a || b || c", {"a": None, "b": None, "c": 3}, True),
    ("amount || backup > 0", {"amount": None, "backup": 9}, True),
    ("session_key || fallback_key == 'X'", {"session_key": None, "fallback_key": "X"}, True),
]


@pytest.mark.parametrize("expr,vars_,expected", _FALLBACK_CASES)
def test_fallback_operator_runtime_parity(expr, vars_, expected):
    """``||`` resolves at runtime; the shared evaluator agrees with the legacy one
    (which fell through to ``_lookup``'s ``||`` support) and never raises a SyntaxError
    into ``expr_engine``."""
    assert eval_guard(expr, vars_, default=False) is expected
    assert _shared_guard(expr, vars_) is expected
    assert _executor_guard(expr, vars_) is expected
    # Legacy parity for the bare ``a || b`` shape (no comparison operator).
    assert _legacy_eval_guard("a || b", {"a": None, "b": 7}) is True


def test_string_literal_not_clobbered():
    """A name token inside a quoted string literal must NOT be name-resolved — the
    single-pass tokenizer keeps the literal verbatim (``status == 'active'``)."""
    assert eval_guard("status == 'active'", {"status": "active"}, default=False) is True
    assert eval_guard("status == 'active'", {"status": "closed"}, default=False) is False
    assert eval_guard('region == "EU"', {"region": "EU"}, default=False) is True


def test_activate_allows_fallback_guard():
    """A valid ``||`` fallback guard must pass the activate-time check (it parses once
    the fallback run is neutralised); only true malformations are flagged."""
    from services.runtime.ai.activate_flow import _invalid_guards
    assert _invalid_guards({"steps": [{"id": "s1", "guard": "a || b"}]}) == []
    assert _invalid_guards({"steps": [{"id": "s1", "guard": "a || b == true"}]}) == []
    assert _invalid_guards({"steps": [{"id": "s1", "guard": "amount || backup > 0"}]}) == []
