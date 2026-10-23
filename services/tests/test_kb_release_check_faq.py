"""T-12 — the ``faq-golden`` step of ``kb_release_check`` (spec kb-faq-admin-restore R-1).

Pinned: a scored FAQ golden run whose every gate passes is PASS; a threshold miss, a
missing / unreadable ``scores.json`` and a NOT_CHECKABLE gate are FAIL (fail-loud,
never SKIP); the limits come from the SHIPPED ``thresholds.yaml`` (a run scored under
a looser gate file cannot pass on its own say-so); and the release check exits ≠ 0
when this step fails. No server, no model: the step only reads evidence.
"""
from __future__ import annotations

import json
from pathlib import Path

import pytest

from services.runtime.ai.eval import kb_release_check as rc
from services.runtime.ai.eval import kb_release_check_faq as faq
from services.runtime.ai.eval import kb_release_check_steps as steps
from services.runtime.ai.eval.kb_faq_golden_metrics import load_config

LOCAL_BASE = "https://agentos.test:8443/api"

#: Headline numbers that clear every shipped gate (thresholds.yaml kb_faq_golden.gates).
GOOD = {"v2_coverage": 0.95, "heading_only_rate": 0.0, "self_contained_rate": 0.98,
        "intra_doc_duplicate_rate": 0.01, "grounded_rate": 1.0, "max_tokens_hits": 0,
        "negative_rejected": 1.0}


def _ctx(tmp_path: Path, run: Path | None = None) -> faq.FaqContext:
    return faq.FaqContext(base_url=LOCAL_BASE, user="u", password="p", verify=False,
                          out=tmp_path / "evidence", golden_limit=1, multiturn_limit=1,
                          concurrency=1, faq_golden_run=str(run) if run else None)


def _scores(run: Path, overall: dict, gates: list | None = None) -> Path:
    run.mkdir(parents=True, exist_ok=True)
    (run / "scores.json").write_text(json.dumps(
        {"verdict": "PASS", "overall": overall, "gates": gates or [],
         "variant": {"kb.faq.prompt_variant": {"value": "A"}}}), encoding="utf-8")
    return run


def test_every_gate_known_to_the_shipped_file_is_covered_by_the_fixture():
    metrics = {key.rsplit("_", 1)[0] for key in load_config()["gates"]}
    assert metrics == set(GOOD), "the test fixture must exercise every shipped gate"


def test_a_run_clearing_every_gate_passes(tmp_path):
    run = _scores(tmp_path / "v1", GOOD)
    out = faq.step_faq_golden(_ctx(tmp_path, run))
    assert out.status == steps.PASS, out.reason
    assert out.details["variant"] == {"kb.faq.prompt_variant": "A"}


@pytest.mark.parametrize("metric, value", [
    ("v2_coverage", 0.80), ("heading_only_rate", 0.10), ("self_contained_rate", 0.90),
    ("intra_doc_duplicate_rate", 0.20), ("grounded_rate", 0.99), ("max_tokens_hits", 1),
    ("negative_rejected", 0.0)])
def test_any_threshold_miss_fails_the_step(tmp_path, metric, value):
    run = _scores(tmp_path / "v1", {**GOOD, metric: value})
    out = faq.step_faq_golden(_ctx(tmp_path, run))
    assert out.status == steps.FAIL
    assert metric in out.reason


def test_the_shipped_limits_win_over_the_scorers_own_verdict(tmp_path):
    """scores.json says PASS, but its numbers miss the shipped gate → FAIL."""
    run = _scores(tmp_path / "v1", {**GOOD, "v2_coverage": 0.5},
                  gates=[{"metric": "v2_coverage", "status": "PASS", "limit": ">= 0.4"}])
    assert faq.step_faq_golden(_ctx(tmp_path, run)).status == steps.FAIL


@pytest.mark.parametrize("overall", [{k: v for k, v in GOOD.items() if k != "v2_coverage"},
                                     {**GOOD, "max_tokens_hits": None}])
def test_not_checkable_fails(tmp_path, overall):
    run = _scores(tmp_path / "v1", overall)
    out = faq.step_faq_golden(_ctx(tmp_path, run))
    assert out.status == steps.FAIL and "NOT_CHECKABLE" in out.reason


def test_scorer_extra_not_checkable_row_is_carried(tmp_path):
    run = _scores(tmp_path / "v1", GOOD, gates=[
        {"metric": "documents_scored", "status": "NOT_CHECKABLE", "limit": "== 20",
         "observed": 1}])
    out = faq.step_faq_golden(_ctx(tmp_path, run))
    assert out.status == steps.FAIL and "documents_scored" in out.reason


def test_missing_scores_fails_loud_not_skip(tmp_path):
    out = faq.step_faq_golden(_ctx(tmp_path))  # default <out>/faq-golden: absent
    assert out.status == steps.FAIL
    assert "faq-golden" in out.reason and "--faq-golden-run" in out.reason


def test_unreadable_scores_fails(tmp_path):
    run = tmp_path / "v1"
    run.mkdir()
    (run / "scores.json").write_text("{not json", encoding="utf-8")
    assert faq.step_faq_golden(_ctx(tmp_path, run)).status == steps.FAIL


def test_step_is_registered_and_skippable():
    assert faq.STEP_NAME in rc.STEP_NAMES
    assert rc.STEP_NAMES == tuple(name for name, _ in rc._steps())


def _stub_other_steps(monkeypatch):
    for attr, label in [("step_health", "health"), ("step_auth", "auth"),
                        ("step_kb_smoke", "kb-smoke"),
                        ("step_guard_bakeoff", "guard-bakeoff"), ("step_golden", "golden")]:
        monkeypatch.setattr(steps, attr,
                            lambda _ctx, _l=label: steps.result(_l, steps.PASS, "fine"))


def test_release_check_exits_non_zero_when_the_step_fails(monkeypatch, tmp_path):
    _stub_other_steps(monkeypatch)
    run = _scores(tmp_path / "v1", {**GOOD, "heading_only_rate": 0.5})
    out = tmp_path / "evidence"
    assert rc.main(["--base-url", LOCAL_BASE, "--out", str(out),
                    "--faq-golden-run", str(run)]) == 1
    summary = json.loads((out / "summary.json").read_text(encoding="utf-8"))
    assert summary["failed_steps"] == [faq.STEP_NAME]


def test_release_check_ready_with_a_passing_faq_golden(monkeypatch, tmp_path):
    _stub_other_steps(monkeypatch)
    out = tmp_path / "evidence"
    _scores(out / faq.DEFAULT_SUBDIR, GOOD)  # the default location inside the evidence dir
    assert rc.main(["--base-url", LOCAL_BASE, "--out", str(out)]) == 0
