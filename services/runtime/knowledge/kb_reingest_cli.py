"""CLI + human report for :mod:`services.runtime.knowledge.kb_reingest`.

Split out of ``kb_reingest`` so each file stays inside its code-health size
budget (rules §6.2). This is the ``python -m services.runtime.knowledge.kb_reingest``
entry point and the ops-report printer only — all re-ingest logic stays in
``kb_reingest``. ``main`` / ``_print`` are re-exported from ``kb_reingest`` so the
module invocation and any caller/test importing ``kb_reingest.main`` are unchanged.
"""
from __future__ import annotations

import argparse
import json
import logging
from typing import Any


def _print(report: dict[str, Any]) -> None:
    verb = "would re-ingest" if report["dry_run"] else "re-ingested"
    print(f"scanned {report['scanned']} · {verb} "
          f"{len(report['would_change'] if report['dry_run'] else report['applied'])} · "
          f"refused {len(report['refused'])} · "
          f"không đọc được {len(report.get('unreadable') or [])}")
    for plan in report["plans"]:
        if plan.get("unreadable"):
            print(f"  #{plan['document_id']:<5} KHÔNG ĐỌC ĐƯỢC ({plan['unreadable']})  "
                  f"{plan['title'][:40]}")
            continue
        if plan.get("refused"):
            print(f"  #{plan['document_id']:<5} REFUSED ({plan['refused']})  "
                  f"{plan['title'][:48]}")
            continue
        current, planned = plan["current"], plan["planned"]
        rebind = plan.get("faq_rebind") or {}
        flag = "→" if plan.get("changes") else "="
        print(f"  #{plan['document_id']:<5} {flag} mục {current['sections']}→"
              f"{planned['sections']} · chunk {current['chunks']}→{planned['chunks']} · "
              f"vỡ {plan['broken_ratio_before']:.4f}→{plan['broken_ratio_after']:.4f} · "
              f"{plan['status']}→{plan['planned_status']}"
              f"{' (' + str(plan['planned_error_code']) + ')' if plan.get('planned_error_code') else ''}"
              f" · FAQ {current['faq']} (giữ chỗ {rebind.get('same', 0)} · chuyển chỗ "
              f"{rebind.get('moved', 0)} · cần xem lại {rebind.get('needs_review', 0)} · "
              f"chưa chứng minh {rebind.get('unverified', 0)})  {plan['title'][:40]}")
    totals = report.get("faq_rebind") or {}
    if any(totals.values()):
        verb = "sẽ" if report["dry_run"] else "đã"
        print(f"FAQ {verb}: giữ chỗ {totals.get('same', 0)} · chuyển chỗ "
              f"{totals.get('moved', 0)} · cần xem lại {totals.get('needs_review', 0)} "
              f"(gỡ khỏi T1) · chưa chứng minh được {totals.get('unverified', 0)} "
              f"(neo theo ord cũ)")
    for item in report.get("applied") or []:
        if item["faq_unbound"]:
            print(f"  !! doc {item['document_id']}: FAQ đã phát hành không chứng minh "
                  f"được mục nguồn — đã gỡ khỏi T1 (cần xem lại): "
                  f"{item['faq_unbound']}")
    if report["dry_run"]:
        print("dry-run: chưa ghi gì — chạy lại với --apply để ghi")


def main(argv: list[str] | None = None) -> int:
    # Imported here (not at module top) so the module invocation
    # `python -m services.runtime.knowledge.kb_reingest` — which imports THIS module
    # back for `main` — never forms an import cycle at load time.
    from . import kb_reingest

    parser = argparse.ArgumentParser(
        prog="python -m services.runtime.knowledge.kb_reingest",
        description="Re-ingest stored KB documents through the real ingest path.")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--dry-run", action="store_true", default=True,
                      help="plan only, write nothing (default)")
    mode.add_argument("--apply", action="store_true",
                      help="re-run the production ingest and rebind the FAQ")
    parser.add_argument("--tenant", default=None, help="limit to one tenant_id")
    parser.add_argument("--document-id", type=int, default=None,
                        help="limit to one kb_document.id")
    parser.add_argument("--format", choices=sorted(kb_reingest.FORMATS), action="append",
                        help=f"repeatable; default {' '.join(kb_reingest.DEFAULT_FORMATS)}")
    parser.add_argument("--broken-only", action="store_true",
                        help="only documents whose stored text still measures broken")
    parser.add_argument("--limit", type=int, default=kb_reingest.DEFAULT_LIMIT,
                        help=f"max documents scanned (default {kb_reingest.DEFAULT_LIMIT})")
    parser.add_argument("--json", action="store_true", help="print the raw report")
    args = parser.parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    with kb_reingest.connection() as conn:
        report = kb_reingest.reingest(
            conn, tenant_id=args.tenant, document_id=args.document_id,
            formats=tuple(args.format or kb_reingest.DEFAULT_FORMATS), limit=args.limit,
            broken_only=args.broken_only, dry_run=not args.apply)
    if args.json:
        print(json.dumps(report, ensure_ascii=False, indent=2, default=str))
    else:
        _print(report)
    # Non-zero when a published FAQ lost its section binding (R-23) — the one
    # outcome that must not pass unnoticed in a pipeline.
    return 1 if report.get("faq_unbound") else 0


__all__ = ["main"]
