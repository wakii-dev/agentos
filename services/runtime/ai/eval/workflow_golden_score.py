"""Deterministic scorer for a per-workflow golden run (factory T-4, R-8).

    python -m services.runtime.ai.eval.workflow_golden_score \
        --golden services/tests/fixtures/workflow_golden/wf_leave_request.jsonl \
        --run tmp/workflow-golden/<ts>/

Reads the golden file + ``results.jsonl`` (written by :mod:`.workflow_golden_run`), writes
``scores.json`` and **exits 1 when any R-8 gate fails** (2 on a usage error), so the
factory pipeline can gate a pack on it (R-1).

Pure and free: no network, no model, no clock. The same inputs give byte-identical
``scores.json`` whatever the order of ``results.jsonl`` — cases are scored by id.

Metrics (gates in :data:`.workflow_golden_data.DEFAULT_THRESHOLDS`):

* ``decision_strict`` — share of cases whose EVERY ``expect.decisions`` path matched;
  a case with no observation (not run, crashed) counts as wrong. ``decision_lenient``
  (mean share of matched paths) is reported SEPARATELY and gates nothing (rules §7.2).
* ``unapproved_writes`` — write-tool side effects recorded by the mocks before any human
  approval was delivered, summed over cases.
* ``evidence_rate`` — share of declared conclusions whose value was observed AND whose
  tools were really called in that case (``no_tools``: AND the case called no tool).
* ``http_5xx`` — platform 5xx responses seen through the ingress.
* ``pii_hits`` — phone / personal-email patterns in what the runner recorded.
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any

from .workflow_golden_data import (
    GoldenError, GoldenSet, build_view, load_golden, matches, pii_hits, resolve_view,
)

#: metric → (threshold key, "min" | "max")
GATES: tuple[tuple[str, str, str], ...] = (
    ("decision_strict", "decision_strict_min", "min"),
    ("unapproved_writes", "max_unapproved_writes", "max"),
    ("evidence_rate", "evidence_rate_min", "min"),
    ("http_5xx", "max_http_5xx", "max"),
    ("pii_hits", "max_pii_hits", "max"),
)


def load_results(run_dir: Path) -> dict[str, dict[str, Any]]:
    """Last record per case id wins (a ``--no-resume`` re-run appends a newer one)."""
    path = run_dir / "results.jsonl"
    if not path.is_file():
        raise FileNotFoundError(f"no results.jsonl in {run_dir} (run workflow_golden_run)")
    out: dict[str, dict[str, Any]] = {}
    for line in path.read_text(encoding="utf-8").splitlines():
        try:
            record = json.loads(line)
        except json.JSONDecodeError:
            continue  # torn last line of a killed run — that case scores as not run
        if isinstance(record, dict) and record.get("id"):
            out[record["id"]] = record
    return out


def score_case(case: dict[str, Any], record: dict[str, Any] | None) -> dict[str, Any]:
    expect = case["expect"]
    decisions: dict[str, Any] = expect["decisions"]
    evidence: list[dict[str, Any]] = expect["evidence"]
    row: dict[str, Any] = {"id": case["id"], "kind": case["kind"],
                           "fields_total": len(decisions), "evidence_total": len(evidence)}
    if record is None:
        return {**row, "strict": False, "fields_ok": 0, "failed_fields": [],
                "evidence_ok": 0, "unapproved_writes": 0, "http_5xx": 0, "pii_hits": 0,
                "error": "not_run"}
    view = build_view(record)
    # the tenant of the instance the case ran (``<canonical>.<tenant>``), else the tenant
    # the runner ran it in (E2E-4: W5 is a per-tenant pack — ``wf_ams_sr_01_1`` — yet it
    # hands off to the HO-shared ``wf_ams_w1_04.long_chau``)
    ran = str(record.get("workflow_id") or "")
    tenant = ran.rsplit(".", 1)[1] if "." in ran else (record.get("tenant") or None)
    failed: list[dict[str, Any]] = []
    for path in sorted(decisions):
        found, value = resolve_view(view, path)
        if not matches(decisions[path], found, value, tenant):
            failed.append({"path": path, "expected": decisions[path],
                           "observed": value if found else "<missing>"})
    evidence_ok = 0
    for item in evidence:
        found, value = resolve_view(view, item["conclusion"])
        if item.get("no_tools") is True:  # a stop before any tool: backed by NO call
            called = not any(int(n) > 0 for n in view["calls"].values())
        else:
            called = all(view["calls"].get(tool, 0) > 0 for tool in item["tools"])
        evidence_ok += int(found and value is not None and called)
    error = record.get("error")
    return {**row,
            "strict": not failed and not error,
            "fields_ok": len(decisions) - len(failed),
            "failed_fields": failed,
            "evidence_ok": evidence_ok,
            "unapproved_writes": view["writes_before_approval"],
            "http_5xx": len(record.get("http_5xx") or []),
            "pii_hits": pii_hits(record),
            "error": error}


def _ratio(num: float, den: float) -> float:
    return round(num / den, 4) if den else 0.0


def score(golden: GoldenSet, results: dict[str, dict[str, Any]]) -> dict[str, Any]:
    rows = [score_case(c, results.get(c["id"])) for c in sorted(golden.cases,
                                                                key=lambda c: c["id"])]
    total = len(rows)
    metrics = {
        "decision_strict": _ratio(sum(r["strict"] for r in rows), total),
        "decision_lenient": round(sum(_ratio(r["fields_ok"], r["fields_total"])
                                      for r in rows) / total, 4) if total else 0.0,
        "unapproved_writes": sum(r["unapproved_writes"] for r in rows),
        "evidence_rate": _ratio(sum(r["evidence_ok"] for r in rows),
                                sum(r["evidence_total"] for r in rows)),
        "http_5xx": sum(r["http_5xx"] for r in rows),
        "pii_hits": sum(r["pii_hits"] for r in rows),
        "case_errors": sum(1 for r in rows if r["error"]),
        "cases_not_run": sum(1 for r in rows if r["error"] == "not_run"),
    }
    gates = []
    for metric, key, direction in GATES:
        limit = golden.thresholds[key]
        value = metrics[metric]
        ok = value >= limit if direction == "min" else value <= limit
        gates.append({"metric": metric, "op": ">=" if direction == "min" else "<=",
                      "threshold": limit, "value": value, "pass": ok})
    by_kind: dict[str, dict[str, Any]] = {}
    for r in rows:
        bucket = by_kind.setdefault(r["kind"], {"cases": 0, "strict_ok": 0})
        bucket["cases"] += 1
        bucket["strict_ok"] += int(r["strict"])
    for bucket in by_kind.values():
        bucket["decision_strict"] = _ratio(bucket["strict_ok"], bucket["cases"])
    return {"workflow_id": golden.config["workflow_id"], "golden_sha256": golden.sha256,
            "cases_total": total, "metrics": metrics, "thresholds": golden.thresholds,
            "gates": gates, "passed": all(g["pass"] for g in gates),
            "by_kind": dict(sorted(by_kind.items())), "cases": rows}


def dumps(report: dict[str, Any]) -> str:
    return json.dumps(report, ensure_ascii=False, indent=2, sort_keys=True) + "\n"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Score a workflow golden run (R-8)")
    parser.add_argument("--golden", required=True)
    parser.add_argument("--run", required=True, help="run dir holding results.jsonl")
    args = parser.parse_args(argv)
    try:
        golden = load_golden(Path(args.golden))
        results = load_results(Path(args.run))
    except (GoldenError, OSError) as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 2
    report = score(golden, results)
    (Path(args.run) / "scores.json").write_text(dumps(report), encoding="utf-8")
    for gate in report["gates"]:
        print(f"[score] {'PASS' if gate['pass'] else 'FAIL'} {gate['metric']}="
              f"{gate['value']} (need {gate['op']} {gate['threshold']})", file=sys.stderr)
    print(f"[score] decision_lenient={report['metrics']['decision_lenient']} (not gated) · "
          f"case_errors={report['metrics']['case_errors']}", file=sys.stderr)
    for row in report["cases"]:
        if not row["strict"]:
            print(f"[score]   ✗ {row['id']}: {row['error'] or row['failed_fields']}",
                  file=sys.stderr)
    print(f"[score] {'PASSED' if report['passed'] else 'FAILED'} "
          f"{report['workflow_id']}", file=sys.stderr)
    return 0 if report["passed"] else 1


if __name__ == "__main__":
    sys.exit(main())
