"""workflow_golden_lane.py — run ONE workflow golden through the env's ingress and score it.

Shared by the lanes that end on a workflow golden (``factory_e2e.py`` G, ``pack_golden_e2e.py``):
the runner ``services.runtime.ai.eval.workflow_golden_run`` with the env's own ingress, accounts
and certificate rule (#1567: the runner's defaults are the old kind sandbox), then the
deterministic scorer ``workflow_golden_score``. One place, so the next lane does not copy it.
"""
from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

import e2e_target as T

ROOT = Path(__file__).resolve().parents[2]


def run_and_score(golden: Path, out: Path, *, users: dict[str, str],
                  tenant: str | None = None, timeout: int = 900) -> tuple[bool, str]:
    """``(passed, detail)``. ``users`` = golden role → realm login (``--user-for``). A runner
    that exits non-zero raises (the run itself broke, nothing was scored); a scorer that
    exits non-zero is ``passed=False`` with the scorer's own verdicts as the detail."""
    py = sys.executable
    argv = [py, "-m", "services.runtime.ai.eval.workflow_golden_run", "--golden", str(golden),
            "--out", str(out), "--kube-context", T.KCTX, "--base-url", f"{T.ORIGIN}/api"]
    for role, login in users.items():
        argv += ["--user-for", f"{role}={login}"]
    if tenant:
        argv += ["--tenant", tenant]
    accounts = os.environ.get("E2E_PASSWORD_FILE", "").strip()  # guardrail-ignore: standalone E2E CLI, path only (never read here) — TD-0366
    if accounts:
        argv += ["--password-file", accounts]
    if T.DIAL_MODE == "nginx":  # unverified only on the nginx dial (e2e_target.dial_tls)
        argv.append("--insecure-tls")
    ran = subprocess.run(argv, cwd=ROOT, capture_output=True, text=True, timeout=timeout)
    if ran.returncode != 0:
        raise RuntimeError(f"workflow_golden_run exit {ran.returncode}: "
                           f"{ran.stderr.strip()[-400:]}")
    score = subprocess.run([py, "-m", "services.runtime.ai.eval.workflow_golden_score",
                            "--golden", str(golden), "--run", str(out)], cwd=ROOT,
                           capture_output=True, text=True, timeout=120)
    return score.returncode == 0, score_detail(out, score.stderr)


def score_detail(run_dir: Path, stderr: str) -> str:
    """WHY a golden scored the way it did — the scorer's own verdicts from ``scores.json``
    (failing gates, each non-strict case's error / failed fields with expected vs
    observed), not just its last stderr line (#1567: "[score] FAILED <id>" said nothing).
    No ``scores.json`` (the scorer refused the run) ⇒ every stderr line."""
    try:
        report = json.loads((run_dir / "scores.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return " | ".join(stderr.strip().splitlines()) or run_dir.name
    gates = [f"{g['metric']}={g['value']} (need {g['op']} {g['threshold']})"
             for g in report.get("gates") or [] if not g.get("pass")]
    cases = [f"{c['id']}: {c.get('error') or json.dumps(c.get('failed_fields'), ensure_ascii=False)}"
             for c in report.get("cases") or [] if not c.get("strict")]
    verdict = "PASSED" if report.get("passed") else "FAILED"
    return " | ".join([f"{verdict} {run_dir.name}", *gates, *cases])
