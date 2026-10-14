"""D8 unit tests — the model×case bake-off grid + golden-calibration MAE math.

Pure-logic (no LLM, no DB): the judge is a MOCKED ``evaluate_fn`` returning a fixed
per-step judgement, so :func:`run_bakeoff` exercises the grid + deterministic
:func:`aggregate`, and :func:`compute_calibration` exercises the MAE / agreement
arithmetic against a hand-built human golden with KNOWN expected values.

Standalone-runnable (like the other scoring tests)::

    PYTHONPATH=<repo> .venv/bin/python -m pytest \
        services/tests/test_qa_scoring_bakeoff.py -n0 -q
"""
from __future__ import annotations

from services.runtime.ai.eval.qa_scoring_bakeoff import (
    BakeoffCase,
    ModelCalibration,
    bake_off,
    compute_calibration,
    load_golden,
    run_bakeoff,
)
from services.runtime.scoring import pharma_chat_v1


# ── helpers ───────────────────────────────────────────────────────────────────


def _mock_evaluate_full():
    """A judge that awards EVERY step its full max (deterministic, no LLM). Returns a
    factory closure so each call yields the evaluate_rubric dict shape."""

    def _fn(text, rubric, *, tier="standard", intent=None, service=None, **kw):
        return {
            "intent": intent or (rubric.intents[0] if rubric.intents else ""),
            "per_step": {s.id: {"score": s.max, "evidence": "ok"} for s in rubric.steps},
            "communication_deduction": 0.0,
            "critical_pct": 0.0,
            "critical_reason": "",
        }

    return _fn


def _mock_evaluate_half():
    """A judge that awards HALF of each step's max."""

    def _fn(text, rubric, *, tier="standard", intent=None, service=None, **kw):
        return {
            "intent": intent or (rubric.intents[0] if rubric.intents else ""),
            "per_step": {s.id: {"score": s.max / 2.0, "evidence": "half"} for s in rubric.steps},
            "communication_deduction": 0.0,
            "critical_pct": 0.0,
            "critical_reason": "",
        }

    return _fn


def _cases(n: int) -> list[BakeoffCase]:
    return [BakeoffCase(case_id=f"c{i}", text=f"conversation {i}", intent=None) for i in range(n)]


# ── run_bakeoff: the model×case grid ──────────────────────────────────────────


def test_bakeoff_grid_shape_and_totals():
    rubric = pharma_chat_v1()
    cases = _cases(3)
    tiers = ["standard", "heavy"]
    cells = run_bakeoff(rubric, cases, tiers, evaluate_fn=_mock_evaluate_full())

    # One cell per (tier × case).
    assert len(cells) == len(tiers) * len(cases)
    # Full-marks judge → total == rubric.total_max on every cell; per_step covers all steps.
    for c in cells:
        assert c.total == rubric.total_max
        assert c.max_total == rubric.total_max
        assert set(c.per_step) == {s.id for s in rubric.steps}
        assert c.error == ""
        assert c.latency_s >= 0.0
    # Both tiers represented.
    assert {c.model_tier for c in cells} == set(tiers)


def test_bakeoff_captures_cell_error_without_aborting():
    rubric = pharma_chat_v1()

    def _boom(text, rubric, **kw):
        raise RuntimeError("judge down")

    cells = run_bakeoff(rubric, _cases(2), ["standard"], evaluate_fn=_boom)
    assert len(cells) == 2
    for c in cells:
        assert c.error == "judge down"
        assert c.total == 0.0
        assert c.per_step == {}


# ── compute_calibration: MAE / agreement arithmetic ───────────────────────────


def test_calibration_perfect_agreement_zero_mae():
    """Golden == the full-marks model output → MAE 0, agreement 1.0."""
    rubric = pharma_chat_v1()
    cases = _cases(2)
    cells = run_bakeoff(rubric, cases, ["standard"], evaluate_fn=_mock_evaluate_full())
    golden = {
        c.case_id: {"total": rubric.total_max,
                    "per_step": {s.id: s.max for s in rubric.steps}}
        for c in cases
    }
    cal = compute_calibration(cells, golden, tolerance=0.0)
    assert set(cal) == {"standard"}
    std = cal["standard"]
    assert isinstance(std, ModelCalibration)
    assert std.n_cases == 2
    assert std.total_mae == 0.0
    assert std.agreement == 1.0
    assert all(v == 0.0 for v in std.per_step_mae.values())


def test_calibration_known_mae_and_agreement():
    """Hand-computed MAE: model gives full marks, golden gives HALF the total.

    total_mae = |max - max/2| = max/2 exactly; agreement depends on tolerance.
    per-step MAE = step.max/2 for each step present in the golden.
    """
    rubric = pharma_chat_v1()
    cases = _cases(2)
    cells = run_bakeoff(rubric, cases, ["standard"], evaluate_fn=_mock_evaluate_full())
    half_total = rubric.total_max / 2.0
    golden = {
        c.case_id: {"total": half_total,
                    "per_step": {s.id: s.max / 2.0 for s in rubric.steps}}
        for c in cases
    }
    # tolerance smaller than the gap → 0 agreement.
    cal = compute_calibration(cells, golden, tolerance=half_total - 0.01)
    std = cal["standard"]
    assert std.total_mae == round(half_total, 4)
    assert std.agreement == 0.0
    for s in rubric.steps:
        assert std.per_step_mae[s.id] == round(s.max / 2.0, 4)

    # tolerance >= the gap → full agreement, MAE unchanged.
    cal2 = compute_calibration(cells, golden, tolerance=half_total)
    assert cal2["standard"].agreement == 1.0
    assert cal2["standard"].total_mae == round(half_total, 4)


def test_calibration_skips_cases_missing_from_golden():
    rubric = pharma_chat_v1()
    cases = _cases(3)
    cells = run_bakeoff(rubric, cases, ["standard"], evaluate_fn=_mock_evaluate_full())
    # Golden only labels ONE of the three cases.
    golden = {"c1": {"total": rubric.total_max,
                     "per_step": {s.id: s.max for s in rubric.steps}}}
    cal = compute_calibration(cells, golden)
    assert cal["standard"].n_cases == 1
    assert cal["standard"].agreement == 1.0


def test_calibration_total_only_golden_ignores_per_step():
    """A total-only golden (no per_step) still yields total MAE + agreement; per-step
    MAE is empty (nothing to compare)."""
    rubric = pharma_chat_v1()
    cases = _cases(1)
    cells = run_bakeoff(rubric, cases, ["standard"], evaluate_fn=_mock_evaluate_half())
    # half-marks judge → total is aggregate of half scores; golden total set to it.
    model_total = cells[0].total
    golden = {"c0": {"total": model_total}}
    cal = compute_calibration(cells, golden, tolerance=0.0)
    assert cal["standard"].total_mae == 0.0
    assert cal["standard"].agreement == 1.0
    assert cal["standard"].per_step_mae == {}


def test_empty_golden_yields_no_calibration():
    rubric = pharma_chat_v1()
    cells = run_bakeoff(rubric, _cases(1), ["standard"], evaluate_fn=_mock_evaluate_full())
    assert compute_calibration(cells, {}) == {}


def test_load_golden_missing_path_returns_empty(tmp_path):
    assert load_golden("") == {}
    assert load_golden(tmp_path / "does-not-exist.json") == {}


def test_load_golden_reads_json(tmp_path):
    import json

    p = tmp_path / "golden.json"
    p.write_text(json.dumps({"c0": {"total": 8.0, "per_step": {"step1": 1.0}}}), encoding="utf-8")
    g = load_golden(p)
    assert g["c0"]["total"] == 8.0


# ── bake_off end-to-end (grid + calibration in one call) ──────────────────────


def test_bake_off_end_to_end_with_golden():
    rubric = pharma_chat_v1()
    cases = _cases(2)
    golden = {
        c.case_id: {"total": rubric.total_max,
                    "per_step": {s.id: s.max for s in rubric.steps}}
        for c in cases
    }
    report = bake_off(rubric, cases, ["standard", "heavy"],
                      golden=golden, evaluate_fn=_mock_evaluate_full(), tolerance=0.0)
    assert report.cases == 2
    assert report.rubric_id == rubric.id
    assert len(report.cells) == 4
    assert set(report.calibration) == {"standard", "heavy"}
    assert report.calibration["standard"].total_mae == 0.0
    # Serializable (CLI --out path).
    d = report.to_dict()
    assert d["cases"] == 2 and "cells" in d and "calibration" in d


def test_bake_off_without_golden_still_runs():
    rubric = pharma_chat_v1()
    report = bake_off(rubric, _cases(2), ["standard"], evaluate_fn=_mock_evaluate_full())
    assert report.calibration == {}
    assert len(report.cells) == 2


# ── Composer follow-up: the capability descriptor references this harness ──────


def test_capability_descriptor_references_bakeoff_entrypoint():
    """Thin composer registration (Stage 3): the discoverable capability descriptor
    points at THIS bake-off harness — no core-composer coupling."""
    from services.runtime.scoring import get_scoring_capability

    cap = get_scoring_capability("conversation_qa_scoring")
    assert cap is not None
    module, func = cap["bakeoff_entrypoint"].split(":")
    assert module == "services.runtime.ai.eval.qa_scoring_bakeoff"
    assert func == "bake_off" and callable(bake_off)

