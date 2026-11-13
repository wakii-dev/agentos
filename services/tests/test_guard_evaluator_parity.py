"""P1-11 — the ONE shared guard evaluator gives IDENTICAL, compound-correct verdicts
on both engines (the Temporal body via ``_eval_guard`` and the dev Executor via its
``_eval_guard``), and the legacy single-binary evaluator is proven WRONG on the exact
compound cases the fix addresses. Plus: fail-safe on a malformed guard, and the
activate-time ``ERR_GUARD_INVALID`` gate.
"""
from __future__ import annotations

import pytest

from services.runtime.executor import _eval_guard as _executor_guard
from services.runtime.specs.guard import (
    GUARD_STRICT_PATCH, SHARED_GUARD_PATCH, eval_guard, select_guard,
)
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


def test_malformed_guard_returns_the_caller_default():
    """``eval_guard`` itself still answers with the caller's default — that is the
    right contract for an OPTIONAL branch, which is what asks for a default."""
    assert eval_guard("a > ", {"a": 1}, default=False) is False
    assert eval_guard("a > ", {"a": 1}, default=True) is True
    # The dev executor guards EFFECTFUL steps, so it refuses to guess exactly like the
    # durable engine (TD-0460 — no engine divergence).
    with pytest.raises(RuntimeError, match="GUARD_UNEVALUABLE"):
        _executor_guard("a > ", {"a": 1})


def _guard_for(*on: str):
    """The evaluator a run gets, given which ``workflow.patched`` ids its history
    carries. Mirrors ``RunWorkflow.run`` exactly (it calls this same selector)."""
    from temporalio.exceptions import ApplicationError

    return select_guard(lambda pid: pid in on, shared=_shared_guard,
                        legacy=_legacy_eval_guard, raise_with=ApplicationError)


def test_the_durable_engine_refuses_to_guess_on_an_effectful_step():
    """The Temporal engine RAISES on an unevaluable guard instead of skipping.

    This replaces an earlier expectation that it "fails safe" to False. That was
    not safe: Golden 2 showed a sandbox-blocked lazy import turning every guard
    into False, so the step that files the company ticket was skipped and the run
    reported a business reason ("not enough balance") that was false. Silently
    not doing the work is the worst answer available; a terminal failure a human
    can see is the right one (rules.md §0: fail loud or degrade to resolvable).
    """
    guard = _guard_for(GUARD_STRICT_PATCH, SHARED_GUARD_PATCH)
    for expr in ("a > ", "a & b"):
        with pytest.raises(Exception) as err:
            guard(expr, {"a": 1, "b": "B"})
        assert "GUARD_UNEVALUABLE" in str(err.value)
    # …and it still answers normally on an evaluable guard.
    assert guard("a > 0 and b < 5", {"a": 3, "b": 2}) is True


def test_the_fail_loud_verdict_is_patch_gated_so_a_replay_cannot_diverge():
    """A run already in flight must replay the verdict ITS history recorded.

    Turning "unevaluable ⇒ skip" into "unevaluable ⇒ raise" changes the command
    stream: a step the run had skipped would now raise mid-replay, which is a
    non-deterministic replay (the run fails for a reason that has nothing to do
    with the business). So the new verdict is gated exactly like every other
    engine behaviour change (``shared-guard-evaluator-v1``,
    ``fail-loud-missing-ref-v1``, ``barrier-guard-failclosed-v1``,
    ``run-degraded-on-declared-skip-v1``). Red if the gate is removed.
    """
    # Replay WITHOUT the new gate but WITH the shared one: lenient, never raises.
    replayed = _guard_for(SHARED_GUARD_PATCH)
    assert replayed is _shared_guard
    assert replayed("a > ", {"a": 1}) is False
    # A pre-P1-11 history still replays the legacy evaluator.
    assert _guard_for() is _legacy_eval_guard
    # The newest gate is asked FIRST, so a history carrying it wins.
    assert _guard_for(GUARD_STRICT_PATCH) is not _shared_guard
    # And the lenient entry point itself keeps the silent-skip verdict, so the
    # module-scope binding fix did not smuggle the raise into the replay path.
    assert _shared_guard("a & b", {"a": "A", "b": "B"}) is False


def test_excel_concat_cannot_silently_act_as_boolean_guard():
    assert eval_guard("a & b", {"a": "A", "b": "B"}, default=False) is False
    with pytest.raises(RuntimeError, match="GUARD_UNEVALUABLE"):
        _executor_guard("a & b", {"a": "A", "b": "B"})
    # The durable engine raises instead (previous test).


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
