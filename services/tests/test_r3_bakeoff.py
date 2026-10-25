"""T-20 / T-22 — intent router bake-off harness, offline with doubles (no model, no net).

Red when reverted:
  * candidates come from the PLATFORM TIER CONFIG (nothing hard-coded); a model that
    also serves a text tier is the general-LLM baseline and is never selectable (R-0);
    a missing Jev-class tier is reported as unavailable, not silently dropped;
  * ``candidate_scope`` runs the real gateway with the tenant decision switch + card
    mode + the candidate's endpoint, and restores everything;
  * the ONE selection gate: R-12 thresholds, +0.03 over retrieval_only, kb_misroute not
    above it, ≤ 0.01 below the general baseline, Stage-B p95 < 300 ms; none ⇒ exit 3;
  * a full offline run writes ``bakeoff.json`` + ``bakeoff.md``;
  * ``compare`` flags a regression (exit 4) and a selection that no longer passes.
"""
from __future__ import annotations

import json

from services.runtime.ai.eval import intent_bakeoff as bo
from services.runtime.ai.eval import intent_bakeoff_cli as cli
from services.runtime.ai.eval.intent_bakeoff_report import compare

GEN = {"provider": "openai_compat", "base_url": "http://vllm/v1", "model": "gen-26b",
       "api_key": "x"}
SMALL = {"provider": "openai_compat", "base_url": "http://vllm-small/v1", "model": "small-e4b",
         "api_key": "x"}


def _tiers(name):
    return {"decision": GEN, "guard": SMALL, "light": GEN, "standard": GEN,
            "heavy": {"provider": "anthropic", "base_url": "", "model": "h"}}[name]


def _discover():
    return bo.discover_candidates(
        tier_config=_tiers,
        decision_config=lambda: {"base_url": GEN["base_url"], "top_logprobs": 8})


def test_candidates_and_roles_come_from_the_tier_config():
    cands = {c.name: c for c in _discover()}
    assert cands["retrieval_only"].role == bo.ROLE_RETRIEVAL
    assert cands["decision@decision"].role == bo.ROLE_GENERAL      # same model as text tiers
    assert cands["decision@guard"].role == bo.ROLE_SMALL
    assert cands["decision@guard"].endpoint["model"] == "small-e4b"
    assert "decision@light" not in cands                             # same endpoint, deduped
    assert cands["decision@jev_class"].unavailable


def test_candidate_scope_drives_the_real_switches_and_restores_them():
    from services.runtime.ai import llm_decision
    from services.runtime.intent import config as intent_config

    small = next(c for c in _discover() if c.name == "decision@guard")
    before = (intent_config.load, llm_decision.tier_config)
    with bo.candidate_scope(small, mode="bilingual"):
        assert llm_decision.tier_config()["model"] == "small-e4b"
        settings = intent_config.load(None)
        assert settings.decision_enabled is True and settings.card_language_mode == "bilingual"
    assert (intent_config.load, llm_decision.tier_config) == before
    with bo.candidate_scope(bo.Candidate("retrieval_only", bo.ROLE_RETRIEVAL)):
        assert intent_config.load(None).decision_enabled is False


def _row(i, label, predicted, *, t1_ms=None):
    row = {"id": f"x{i}", "text": "t", "expected_label": label, "expected": {},
           "outcome": "plan", "predicted_label": predicted, "decision": "route",
           "label_source": "t1" if t1_ms else "t0", "t0_top": [], "latency_s": 0.01}
    if t1_ms is not None:
        row["t1"] = {"probs": {predicted: 0.99}, "latency_ms": t1_ms}
    return row


def _runner(accuracy, *, t1_ms=None, n=40):
    def run(set_name, item):
        good = item["i"] < accuracy * n
        return _row(item["i"], "workflow:a", "workflow:a" if good else "kb:hr", t1_ms=t1_ms)
    return run


def _report(acc_retrieval, acc_small, acc_general, p95):
    sets = {"golden": [{"i": i} for i in range(40)], "heldout": [{"i": i} for i in range(40)]}
    cands = [c for c in _discover() if not c.unavailable]
    rows: dict[str, object] = {}
    run_for = {"retrieval_only": _runner(acc_retrieval),
               "decision@guard": _runner(acc_small, t1_ms=p95),
               "decision@decision": _runner(acc_general, t1_ms=900.0)}

    def run_item(set_name, item):
        return rows["current"](set_name, item)

    report = {"started": "", "modes": ["vi"], "candidates": [], "results": {}}
    for cand in cands:
        report["candidates"].append({"name": cand.name, "role": cand.role})
    for set_name, items in sets.items():
        report["results"][set_name] = {}
        for cand in cands:
            rows["current"] = run_for[cand.name]
            got, _ = bo.run_set(items, cand, mode="vi",
                                run_item=lambda it, s=set_name: run_item(s, it))
            report["results"][set_name][cand.name] = bo.summarise(got, {})
    report["gate"] = bo.gate(report)
    return report


def test_the_gate_selects_a_small_model_that_beats_retrieval_and_holds_the_baseline():
    report = _report(0.90, 1.0, 1.0, p95=120.0)
    assert report["gate"]["selected"] == "decision@guard"
    assert "decision@decision" not in report["gate"]["checks"]      # baseline never eligible
    assert bo.exit_code(report) == 0


def test_the_gate_refuses_each_failed_condition():
    slow = _report(0.90, 1.0, 1.0, p95=450.0)
    assert slow["gate"]["selected"] is None and bo.exit_code(slow) == 3
    no_gain = _report(0.99, 1.0, 1.0, p95=100.0)
    assert any("retrieval" in r for r in no_gain["gate"]["checks"]["decision@guard"])
    below_general = _report(0.5, 0.96, 1.0, p95=100.0)
    assert any("general-LLM" in r for r in below_general["gate"]["checks"]["decision@guard"])


def test_an_offline_run_writes_the_report_and_compare_flags_regressions(tmp_path):
    good, bad = _report(0.90, 1.0, 1.0, p95=120.0), _report(0.90, 0.96, 1.0, p95=120.0)
    path = bo.write_report(good, tmp_path / "a")
    bo.write_report(bad, tmp_path / "b")
    assert json.loads(path.read_text())["gate"]["selected"] == "decision@guard"
    assert "Selection gate" in (tmp_path / "a" / "bakeoff.md").read_text()
    regressions = compare(good, bad)
    assert any("strict_accuracy" in r for r in regressions)
    assert any("no longer passes" in r for r in regressions)
    assert compare(good, good) == []
    args = cli.build_parser().parse_args(
        ["compare", str(path), str(tmp_path / "b" / "bakeoff.json")])
    assert cli.dispatch(args) == 4


def test_score_builds_the_report_from_existing_runs(tmp_path):
    for name, acc in (("off", 0.9), ("on", 1.0)):
        run = tmp_path / name
        run.mkdir()
        rows = [_row(i, "workflow:a", "workflow:a" if i < acc * 40 else "kb:hr",
                     t1_ms=80.0 if name == "on" else None) for i in range(40)]
        (run / "results.jsonl").write_text("\n".join(json.dumps(r) for r in rows) + "\n")
        (run / "meta.json").write_text("{}")
    args = cli.build_parser().parse_args(
        ["score", "--out", str(tmp_path / "rep"),
         "--from", f"golden:retrieval_only={tmp_path / 'off'}",
         "--from", f"golden:decision@guard={tmp_path / 'on'}",
         "--role", "decision@guard=decision_small"])
    assert cli.dispatch(args) == 0
    report = json.loads((tmp_path / "rep" / "bakeoff.json").read_text())
    assert report["gate"]["selected"] == "decision@guard"
