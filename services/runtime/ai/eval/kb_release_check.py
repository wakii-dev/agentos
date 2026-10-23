"""One-command release verification for deploy day (runbook Phase 9 + 10).

Two modes, one command. **Measure** (no ``--run``) drives the six ordered steps
against a live host; **gate** (``--run <dir>``, R-15) aggregates the score/report
files already in an evidence dir into ONE PASS/FAIL against ``thresholds.yaml``
and measures nothing:

    # local kind cluster
    python -m services.runtime.ai.eval.kb_release_check

    # a real server, password out of argv, guard endpoint reachable
    KB_CHECK_PASSWORD=… python -m services.runtime.ai.eval.kb_release_check \
        --base-url https://kb.example.com/api --user finance.lead \
        --guard-base-url http://agentos-vllm-guard.agentos-infra.svc.cluster.local:8000/v1 \
        --guard-model google/gemma-4-E4B-it --out tmp/release-$(date +%F)

    # one PASS/FAIL over that evidence dir, no server needed
    python -m services.runtime.ai.eval.kb_release_check --run tmp/release-2026-10-17

Six ordered steps — ``health`` → ``auth`` → ``kb-smoke`` → ``guard-bakeoff`` →
``golden`` → ``faq-golden`` (grades ``--faq-golden-run``, :mod:`.kb_release_check_faq`) — each PASS / FAIL / SKIP with a reason, then one ``summary.json`` +
``summary.md`` an operator can attach to the release ticket. Exit ``0`` only when
every required step passed, ``1`` when one failed, ``2`` when the check could not
start (bad arguments, no password for a non-local host, unusable gate file).

This module is the **driver**: argument resolution, order, verdict, summary. The
measurements live in :mod:`.kb_release_check_steps`, and they re-implement
nothing — ``kb_golden_run`` replays, ``kb_golden_score`` grades,
``kb_golden_dialog`` owns the dialog policy, ``guard_bakeoff`` owns R-7. The gate
mode re-measures nothing either: it only reads what those tools wrote. Run
``scripts/deploy/smoke-prod.sh`` first for the infrastructure gates (pod
rollouts, worker heartbeats, UI root); this check covers what that script
cannot: whether the KB actually answers correctly, with citations, in one voice.

Environment-agnostic by construction: everything derives from ``--base-url``, so
the same command verifies the kind cluster today and the real server later. TLS
verification is disabled ONLY for the local self-signed ingress, through the
golden runner's own host allowlist — one allowlist, so pointing this at a shared
host can never silently downgrade.
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import time
from collections.abc import Mapping
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from . import kb_golden_run as runner
from . import kb_release_check_faq as faq_step
from . import kb_release_check_parity as parity
from . import kb_release_check_steps as steps
from .kb_eval_auth import (  # noqa: F401  (re-export — ONE rule, every runner)
    LOCAL_DEV_PASSWORD,
    PASSWORD_ENV,
    is_local_dev_host,
    resolve_password,
)
from .kb_release_check_steps import FAIL, PASS, SKIP, THRESHOLDS, Context, StepResult

DEFAULT_BASE_URL = runner.DEFAULT_BASE
DEFAULT_USER = "finance.lead"

#: Declarative gates for ``--run`` (R-15). Data, not code: a limit moves by
#: editing this file, and it is the only place the aggregated gate reads limits.
THRESHOLDS_PATH = Path(__file__).resolve().parent / "thresholds.yaml"

#: The third outcome of a gate. A report that is absent, a metric the report does
#: not carry, or a null observation is NOT a pass — it is "could not be checked",
#: and it fails the run unless ``--allow-missing`` says the gap is known.
NOT_CHECKABLE = "NOT_CHECKABLE"

#: The only two accepted threshold key forms: ``_max`` is a ceiling, ``_min`` a
#: floor. A key with neither suffix is a typo and fails loud (the reference
#: harness silently skipped those, which is how a gate quietly stops gating).
CEILING_SUFFIX, FLOOR_SUFFIX = "_max", "_min"

#: ``PASSWORD_ENV`` (the env var carrying the login password) and
#: ``LOCAL_DEV_PASSWORD`` (defaulted for a local dev host ONLY) are owned by
#: :mod:`.kb_eval_auth` and re-exported above, so this module and the golden
#: runner can never disagree about the credential rule (R-11).

#: Step order. Also the ``--skip`` vocabulary, so a typo fails loudly instead of
#: silently skipping nothing. ``test_kb_release_check`` pins it against
#: :func:`_steps`, so the two cannot drift.
STEP_NAMES: tuple[str, ...] = ("health", "auth", "kb-smoke", "guard-bakeoff",
                               "golden", faq_step.STEP_NAME)


def _steps() -> list[tuple[str, Any]]:
    """``(name, function)`` in execution order.

    Resolved through the module object at call time, so a test can monkeypatch an
    individual step without rebuilding the registry.
    """
    return [("health", steps.step_health), ("auth", steps.step_auth),
            ("kb-smoke", steps.step_kb_smoke),
            ("guard-bakeoff", steps.step_guard_bakeoff),
            ("golden", steps.step_golden),
            (faq_step.STEP_NAME, faq_step.step_faq_golden)]  # grades a scored run (T-12)


#: Host trust + password resolution live in :mod:`.kb_eval_auth` (one rule, every
#: eval runner imports it) and are re-exported at the import above, so
#: ``rc.is_local_dev_host`` / ``rc.resolve_password`` keep resolving unchanged.
#: ``--password`` → :data:`PASSWORD_ENV` → ``demo`` for a local dev host only; a
#: non-local host with no password raises ``ValueError`` and ``main`` turns that
#: into exit 2 before it creates the evidence dir.


# ── summary ─────────────────────────────────────────────────────────────────


def build_summary(ctx: Context, results: list[StepResult], started: str,
                  finished: str) -> dict[str, Any]:
    failed = [r.name for r in results if not r.ok]
    return {
        "verdict": "READY" if not failed else "NOT READY",
        "exit_code": 0 if not failed else 1,
        "failed_steps": failed,
        "base_url": ctx.base_url,
        "user": ctx.user,
        "tls_verify": ctx.verify,
        "guard_base_url": ctx.guard_base_url or None,
        "started_utc": started,
        "finished_utc": finished,
        "limits": {"golden": ctx.golden_limit, "multiturn": ctx.multiturn_limit,
                   "concurrency": ctx.concurrency},
        "thresholds": THRESHOLDS,
        "steps": [{"name": r.name, "status": r.status, "reason": r.reason,
                   "elapsed_s": round(r.elapsed_s, 1), "details": r.details}
                  for r in results],
    }


def render_markdown(summary: dict[str, Any]) -> str:
    """The operator-pasteable summary (release ticket / MR evidence)."""
    lines = [
        f"# KB release check — {summary['verdict']}",
        "",
        f"- Target: `{summary['base_url']}` (user `{summary['user']}`, TLS verify "
        f"{'on' if summary['tls_verify'] else 'OFF — local dev host'})",
        f"- Window: {summary['started_utc']} → {summary['finished_utc']}",
        f"- Guard endpoint: {summary['guard_base_url'] or 'not measured (step skipped)'}",
        "",
        "| Step | Status | Took | Reason |",
        "|---|---|---|---|",
    ]
    for step in summary["steps"]:
        reason = str(step["reason"]).replace("|", "\\|").replace("\n", " ")
        lines.append(f"| `{step['name']}` | **{step['status']}** | "
                     f"{step['elapsed_s']}s | {reason[:400]} |")
    lines += ["", "## Golden floors (OQ-8, B 2026-10-19)", ""]
    lines += [f"- `{key}`: {value}" for key, value in summary["thresholds"].items()]
    lines += ["", "Evidence in this directory: `summary.json`, "
                  "`kb-smoke-scores.json`, `golden-*/scores.json`, `guard-*.json`.",
              ""]
    return "\n".join(lines)


# ── release gate: aggregate an evidence dir into one PASS/FAIL (R-15) ───────


class ThresholdError(ValueError):
    """``thresholds.yaml`` is unusable — a typo must stop the gate, not relax it."""


def load_thresholds(path: Path = THRESHOLDS_PATH) -> dict[str, Any]:
    """Parse the gate file, failing loud on anything it cannot honour."""
    if not path.is_file():
        raise ThresholdError(f"thresholds file missing: {path}")
    import yaml  # same loader kb_golden_synth_pack already uses

    data = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    if not isinstance(data, Mapping):
        raise ThresholdError(f"{path.name}: expected a mapping at the top level")
    reports, gates = data.get("reports"), data.get("gates")
    for name, value in (("reports", reports), ("gates", gates)):
        if not isinstance(value, Mapping) or not value:
            raise ThresholdError(f"{path.name}: expected a non-empty '{name}:' mapping")
    for section in (*gates, *(data.get("informational") or {})):
        if section not in reports:
            raise ThresholdError(
                f"{path.name}: section {section!r} has no entry under 'reports:' "
                f"(known: {sorted(reports)})")
    for section, limits in gates.items():
        for key in limits or {}:
            classify_limit(key, where=f"{path.name}:gates.{section}")
    try:  # v2-parity baselines (kb-v2-port T-18): malformed data fails loud too
        parity.validate_parity(data.get("parity"), reports, path.name)
    except parity.ParityError as exc:
        raise ThresholdError(str(exc)) from exc
    return dict(data)


def classify_limit(key: str, *, where: str = "thresholds") -> tuple[str, str]:
    """``('verdict_accuracy', '_min')`` for ``verdict_accuracy_min``.

    Raises :class:`ThresholdError` for a key with neither suffix: a mistyped gate
    that is silently ignored is worse than no gate at all.
    """
    for suffix in (CEILING_SUFFIX, FLOOR_SUFFIX):
        if key.endswith(suffix) and len(key) > len(suffix):
            return key[: -len(suffix)], suffix
    raise ThresholdError(
        f"{where}: {key!r} ends with neither {CEILING_SUFFIX!r} (ceiling) nor "
        f"{FLOOR_SUFFIX!r} (floor)")


def _dig(data: Any, dotted: str) -> Any:
    """Walk ``a.b.c`` through nested mappings; ``None`` when any hop is absent."""
    current = data
    for part in (p for p in dotted.split(".") if p):
        if not isinstance(current, Mapping):
            return None
        current = current.get(part)
    return current


def read_report(run_dir: Path, spec: Mapping[str, Any]) -> Mapping[str, Any] | None:
    """Metrics mapping for one report entry, or ``None`` when it is not there.

    ``None`` covers every "cannot read" case the same way — file absent, not
    JSON, or the declared ``metrics_at`` path missing — because all three mean
    the same thing to the gate: this was not measured.
    """
    path = run_dir / str(spec.get("path") or "")
    if not path.is_file():
        return None
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    metrics = _dig(data, str(spec.get("metrics_at") or ""))
    return metrics if isinstance(metrics, Mapping) else None


def _observed(value: Any) -> float | None:
    """A gradable number, or ``None``. ``bool`` is rejected on purpose: ``True``
    compares as ``1`` and would turn a flag into a silently passing metric."""
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    return float(value)


def _gate_row(section: str, key: str, limit: Any, metrics: Mapping[str, Any] | None,
              report_path: str) -> dict[str, Any]:
    """One gate -> one row. Three outcomes; absent/null never becomes PASS."""
    metric, suffix = classify_limit(key)
    ceiling = suffix == CEILING_SUFFIX
    row: dict[str, Any] = {
        "report": section, "file": report_path, "metric": metric,
        "limit": f"{'<=' if ceiling else '>='} {limit}",
        "observed": None if metrics is None else metrics.get(metric),
        "status": NOT_CHECKABLE, "detail": "",
    }
    observed = None if metrics is None else _observed(metrics.get(metric))
    if metrics is None:
        row["detail"] = "report not in the run dir"
    elif metric not in metrics:
        row["detail"] = "report does not carry this metric"
    elif observed is None:
        row["detail"] = "observed value is null / not a number"
    else:
        ok = observed <= float(limit) if ceiling else observed >= float(limit)
        row["status"] = PASS if ok else FAIL
    return row


def evaluate_gate(run_dir: Path, thresholds: Mapping[str, Any]) -> dict[str, Any]:
    """Compare every declared gate with the evidence in ``run_dir``. Pure read."""
    reports: Mapping[str, Any] = thresholds["reports"]
    loaded = {section: read_report(run_dir, spec or {})
              for section, spec in reports.items()}
    # One file can back two sections (overall + dialog of the same scores.json),
    # so the operator-facing list is of FILES, deduped.
    missing = sorted({str((reports[s] or {}).get("path") or s)
                      for s, metrics in loaded.items() if metrics is None})
    rows = [_gate_row(section, key, (limits or {})[key], loaded[section],
                      str((reports[section] or {}).get("path") or ""))
            for section, limits in thresholds["gates"].items()
            for key in sorted(limits or {})]
    info = [{"report": section, "metric": metric,
             "observed": (loaded[section] or {}).get(metric),
             "reason": " ".join(str((entries or {})[metric]).split())}
            for section, entries in (thresholds.get("informational") or {}).items()
            for metric in sorted(entries or {})]
    parity_rows, parity_info = parity.parity_rows(run_dir, thresholds, loaded, _gate_row)
    rows += parity_rows
    info += parity_info
    counts = {status: sum(1 for r in rows if r["status"] == status)
              for status in (PASS, FAIL, NOT_CHECKABLE)}
    return {
        "run": str(run_dir), "thresholds_file": str(THRESHOLDS_PATH),
        "thresholds_version": thresholds.get("version"),
        "gates_total": len(rows), "passed": counts[PASS], "failed": counts[FAIL],
        "not_checkable": counts[NOT_CHECKABLE], "missing_reports": missing,
        "rows": rows, "informational": info,
    }


def gate_verdict(report: Mapping[str, Any], *, allow_missing: bool) -> dict[str, Any]:
    """Turn the measured rows into READY / NOT READY + an exit code.

    ``--allow-missing`` forgives gates that could not be checked — but never a
    run where NOTHING was checked: "nothing measured" reported as READY is the
    exact silent-wrong this gate exists to prevent.
    """
    reasons: list[str] = []
    if report["failed"]:
        reasons.append("; ".join(
            f"{r['report']}.{r['metric']} = {r['observed']} (needs {r['limit']})"
            for r in report["rows"] if r["status"] == FAIL))
    blocked = [r for r in report["rows"] if r["status"] == NOT_CHECKABLE]
    if blocked and not allow_missing:
        reasons.append("not checkable (pass --allow-missing only when the gap is "
                       "known): " + "; ".join(f"{r['report']}.{r['metric']} — "
                                              f"{r['detail']}" for r in blocked))
    if not report["passed"]:
        reasons.append("no gate could be measured in this run dir, so there is "
                       "nothing to certify")
    return {**report, "allow_missing": allow_missing,
            "verdict": "READY" if not reasons else "NOT READY",
            "exit_code": 0 if not reasons else 1, "reasons": reasons}


def render_gate_markdown(gate: Mapping[str, Any]) -> str:
    """Operator-pasteable gate table (release ticket / MR evidence)."""
    lines = [
        f"# KB release gate — {gate['verdict']}",
        "",
        f"- Evidence dir: `{gate['run']}`",
        f"- Thresholds: `{gate['thresholds_file']}` (version {gate['thresholds_version']})",
        f"- Gates: {gate['passed']} pass · {gate['failed']} fail · "
        f"{gate['not_checkable']} not checkable (of {gate['gates_total']})"
        + ("  — `--allow-missing`" if gate["allow_missing"] else ""),
        "",
        "| Report | Metric | Observed | Limit | Status |",
        "|---|---|---|---|---|",
    ]
    for row in gate["rows"]:
        detail = f" — {row['detail']}" if row["detail"] else ""
        lines.append(f"| `{row['report']}` | `{row['metric']}` | "
                     f"{row['observed']} | `{row['limit']}` | "
                     f"**{row['status']}**{detail} |")
    if gate["missing_reports"]:
        lines += ["", "Missing reports: "
                  + ", ".join(f"`{p}`" for p in gate["missing_reports"])]
    if gate["informational"]:
        lines += ["", "## Informational (never gates)", "",
                  "| Report | Metric | Observed | Why not gated |", "|---|---|---|---|"]
        for row in gate["informational"]:
            lines.append(f"| `{row['report']}` | `{row['metric']}` | "
                         f"{row['observed']} | {row['reason']} |")
    for reason in gate["reasons"]:
        lines += ["", f"**NOT READY** — {reason}"]
    return "\n".join(lines) + "\n"


def run_gate(run_dir: Path, *, allow_missing: bool,
             thresholds_path: Path = THRESHOLDS_PATH) -> int:
    """``--run`` mode: read the evidence, write ``gate.json`` + ``gate.md``."""
    if not run_dir.is_dir():
        print(f"ERROR: --run {run_dir} is not a directory: there is no evidence to "
              f"aggregate (this is not a gate failure, nothing ran)", file=sys.stderr)
        return 2
    try:
        thresholds = load_thresholds(thresholds_path)
    except ThresholdError as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 2
    gate = gate_verdict(evaluate_gate(run_dir, thresholds),
                        allow_missing=allow_missing)
    (run_dir / "gate.json").write_text(
        json.dumps(gate, ensure_ascii=False, indent=2), encoding="utf-8")
    (run_dir / "gate.md").write_text(render_gate_markdown(gate), encoding="utf-8")
    for row in gate["rows"]:
        label = f"{row['report']}.{row['metric']}"
        print(f"[{row['status']:>13}] {label:<58} {row['observed']}  {row['limit']}"
              + (f"  ({row['detail']})" if row["detail"] else ""), file=sys.stderr)
    print(f"\n{gate['verdict']} — {run_dir / 'gate.md'}")
    for reason in gate["reasons"]:
        print(f"  - {reason}")
    return int(gate["exit_code"])


# ── CLI ─────────────────────────────────────────────────────────────────────


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="One-command KB release verification (runbook Phase 9 + 10)")
    parser.add_argument("--base-url", default=DEFAULT_BASE_URL,
                        help=f"API base through the ingress (default {DEFAULT_BASE_URL})")
    parser.add_argument("--user", default=DEFAULT_USER)
    parser.add_argument("--password", default=None,
                        help=f"login password; prefer the {PASSWORD_ENV} env var")
    parser.add_argument("--guard-base-url", default="",
                        help="OpenAI-compatible guard endpoint; omit to skip R-7")
    parser.add_argument("--guard-model", default=steps.DEFAULT_GUARD_MODEL)
    parser.add_argument("--golden-limit", type=int, default=200,
                        help="single-turn conversations to sample (default 200)")
    parser.add_argument("--multiturn-limit", type=int, default=60,
                        help="multiturn chains to sample (default 60)")
    parser.add_argument("--concurrency", type=int, default=2)
    parser.add_argument("--out", default=None,
                        help="evidence dir (default tmp/kb-release-check-<utc>)")
    parser.add_argument("--faq-golden-run", default=None, metavar="DIR",
                        help="scored kb_faq_golden run to grade (default <out>/faq-golden)")
    parser.add_argument("--skip", action="append", default=[], choices=STEP_NAMES,
                        metavar="STEP", help=f"skip a step: {', '.join(STEP_NAMES)}")
    gate = parser.add_argument_group(
        "gate mode (R-15)", "aggregate an existing evidence dir; measures nothing")
    gate.add_argument("--run", default=None, metavar="DIR",
                      help="aggregate the score/report files in DIR against "
                           "thresholds.yaml into one PASS/FAIL and exit")
    gate.add_argument("--allow-missing", action="store_true",
                      help="a gate that could not be checked (report or metric "
                           "absent) does not fail the run — a run where NOTHING "
                           "was checked still fails")
    gate.add_argument("--thresholds", default=str(THRESHOLDS_PATH),
                      help=f"gate file (default {THRESHOLDS_PATH.name} beside this "
                           f"module)")
    return parser


def main(argv: list[str] | None = None) -> int:
    args = _parser().parse_args(argv)
    if args.run:
        return run_gate(Path(args.run), allow_missing=args.allow_missing,
                        thresholds_path=Path(args.thresholds))
    try:
        password = resolve_password(args.base_url, args.password, os.environ)
    except ValueError as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 2

    stamp = datetime.now(timezone.utc).strftime("%Y%m%d-%H%M%S")
    out = Path(args.out or f"tmp/kb-release-check-{stamp}")
    out.mkdir(parents=True, exist_ok=True)
    verify = runner.tls_verify_for(args.base_url)
    ctx = faq_step.FaqContext(base_url=args.base_url.rstrip("/"), user=args.user,
                  password=password, verify=verify, out=out,
                  golden_limit=args.golden_limit,
                  multiturn_limit=args.multiturn_limit,
                  concurrency=args.concurrency,
                  guard_base_url=args.guard_base_url.rstrip("/"),
                  guard_model=args.guard_model, faq_golden_run=args.faq_golden_run)

    print(f"[check] {ctx.base_url} as {ctx.user} "
          f"(TLS verify {'on' if verify else 'OFF — local dev host'})",
          file=sys.stderr)
    print(f"[check] evidence → {out}", file=sys.stderr)
    started = datetime.now(timezone.utc).isoformat(timespec="seconds")
    skipped = set(args.skip)
    results: list[StepResult] = []
    for name, func in _steps():
        if name in skipped:
            results.append(steps.result(name, SKIP, "skipped via --skip"))
            print(f"[{name}] SKIP", file=sys.stderr)
            continue
        clock = time.perf_counter()
        try:
            result = func(ctx)
        # A release check must still produce its summary: an unhandled fault in
        # one step becomes that step's FAIL, not a lost run.
        except Exception as exc:  # guardrail-ignore: see the comment above
            result = steps.result(name, FAIL,
                                  f"unhandled {type(exc).__name__}: {exc}")
        result.elapsed_s = time.perf_counter() - clock
        results.append(result)
        print(f"[{name}] {result.status} ({result.elapsed_s:.1f}s) {result.reason}",
              file=sys.stderr)

    summary = build_summary(
        ctx, results, started,
        datetime.now(timezone.utc).isoformat(timespec="seconds"))
    (out / "summary.json").write_text(
        json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8")
    (out / "summary.md").write_text(render_markdown(summary), encoding="utf-8")
    print(f"\n{summary['verdict']} — {out / 'summary.md'}")
    return int(summary["exit_code"])


if __name__ == "__main__":
    sys.exit(main())
