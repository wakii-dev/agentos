"""Report / compare teach-compose golden runs (T-12, rules §7.5).

    python -m services.runtime.ai.eval.teach_compose_report --run <run_dir>
    python -m services.runtime.ai.eval.teach_compose_report --compare <runA> <runB>

Reads each run's ``scores.json`` (written by ``teach_compose_score``); a run without one is
scored on the fly from its ``results.jsonl`` with the same golden. ``--compare`` prints the
headline delta (strict, lenient, per category), every case that flipped, and the failure
causes that grew or shrank — so a composer/prompt/model change is judged against the
previous run, not by eyeballing two reports.
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any

from .teach_compose_score import DEFAULT_GOLDEN, load_cases, load_results, score_run


def load_scores(run_dir: Path, golden: Path) -> dict[str, Any]:
    path = run_dir / "scores.json"
    if path.is_file():
        return json.loads(path.read_text(encoding="utf-8"))
    return score_run(load_cases(golden), load_results(run_dir))


def render(scores: dict[str, Any], title: str) -> str:
    lines = [f"# {title}", "",
             f"strict {scores['strict']:.4f} · lenient {scores['lenient']:.4f} · "
             f"cases {scores['cases']}", "", "| category | n | strict |", "|---|---|---|"]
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
             f"- lenient {d(a['lenient'], b['lenient'])}", ""]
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


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Report / compare teach-compose runs")
    parser.add_argument("--golden", default=DEFAULT_GOLDEN)
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--run")
    group.add_argument("--compare", nargs=2, metavar=("RUN_A", "RUN_B"))
    args = parser.parse_args(argv)
    golden = Path(args.golden)
    if args.run:
        text = render(load_scores(Path(args.run), golden), f"teach-compose · {args.run}")
        (Path(args.run) / "report.md").write_text(text + "\n", encoding="utf-8")
    else:
        ra, rb = (Path(p) for p in args.compare)
        text = compare(load_scores(ra, golden), load_scores(rb, golden), ra.name, rb.name)
    print(text)
    return 0


if __name__ == "__main__":
    sys.exit(main())
