"""Report / compare teach-compose golden runs (T-12, rules §7.5).

    python -m services.runtime.ai.eval.teach_compose_report --run <run_dir>
    python -m services.runtime.ai.eval.teach_compose_report --compare <runA> <runB>
    python -m services.runtime.ai.eval.teach_compose_report --mean <dir> [<dir> …]

Reads each run's ``scores.json`` (written by ``teach_compose_score``); a run without one is
scored on the fly from its ``results.jsonl`` with the same golden. ``--compare`` prints the
headline delta (strict, lenient, per category), every case that flipped, and the failure
causes that grew or shrank — so a composer/prompt/model change is judged against the
previous run, not by eyeballing two reports.

``--mean … --gate v3`` (spec teach-compose-v2 T-24, R-24): protocol-v3 run dirs are scored by
exam pass rate per set; exit 1 unless every ``--gate-sets`` set has ≥ 3 runs with mean ≥ 0.90
and min ≥ 0.87, exit 2 when a set has no v3 run. Other protocols in the same call (one-shot
draft/executable-strict, R-10) are printed but never gate under ``--gate v3``.

``--mean`` (spec teach-compose-v2 D-11) takes run dirs — a dir holding ``run-1 … run-N``
expands to them — groups them by (set, composer, protocol) from each ``run.json``, and
prints per group draft-strict / executable-strict / lenient per run with mean, min, max and
sample standard deviation, the case × run matrix with the flipped cases, and the composer ×
protocol matrix. Gate (exit 1 when missed): every (composer ``--gate-composer``, protocol
v2) group has mean executable-strict ≥ 0.9 AND min ≥ 0.87; no such group ⇒ exit 2.

R-16 (``teach_compose_outcome``): ``--run`` and ``--mean`` print propose latency p50/p95,
rule compile coverage and — with ``--invocations <ai_invocations export>`` — tokens per
session beside strict; ``--mean`` adds the p50 latency ratio composer v2 / v1 (≤ 2).
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any

from .teach_compose_outcome import load_invocations, outcome, render_outcome
from .teach_compose_report_mean import (
    GATE_MEAN, GATE_MIN, GATE_RUNS, _meta, expand, mean_report, stats)
from .teach_compose_score import DEFAULT_GOLDEN, load_results, run_protocol, score_dir


def load_scores(run_dir: Path, golden: Path) -> dict[str, Any]:
    path = run_dir / "scores.json"
    if path.is_file():
        return json.loads(path.read_text(encoding="utf-8"))
    return score_dir(run_dir, golden)


def render(scores: dict[str, Any], title: str, r16: dict[str, Any] | None = None) -> str:
    if scores.get("protocol") == "v3":
        head = (f"exam-pass {scores['exam_pass_rate']:.4f} · aborted {scores['aborted']} · "
                f"report-only {json.dumps(scores['report_only'], ensure_ascii=False)}")
    elif scores.get("protocol") == "v2":
        head = (f"draft-strict {scores['draft_strict']:.4f} · executable-strict "
                f"{scores['executable_strict']:.4f} · lenient {scores['lenient']:.4f}")
    else:
        head = f"strict {scores['strict']:.4f} · lenient {scores['lenient']:.4f}"
    lines = [f"# {title}", "", f"{head} · cases {scores['cases']}", ""]
    if r16 is not None:  # spec R-16: the outcome numbers printed beside strict
        lines += [render_outcome(r16), ""]
    lines += ["| category | n | strict |", "|---|---|---|"]
    for cat, row in scores["by_category"].items():
        lines.append(f"| {cat} | {row['n']} | {row['strict']:.4f} |")
    lines += ["", "| case | pass | partial | failed checks |", "|---|---|---|---|"]
    for r in scores["rows"]:
        failed = "; ".join(f"{f['check']} ({f['detail']})" for f in r["failed"])
        lines.append(f"| {r['id']} | {'✅' if r['pass'] else '❌'} | {r['partial']:.2f} | "
                     f"{failed} |")
    lines += ["", "## Failure causes", ""]
    for cause, ids in scores["failure_causes"].items():
        lines.append(f"- **{cause}** ×{len(ids)}: {', '.join(ids)}")
    return "\n".join(lines)


def compare(a: dict[str, Any], b: dict[str, Any], name_a: str, name_b: str) -> str:
    def d(x: float, y: float) -> str:
        return f"{x:.4f} → {y:.4f} ({y - x:+.4f})"

    lines = [f"# Compare {name_a} → {name_b}", "",
             f"- strict {d(a['strict'], b['strict'])}",
             f"- lenient {d(a['lenient'], b['lenient'])}"]
    for key in ("draft_strict", "executable_strict"):
        if key in a and key in b:
            lines.append(f"- {key} {d(a[key], b[key])}")
    lines.append("")
    for cat in sorted(set(a["by_category"]) | set(b["by_category"])):
        sa = a["by_category"].get(cat, {}).get("strict", 0.0)
        sb = b["by_category"].get(cat, {}).get("strict", 0.0)
        lines.append(f"- {cat}: {d(sa, sb)}")
    rows_a = {r["id"]: r for r in a["rows"]}
    flips = [(r["id"], rows_a[r["id"]]["pass"], r["pass"]) for r in b["rows"]
             if r["id"] in rows_a and rows_a[r["id"]]["pass"] != r["pass"]]
    lines += ["", "## Flipped cases", ""]
    lines += [f"- {cid}: {'✅' if pa else '❌'} → {'✅' if pb else '❌'}"
              for cid, pa, pb in flips] or ["- none"]
    lines += ["", "## Failure causes (count A → B)", ""]
    ca, cb = a["failure_causes"], b["failure_causes"]
    for cause in sorted(set(ca) | set(cb)):
        na, nb = len(ca.get(cause, [])), len(cb.get(cause, []))
        if na != nb:
            lines.append(f"- {cause}: {na} → {nb}")
    return "\n".join(lines)


# ── protocol v3 mean-of-N (spec teach-compose-v2 T-24, R-24) ─────────────────

V3_GATE_SETS = ("cases_v3.json", "heldout_v3.json")


def split_v3(paths: list[Path]) -> tuple[list[Path], list[Path]]:
    """(v3 run dirs, other run dirs) after ``run-*`` expansion, by each ``run.json``."""
    v3, other = [], []
    for run_dir in expand(paths):
        (v3 if run_protocol(run_dir) == "v3" else other).append(run_dir)
    return v3, other


def v3_gate(rates: list[float]) -> bool:
    """R-24 gate on the exam pass rate ONLY: ≥ 3 runs, mean ≥ 0.90, min ≥ 0.87."""
    return (len(rates) >= GATE_RUNS and stats(rates)["mean"] >= GATE_MEAN
            and min(rates) >= GATE_MIN)


def v3_mean_report(dirs: list[Path], golden: Path,
                   gate_sets: tuple[str, ...] = V3_GATE_SETS) -> tuple[list[str], int]:
    """(markdown lines, exit code): 0 every gate set passes · 1 one fails · 2 a gate set has
    no v3 run (nothing proven, fail loud)."""
    groups: dict[str, list[tuple[Path, dict]]] = {}
    for run_dir in dirs:
        meta = _meta(run_dir)
        gold = Path(meta["golden_file"]) if meta.get("golden_file") else golden
        groups.setdefault(gold.name, []).append((run_dir, score_dir(run_dir, gold, "v3")))
    lines = ["# teach-compose golden v3 · mean report (exam pass rate)", ""]
    gate_lines, code = [], 0
    for name in sorted(groups):
        runs = groups[name]
        rates = [sc["exam_pass_rate"] for _, sc in runs]
        st = stats(rates)
        lines += [f"## {name} · protocol v3 · {len(runs)} run(s)", "",
                  "| run | exam pass | aborted | turns-to-done p50/p90 | corrections/skill | "
                  "first-try skills | first-exam pass |", "|---|---|---|---|---|---|---|"]
        for run_dir, sc in runs:
            ro = sc["report_only"]
            lines.append(f"| {run_dir.name} | {sc['exam_pass_rate']:.4f} | {sc['aborted']} | "
                         f"{ro['turns_to_done']['median']}/{ro['turns_to_done']['p90']} | "
                         f"{ro['corrections_per_skill']} | {ro['first_try_skill_rate']} | "
                         f"{ro['first_exam_pass_rate']} |")
        lines += [f"| **mean / min / max / stdev** | {st['mean']:.4f} / {st['min']:.4f} / "
                  f"{st['max']:.4f} / {st['stdev']:.4f} | | | | | |", ""]
        ids = [r["id"] for r in runs[0][1]["rows"]]
        verdict = [{r["id"]: r["pass"] for r in sc["rows"]} for _, sc in runs]
        flips = [i for i in ids if len({v.get(i) for v in verdict}) > 1]
        lines += [f"Flipped cases ({len(flips)}): {', '.join(flips) or 'none'}", ""]
        for cause, who in runs[-1][1]["failure_causes"].items():
            lines.append(f"- {runs[-1][0].name} **{cause}** ×{len(who)}: {', '.join(who)}")
        lines.append("")
        if name in gate_sets:
            ok = v3_gate(rates)
            code = max(code, 0 if ok else 1)
            gate_lines.append(f"- {name}: mean {st['mean']:.4f} (≥ {GATE_MEAN}) · min "
                              f"{st['min']:.4f} (≥ {GATE_MIN}) · runs {len(rates)} "
                              f"(≥ {GATE_RUNS}) ⇒ {'PASS' if ok else 'FAIL'}")
    for name in gate_sets:
        if name not in groups:
            code = 2
            gate_lines.append(f"- {name}: no protocol-v3 run ⇒ FAIL (nothing proven)")
    lines += ["## Gate v3 (exam pass rate only; turns/clicks/corrections are report-only)",
              ""] + gate_lines
    return lines, code


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Report / compare teach-compose runs")
    parser.add_argument("--golden", default=DEFAULT_GOLDEN)
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--run")
    group.add_argument("--compare", nargs=2, metavar=("RUN_A", "RUN_B"))
    group.add_argument("--mean", nargs="+", metavar="DIR")
    parser.add_argument("--gate-composer", default="v2")
    parser.add_argument("--gate", choices=("v2", "v3"), default="v2",
                        help="--mean: v2 = executable-strict (D-11); v3 = exam pass rate on "
                             "every --gate-sets set (R-24); the other protocol is report-only")
    parser.add_argument("--gate-sets", default=",".join(V3_GATE_SETS),
                        help="--gate v3: golden file names that must each pass")
    parser.add_argument("--out", help="--mean: also write the report here (markdown)")
    parser.add_argument("--invocations", help="R-16 tokens/session: ai_invocations export "
                                              "(CSV with header, or .jsonl) of the run window")
    args = parser.parse_args(argv)
    golden = Path(args.golden)
    calls = load_invocations(Path(args.invocations)) if args.invocations else None
    if args.mean:
        v3_dirs, other = split_v3([Path(p) for p in args.mean])
        text, code = mean_report(other, golden, args.gate_composer, invocations=calls) \
            if other else ("", 2)
        if v3_dirs or args.gate == "v3":
            v3_lines, v3_code = v3_mean_report(v3_dirs, golden, tuple(
                s for s in args.gate_sets.split(",") if s))
            text = "\n".join([text, ""] + v3_lines) if text else "\n".join(v3_lines)
            code = v3_code if args.gate == "v3" else code  # the other gate is report-only
        if args.out:
            Path(args.out).write_text(text + "\n", encoding="utf-8")
        print(text)
        return code
    if args.run:
        run = Path(args.run)
        r16 = outcome(list(load_results(run).values()), calls)
        text = render(load_scores(run, golden), f"teach-compose · {args.run}", r16)
        (Path(args.run) / "report.md").write_text(text + "\n", encoding="utf-8")
    else:
        ra, rb = (Path(p) for p in args.compare)
        text = compare(load_scores(ra, golden), load_scores(rb, golden), ra.name, rb.name)
    print(text)
    return 0


if __name__ == "__main__":
    sys.exit(main())
