"""One-command release verification for deploy day (runbook Phase 9 + 10).

    # local kind cluster
    python -m services.runtime.ai.eval.kb_release_check

    # a real server, password out of argv, guard endpoint reachable
    KB_CHECK_PASSWORD=… python -m services.runtime.ai.eval.kb_release_check \
        --base-url https://kb.example.com/api --user finance.lead \
        --guard-base-url http://agentops-vllm-guard.ho-agentops-infra.svc.cluster.local:8000/v1 \
        --guard-model google/gemma-4-E4B-it --out tmp/release-$(date +%F)

Five ordered steps — ``health`` → ``auth`` → ``kb-smoke`` → ``guard-bakeoff`` →
``golden`` — each PASS / FAIL / SKIP with a reason, then one ``summary.json`` +
``summary.md`` an operator can attach to the release ticket. Exit ``0`` only when
every required step passed, ``1`` when one failed, ``2`` when the check could not
start (bad arguments, or no password for a non-local host).

This module is the **driver**: argument resolution, order, verdict, summary. The
measurements live in :mod:`.kb_release_check_steps`, and they re-implement
nothing — ``kb_golden_run`` replays, ``kb_golden_score`` grades,
``kb_golden_dialog`` owns the dialog policy, ``guard_bakeoff`` owns R-7. Run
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
from . import kb_release_check_steps as steps
from .kb_release_check_steps import FAIL, SKIP, THRESHOLDS, Context, StepResult

DEFAULT_BASE_URL = runner.DEFAULT_BASE
DEFAULT_USER = "finance.lead"

#: Env var carrying the login password. Preferred over ``--password`` on a shared
#: host: ``argv`` is readable by every user on the box via ``ps``.
PASSWORD_ENV = "KB_CHECK_PASSWORD"

#: Defaulted ONLY for a local dev host — the seeded demo realm password.
LOCAL_DEV_PASSWORD = "demo"  # noqa: S105 - seeded local demo realm, local only

#: Step order. Also the ``--skip`` vocabulary, so a typo fails loudly instead of
#: silently skipping nothing. ``test_kb_release_check`` pins it against
#: :func:`_steps`, so the two cannot drift.
STEP_NAMES: tuple[str, ...] = ("health", "auth", "kb-smoke", "guard-bakeoff",
                               "golden")


def _steps() -> list[tuple[str, Any]]:
    """``(name, function)`` in execution order.

    Resolved through the module object at call time, so a test can monkeypatch an
    individual step without rebuilding the registry.
    """
    return [("health", steps.step_health), ("auth", steps.step_auth),
            ("kb-smoke", steps.step_kb_smoke),
            ("guard-bakeoff", steps.step_guard_bakeoff),
            ("golden", steps.step_golden)]


def is_local_dev_host(base_url: str) -> bool:
    """Is this the local self-signed ingress?

    Reuses the golden runner's allowlist instead of keeping a second copy, so
    "TLS off" and "a password may be defaulted" can never disagree about what
    counts as local.
    """
    return not runner.tls_verify_for(base_url)


def resolve_password(base_url: str, cli_password: str | None,
                     env: Mapping[str, str]) -> str:
    """``--password`` → :data:`PASSWORD_ENV` → ``demo`` (local dev host only).

    ``env`` is injected rather than read inside, so this stays a pure function
    and the refusal is testable without mutating the process environment. Raises
    ``ValueError`` for a non-local host with no password: inventing a credential
    against a shared environment either locks an account out or "verifies"
    nothing at all.
    """
    if cli_password:
        return cli_password
    from_env = (env.get(PASSWORD_ENV) or "").strip()
    if from_env:
        return from_env
    if is_local_dev_host(base_url):
        return LOCAL_DEV_PASSWORD
    raise ValueError(
        f"no password for non-local host {base_url!r}: pass --password, or set "
        f"{PASSWORD_ENV} (preferred — argv is readable via ps). The 'demo' "
        f"default applies to local dev hosts only.")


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
    lines += ["", "## Golden floors (alpha, commit 7eaa4d23)", ""]
    lines += [f"- `{key}`: {value}" for key, value in summary["thresholds"].items()]
    lines += ["", "Evidence in this directory: `summary.json`, "
                  "`kb-smoke-scores.json`, `golden-*/scores.json`, `guard-*.json`.",
              ""]
    return "\n".join(lines)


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
    parser.add_argument("--skip", action="append", default=[], choices=STEP_NAMES,
                        metavar="STEP", help=f"skip a step: {', '.join(STEP_NAMES)}")
    return parser


def main(argv: list[str] | None = None) -> int:
    args = _parser().parse_args(argv)
    try:
        password = resolve_password(args.base_url, args.password, os.environ)
    except ValueError as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 2

    stamp = datetime.now(timezone.utc).strftime("%Y%m%d-%H%M%S")
    out = Path(args.out or f"tmp/kb-release-check-{stamp}")
    out.mkdir(parents=True, exist_ok=True)
    verify = runner.tls_verify_for(args.base_url)
    ctx = Context(base_url=args.base_url.rstrip("/"), user=args.user,
                  password=password, verify=verify, out=out,
                  golden_limit=args.golden_limit,
                  multiturn_limit=args.multiturn_limit,
                  concurrency=args.concurrency,
                  guard_base_url=args.guard_base_url.rstrip("/"),
                  guard_model=args.guard_model)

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
