"""R-16 outcome numbers (spec teach-compose-v2 R-16, review Pass 2 R2-3) — offline.

* propose latency p50/p95 from the runner's per-case timing (and the older fallback);
* tokens per session joined from an ``ai_invocations`` export by each case's window —
  overlapping windows are reported ambiguous, never split by guess;
* rule compile coverage from the last draft (compiled rule step vs pending transform);
* the rule-phrasing runner: a perfect extractor double (the hand-written Rule IR of every
  phrasing) passes 47/47 through the REAL compile + dry run; a wrong rule fails it.
"""
from __future__ import annotations

import json
from pathlib import Path

import pytest

from services.runtime.ai.eval import teach_compose_outcome as oc
from services.runtime.ai.eval import teach_compose_report as report
from services.runtime.ai.eval.teach_compose_report_mean import r16_lines
from services.tests.test_process_ir_compile import RULE_IRS

FIX = Path(__file__).resolve().parent / "fixtures" / "teach_compose_golden"
PHRASINGS = json.loads((FIX / "rule_phrasings_v2.json").read_text(encoding="utf-8"))


def _rec(cid: str, call: float | None = None, start: str = "", end: str = "", **t) -> dict:
    timings = dict(t)
    if call is not None:
        timings["propose_call_s"] = call
    rec = {"id": cid, "timings": timings}
    if start:
        rec["window"] = {"started_at": start, "ended_at": end}
    return rec


# ── latency ──────────────────────────────────────────────────────────────────────────
def test_propose_latency_uses_the_call_timing_and_names_a_fallback():
    got = oc.propose_latency([_rec(f"c{i}", float(i)) for i in range(1, 11)])
    assert (got["n"], got["p50"], got["p95"], got["source"]) == (10, 5.5, 9.55, "propose_call_s")
    old = oc.propose_latency([_rec("a", analyze_s=10.0, propose_s=14.0), _rec("b", 2.0)])
    assert old["p50"] == 3.0 and old["source"] == "propose_s-analyze_s (1/2)"
    assert oc.propose_latency([_rec("x")])["p50"] is None


def test_latency_ratio_gate_shape():
    assert oc.latency_ratio({"p50": 30.0}, {"p50": 20.0}) == {"ratio": 1.5, "ok": True}
    assert oc.latency_ratio({"p50": 50.0}, {"p50": 20.0})["ok"] is False
    assert oc.latency_ratio({"p50": None}, {"p50": 20.0})["ok"] is None


# ── tokens ───────────────────────────────────────────────────────────────────────────
def test_tokens_join_by_window_and_overlap_is_ambiguous(tmp_path):
    csv_file = tmp_path / "inv.csv"
    csv_file.write_text(
        "created_at,feature,input_tokens,output_tokens\n"
        "2026-10-23 03:00:05+00,teach_ir.step,100,20\n"
        "2026-10-23 03:00:06+00,teach_compose.chat,50,5\n"
        "2026-10-23 03:01:05+00,teach_ir.rule,300,30\n"     # in both b and c
        "2026-10-23 04:00:00+00,teach_ir.rule,999,9\n",     # in no window
        encoding="utf-8")
    calls = oc.load_invocations(csv_file)
    results = [_rec("a", 1, "2026-10-23T03:00:00+00:00", "2026-10-23T03:00:30+00:00"),
               _rec("b", 1, "2026-10-23T03:01:00+00:00", "2026-10-23T03:01:30+00:00"),
               _rec("c", 1, "2026-10-23T03:01:02+00:00", "2026-10-23T03:01:40+00:00"),
               _rec("d", 1)]
    got = oc.session_tokens(results, calls)
    assert got["per_case"] == [{"id": "a", "total": 175, "teach_ir": 120, "calls": 2}]
    assert got["ambiguous"] == ["b", "c"]
    assert (got["cases"], got["windowed"], got["attributed"], got["mean"]) == (4, 3, 1, 175)


def test_invocation_without_a_timestamp_fails_loud(tmp_path):
    bad = tmp_path / "inv.csv"
    bad.write_text("created_at,feature,input_tokens,output_tokens\n,teach_ir.step,1,1\n",
                   encoding="utf-8")
    with pytest.raises(ValueError, match="created_at"):
        oc.load_invocations(bad)


# ── coverage ─────────────────────────────────────────────────────────────────────────
def _draft(nodes: list[dict], specs: dict) -> dict:
    return {"session": {"current_graph": {"nodes": nodes}}, "specs": specs}


def test_rule_coverage_counts_compiled_rule_steps_against_pending_transforms():
    turn1 = _draft([{"id": "stp_a", "type": "pending", "expected_kind": "transform",
                     "ir_element": "stp_a"}], {})
    final = _draft([
        {"id": "stp_a", "type": "transform", "data": {"ir_element": "stp_a"}},
        {"id": "stp_m", "type": "transform", "data": {"ir_element": "stp_m"}},     # merge only
        {"id": "stp_b", "type": "pending", "expected_kind": "transform", "ir_element": "stp_b"},
        {"id": "stp_r", "type": "pending", "expected_kind": "reconcile", "ir_element": "stp_r"},
        {"id": "src_x", "type": "fetch", "data": {"ir_element": "src_x"}}],
        {"stp_a": {"operations": [{"kind": "transform"}]},
         "stp_m": {"operations": [{"kind": "merge"}]}})
    rec = {**turn1, "final": final}                       # the LAST draft is measured
    assert oc.rule_counts(rec) == (1, 1)
    v1 = _draft([{"id": "clean_0", "type": "transform"}], {})
    assert oc.rule_counts(v1) is None
    assert oc.compile_coverage([rec, v1]) == {"compiled": 1, "pending": 1, "coverage": 0.5}


def test_report_prints_the_r16_line_beside_strict():
    scores = {"protocol": "v2", "draft_strict": 0.5, "executable_strict": 0.5, "lenient": 0.7,
              "cases": 2, "by_category": {}, "rows": [], "failure_causes": {}}
    r16 = oc.outcome([_rec("a", 4.0)])
    text = report.render(scores, "t", r16)
    assert "R-16: propose p50 4.0s" in text and "tokens/session —" in text
    assert text.index("R-16") < text.index("| category")


def test_mean_report_compares_p50_latency_of_composer_v2_to_v1():
    def group(call: float) -> list[dict]:
        return [{"results": [_rec("a", call), _rec("b", call)]}]

    lines = r16_lines({("g.json", "v1", "v2"): group(10.0), ("g.json", "v2", "v2"): group(25.0)},
                      None)
    assert any("latency p50 v2/v1 · g.json · protocol v2: 2.5 (≤ 2) ❌" in ln for ln in lines)


# ── rule phrasings: real compile + dry run behind an extractor double ────────────────
def _ir_for(case: dict, rule: dict) -> dict:
    ev = [{"turn": 0, "quote": case["phrasing"][:40]}]
    kind = "aggregate" if any("aggregate" in s for s in rule["steps"]) else "clean"
    return {"ir_version": "2.0",
            "sources": [{"id": "src_data", "name": "Bảng", "acquire": "upload",
                         "sample_file": f"{case['id']}.csv", "columns": case["columns"],
                         "evidence": ev}],
            "steps": [{"id": "stp_rule", "name": "Quy tắc", "kind": kind,
                       "inputs": ["src_data"], "rule": rule, "evidence": ev}],
            "outputs": [], "notifications": [], "approvals": [], "params": [], "questions": []}


def _double(rules: dict):
    by_phrase = {p["phrasing"]: p for p in PHRASINGS["phrasings"]}

    def extractor(turns, samples):
        case = next(c for text, c in by_phrase.items() if text in turns[0])
        return _ir_for(case, rules[case["id"]]), list(turns)
    return extractor


#: Generic gaps of the compose pipeline this runner surfaced (fx1 handoff, REQUESTS): with
#: the exact Rule IR the pipeline still holds these as pending — rp33 ``select_columns`` is
#: lowered to transform rule ``select``, which the skill-spec contract rejects in the dry
#: run; rp38 ``strip_leading_zeros`` compiles (executor alias) but the D-8 business check
#: reads the raw name against the canonical normalizer list. Fixing either turns this test
#: red on purpose — drop the id here then.
def test_perfect_extraction_passes_every_phrasing_through_the_real_dry_run():
    # rp33 (``select`` in the op contract) and rp38 (``strip_leading_zeros`` alias in D-8)
    # were pipeline gaps until fix-fx2; reverting either fix turns this red.
    got = oc.run_phrasings(PHRASINGS, _double(RULE_IRS), repeat=1)
    failed = {r["id"]: r.get("error") for r in got["runs"][0]["rows"] if not r["pass"]}
    assert failed == {}
    assert got["phrasings"] == len(PHRASINGS["phrasings"]) == 47
    assert got["mean"] == 1.0 and got["gate"] == "pass"


def test_wrong_rule_or_extractor_error_fails_the_phrasing_and_the_gate():
    keep_all = {"steps": [{"keep_rows": {"cmp": "eq", "left": {"lit": 1}, "right": {"lit": 1}}}]}
    rules = {**RULE_IRS, "rp01": keep_all}
    data = {**PHRASINGS, "phrasings": PHRASINGS["phrasings"][:2]}
    got = oc.run_phrasings(data, _double(rules), repeat=2)
    first = got["runs"][0]["rows"][0]
    assert first["id"] == "rp01" and not first["pass"] and first["error"]
    assert got["rates"] == [0.5, 0.5] and got["gate"] == "fail"

    def broken(turns, samples):
        raise RuntimeError("gateway down")
    row = oc.check_phrasing(PHRASINGS["phrasings"][0], broken, oc.run_clock("2026-10-22"))
    assert row["pass"] is False and row["error"].startswith("RuntimeError")


def test_run_clock_pins_the_fixture_run_date():
    clock = oc.run_clock("2026-10-22")
    assert clock["at"].startswith("2026-10-22T10:00") and clock["tz"]
