#!/usr/bin/env python3
"""How far a worker-pack workflow is from a REAL E2E run on CI, by owner (spec wf-readiness).

Offline and deterministic (R-1): no DB, no network, no LLM unless ``--db`` is asked. The
workflow is compiled exactly as ``scripts/pack_lint.py`` compiles it (``resolve_usages`` +
``loader.published_definition``) and judged by 8 layers, each against ONE evidence source
(``_wf_readiness_layers``; sources in ``_wf_readiness_sources``): tool · skill · table ·
file · structure · env · test · governance. A source that is absent gives ``unknown``,
never a guess (R-3). Knows no use case (P1.2).

Usage:
    python scripts/wf_readiness.py --workflow <wf_id> [--json] [--md <out.md>]
    python scripts/wf_readiness.py --workflow <wf_id> --endpoints <export.json>
    python scripts/wf_readiness.py --workflow <wf_id> --db          # AGENTOS_DB_URL
    python scripts/wf_readiness.py --pack <pack.json> [--workflow <wf_id>] [--library <p>]*

``--endpoints`` reads the snapshot ``scripts/import_mcp_endpoints.py --export`` writes;
``--db`` builds the same snapshot live (one code path after that, R-4).

Exit codes: 0 ready · 1 at least one ``missing`` gap · 2 no ``missing`` but some
``unknown`` (a source is absent) · 3 workflow not found · 4 bad invocation / unreadable
input (a malformed export, a pack whose declared_gaps / tenant scope is outside the schema).
"""
from __future__ import annotations

import argparse
import json
import sys
from datetime import datetime, timezone
from pathlib import Path

SCRIPTS = Path(__file__).resolve().parent
ROOT = SCRIPTS.parent
for _p in (str(ROOT), str(SCRIPTS)):
    if _p not in sys.path:
        sys.path.insert(0, _p)

from _pack_lint_checks import resolve_usages  # noqa: E402
from _pack_lint_context import LintContext, build_context  # noqa: E402
from _wf_readiness_layers import Subject, run_layers  # noqa: E402
from _wf_readiness_report import (  # noqa: E402
    EXIT_NOT_FOUND, Gap, gap, report_json, report_markdown,
)
from _wf_readiness_sources import (  # noqa: E402
    SourceError, Sources, build_sources, find_workflow, shipped_pack_paths, worker_packs,
)

from services.runtime.workforce_seed import loader, pack_v2  # noqa: E402

EXIT_USAGE = 4


def compile_subject(pack: dict, workflow: dict, ctx: LintContext,
                    tenant: str | None = None) -> tuple[Subject, list[Gap]]:
    """The workflow as pack_lint sees it (``tenant``: that instance's bound workflow). A
    definition the loader refuses still yields a subject (raw steps) plus one ``skill`` gap
    naming the refusal, so the other layers run."""
    where = f"$.workflows[{workflow.get('id')}]"
    steps, findings = resolve_usages(workflow, ctx, where)
    extra: list[Gap] = []
    try:
        definition = loader.published_definition(pack, workflow, steps)
    except loader.PackValidationError as exc:
        definition = {**(workflow.get("definition") or {}), "steps": steps}
        extra.append(gap("skill", "missing", "definition", f"loader từ chối compile: {exc}",
                         "python scripts/pack_lint.py <pack> và sửa theo finding"))
    subject = Subject(pack=pack, workflow=workflow, steps=steps, definition=definition,
                      usage_findings=findings, where=where, tenant=tenant)
    return subject, extra


def assess(pack: dict, workflow: dict, ctx: LintContext, sources: Sources) -> dict:
    """The report document of one workflow (spec §Design "Output JSON")."""
    gaps: list[Gap] = []
    for tenant, bound in pack_v2.tenant_bound_workflows(pack, [workflow]):  # each instance
        subject, extra = compile_subject(pack, bound, ctx, tenant)  # (hr-12-fptshop-tenant R-2)
        gaps += extra + run_layers(ctx, subject, sources)  # same gap twice ⇒ one (sort_gaps)
    return report_json(workflow=subject.wf_id, pack=subject.pack_id,
                       pack_version=pack.get("pack_version"),
                       generated_at=datetime.now(timezone.utc).isoformat(timespec="seconds"),
                       sources=sources.describe(), gaps=gaps)


def locate(wf_id: str | None, pack_file: Path | None) -> tuple[Path, dict, dict] | None:
    """``(pack path, pack, workflow)`` — from ``--pack`` (its first workflow when no id is
    given) or from the shipped packs (loader discovery)."""
    paths = [pack_file] if pack_file is not None else shipped_pack_paths()
    if wf_id is not None:
        return find_workflow(wf_id, paths)
    for path, pack in worker_packs(paths):
        try:
            return path, pack, pack_v2.pack_workflows(pack)[0]
        except pack_v2.PackShapeError:
            return None
    return None


def _parse(argv: list[str] | None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--workflow", metavar="WF_ID",
                        help="workflow id to assess (searched in the shipped packs, or in "
                             "--pack)")
    parser.add_argument("--pack", type=Path, metavar="PACK.json",
                        help="assess a pack file instead of the shipped packs (first "
                             "workflow unless --workflow)")
    registry = parser.add_mutually_exclusive_group()
    registry.add_argument("--endpoints", type=Path, metavar="EXPORT.json",
                          help="registry snapshot from import_mcp_endpoints.py --export")
    registry.add_argument("--db", action="store_true",
                          help="read mcp_endpoints / mcp_servers / mcp_credentials live "
                               "(AGENTOS_DB_URL) — same shape as --endpoints")
    parser.add_argument("--library", action="append", type=Path, default=[],
                        help="extra library pack(s) skill_ref may resolve against")
    parser.add_argument("--json", action="store_true", help="print the JSON report")
    parser.add_argument("--md", type=Path, metavar="OUT.md",
                        help="also write the Vietnamese Markdown report (by owner)")
    args = parser.parse_args(argv)
    if args.workflow is None and args.pack is None:
        parser.error("give --workflow <id> and/or --pack <file>")
    return args


def _print_text(doc: dict) -> None:
    s = doc["summary"]["by_status"]
    print(f"{doc['workflow']} (pack {doc['pack']}): {s['missing']} missing · "
          f"{s['unknown']} unknown · {s['ok']} ok · exit {doc['summary']['exit']}")
    for g in doc["gaps"]:
        if g["status"] == "ok":
            continue
        step = f" @{g['step']}" if g["step"] else ""
        print(f"  [{g['status']:7}] {g['layer']}/{g['owner']}{step} {g['subject']}: "
              f"{g['evidence']} → {g['fix_hint']}")


def main(argv: list[str] | None = None) -> int:
    args = _parse(argv)
    try:
        found = locate(args.workflow, args.pack)
    except (OSError, json.JSONDecodeError) as exc:
        print(f"wf_readiness: cannot read pack: {exc}", file=sys.stderr)
        return EXIT_USAGE
    if found is None:
        print(f"wf_readiness: workflow {args.workflow!r} not found"
              + (f" in {args.pack}" if args.pack else " in the shipped packs"), file=sys.stderr)
        return EXIT_NOT_FOUND
    path, pack, workflow = found
    try:
        sources = build_sources(endpoints_file=args.endpoints, use_db=args.db)
    except (OSError, json.JSONDecodeError, SourceError, RuntimeError) as exc:
        print(f"wf_readiness: cannot load sources: {exc}", file=sys.stderr)
        return EXIT_USAGE
    ctx = build_context(library_paths=list(args.library) + [path])
    try:
        doc = assess(pack, workflow, ctx, sources)
    except ValueError as exc:  # pack vocabulary outside the schema (owner/kind/tenant scope)
        print(f"wf_readiness: cannot assess {path.name}: {exc}", file=sys.stderr)
        return EXIT_USAGE
    if args.md:
        args.md.parent.mkdir(parents=True, exist_ok=True)
        args.md.write_text(report_markdown(doc), encoding="utf-8")
    if args.json:
        print(json.dumps(doc, ensure_ascii=False, indent=2))
    else:
        _print_text(doc)
    return int(doc["summary"]["exit"])


if __name__ == "__main__":
    sys.exit(main())
