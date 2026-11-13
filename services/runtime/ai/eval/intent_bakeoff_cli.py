"""CLI of the intent router bake-off (see :mod:`.intent_bakeoff` for the method).

Sub-commands (exit codes: 0 ok · 2 usage/setup · 3 no candidate passed the gate ·
4 regression against the previous report · 5 a re-run is due):

``run``      real gateway on a SCRATCH database (``AGENTOS_DB_URL``), every candidate ×
             card-language mode × set; writes ``bakeoff.json`` + ``bakeoff.md``.
``score``    the same report from runs that already exist (``intent_golden_run`` dirs).
``compare``  T-22: new report vs the previous one (exit 4 on a regression).
``due``      T-22: is a re-run due for ``--tenant`` (exit 5 when it is)?
``record-baseline``  after a run, store the label count + date the clock compares to.
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any

from . import intent_bakeoff as bo

_SETS = ("golden", "heldout", "factory")


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Intent router bake-off (T-20 / T-22)")
    sub = parser.add_subparsers(dest="cmd", required=True)
    run = sub.add_parser("run")
    run.add_argument("--sets", default="golden,heldout,factory")
    run.add_argument("--modes", default="vi", help="card language modes: vi,en,bilingual")
    run.add_argument("--tiers", default=",".join(bo.CANDIDATE_TIERS))
    run.add_argument("--out", required=True)
    run.add_argument("--tenant", default="fptshop")
    run.add_argument("--principal", default="finance.lead")
    run.add_argument("--limit", type=int, default=0)
    run.add_argument("--fixture-dir", default="")
    score = sub.add_parser("score")
    score.add_argument("--from", dest="sources", action="append", required=True,
                       help="SET:CANDIDATE=RUN_DIR (an intent_golden_run output dir)")
    score.add_argument("--role", action="append", default=[],
                       help="CANDIDATE=ROLE (retrieval_only|decision_small|jev_class|"
                            "finetuned|general_llm); retrieval_only is implied by name")
    score.add_argument("--out", required=True)
    compare = sub.add_parser("compare")
    compare.add_argument("old")
    compare.add_argument("new")
    for name in ("due", "record-baseline"):
        p = sub.add_parser(name)
        p.add_argument("--tenant", required=True)
        if name == "record-baseline":
            p.add_argument("--report", required=True)
    return parser


def _cmd_run(args: argparse.Namespace) -> int:
    from . import intent_golden_run as igr

    fixture_dir = Path(args.fixture_dir) if args.fixture_dir else igr.FIXTURE_DIR
    sets = [s for s in args.sets.split(",") if s]
    if any(s not in _SETS for s in sets):
        print(f"intent_bakeoff: --sets must be within {_SETS}", file=sys.stderr)
        return 2
    igr._skip_guard()
    conn = igr.connect()
    try:
        igr.ensure_schema(conn)
        items, meta, contexts = {}, {}, {}
        for name in sets:
            if name == igr.FACTORY_SET:
                scenario = igr.ensure_factory_scenario(conn, fixture_dir=fixture_dir)
                tenant = str(scenario["tenant"])
                principal = igr.EvalPrincipal(username=str(scenario["owner_sub"]),
                                              tenant_id=tenant, departments=[])
            else:
                tenant = args.tenant
                principal = igr.EvalPrincipal(username=args.principal, tenant_id=tenant)
                igr.ensure_scenario(conn, tenant_id=tenant, owner_sub=principal.username)
                if not contexts.get("seeded"):
                    igr.seed_corpus(conn, igr.load_set("seed", fixture_dir=fixture_dir),
                                    tenant_id=tenant)
                    contexts["seeded"] = True
            from services.runtime.intent.context import allowed_labels

            allowed = allowed_labels(conn, principal, tenant_id=tenant)
            if igr.RESTRICTED_LABEL in allowed.labels:
                print("FATAL: RBAC fixture leaks the restricted label", file=sys.stderr)
                return 2
            rows = igr.load_set(name, fixture_dir=fixture_dir)
            items[name] = rows[: args.limit] if args.limit else rows
            meta[name] = {"allowed_labels": list(allowed.labels),
                          "restricted_label": igr.RESTRICTED_LABEL, "set": name}
            contexts[name] = (principal, allowed)

        def run_item(set_name: str, item: dict) -> dict:
            principal, allowed = contexts[set_name]
            return igr.run_item(conn, item, principal, allowed=allowed)

        candidates = bo.discover_candidates([t for t in args.tiers.split(",") if t])
        report = bo.bakeoff(items, candidates, run_item=run_item, meta=meta,
                            modes=[m for m in args.modes.split(",") if m], conn=conn,
                            preflight=_preflight)
        report["deviations"] = {"guard": "skip", "audit": "off"}
    finally:
        conn.close()
    return _finish(report, Path(args.out))


def _preflight(candidate: bo.Candidate) -> str:
    """'' when the candidate's endpoint returns logprobs, else why it cannot run."""
    from services.runtime.ai import llm_decision

    with bo.candidate_scope(candidate):
        try:
            llm_decision.preflight()
        except llm_decision.DecisionError as exc:
            return f"preflight failed: {type(exc).__name__}"
    return ""


def _cmd_score(args: argparse.Namespace) -> int:
    from .intent_golden_score import load_results

    roles = dict(item.split("=", 1) for item in args.role)
    report: dict[str, Any] = {"started": "", "modes": ["vi"], "candidates": [],
                              "results": {}, "deviations": {"source": "existing runs"}}
    seen: set[str] = set()
    for source in args.sources:
        try:
            key, run_dir = source.split("=", 1)
            set_name, name = key.split(":", 1)
        except ValueError:
            print(f"intent_bakeoff: bad --from {source!r}", file=sys.stderr)
            return 2
        role = bo.ROLE_RETRIEVAL if name == bo.ROLE_RETRIEVAL else roles.get(name)
        if role is None:
            print(f"intent_bakeoff: give --role {name}=<role>", file=sys.stderr)
            return 2
        rows, meta = load_results(Path(run_dir))
        report["results"].setdefault(set_name, {})[name] = bo.summarise(rows, meta)
        if name not in seen:
            seen.add(name)
            report["candidates"].append({"name": name, "role": role, "tier": "",
                                         "model": "", "mode": "vi", "unavailable": ""})
    report["gate"] = bo.gate(report)
    return _finish(report, Path(args.out))


def _finish(report: dict[str, Any], out: Path) -> int:
    path = bo.write_report(report, out)
    verdict = report["gate"]
    print(f"intent_bakeoff: wrote {path}")
    for name, reasons in verdict["checks"].items():
        print(f"  {name}: {'PASS' if not reasons else 'FAIL — ' + '; '.join(reasons[:4])}")
    print(f"  selected: {verdict['selected'] or 'none (decision stays OFF; T-20b)'}")
    return bo.exit_code(report)


def _cmd_compare(args: argparse.Namespace) -> int:
    from .intent_bakeoff_report import compare

    old = json.loads(Path(args.old).read_text(encoding="utf-8"))
    new = json.loads(Path(args.new).read_text(encoding="utf-8"))
    regressions = compare(old, new)
    for line in regressions:
        print(f"REGRESSION {line}")
    print(f"intent_bakeoff compare: {len(regressions)} regression(s)")
    return 4 if regressions else 0


def _cmd_due(args: argparse.Namespace, *, record: bool = False) -> int:
    from datetime import datetime, timezone

    from services.runtime.intent import reeval_job
    from services.runtime.store import Store

    store = Store()
    with store._conn() as conn:
        if record:
            report = json.loads(Path(args.report).read_text(encoding="utf-8"))
            value = reeval_job.record_baseline(store, conn, args.tenant,
                                               selected=(report.get("gate") or {}).get("selected"))
            print(f"recorded {reeval_job.BASELINE_KEY} for {args.tenant}: {value}")
            return 0
        reason = reeval_job.due_reason(reeval_job.label_count(conn, args.tenant),
                                       reeval_job.read_baseline(store, args.tenant),
                                       now=datetime.now(timezone.utc))
    print(f"{args.tenant}: {'due — ' + reason if reason else 'not due'}")
    return 5 if reason else 0


def dispatch(args: argparse.Namespace) -> int:
    if args.cmd == "run":
        return _cmd_run(args)
    if args.cmd == "score":
        return _cmd_score(args)
    if args.cmd == "compare":
        return _cmd_compare(args)
    return _cmd_due(args, record=args.cmd == "record-baseline")


__all__ = ["build_parser", "dispatch"]
