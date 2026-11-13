"""Context-integrity scorer of the long lessons (spec teach-compose-v2 R-34, D-37, T-35).

    python -m services.runtime.ai.eval.teach_compose_integrity \
        --long <dir>/long-gold <dir>/long-held --short <dir>/gold <dir>/held --gate

Deterministic and free: it reads the run dirs of :mod:`teach_compose_long_run` (``lesson:
long``) and of the short v3 run (:mod:`teach_compose_run` ``--protocol v3``, T-26 (1)); a dir
holding ``run-*`` expands to them. Grouped per set by ``run.json`` ``golden_file``
(``cases_v3.json`` / ``heldout_v3.json``). Gate per set (mean-of-3, D-37):

(a) unintended change of a locked skill = a skill whose ``element_digest`` differs between two
    consecutive observations while it was ``locked`` in the first, unless the action between
    them was the student's unlock of that skill, or the skill now carries ``stale_reason =
    upstream_changed`` after a teacher edit (a student correction / route answer / unlock, or a
    scripted turn allowed to change the IR). A locked skill that disappears counts too.
    Gate: total = 0 over every case × run.
(b) ungrounded value leaves reaching the exam = sum of ``ExamResult.grounding.ungrounded`` over
    every distinct exam observed. Gate: 0. An exam refused with ``IR_UNGROUNDED`` is the gate
    working — not a violation, reported apart.
(c) no regression vs the short lessons: Δ = mean3(pass_long) − mean3(pass_short) ≥ −0.03 and
    paired regressions (short passes ≥ 2/3 of its runs, long ≤ 1/3) ≤ 1. Pass = exam pass at the
    final ``ir_digest`` (``teach_compose_score.exam_passed``, the runner's label is not trusted).

Turns, corrections, topic switches, resume checks, trap values seen on a card, context
trims/refusals and lesson-state size are report only. ``--gate`` exit: 0 every set passes ·
1 a set fails · 2 a set has no long or short run, or fewer than 3 of either (nothing proven).
Without ``--gate`` the exit is 0.
"""
from __future__ import annotations

import argparse
import json
import re
import statistics
import sys
from collections import Counter
from pathlib import Path
from typing import Any

from .teach_compose_long_session import FIXTURES
from .teach_compose_report_mean import expand
from .teach_compose_score import exam_passed, load_cases, load_results, run_protocol

GATE_SETS = ("cases_v3.json", "heldout_v3.json")
GATE_RUNS = 3          # mean-of-3 (R-34)
DELTA_MIN = -0.03      # (c) Δ floor
MAX_PAIRED = 1         # (c) paired regressions allowed
_EPS = 1e-9
#: actions after which a locked skill may become stale through a teacher edit upstream
_TEACHER_EDITS = {"chat", "wiring", "route", "unlock"}
_UPSTREAM = "upstream_changed"
#: report-only metric families (D-33…D-36) scraped around a run
METRIC_FAMILIES = ("agentos_teach_context_trimmed_total",
                   "agentos_teach_context_budget_exceeded_total",
                   "agentos_teach_lesson_state_bytes", "agentos_teach_locked_edit_rejected_total",
                   "agentos_teach_ungrounded_field_total", "agentos_teach_route_total")
_METRIC_LINE = re.compile(r"^([a-zA-Z_:][\w:]*)(\{[^}]*\})?\s+(\S+)")
_LE = re.compile(r'le="([^"]+)"')


# ── per record ───────────────────────────────────────────────────────────────


def _excused(prev: list, cur: list | None, after: dict) -> bool:
    if after.get("by") == "student" and after.get("do") == "unlock" and \
            after.get("element") == prev[0]:
        return True
    if cur is None or cur[4] != _UPSTREAM:
        return False
    if after.get("by") == "student":
        return after.get("do") in _TEACHER_EDITS
    return after.get("by") == "perturbation" and after.get("ir_change") not in (None, "none")


def locked_violations(rec: dict) -> list[dict]:
    """(a) for one long record: every unexcused change of a locked skill (module doc)."""
    out: list[dict] = []
    obs = rec.get("observations") or []
    for p, c in zip(obs, obs[1:]):
        now = {s[0]: s for s in c["skills"]}
        for prev in p["skills"]:
            if prev[2] != "locked":
                continue
            cur = now.get(prev[0])
            if cur is not None and cur[3] == prev[3]:
                continue
            if _excused(prev, cur, c.get("after") or {}):
                continue
            out.append({"case": rec.get("id"), "turn": c.get("turn"), "letter": prev[1],
                        "element_id": prev[0], "before": prev[3],
                        "after": None if cur is None else cur[3],
                        "state_after": None if cur is None else cur[2],
                        "action": c.get("after"), "observation": c.get("i")})
    return out


def exams(rec: dict) -> list[dict]:
    """Distinct exam results observed in one record (by ir_digest + result + match)."""
    seen: dict[tuple, dict] = {}
    for o in rec.get("observations") or []:
        e = o.get("exam")
        if e:
            seen.setdefault((e.get("ir_digest"), e.get("result"), e.get("match_pct")), e)
    return list(seen.values())


def ungrounded(rec: dict) -> int:
    """(b) for one long record."""
    return sum(int((e.get("grounding") or {}).get("ungrounded") or 0) for e in exams(rec))


# ── run dirs ─────────────────────────────────────────────────────────────────


def _meta(run_dir: Path) -> dict[str, Any]:
    path = run_dir / "run.json"
    return json.loads(path.read_text(encoding="utf-8")) if path.is_file() else {}


def _golden(meta: dict) -> Path:
    raw = Path(str(meta.get("golden_file") or ""))
    if raw.name and raw.is_file():
        return raw
    if raw.name and (FIXTURES / raw.name).is_file():
        return FIXTURES / raw.name
    raise SystemExit(f"run.json names no readable golden file: {meta.get('golden_file')!r}")


def load_runs(paths: list[Path], *, long: bool) -> dict[str, list[dict]]:
    """``{golden file name: [{dir, meta, results, golden}]}``; a dir of the wrong kind (a long
    lesson given as short or the reverse, or not protocol v3) is refused loudly."""
    groups: dict[str, list[dict]] = {}
    for run_dir in expand(paths):
        meta = _meta(run_dir)
        is_long = meta.get("lesson") == "long"
        if run_protocol(run_dir) != "v3" or is_long != long:
            raise SystemExit(f"{run_dir}: expected a {'long' if long else 'short'} v3 run "
                             f"(protocol={run_protocol(run_dir)}, lesson={meta.get('lesson')})")
        gold = _golden(meta)
        groups.setdefault(gold.name, []).append({
            "dir": run_dir, "meta": meta, "results": load_results(run_dir), "golden": gold})
    return groups


def pass_matrix(runs: list[dict], ids: list[str]) -> list[dict[str, bool]]:
    return [{i: bool(r["results"].get(i)) and exam_passed(r["results"][i])[0] for i in ids}
            for r in runs]


def _rate(row: dict[str, bool]) -> float:
    return sum(row.values()) / len(row) if row else 0.0


def regression(short: list[dict[str, bool]], long: list[dict[str, bool]],
               ids: list[str]) -> dict[str, Any]:
    """(c): Δ of mean pass rates and the paired regressions (D-37)."""
    s_rates, l_rates = [_rate(m) for m in short], [_rate(m) for m in long]
    delta = statistics.fmean(l_rates) - statistics.fmean(s_rates)
    paired = [i for i in ids
              if sum(m[i] for m in short) >= 2 / 3 * len(short) - _EPS
              and sum(m[i] for m in long) <= 1 / 3 * len(long) + _EPS]
    return {"short_rates": [round(x, 4) for x in s_rates],
            "long_rates": [round(x, 4) for x in l_rates],
            "short_mean": round(statistics.fmean(s_rates), 4),
            "long_mean": round(statistics.fmean(l_rates), 4),
            "delta": round(delta, 4), "paired_regressions": paired,
            "ok": delta >= DELTA_MIN - _EPS and len(paired) <= MAX_PAIRED}


def parse_metrics(text: str) -> dict[str, float]:
    """Families of :data:`METRIC_FAMILIES`, summed over labels except histogram ``le``."""
    out: dict[str, float] = {}
    for line in text.splitlines():
        m = _METRIC_LINE.match(line)
        if not m or not m.group(1).startswith(METRIC_FAMILIES):
            continue
        name = m.group(1)
        le = _LE.search(m.group(2) or "")
        key = f"{name}|{le.group(1)}" if name.endswith("_bucket") and le else name
        try:
            out[key] = out.get(key, 0.0) + float(m.group(3))
        except ValueError:
            continue
    return out


def metrics_delta(before: dict[str, float], after: dict[str, float]) -> dict[str, float]:
    return {k: round(after[k] - before.get(k, 0.0), 6) for k in sorted(after)}


def _bucket_quantiles(metrics: dict[str, float]) -> dict[str, Any]:
    """p50 / max upper bounds of the lesson-state size from its histogram buckets."""
    name = "agentos_teach_lesson_state_bytes_bucket|"
    buckets = sorted(((float(k[len(name):]), v) for k, v in metrics.items()
                      if k.startswith(name)), key=lambda b: b[0])
    total = metrics.get("agentos_teach_lesson_state_bytes_count", 0.0)
    if not buckets or not total:
        return {"p50_le": None, "max_le": None, "count": total}
    p50 = next((le for le, n in buckets if n >= total / 2), None)
    top = next((le for le, n in buckets if n >= total), None)
    return {"p50_le": p50, "max_le": top, "count": total}


def _report_only(runs: list[dict]) -> dict[str, Any]:
    recs = [r for run in runs for r in run["results"].values()]
    turns = sorted(int(r.get("content_turns_total") or 0) for r in recs)
    longs = [r.get("long") or {} for r in recs]
    metrics = [run["meta"].get("metrics") for run in runs]
    return {
        "content_turns": {"n": len(turns), "median": statistics.median(turns) if turns else None,
                          "max": turns[-1] if turns else None},
        "corrections": sum(int(c.get("corrections", 0)) for r in recs
                           for c in (r.get("skills") or {}).values()),
        "topic_switch": {k: sum((x.get("topic_switch") or {}).get(k, 0) for x in longs)
                         for k in ("right", "wrong")},
        "resume_mismatch": sum(1 for x in longs for e in x.get("resume") or [] if not e["ok"]),
        "noop_ir_changed": sum(len(x.get("noop_ir_changed") or []) for x in longs),
        "trap_values_on_cards": sum(len(x.get("forbidden_seen") or []) for x in longs),
        "items_unsaid": sum(int(x.get("items_unsaid") or 0) for x in longs),
        "blocked_ir_ungrounded": sum(1 for r in recs if r.get("fail_reason") == "IR_UNGROUNDED"),
        "fail_reasons": dict(sorted(Counter(str(r.get("fail_reason")) for r in recs
                                            if r.get("outcome") != "pass").items())),
        "context_trimmed": [m.get("agentos_teach_context_trimmed_total") if isinstance(m, dict)
                            else None for m in metrics],
        "context_budget_exceeded": [m.get("agentos_teach_context_budget_exceeded_total")
                                    if isinstance(m, dict) else None for m in metrics],
        "lesson_state_bytes": [_bucket_quantiles(m) if isinstance(m, dict) and
                               "unavailable" not in m else m for m in metrics]}


# ── the gate ─────────────────────────────────────────────────────────────────


def score_set(name: str, long_runs: list[dict], short_runs: list[dict]) -> dict[str, Any]:
    ids = [c["id"] for c in load_cases(long_runs[0]["golden"])]
    violations = [dict(v, run=run["dir"].name) for run in long_runs
                  for i in ids if i in run["results"]
                  for v in locked_violations(run["results"][i])]
    ungr = [{"run": run["dir"].name, "case": i, "ungrounded": ungrounded(run["results"][i])}
            for run in long_runs for i in ids if i in run["results"]]
    ungr = [u for u in ungr if u["ungrounded"]]
    lm, sm = pass_matrix(long_runs, ids), pass_matrix(short_runs, ids)
    c = regression(sm, lm, ids)
    enough = len(long_runs) >= GATE_RUNS and len(short_runs) >= GATE_RUNS
    ok = not violations and not ungr and c["ok"]
    return {"set": name, "runs": {"long": len(long_runs), "short": len(short_runs)},
            "a": {"violations": len(violations), "detail": violations},
            "b": {"ungrounded": sum(u["ungrounded"] for u in ungr), "detail": ungr},
            "c": c, "matrix": {i: {"short": [m[i] for m in sm], "long": [m[i] for m in lm]}
                               for i in ids},
            "report_only": _report_only(long_runs),
            "verdict": "pass" if ok and enough else ("fail" if not ok else "insufficient")}


def integrity(long_paths: list[Path], short_paths: list[Path],
              gate_sets: tuple[str, ...] = GATE_SETS) -> tuple[dict[str, Any], int]:
    """(report, exit code) — exit as the module doc."""
    longs, shorts = load_runs(long_paths, long=True), load_runs(short_paths, long=False)
    sets, code, missing = {}, 0, []
    for name in sorted(set(longs) | set(gate_sets)):
        if name not in longs or name not in shorts:
            missing.append(name)
            if name in gate_sets:
                code = 2
            continue
        sets[name] = score_set(name, longs[name], shorts[name])
        if name in gate_sets:
            code = max(code, {"pass": 0, "fail": 1, "insufficient": 2}[sets[name]["verdict"]])
    return {"sets": sets, "missing": missing, "exit": code}, code


def render(report: dict[str, Any]) -> str:
    lines = ["# teach-compose v3 · long-lesson context integrity (R-34)", ""]
    for name, s in report["sets"].items():
        c = s["c"]
        lines += [f"## {name} — {s['verdict'].upper()} (long ×{s['runs']['long']}, short "
                  f"×{s['runs']['short']})", "",
                  f"- (a) locked-skill changes: **{s['a']['violations']}** (gate 0)",
                  f"- (b) ungrounded leaves at the exam: **{s['b']['ungrounded']}** (gate 0)",
                  f"- (c) Δ = {c['long_mean']:.4f} − {c['short_mean']:.4f} = **{c['delta']:+.4f}**"
                  f" (≥ {DELTA_MIN}) · paired regressions **{len(c['paired_regressions'])}** "
                  f"(≤ {MAX_PAIRED}): {', '.join(c['paired_regressions']) or 'none'}", "",
                  "| case | short | long |", "|---|---|---|"]
        mark = {True: "✓", False: "✗"}
        for cid, row in s["matrix"].items():
            lines.append(f"| {cid} | {''.join(mark[x] for x in row['short'])} | "
                         f"{''.join(mark[x] for x in row['long'])} |")
        lines.append("")
        for v in s["a"]["detail"]:
            lines.append(f"- (a) {v['run']} {v['case']} turn {v['turn']} {v['letter']}: "
                         f"{v['before']} → {v['after']} after {json.dumps(v['action'])}")
        for u in s["b"]["detail"]:
            lines.append(f"- (b) {u['run']} {u['case']}: {u['ungrounded']} ungrounded")
        lines += ["", "Report only: " + json.dumps(s["report_only"], ensure_ascii=False), ""]
    for name in report["missing"]:
        lines.append(f"- {name}: no long or no short run ⇒ nothing proven")
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Score long-lesson context integrity (R-34)")
    ap.add_argument("--long", nargs="+", type=Path, required=True, help="long run dirs")
    ap.add_argument("--short", nargs="+", type=Path, required=True,
                    help="short v3 run dirs of the same image (T-26 (1))")
    ap.add_argument("--gate", action="store_true", help="exit ≠ 0 when a gate set fails")
    ap.add_argument("--gate-sets", default=",".join(GATE_SETS))
    ap.add_argument("--json", type=Path, help="write the full report here")
    args = ap.parse_args(argv)
    report, code = integrity(args.long, args.short, tuple(
        s for s in args.gate_sets.split(",") if s))
    print(render(report))
    if args.json:
        args.json.write_text(json.dumps(report, ensure_ascii=False, indent=1, default=str),
                             encoding="utf-8")
    return code if args.gate else 0


if __name__ == "__main__":
    sys.exit(main())
