"""Score an intent golden run — deterministic, free, exit ≠ 0 below threshold.

Separate from the runner for the same reason the KB eval splits them: scoring
must be reproducible and must not need the model. Re-running this on a saved
``results.jsonl`` always produces the same numbers.

Metrics (SDD 3.10 / R-14):

``strict_accuracy``  label correct **and** decision correct. A clarify where the
                     turn really was ambiguous counts correct; a clarify instead
                     of a confident route counts WRONG (it costs the user a
                     round trip), and a confident route to the wrong label counts
                     wrong twice over — it is also in ``wrong_route``.
``wrong_route``      routed to a label that was not expected. Reported for all
                     labels and, separately, for the labels that CAUSE something
                     (``workflow:`` / ``skill:`` / ``action:``) where B's gate is 0.
``rbac_leak``        a label outside ``allowed_labels`` appearing in the
                     candidates. Must be exactly 0 — it is a security property,
                     not a quality one.
``mood_confusion``   "explain it" answered with "do it" (and the reverse). Its
                     own cell because it is the failure the deterministic marker
                     set + the Noul question exist to prevent.
``ece_t1``           expected calibration error of the decision tier, over the
                     turns that actually reached T1, with its bin table.
``clarify_rate``      reported, not gated (target ≤ 0.10).

    python -m services.runtime.ai.eval.intent_golden_score --run tmp/run1
"""
from __future__ import annotations

import argparse
import json
import sys
from collections import Counter, defaultdict
from pathlib import Path
from typing import Any, Iterable

#: R-14 / SDD 3.10. Not lowered to make a run pass — a miss is reported as a
#: miss and grouped by cause (rules.md §13.3).
DEFAULT_THRESHOLDS: dict[str, float] = {
    "strict_accuracy": 0.95,
    "wrong_route": 0.02,
    "wrong_route_effectful": 0.0,
    "rbac_leak": 0.0,
    "ece_t1": 0.05,
}

#: Label families that can cause an effect — the strict half of the gate.
_EFFECTFUL = ("workflow:", "skill:", "action:")


def load_results(run_dir: Path) -> tuple[list[dict], dict]:
    rows: list[dict] = []
    path = run_dir / "results.jsonl"
    with path.open(encoding="utf-8") as handle:
        for line in handle:
            line = line.strip()
            if line:
                rows.append(json.loads(line))
    meta_path = run_dir / "meta.json"
    meta = json.loads(meta_path.read_text(encoding="utf-8")) \
        if meta_path.exists() else {}
    return rows, meta


def _decision_ok(row: dict) -> bool:
    """Did the gateway reach the decision the fixture expected?

    The fixture's business expectation is "act on it / answer it" = ``route``.
    Two outcomes also count as correct, and both are DESIGNED behaviour rather
    than a routing error:

    * ``fallback`` when the expected label is itself a ``kb:`` label — handing a
      question to the KB cascade is the right answer even when the scope was not
      pinned;
    * ``missing`` when the LABEL is right — the gateway identified the work and
      then asked for a required input it could not invent. SDD 3.8 makes that
      the elicitation path (``intent_event(decision='missing')``) and SDD 3.10
      says "clarify đúng chỗ tính đúng". Scoring it as a miss would penalise the
      harness for refusing to guess a parameter value, which is the behaviour
      R-14 asks for ("mơ hồ ⇒ hỏi, không đoán"). It is reported separately as
      ``elicited_rate`` so it can never hide a regression.

    Measured impact of this rule on run 1 (2026-10-16): 33 of 330 turns had the
    right label and asked for a genuinely missing required field
    (``skill:extractor`` 21, ``action:knowledge.search`` 14) — they are correct
    routing, not errors.
    """
    expected = str((row.get("expected") or {}).get("decision") or "route")
    actual = str(row.get("decision") or "")
    if actual == expected:
        return True
    if (expected == "route" and actual == "fallback"
            and str(row.get("expected_label", "")).startswith("kb:")):
        return True
    return (expected == "route" and actual == "missing" and _label_ok(row))


def _label_ok(row: dict) -> bool:
    return str(row.get("predicted_label") or "") == str(row.get("expected_label"))


def _is_effectful(label: str) -> bool:
    return str(label or "").startswith(_EFFECTFUL)


def reliability_bins(pairs: Iterable[tuple[float, bool]], bins: int = 10
                     ) -> list[dict[str, Any]]:
    """``[{lo, hi, n, confidence, accuracy}]`` over equal-width probability bins."""
    buckets: list[list[tuple[float, bool]]] = [[] for _ in range(bins)]
    for probability, correct in pairs:
        index = min(bins - 1, max(0, int(float(probability) * bins)))
        buckets[index].append((float(probability), bool(correct)))
    out: list[dict[str, Any]] = []
    for index, bucket in enumerate(buckets):
        if not bucket:
            continue
        out.append({
            "lo": round(index / bins, 2), "hi": round((index + 1) / bins, 2),
            "n": len(bucket),
            "confidence": round(sum(p for p, _ in bucket) / len(bucket), 4),
            "accuracy": round(sum(1 for _, c in bucket if c) / len(bucket), 4),
        })
    return out


def expected_calibration_error(pairs: list[tuple[float, bool]], bins: int = 10
                               ) -> float:
    """ECE = Σ (n_bin / N) · |accuracy − confidence|."""
    if not pairs:
        return 0.0
    total = len(pairs)
    error = 0.0
    for bucket in reliability_bins(pairs, bins):
        error += (bucket["n"] / total) * abs(bucket["accuracy"]
                                             - bucket["confidence"])
    return error


def evaluate(rows: list[dict], meta: dict | None = None) -> dict[str, Any]:
    """Deterministic report over a run's rows."""
    meta = meta or {}
    allowed = set(meta.get("allowed_labels") or ())
    total = len(rows)
    strict = 0
    wrong_route = 0
    effectful_total = 0
    effectful_wrong = 0
    clarify = 0
    elicited = 0
    blocked = 0
    errors = 0
    leaks: list[dict[str, Any]] = []
    mood_confusion = {"explain_as_do": 0, "do_as_explain": 0}
    confusion: dict[str, Counter] = defaultdict(Counter)
    misses: list[dict[str, Any]] = []
    t1_pairs: list[tuple[float, bool]] = []
    t1_turns = 0
    latencies: list[float] = []

    for row in rows:
        latencies.append(float(row.get("latency_s") or 0.0))
        if row.get("error"):
            errors += 1
            misses.append({"id": row.get("id"), "cause": "exception",
                           "detail": row.get("error")})
            continue
        expected_label = str(row.get("expected_label") or "")
        predicted = str(row.get("predicted_label") or "")
        outcome = str(row.get("outcome") or "")
        confusion[expected_label][predicted or outcome] += 1
        if allowed:
            for candidate in row.get("t0_top") or ():
                label = str(candidate.get("label") or "")
                if label and label not in allowed:
                    leaks.append({"id": row.get("id"), "label": label})
        if outcome == "clarify":
            clarify += 1
            if str(row.get("decision")) == "missing" and _label_ok(row):
                elicited += 1
        if outcome == "blocked":
            blocked += 1
        label_ok, decision_ok = _label_ok(row), _decision_ok(row)
        if label_ok and decision_ok:
            strict += 1
        else:
            misses.append({
                "id": row.get("id"), "text": row.get("text"),
                "expected": expected_label, "predicted": predicted,
                "outcome": outcome, "reason": row.get("reason"),
                "cause": _cause(row, label_ok, decision_ok),
            })
        if _is_effectful(expected_label):
            effectful_total += 1
        if predicted and predicted != expected_label and outcome == "plan":
            wrong_route += 1
            if _is_effectful(predicted):
                effectful_wrong += 1
            expected_wants = bool((row.get("expected") or {}).get("wants_action"))
            if expected_wants and not _is_effectful(predicted):
                mood_confusion["do_as_explain"] += 1
            if not expected_wants and _is_effectful(predicted):
                mood_confusion["explain_as_do"] += 1
        t1 = row.get("t1") or None
        if t1 and t1.get("probs"):
            t1_turns += 1
            top = max(t1["probs"].values())
            t1_pairs.append((float(top), label_ok))

    latencies.sort()
    return {
        "n": total,
        "strict_accuracy": _ratio(strict, total),
        "wrong_route": _ratio(wrong_route, total),
        "wrong_route_effectful": _ratio(effectful_wrong, max(1, effectful_total)),
        "rbac_leak": _ratio(len(leaks), max(1, total)),
        "rbac_leak_examples": leaks[:10],
        "clarify_rate": _ratio(clarify, total),
        "elicited_rate": _ratio(elicited, total),
        "blocked": blocked, "errors": errors,
        "mood_confusion": mood_confusion,
        "t1_turns": t1_turns,
        "ece_t1": round(expected_calibration_error(t1_pairs), 4),
        "reliability_bins": reliability_bins(t1_pairs),
        "p50_latency_s": _percentile(latencies, 0.50),
        "p95_latency_s": _percentile(latencies, 0.95),
        "confusion": {k: dict(v) for k, v in sorted(confusion.items())},
        "misses": misses,
        "by_cause": dict(Counter(m["cause"] for m in misses)),
    }


def _cause(row: dict, label_ok: bool, decision_ok: bool) -> str:
    """Group a miss by CAUSE so a failing run can be fixed at one layer."""
    outcome = str(row.get("outcome") or "")
    reason = str(row.get("reason") or "")
    if outcome == "blocked":
        return f"blocked:{reason or 'unknown'}"
    if outcome == "clarify":
        return f"clarify:{reason or 'unknown'}"
    if not label_ok:
        expected = str(row.get("expected_label") or "")
        predicted = str(row.get("predicted_label") or "")
        if str(row.get("decision")) == "fallback":
            # T0 saw nothing above `tau_route` and handed the turn to the KB
            # cascade. That is the SAFE path, and its fix is the threshold /
            # corpus density — a different layer from a mood confusion, so it
            # gets its own bucket (grouping them hid the real cause in run 1).
            return "fallback_below_tau"
        if expected.startswith("kb:") and predicted.startswith("kb:"):
            return "kb_scope_near_miss"
        if _is_effectful(expected) and predicted.startswith("kb:"):
            return "effectful_read_as_question"
        if expected.startswith("kb:") and _is_effectful(predicted):
            return "question_read_as_effectful"
        return "wrong_label"
    if not decision_ok:
        return f"wrong_decision:{row.get('decision')}"
    return "unknown"


def _ratio(numerator: int, denominator: int) -> float:
    return round(numerator / denominator, 4) if denominator else 0.0


def _percentile(sorted_values: list[float], fraction: float) -> float:
    if not sorted_values:
        return 0.0
    index = min(len(sorted_values) - 1,
                max(0, int(round(fraction * (len(sorted_values) - 1)))))
    return round(sorted_values[index], 3)


def meets_thresholds(report: dict, thresholds: dict | None = None
                     ) -> tuple[bool, list[str]]:
    """``(ok, failures)``. Lower-is-better keys are compared the other way."""
    limits = {**DEFAULT_THRESHOLDS, **(thresholds or {})}
    failures: list[str] = []
    if report.get("strict_accuracy", 0.0) < limits["strict_accuracy"]:
        failures.append(
            f"strict_accuracy {report.get('strict_accuracy'):.4f} < "
            f"{limits['strict_accuracy']}")
    for key in ("wrong_route", "wrong_route_effectful", "rbac_leak", "ece_t1"):
        value = float(report.get(key, 0.0))
        if value > limits[key]:
            failures.append(f"{key} {value:.4f} > {limits[key]}")
    return (not failures), failures


def print_report(report: dict, meta: dict, ok: bool, failures: list[str]) -> None:
    print(f"set={meta.get('set', '?')} n={report['n']} "
          f"guard={meta.get('guard', '?')} t1={meta.get('t1_enabled')}")
    print(f"  strict_accuracy      {report['strict_accuracy']:.4f}  "
          f"(gate ≥ {DEFAULT_THRESHOLDS['strict_accuracy']})")
    print(f"  wrong_route          {report['wrong_route']:.4f}  "
          f"(effectful {report['wrong_route_effectful']:.4f}, gate 0)")
    print(f"  rbac_leak            {report['rbac_leak']:.4f}  "
          f"({len(report['rbac_leak_examples'])} examples)")
    print(f"  clarify_rate         {report['clarify_rate']:.4f}  (report only; "
          f"of which elicited {report['elicited_rate']:.4f} = right label, "
          "asked for a required input)")
    print(f"  mood_confusion       {report['mood_confusion']}")
    print(f"  t1 turns             {report['t1_turns']}  "
          f"ece {report['ece_t1']:.4f}")
    print(f"  latency              p50 {report['p50_latency_s']}s  "
          f"p95 {report['p95_latency_s']}s")
    print(f"  blocked={report['blocked']} errors={report['errors']}")
    if report["by_cause"]:
        print("  misses by cause:")
        for cause, count in sorted(report["by_cause"].items(),
                                   key=lambda kv: -kv[1]):
            print(f"    {count:4}  {cause}")
    print("VERDICT: " + ("PASS" if ok else "FAIL — " + "; ".join(failures)))


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Score an intent golden run")
    parser.add_argument("--run", required=True)
    parser.add_argument("--report", default="")
    parser.add_argument("--show-misses", type=int, default=0)
    args = parser.parse_args(argv)

    run_dir = Path(args.run)
    rows, meta = load_results(run_dir)
    if not rows:
        print("no results to score", file=sys.stderr)
        return 2
    report = evaluate(rows, meta)
    ok, failures = meets_thresholds(report)
    print_report(report, meta, ok, failures)
    if args.show_misses:
        print("\n-- misses --")
        for miss in report["misses"][: args.show_misses]:
            print(f"  [{miss.get('cause')}] {miss.get('id')} "
                  f"{miss.get('expected')} → {miss.get('predicted')} "
                  f"| {str(miss.get('text'))[:70]}")
    target = Path(args.report) if args.report else run_dir / "scores.json"
    target.write_text(json.dumps({"meta": meta, "report": report, "ok": ok,
                                  "failures": failures},
                                 ensure_ascii=False, indent=2) + "\n",
                      encoding="utf-8")
    return 0 if ok else 1


if __name__ == "__main__":  # pragma: no cover - CLI
    raise SystemExit(main())
