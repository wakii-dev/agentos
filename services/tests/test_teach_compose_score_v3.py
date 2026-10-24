"""Golden v3 scorer + mean report (spec teach-compose-v2 T-24, R-24) — offline records.

Pins: a case passes ⇔ the stored loop view shows the exam ``pass`` at its final
``ir_digest`` (the runner's label is not trusted); a missing record is ``not_run``; an aborted
case fails and is counted apart; turns / clicks / corrections are report-only (huge counts never
fail a case and the gate code does not read them); ``--mean --gate v3`` exits 0 / 1 / 2 on
mean ≥ 0.90 AND min ≥ 0.87 per set (both sets required), and a one-shot (protocol v2) run in
the same call never gates.
"""
from __future__ import annotations

import ast
import inspect
import json
from pathlib import Path

from services.runtime.ai.eval import teach_compose_report as report
from services.runtime.ai.eval import teach_compose_score as score

FIX = Path(__file__).resolve().parent / "fixtures" / "teach_compose_golden"
GOLD, HOLD = FIX / "cases_v3.json", FIX / "heldout_v3.json"
CASES, HELD = score.load_cases(GOLD), score.load_cases(HOLD)
D1, D2 = "a" * 64, "b" * 64


def _rec(cid: str, ok: bool = True, *, digest: str = D1, turns: int = 5, status: str = "ok",
         reason: str | None = None) -> dict:
    exam = {"result": "pass" if ok else "fail", "ir_digest": digest, "match_pct": 100.0}
    return {"id": cid, "protocol": "v3", "status": status, "outcome": "pass" if ok else "fail",
            "fail_reason": reason, "final_view": {"phase": "ready", "ir_digest": D1,
                                                  "exam": exam, "skills": []},
            "content_turns": turns, "clicks_total": 2 * turns, "k": 3, "first_try": 2,
            "skills": {"S1": {"corrections": 1, "fallback": 1}, "S2": {"corrections": 0}},
            "exams": [{"result": "fail"}, {"result": "pass"}]}


def test_pass_needs_exam_pass_at_the_final_digest():
    case = CASES[0]
    assert score.score_case_v3(case, _rec(case["id"]))["pass"]
    stale = score.score_case_v3(case, _rec(case["id"], digest=D2))
    assert not stale["pass"] and "older ir_digest" in stale["failed"][0]["detail"]
    lie = _rec(case["id"], ok=False)
    lie["outcome"] = "pass"  # the runner's label is not trusted
    assert not score.score_case_v3(case, lie)["pass"]
    assert score.score_case_v3(case, None)["failed"][0]["check"] == "not_run"
    no_view = {**_rec(case["id"]), "final_view": None, "fail_reason": "HTTP_500"}
    assert "HTTP_500" in score.score_case_v3(case, no_view)["failed"][0]["detail"]


def test_run_rate_aborted_and_report_only_numbers():
    ids = [c["id"] for c in CASES[:4]]
    results = {ids[0]: _rec(ids[0], turns=3), ids[1]: _rec(ids[1], turns=9),
               ids[2]: _rec(ids[2], ok=False, reason="script_exhausted"),
               ids[3]: _rec(ids[3], ok=False, status="aborted", reason="aborted")}
    out = score.score_run_v3(CASES[:4], results)
    assert out["exam_pass_rate"] == 0.5 == out["strict"] and out["aborted"] == 1
    assert out["failure_causes"] == {"script_exhausted": [ids[2]], "aborted": [ids[3]]}
    ro = out["report_only"]
    assert ro["turns_to_done"] == {"n": 2, "median": 3.0, "p90": 9.0}
    assert ro["corrections_per_skill"] == round(4 / 12, 4)
    assert ro["first_try_skill_rate"] == round(8 / 12, 4)
    assert ro["first_exam_pass_rate"] == 0.0 and ro["fallback_share"] == 1.0


def test_turn_counts_never_fail_a_case_and_gates_do_not_read_them():
    case = CASES[0]
    assert score.score_case_v3(case, _rec(case["id"], turns=10_000))["pass"]
    for fn in (score.exam_passed, report.v3_gate):
        names = {n.id for n in ast.walk(ast.parse(inspect.getsource(fn)))
                 if isinstance(n, ast.Name)} | {
                 n.value for n in ast.walk(ast.parse(inspect.getsource(fn)))
                 if isinstance(n, ast.Constant) and isinstance(n.value, str)}
        assert not any(w in x for x in names for w in ("turn", "click", "correction")), fn
    verdict = inspect.getsource(score.score_case_v3).split("row[\"report\"]")[0]
    assert "turn" not in verdict and "click" not in verdict


def _run(path: Path, golden: Path, recs: list[dict], protocol: str = "v3") -> None:
    path.mkdir(parents=True)
    (path / "results.jsonl").write_text("".join(json.dumps(r, ensure_ascii=False) + "\n"
                                                for r in recs), encoding="utf-8")
    (path / "run.json").write_text(json.dumps({"protocol": protocol, "composer": "v2",
                                               "golden_file": str(golden)}), encoding="utf-8")


def _recs(cases: list[dict], fails: int) -> list[dict]:
    return [_rec(c["id"], ok=i >= fails) for i, c in enumerate(cases)]


def test_score_main_gates_on_exam_pass_rate(tmp_path):
    _run(tmp_path / "r", GOLD, _recs(CASES, 0))
    assert score.main(["--golden", str(GOLD), "--run", str(tmp_path / "r")]) == 0
    data = json.loads((tmp_path / "r" / "scores.json").read_text(encoding="utf-8"))
    assert data["protocol"] == "v3" and data["gate"] == "pass"
    _run(tmp_path / "f", GOLD, _recs(CASES, 3))  # 20/23 = 0.87 < 0.9
    assert score.main(["--golden", str(GOLD), "--run", str(tmp_path / "f")]) == 1


def test_mean_gate_v3_pass_fail_missing_and_one_shot_report_only(tmp_path, capsys):
    def make(root: Path, gold_fails: list[int], held_fails: list[int] | None) -> Path:
        for i, f in enumerate(gold_fails, 1):
            _run(root / "gold" / f"run-{i}", GOLD, _recs(CASES, f))
        for i, f in enumerate(held_fails or [], 1):
            _run(root / "held" / f"run-{i}", HOLD, _recs(HELD, f))
        return root

    def gate(root: Path, *extra: str) -> int:
        dirs = [str(p) for p in (root / "gold", root / "held") if p.exists()]
        return report.main(["--mean", *dirs, *extra, "--gate", "v3"])

    ok = make(tmp_path / "ok", [1, 2, 0], [0, 2, 1])  # gold min 21/23=.913; held min 22/24
    assert gate(ok) == 0
    out = capsys.readouterr().out
    assert "cases_v3.json: mean" in out and "PASS" in out and "Flipped cases" in out
    low = make(tmp_path / "low", [0, 0, 4], [0, 0, 0])  # gold min 19/23 = .826 < .87
    assert gate(low) == 1
    few = make(tmp_path / "few", [0, 0], [0, 0, 0])  # 2 runs prove nothing
    assert gate(few) == 1
    missing = make(tmp_path / "miss", [0, 0, 0], None)
    assert gate(missing) == 2
    assert "heldout_v3.json: no protocol-v3 run" in capsys.readouterr().out
    v2 = tmp_path / "ok" / "oneshot"  # a failing one-shot run never gates under --gate v3
    _run(v2 / "run-1", FIX / "cases_v2.json", [], protocol="v2")
    assert report.main(["--mean", str(ok / "gold"), str(ok / "held"), str(v2),
                        "--gate", "v3"]) == 0
    assert "executable-strict" in capsys.readouterr().out
