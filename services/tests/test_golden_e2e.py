"""Golden end-to-end fidelity suite (skill-fidelity spec, the verify gate).

This is the suite that proves the WHOLE capture->execute->verify->activate loop on
several realistic, hand-authored requirement cases — not just the one An Khoa
fixture. Structural validity ("the spec parses") is necessary but not sufficient;
this suite asserts the generated specs are *correct*: they run real work on real
(dirty) inputs, satisfy the right acceptance criteria, and — crucially — a dirty
input that violates the contract is NEVER silently passed.

For each golden case (see ``fixtures/golden_cases.py``) the suite runs the full
pipeline:

1. CAPTURE   — ``generate_skill_specs(analysis, mock=True)`` (for ``analysis``
               cases) or use the hand-authored ``spec``; assert it validates and
               carries a deterministic, self-consistent ``code_hash``.
2. VERIFY    — synthesize/attach fixture inputs, run the SAME interpreter via
               ``contract_trial_runner``; assert the status and per-criterion
               acceptance outcomes are exactly as expected (no silent green).
3. EXECUTE   — run the spec through the interpreter directly and assert the
               produced output TABLE is value-correct (``assert_output``).
4. ACTIVATE  — ``build_workflow_definition`` -> ``parse_workflow`` -> run the
               ``ai_generated`` step on a BARE executor; assert the activated path
               produces the same correct table.
5. GUARD     — where a case carries a ``dirty_guard``, run that crafted-dirty input
               and assert the trial reports the HONEST failure status (``fail`` /
               ``error``), never ``pass``.
"""
from __future__ import annotations

import asyncio
from types import SimpleNamespace

import pandas as pd
import pytest

from services.runtime.ai.sample_data_generator import generate_spec_fixtures
from services.runtime.ai.spec_generator import compute_spec_hash, generate_skill_specs
from services.runtime.ai.spec_workflow import build_workflow_definition
from services.runtime.dsl import parse_workflow
from services.runtime.executor import Executor
from services.runtime.specs.interpreter import Interpreter
from services.runtime.specs.trial import contract_trial_runner
from services.runtime.specs.validator import validate_skill_spec

from services.tests.fixtures.golden_cases import GoldenCase, all_golden_cases


# ── helpers ──────────────────────────────────────────────────────────────────


def _bare_executor() -> Executor:
    """An Executor with no Store/workspace — ``_run_ai_generated_step`` only
    touches ``step.config``/``step.inputs``/``step.id`` and ``ctx.vars``."""
    return Executor.__new__(Executor)


def _capture_spec(case: GoldenCase) -> dict:
    """Run the CAPTURE end and return the single validated skill_spec."""
    if case.kind == "analysis":
        res = generate_skill_specs(case.analysis, case.team_proposal, mock=True)
        assert res["ok"], f"{case.case_id}: capture rejected specs: {res.get('rejected')}"
        specs = res["data"]["skill_specs"]
        assert len(specs) == 1, f"{case.case_id}: expected exactly one spec, got {len(specs)}"
        return specs[0]
    assert case.spec is not None, f"{case.case_id}: spec case missing spec"
    return case.spec


def _resolve_inputs(case: GoldenCase, spec: dict) -> dict:
    """The fixture inputs for a case.

    - ``spec`` cases carry hand-authored inputs on the case.
    - ``analysis`` cases have a generator-derived input name we don't know up
      front, so we synthesize REAL DataFrame fixtures from the validated spec via
      ``generate_spec_fixtures`` (the same path the live ``/trial`` endpoint uses).
      Those frames carry deliberately-dirty rows (nulls/dupes/CANCELLED) so the
      clean+dedupe operations have real work and the acceptance criteria are
      non-trivially asserted.
    """
    if case.kind == "spec":
        return case.inputs
    if case.analysis_inputs is not None:
        # Explicit dirty input for an analysis case the generator can't dirty enough.
        return case.analysis_inputs
    fixtures = generate_spec_fixtures(spec)
    return fixtures[spec["skill_id"]]["inputs"]


def _primary_output(outputs: dict):
    """The skill's terminal product (the single declared primary output)."""
    assert outputs, "interpreter produced no declared outputs"
    return next(iter(outputs.values()))


def _run_trial(spec: dict, inputs: dict) -> dict:
    return asyncio.run(contract_trial_runner(spec, inputs))


def _run_interpreter(spec: dict, inputs: dict):
    return asyncio.run(Interpreter().run_skill_spec(spec, inputs))


# ── per-case fixtures discovery ──────────────────────────────────────────────

_CASES = all_golden_cases()


def _case_id(case: GoldenCase) -> str:
    return case.case_id


# ── 1. CAPTURE: validate + deterministic hash ────────────────────────────────


@pytest.mark.parametrize("case", _CASES, ids=_case_id)
def test_capture_produces_valid_spec_with_deterministic_hash(case: GoldenCase):
    spec = _capture_spec(case)

    result = validate_skill_spec(spec)
    assert result.ok, f"{case.case_id}: spec invalid: {[str(e) for e in result.errors]}"

    # The emitted spec's code_hash must reproduce from its own content (no
    # wall-clock / randomness): recomputing on the spec yields the stored value.
    expected_hash = compute_spec_hash(spec)
    assert spec["code_hash"] == expected_hash, (
        f"{case.case_id}: code_hash drift — stored {spec['code_hash']!r} != "
        f"recomputed {expected_hash!r}"
    )

    # Determinism across a fresh capture (analysis cases only — assembler is the
    # generator under test; hand-authored specs are deterministic by construction).
    if case.kind == "analysis":
        again = _capture_spec(case)
        assert again["code_hash"] == spec["code_hash"], (
            f"{case.case_id}: re-capture produced a different hash"
        )
        assert again["skill_id"] == spec["skill_id"]


# ── 2. VERIFY: contract trial status + per-criterion acceptance ──────────────


@pytest.mark.parametrize("case", _CASES, ids=_case_id)
def test_verify_contract_trial_acceptance(case: GoldenCase):
    spec = _capture_spec(case)
    inputs = _resolve_inputs(case, spec)
    report = _run_trial(spec, inputs)

    assert report["status"] == case.expected_status, (
        f"{case.case_id}: trial status {report['status']!r} != expected "
        f"{case.expected_status!r}; summary={report.get('output_summary')!r}; "
        f"acceptance={report.get('acceptance')}"
    )

    # Every expected criterion must be present with the exact outcome (met /
    # violated / advisory). This is what makes "the spec ran" into "the spec ran
    # AND asserted the right thing".
    by_id = {a["id"]: a for a in report.get("acceptance", [])}
    for crit_id, expected_passed in case.expected_acceptance.items():
        assert crit_id in by_id, (
            f"{case.case_id}: acceptance criterion {crit_id!r} missing from trial "
            f"report (got {list(by_id)})"
        )
        assert by_id[crit_id]["passed"] is expected_passed, (
            f"{case.case_id}: criterion {crit_id!r} passed="
            f"{by_id[crit_id]['passed']!r} != expected {expected_passed!r} "
            f"({by_id[crit_id].get('detail')})"
        )

    # A "pass" status must NOT hide any violated criterion (defensive: status is
    # derived, but assert the invariant directly so a future status-derivation
    # bug can't sneak a false-green through).
    if report["status"] == "pass":
        assert all(a["passed"] is not False for a in report.get("acceptance", [])), (
            f"{case.case_id}: status=pass but a criterion is violated — silent green"
        )


# ── 3. EXECUTE: the produced output table is value-correct ────────────────────


@pytest.mark.parametrize("case", _CASES, ids=_case_id)
def test_execute_output_is_correct(case: GoldenCase):
    spec = _capture_spec(case)
    inputs = _resolve_inputs(case, spec)
    result = _run_interpreter(spec, inputs)
    out = _primary_output(result.outputs)
    case.assert_output(out)


# ── 4. ACTIVATE: build workflow -> parse -> run ai_generated on bare executor ─


@pytest.mark.parametrize("case", _CASES, ids=_case_id)
def test_activate_path_runs_same_spec(case: GoldenCase):
    spec = _capture_spec(case)
    node_id = case.node_id or spec["skill_id"]

    graph = {"nodes": [{"id": node_id, "data": {"label": spec.get("name", node_id)}}], "edges": []}
    wf_def = build_workflow_definition(
        graph, [spec], workflow_id=f"wf_{case.case_id}", name=spec.get("name", node_id), domain="finance"
    )
    workflow = parse_workflow(wf_def)

    ai_steps = [s for s in workflow.steps if s.type == "ai_generated"]
    assert len(ai_steps) == 1, (
        f"{case.case_id}: expected one ai_generated step, got "
        f"{[(s.id, s.type) for s in workflow.steps]} — the spec did not bind to "
        f"its graph node (would silently no-op in production)"
    )
    step = ai_steps[0]

    # The run inputs land in ctx.vars under their declared names; the step's
    # ${name} bindings resolve from there (source node).
    inputs = _resolve_inputs(case, spec)
    ctx = SimpleNamespace(vars=dict(inputs), workspace=None, run_id=f"run_{case.case_id}")
    outputs = asyncio.run(_bare_executor()._run_ai_generated_step(step, ctx))

    primary_name = spec["outputs"][0]["name"]
    assert primary_name in outputs, (
        f"{case.case_id}: activated step did not expose declared output "
        f"{primary_name!r}; got {list(outputs)}"
    )
    case.assert_output(outputs[primary_name])


# ── 5. GUARD: a dirty input must NOT silently pass ───────────────────────────


@pytest.mark.parametrize(
    "case", [c for c in _CASES if c.dirty_guard is not None], ids=_case_id
)
def test_dirty_guard_never_silent_green(case: GoldenCase):
    guard = case.dirty_guard
    spec = guard.spec_override or _capture_spec(case)
    report = _run_trial(spec, guard.inputs)

    assert report["status"] != "pass", (
        f"{case.case_id}: SILENT GREEN — dirty input ({guard.reason}) reported "
        f"status=pass; acceptance={report.get('acceptance')}"
    )
    assert report["status"] == guard.expect_status, (
        f"{case.case_id}: dirty input expected status {guard.expect_status!r}, got "
        f"{report['status']!r}; summary={report.get('output_summary')!r}; "
        f"acceptance={report.get('acceptance')}"
    )


# ── coverage sanity: all six operation kinds appear across the golden cases ───


def test_golden_suite_covers_all_six_operation_kinds():
    kinds: set[str] = set()
    for case in _CASES:
        spec = _capture_spec(case)
        for op in spec.get("operations", []):
            kinds.add(op["kind"])
    assert {"merge", "transform", "reconcile", "detect", "report"}.issubset(kinds), (
        f"golden suite missing operation kinds: "
        f"{ {'merge','transform','reconcile','detect','report'} - kinds }"
    )
    # 'fetch' is intentionally exercised by its own simulated-honesty test below
    # (it has no pre-activation data), not by a pass-case here.


# ── fetch honesty: a fetch with no data is 'simulated', never a silent green ──


def test_fetch_only_spec_is_simulated_not_passed():
    """A ``fetch``-only skill has no concrete data pre-activation; the trial must
    report ``simulated`` ("Mô phỏng (dữ liệu mẫu)"), NEVER ``pass``."""
    spec = {
        "skill_id": "an_lay",
        "name": "An Lấy",
        "skill_type": "fetch",
        "mission": "Tải dữ liệu từ cổng CQT (chưa có dữ liệu trước kích hoạt).",
        "inputs": [{"name": "source", "type": "table", "source": "fetch"}],
        "outputs": [{"name": "fetched", "type": "table"}],
        "operations": [
            {"id": "op_fetch", "kind": "fetch", "input_ref": "source", "params": {"source": "live"}}
        ],
        "acceptance_criteria": [
            {"id": "AC-rows", "kind": "row_count", "expect": "expr: n_rows(txn_id) >= 1"}
        ],
        "code_gen": {"escape_hatch": False, "custom_python": None},
        "provenance": {"source_br": [], "generated_by": "golden_author", "confidence": 0.9},
        "version": 1,
        "code_hash": "sha256:" + "0" * 64,
    }
    assert validate_skill_spec(spec).ok, [str(e) for e in validate_skill_spec(spec).errors]
    report = _run_trial(spec, {"source": pd.DataFrame()})
    assert report["status"] == "simulated", (
        f"fetch-only with no data must be 'simulated', got {report['status']!r}: "
        f"{report.get('output_summary')!r}"
    )
    assert report["status"] != "pass"
