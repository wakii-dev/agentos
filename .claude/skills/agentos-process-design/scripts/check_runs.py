#!/usr/bin/env python3
"""Test runs of a DRAFT, one per conclusion, each checked against the conclusion it must
reach (spec agentos-process-design-skill R-18; workflow-create-api #3182 OQ-11, OQ-12).

    check_runs.py --work <dir> --brief brief.json --version-id <wfv_…> [--yes]
                  [--timeout 900] [--interval 5] [--workflow-id <id>] [--profile ci]

One case per ``brief.outcomes[]``: its ``test_inputs`` (the run form's inputs, chosen by the
user) and its ``expect`` (``<step id>.<output key>[.<key or index>…]``: where the run shows
its conclusion). A run has no generic "conclusion" field — ``outcome`` only says
``completed`` or ``rejected`` — so the check compares ``code`` with the value at ``expect``
in that step's outputs (``GET /runs/<id>`` ``steps[]``, else the run's ``outputs``).

Without ``--yes``: prints the planned runs (JSON) and exits 0; nothing is started. With
``--yes`` (after the user's yes; a run acts for real on CI systems): a case without
``test_inputs`` or ``expect`` stops everything first (exit 4, no run); then ``POST /runs``
``{workflow_id, inputs, workflow_version_id}`` per case, ``GET /runs/<id>`` until the run
leaves pending / running / awaiting_* or ``--timeout``, and writes ``<work>/runs-check.json``
``{workflow_id, version_id, at, all_pass, cases: [{outcome, run_id, status, run_outcome,
outcome_ok, conclusion, failed_step, error}]}``. A case passes only when the run
``succeeded`` with ``outcome: completed`` AND the value at ``expect`` equals the code.

Exit 0 plan printed / every case passed · 1 a case did not pass · 4 bad input, API refused.
"""

from __future__ import annotations

import argparse
import json
import sys
import time
from datetime import UTC, datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from _api import ApiError, call  # noqa: E402

RUNS_CHECK = "runs-check.json"
#: a run in one of these has not finished yet (awaiting_*: a person acts in the Portal)
WAITING = {"pending", "running", "awaiting_approval", "awaiting_login"}


def cases(brief: dict) -> list[dict]:
    return [
        {
            "outcome": o["code"],
            "text": o.get("text") or "",
            "inputs": o.get("test_inputs"),
            "expect": o.get("expect"),
        }
        for o in brief.get("outcomes") or []
    ]


def missing(case: dict) -> list[str]:
    return [k for k in ("inputs", "expect") if not case.get(k) and case.get(k) != {}]


def read_path(run: dict, expect: str):
    """The value at ``<step>.<key>…`` of a run detail, or ``KeyError``."""
    step, *keys = expect.split(".")
    rows = [s for s in run.get("steps") or [] if s.get("step_id") == step]
    value = rows[-1].get("outputs") if rows else None
    if value is None:
        value = (run.get("outputs") or {}).get(step)
    if value is None:
        raise KeyError(f"bước {step} không có kết quả")
    for k in keys:
        if isinstance(value, list) and k.isdigit() and int(k) < len(value):
            value = value[int(k)]
        elif isinstance(value, dict) and k in value:
            value = value[k]
        else:
            raise KeyError(f"không có {k} trong kết quả của {step}")
    return value


def verdict(case: dict, run: dict) -> dict:
    status, run_outcome = run.get("status"), run.get("outcome")
    failed = next((s for s in run.get("steps") or [] if s.get("status") == "failed"), None)
    row = {
        "outcome": case["outcome"],
        "run_id": run.get("run_id"),
        "status": status,
        "run_outcome": run_outcome,
        "outcome_ok": False,
        "conclusion": None,
        "failed_step": (failed or {}).get("step_id"),
        "error": (failed or {}).get("error") or run.get("error"),
    }
    if status in WAITING:
        return {**row, "error": row["error"] or f"chưa xong (còn {status}) khi hết giờ chờ"}
    try:
        row["conclusion"] = read_path(run, case["expect"])
    except KeyError as exc:
        row["error"] = row["error"] or f"không đọc được kết luận ở {case['expect']}: {exc}"
    ok = status == "succeeded" and run_outcome == "completed"
    row["outcome_ok"] = ok and str(row["conclusion"]) == case["outcome"]
    if ok and not row["outcome_ok"] and not row["error"]:
        row["error"] = f"kết luận là {row['conclusion']!r}, mong đợi {case['outcome']!r}"
    return row


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--work", type=Path, required=True)
    ap.add_argument("--brief", type=Path, required=True)
    ap.add_argument("--version-id", required=True, help="the draft's version_id (wfv_…)")
    ap.add_argument("--yes", action="store_true", help="start the runs (after the user's yes)")
    ap.add_argument("--timeout", type=float, default=900.0, help="seconds to wait in all")
    ap.add_argument("--interval", type=float, default=5.0, help="seconds between reads")
    ap.add_argument("--workflow-id", help="default: the id of the dry run, else <wf_id>.<tenant>")
    ap.add_argument("--profile")
    a = ap.parse_args(argv)
    try:
        brief = json.loads(a.brief.read_text(encoding="utf-8"))
        meta = json.loads((a.work / "collect.json").read_text(encoding="utf-8"))
        dry_path = a.work / "dryrun.json"
        dry = json.loads(dry_path.read_text(encoding="utf-8")) if dry_path.is_file() else None
        wf = a.workflow_id or (dry or {}).get("workflow_id") or f"{brief['wf_id']}.{meta['tenant']}"
        todo = cases(brief)
    except (OSError, ValueError, KeyError) as exc:
        print(f"check_runs: {exc}", file=sys.stderr)
        return 4
    plan = {
        "workflow_id": wf,
        "version_id": a.version_id,
        "runs": [
            {
                "outcome": c["outcome"],
                "body": {
                    "workflow_id": wf,
                    "inputs": c["inputs"],
                    "workflow_version_id": a.version_id,
                },
                "expect": c["expect"],
                "missing": missing(c),
            }
            for c in todo
        ],
    }
    if not a.yes:
        print(json.dumps(plan, ensure_ascii=False, indent=1))
        return 0
    if gaps := [f"{c['outcome']}: thiếu {', '.join(missing(c))}" for c in todo if missing(c)]:
        print(f"check_runs: chưa đủ ca thử, không chạy gì — {'; '.join(gaps)}", file=sys.stderr)
        return 4
    rows: dict[str, dict] = {}
    started: dict[str, str] = {}
    for c in todo:
        body = {"workflow_id": wf, "inputs": c["inputs"], "workflow_version_id": a.version_id}
        try:
            started[c["outcome"]] = call("POST", "/runs", body=body, write=True, profile=a.profile)[
                "run_id"
            ]
        except (ApiError, KeyError, TypeError) as exc:
            rows[c["outcome"]] = {
                "outcome": c["outcome"],
                "run_id": None,
                "status": None,
                "run_outcome": None,
                "outcome_ok": False,
                "conclusion": None,
                "failed_step": None,
                "error": f"không chạy được: {exc}",
            }
    last: dict[str, dict] = {}
    deadline = time.monotonic() + a.timeout
    while True:
        try:
            for name, rid in started.items():
                if name not in last or last[name].get("status") in WAITING:
                    last[name] = call("GET", f"/runs/{rid}", profile=a.profile)
        except ApiError as exc:
            print(f"check_runs: {exc}", file=sys.stderr)
            return 4
        if all(r.get("status") not in WAITING for r in last.values()):
            break
        if time.monotonic() >= deadline:
            break
        time.sleep(a.interval)
    for c in todo:
        if c["outcome"] in last:
            rows[c["outcome"]] = verdict(c, last[c["outcome"]])
    ordered = [rows[c["outcome"]] for c in todo]
    report = {
        "workflow_id": wf,
        "version_id": a.version_id,
        "at": datetime.now(UTC).isoformat(timespec="seconds"),
        "all_pass": bool(ordered) and all(r["outcome_ok"] for r in ordered),
        "cases": ordered,
    }
    (a.work / RUNS_CHECK).write_text(
        json.dumps(report, ensure_ascii=False, indent=1) + "\n", encoding="utf-8"
    )
    print(
        json.dumps(
            {
                "runs_check": str(a.work / RUNS_CHECK),
                "all_pass": report["all_pass"],
                "passed": sum(r["outcome_ok"] for r in ordered),
                "cases": len(ordered),
            },
            ensure_ascii=False,
        )
    )
    return 0 if report["all_pass"] else 1


if __name__ == "__main__":
    sys.exit(main())
