#!/usr/bin/env python3
"""Test runs of a DRAFT, one per conclusion, each checked against the conclusion it must
reach (spec agentos-process-design-skill R-18; workflow-create-api #3182 OQ-11, OQ-12).

    check_runs.py --work <dir> --brief brief.json --version-id <wfv_…> [--yes]
                  [--run <code>=<run_id> …] [--timeout 900] [--interval 5] [--workflow-id <id>] [--profile ci]

One case per ``brief.outcomes[]``: its ``test_inputs`` (the run form's inputs, chosen by the
user) and its ``expect`` (``<step id>.<output key>[.<key or index>…]``: where the run shows
its conclusion). A run has no generic "conclusion" field — ``outcome`` only says
``completed`` or ``rejected`` — so the check compares ``code`` with the value at ``expect``
in that step's outputs (``GET /runs/<id>`` ``steps[]``, else the run's ``outputs``).

A conclusion that is an approver saying no (``"ends": "rejected"``, no ``expect``; review
#3320 P1-4): its run waits at the approval, the user rejects it in the Portal, and the case
passes when the run ends ``succeeded`` with ``outcome: rejected`` (check it with ``--run``).
No step after the approval runs, so nothing is written to a real system.

``--run approved=run_…`` (R-24) checks a run that already exists instead of starting one:
a process that reads a system which only answers company accounts cannot be started by the
password profile (409), so a person with such an account starts the same body, and the run
is checked here. The run must be of this exact draft and of the case's inputs (exit 4
otherwise). When every case has its run nothing is started, so ``--yes`` is not needed.

``brief.rule_cases`` (R-20, ``_rule_cases``) are compared with the rows of all these runs.

Otherwise, without ``--yes``: prints the planned runs (JSON) and exits 0; nothing is started. With
``--yes`` (after the user's yes; a run acts for real on CI systems): a case without
``test_inputs`` or ``expect`` stops everything first (exit 4, no run); then ``POST /runs``
``{workflow_id, inputs, workflow_version_id}`` per case, ``GET /runs/<id>`` until the run
leaves pending / running / awaiting_login, waits for an approver, or ``--timeout``, and writes ``<work>/runs-check.json``
``{workflow_id, version_id, at, all_pass, cases: [{outcome, run_id, status, run_outcome,
outcome_ok, conclusion, failed_step, error}], rules: [{id, status, seen, wrong, why}],
pending_approvals: [run ids]}``. A case passes only when the run
``succeeded`` with ``outcome: completed`` AND the value at ``expect`` equals the code;
``all_pass`` also needs no rule case that fails. A rule case no row matched is ``not_seen``:
it does not block, it is said. A run left waiting for an approver is not passed: approve it
or reject it in the Portal, then check it again with ``--run``.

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
import _stdio  # noqa: E402,F401  (UTF-8 output on Windows)
import _rule_cases  # noqa: E402
from _api import ApiError, call, same_account  # noqa: E402

RUNS_CHECK = "runs-check.json"
#: a run in one of these moves on soon: keep reading it
MOVING = {"pending", "running", "awaiting_login"}
APPROVAL = "awaiting_approval"
REJECTED = "rejected"  # ``outcomes[].ends`` and the ``outcome`` of a run an approver refused
#: words of the server's refusal when a system only answers company accounts (HTTP 409)
COMPANY_ACCOUNT = "tài khoản công ty"


def cases(brief: dict) -> list[dict]:
    return [
        {
            "outcome": o["code"],
            "text": o.get("text") or "",
            "inputs": o.get("test_inputs"),
            "expect": o.get("expect"),
            "ends": o.get("ends"),
        }
        for o in brief.get("outcomes") or []
    ]


def missing(case: dict) -> list[str]:
    need = ("inputs",) if case.get("ends") == REJECTED else ("inputs", "expect")
    return [k for k in need if not case.get(k) and case.get(k) != {}]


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


def given_runs(pairs: list[str], todo: list[dict]) -> dict[str, str]:
    out: dict[str, str] = {}
    codes = {c["outcome"] for c in todo}
    for p in pairs:
        code, _, rid = p.partition("=")
        if code not in codes or not rid:
            raise ValueError(f"--run {p!r}: cần <mã kết luận>=<run_id>, mã là {sorted(codes)}")
        out[code] = rid
    return out


def mismatch(case: dict, run: dict, wf: str, version_id: str) -> str | None:
    """Why an existing run is not a test of this case, or ``None``."""
    if run.get("workflow_id") != wf or run.get("workflow_version_id") != version_id:
        return (
            f"là lượt chạy của {run.get('workflow_id')} {run.get('workflow_version_id')}, "
            f"không phải bản nháp {version_id}"
        )
    real = run.get("inputs") or {}
    lost = [k for k, v in (case["inputs"] or {}).items() if str(real.get(k)) != str(v)]
    return f"khác đầu vào của ca thử ở {', '.join(sorted(lost))}" if lost else None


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
    if status == APPROVAL:
        hint = (
            "ca này là người duyệt từ chối: từ chối phiếu trên Portal, rồi kiểm lại bằng --run"
            if case.get("ends") == REJECTED
            else "duyệt hoặc từ chối trên Portal, rồi kiểm lại bằng --run"
        )
        return {**row, "error": f"đang chờ người duyệt: {hint}"}
    if status in MOVING:
        return {**row, "error": row["error"] or f"chưa xong (còn {status}) khi hết giờ chờ"}
    if case.get("ends") == REJECTED:  # the conclusion IS the approver's no
        row["outcome_ok"] = status == "succeeded" and run_outcome == REJECTED
        if row["outcome_ok"]:
            return {**row, "conclusion": case["outcome"]}
        why = f"lượt chạy kết thúc {status} / {run_outcome}, mong đợi người duyệt từ chối"
        return {**row, "error": row["error"] or why}
    try:
        row["conclusion"] = read_path(run, case["expect"])
    except KeyError as exc:
        row["error"] = row["error"] or f"không đọc được kết luận ở {case['expect']}: {exc}"
    ok = status == "succeeded" and run_outcome == "completed"
    row["outcome_ok"] = ok and str(row["conclusion"]) == case["outcome"]
    if ok and not row["outcome_ok"] and not row["error"]:
        row["error"] = f"kết luận là {row['conclusion']!r}, mong đợi {case['outcome']!r}"
    if run_outcome == "rejected" and not row["error"]:
        row["error"] = "người duyệt đã từ chối lượt chạy này"
    return row


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--work", type=Path, required=True)
    ap.add_argument("--brief", type=Path, required=True)
    ap.add_argument("--version-id", required=True, help="the draft's version_id (wfv_…)")
    ap.add_argument("--yes", action="store_true", help="start the runs (after the user's yes)")
    ap.add_argument(
        "--run", action="append", default=[], help="<outcome code>=<run_id>: check this run"
    )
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
        started = given_runs(a.run, todo)
        if a.yes or started:  # about to start or read runs: the account that collected
            same_account(meta.get("account"), a.profile)
    except (OSError, ValueError, KeyError, ApiError) as exc:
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
                "run_id": started.get(c["outcome"]),
            }
            for c in todo
        ],
    }
    if not a.yes and len(started) < len(todo):
        print(json.dumps(plan, ensure_ascii=False, indent=1))
        return 0
    if gaps := [f"{c['outcome']}: thiếu {', '.join(missing(c))}" for c in todo if missing(c)]:
        print(f"check_runs: chưa đủ ca thử, không chạy gì — {'; '.join(gaps)}", file=sys.stderr)
        return 4
    rows: dict[str, dict] = {}
    last: dict[str, dict] = {}
    try:
        for c in todo:
            if rid := started.get(c["outcome"]):
                last[c["outcome"]] = call("GET", f"/runs/{rid}", profile=a.profile)
                if why := mismatch(c, last[c["outcome"]], wf, a.version_id):
                    raise ValueError(f"{rid} {why}")
    except (ApiError, ValueError) as exc:  # before any run is started
        print(f"check_runs: {exc}", file=sys.stderr)
        return 4
    for c in todo:
        if c["outcome"] in started:
            continue
        body = {"workflow_id": wf, "inputs": c["inputs"], "workflow_version_id": a.version_id}
        try:
            started[c["outcome"]] = call("POST", "/runs", body=body, write=True, profile=a.profile)[
                "run_id"
            ]
        except (ApiError, KeyError, TypeError) as exc:
            hint = (
                f"; nhờ người có tài khoản công ty chạy đúng bản nháp này rồi kiểm bằng "
                f"--run {c['outcome']}=<run_id>"
                if COMPANY_ACCOUNT in str(exc)
                else ""
            )
            rows[c["outcome"]] = {
                "outcome": c["outcome"],
                "run_id": None,
                "status": None,
                "run_outcome": None,
                "outcome_ok": False,
                "conclusion": None,
                "failed_step": None,
                "error": f"không chạy được: {exc}{hint}",
            }
    deadline = time.monotonic() + a.timeout
    while True:
        try:
            for name, rid in started.items():
                if name not in last or last[name].get("status") in MOVING:
                    last[name] = call("GET", f"/runs/{rid}", profile=a.profile)
        except ApiError as exc:
            print(f"check_runs: {exc}", file=sys.stderr)
            return 4
        if all(r.get("status") not in MOVING for r in last.values()):
            break
        if time.monotonic() >= deadline:
            break
        time.sleep(a.interval)
    for c in todo:
        if c["outcome"] in last:
            rows[c["outcome"]] = verdict(c, last[c["outcome"]])
    ordered = [rows[c["outcome"]] for c in todo]
    rules = _rule_cases.check(brief.get("rule_cases") or [], list(last.values()))
    bad = [r["id"] for r in rules if r["status"] == _rule_cases.FAIL]
    waiting = [started[n] for n, r in last.items() if r.get("status") == APPROVAL]
    report = {
        "workflow_id": wf,
        "version_id": a.version_id,
        "at": datetime.now(UTC).isoformat(timespec="seconds"),
        "all_pass": bool(ordered) and all(r["outcome_ok"] for r in ordered) and not bad,
        "cases": ordered,
        "rules": rules,
        "pending_approvals": waiting,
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
                "rules_failed": bad,
                "rules_not_seen": [r["id"] for r in rules if r["status"] == _rule_cases.NOT_SEEN],
                "pending_approvals": waiting,
            },
            ensure_ascii=False,
        )
    )
    return 0 if report["all_pass"] else 1


if __name__ == "__main__":
    sys.exit(main())
