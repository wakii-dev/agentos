"""Mean-of-N report of the teach-compose golden (spec teach-compose-v2 D-11, R-10).

Groups run dirs by (set, composer, protocol) from each ``run.json`` and reports, per group:
draft-strict / executable-strict / lenient per run with mean, min, max and sample standard
deviation; the case × run matrix and the cases that flip between runs; plus the composer ×
protocol matrix of means (T-13 cells: gate = (v2, v2) × 3; report = (v2, v1), (v1, v2)).

Gate: each (``gate_composer``, protocol v2) group must reach mean executable-strict ≥ 0.9
AND min ≥ 0.87 over ≥ 3 runs (exit 1 otherwise); no such group ⇒ exit 2 (nothing proven, fail loud).
A protocol-v1 run has no executable-strict (the column reads ``—``).
"""
from __future__ import annotations

import json
import statistics
from pathlib import Path
from typing import Any

from .teach_compose_outcome import (
    COVERAGE_MIN, latency_ratio, outcome, render_outcome)
from .teach_compose_score import load_results, score_dir

GATE_MEAN = 0.9
GATE_MIN = 0.87
GATE_RUNS = 3  # mean-of-3 (R-10): fewer independent runs prove nothing
METRICS = ("draft_strict", "executable_strict", "lenient")


def expand(paths: list[Path]) -> list[Path]:
    """Run dirs: a dir holding ``run-*`` sub-dirs expands to them (sorted)."""
    out: list[Path] = []
    for p in paths:
        subs = sorted(d for d in p.glob("run-*") if d.is_dir())
        out += subs or [p]
    return out


def _meta(run_dir: Path) -> dict[str, Any]:
    path = run_dir / "run.json"
    return json.loads(path.read_text(encoding="utf-8")) if path.is_file() else {}


def _metrics(scores: dict[str, Any]) -> dict[str, float | None]:
    if scores.get("protocol") == "v2":
        return {m: scores[m] for m in METRICS}
    return {"draft_strict": scores["strict"], "executable_strict": None,
            "lenient": scores["lenient"]}


def stats(values: list[float]) -> dict[str, float]:
    return {"mean": round(statistics.fmean(values), 4), "min": min(values),
            "max": max(values),
            "stdev": round(statistics.stdev(values), 4) if len(values) > 1 else 0.0}


def load_groups(paths: list[Path], golden: Path) -> dict[tuple[str, str, str], list[dict]]:
    groups: dict[tuple[str, str, str], list[dict]] = {}
    for run_dir in expand(paths):
        meta = _meta(run_dir)
        gold = Path(meta["golden_file"]) if meta.get("golden_file") else golden
        if not gold.is_file():
            gold = golden
        scores = score_dir(run_dir, gold)
        key = (gold.name, str(meta.get("composer") or "unknown"), scores["protocol"])
        groups.setdefault(key, []).append({"dir": run_dir, "scores": scores,
                                           "metrics": _metrics(scores),
                                           "results": list(load_results(run_dir).values())})
    return groups


def _fmt(x: float | None) -> str:
    return "—" if x is None else f"{x:.4f}"


def render_group(key: tuple[str, str, str], runs: list[dict]) -> tuple[list[str], dict]:
    set_name, composer, protocol = key
    lines = [f"## {set_name} · composer {composer} · protocol {protocol} · {len(runs)} run(s)",
             "", "| run | draft-strict | executable-strict | lenient |", "|---|---|---|---|"]
    for r in runs:
        m = r["metrics"]
        lines.append(f"| {r['dir'].name} | {_fmt(m['draft_strict'])} | "
                     f"{_fmt(m['executable_strict'])} | {_fmt(m['lenient'])} |")
    summary: dict[str, dict[str, float] | None] = {}
    for metric in METRICS:
        vals = [r["metrics"][metric] for r in runs if r["metrics"][metric] is not None]
        summary[metric] = stats(vals) if vals else None
    for label in ("mean", "min", "max", "stdev"):
        cells = [_fmt(summary[m][label]) if summary[m] else "—" for m in METRICS]
        lines.append(f"| **{label}** | " + " | ".join(cells) + " |")
    ids = [row["id"] for row in runs[0]["scores"]["rows"]]
    verdict = [{row["id"]: row["pass"] for row in r["scores"]["rows"]} for r in runs]
    lines += ["", "| case | " + " | ".join(r["dir"].name for r in runs) + " |",
              "|---|" + "---|" * len(runs)]
    flips = []
    for cid in ids:
        marks = [v.get(cid) for v in verdict]
        if len(set(marks)) > 1:
            flips.append(cid)
        lines.append(f"| {cid} | " + " | ".join("✅" if m else "❌" for m in marks) + " |")
    lines += ["", f"Flipped cases ({len(flips)}): {', '.join(flips) or 'none'}", ""]
    return lines, {"summary": summary, "flips": flips}


def r16_lines(groups: dict[tuple[str, str, str], list[dict]],
              invocations: list[dict] | None) -> list[str]:
    """R-16 per group (all runs pooled) + the p50 latency ratio composer v2 / v1 per
    (set, protocol). Reported, not gated: R-16 is a Should (spec §Requirements)."""
    lines = ["## Outcome (R-16)", ""]
    per: dict[tuple[str, str, str], dict] = {}
    for key in sorted(groups):
        per[key] = outcome([r for run in groups[key] for r in run["results"]], invocations)
        cov = per[key]["coverage"]["coverage"]
        mark = "" if cov is None else (" ✅" if cov >= COVERAGE_MIN else " ❌")
        lines.append(f"- {key[0]} · composer {key[1]} · protocol {key[2]}: "
                     f"{render_outcome(per[key])}{mark}")
    for (set_name, composer, protocol), o in per.items():
        base = per.get((set_name, "v1", protocol))
        if composer == "v2" and base is not None:
            r = latency_ratio(o["latency"], base["latency"])
            verdict = "—" if r["ok"] is None else ("✅" if r["ok"] else "❌")
            lines.append(f"- latency p50 v2/v1 · {set_name} · protocol {protocol}: "
                         f"{r['ratio']} (≤ 2) {verdict}")
    return lines + [""]


def mean_report(paths: list[Path], golden: Path, gate_composer: str = "v2",
                invocations: list[dict] | None = None) -> tuple[str, int]:
    """(markdown report, exit code) — see the module docstring."""
    groups = load_groups(paths, golden)
    lines = ["# teach-compose golden · mean report", ""]
    matrix = ["## Composer × protocol (means)", "",
              "| set | composer | protocol | runs | draft-strict | executable-strict | "
              "lenient |", "|---|---|---|---|---|---|---|"]
    gate_lines, gated, failed = [], 0, 0
    for key in sorted(groups):
        body, info = render_group(key, groups[key])
        lines += body
        s = info["summary"]
        matrix.append(f"| {key[0]} | {key[1]} | {key[2]} | {len(groups[key])} | "
                      + " | ".join(_fmt(s[m]["mean"]) if s[m] else "—" for m in METRICS)
                      + " |")
        if key[1] == gate_composer and key[2] == "v2":
            gated += 1
            ex = s["executable_strict"]
            ok = (bool(ex) and len(groups[key]) >= GATE_RUNS and ex["mean"] >= GATE_MEAN
                  and ex["min"] >= GATE_MIN)
            failed += not ok
            gate_lines.append(f"- {key[0]}: mean {_fmt(ex and ex['mean'])} (≥ {GATE_MEAN}) · "
                              f"min {_fmt(ex and ex['min'])} (≥ {GATE_MIN}) · "
                              f"runs {len(groups[key])} (≥ {GATE_RUNS}) ⇒ {'PASS' if ok else 'FAIL'}")
    code = 2 if gated == 0 else (1 if failed else 0)
    gate_lines = gate_lines or [f"- no (composer {gate_composer}, protocol v2) run found"]
    text = "\n".join(lines + matrix + [""] + r16_lines(groups, invocations)
                     + ["## Gate (executable-strict)", ""] + gate_lines)
    return text, code


__all__ = ["GATE_MEAN", "GATE_MIN", "GATE_RUNS", "expand", "load_groups", "mean_report", "stats"]
