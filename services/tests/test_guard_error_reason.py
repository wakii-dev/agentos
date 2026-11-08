"""ams-w1 R-1: a step guard that does not evaluate is never a SILENT skip.

The bug (W1-01): ``table_lookup`` missed -> NaN -> guard ``(nan or '')`` raised
``'nan' is not defined`` -> the comment step was skipped, no reason on the run.
Pinned here: the skip record carries ``guard_error`` (on a patched run), the error
reaches the run's skip reasons (``run_terminal``), and errors are counted.
"""
from __future__ import annotations

from prometheus_client import REGISTRY

from services.runtime.specs import guard as g
from services.runtime.specs import run_terminal as rt

BROKEN = "(x or '') !="  # unevaluable (syntax); NaN itself is read as None since #1866
NAN_VARS = {"x": float("nan")}  # the W1-01 shape: a missed lookup came back NaN


def _errors(kind: str) -> float:
    return REGISTRY.get_sample_value("agentos_step_guard_errors_total", {"kind": kind}) or 0.0


def test_guard_verdict_names_the_error_and_counts_it():
    before = _errors("eval_error") + _errors("invalid")
    verdict, error = g.guard_verdict(BROKEN, NAN_VARS)
    assert verdict is None and error
    assert _errors("eval_error") + _errors("invalid") == before + 1


def test_clean_verdicts_carry_no_error():
    assert g.guard_verdict("a > 0", {"a": 1}) == (True, None)
    assert g.guard_verdict("a > 0", {"a": 0}) == (False, None)
    assert g.guard_verdict("", {}) == (None, None)


def test_skip_record_carries_guard_error_only_on_a_patched_run():
    rec = g.skip_record(BROKEN, NAN_VARS, lambda _pid: True)
    assert rec["skipped"] is True and rec[g.GUARD_ERROR_KEY]
    legacy = g.skip_record(BROKEN, NAN_VARS, lambda _pid: False)
    assert legacy == {"skipped": True, "guard": BROKEN}  # replay unchanged
    clean = g.skip_record("a > 0", {"a": 0}, lambda _pid: True)
    assert g.GUARD_ERROR_KEY not in clean


def test_a_guard_error_reaches_the_skip_reasons_without_a_declaration():
    steps = [{"id": "comment", "type": "mcp_call", "guard": BROKEN}]
    outputs = {"comment": g.skip_record(BROKEN, NAN_VARS, lambda _pid: True)}
    reasons = rt.skip_reasons_so_far(steps, outputs, {})
    assert "comment" in reasons and "điều kiện lỗi" in reasons
    status, _out, error = rt.terminal_run_status(steps, outputs, degrade_enabled=True)
    assert status == rt.STATUS_DEGRADED and "comment" in error


def test_a_clean_false_guard_without_a_declaration_is_still_not_a_reason():
    steps = [{"id": "opt", "guard": "a > 0"}]
    outputs = {"opt": g.skip_record("a > 0", {"a": 0}, lambda _pid: True)}
    assert rt.skip_reasons_so_far(steps, outputs, {}) == ""
    assert rt.terminal_run_status(steps, outputs, degrade_enabled=True)[0] == \
        rt.STATUS_SUCCEEDED


def test_eval_guard_lenient_path_counts_errors_too():
    before = _errors("eval_error") + _errors("invalid")
    assert g.eval_guard(BROKEN, NAN_VARS, default=False) is False
    assert _errors("eval_error") + _errors("invalid") == before + 1
