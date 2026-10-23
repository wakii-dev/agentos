"""CLI for :mod:`faq_regen` (spec kb-faq-admin-restore R-6 / T-9, OQ-6).

    python -m services.runtime.knowledge.faq_regen_cli --dry-run [--tenant T] [--document-id N ...]
    python -m services.runtime.knowledge.faq_regen_cli --apply   [--tenant T] [--document-id N ...]

``--dry-run`` (the default) lists every selected FAQ and the counts per reason / tenant /
action and writes NOTHING. ``--apply`` supersedes / flags / holds the selected rows, then
starts :class:`~services.runtime.kb_derive_workflow.KbDeriveKnowledgeWorkflow` once per
document whose FAQs are regenerated — the same workflow, id scheme
(``kb-derive-<tenant>-<doc>``) and task queue the OCR approval uses, so a second click
cannot start a concurrent derivation. Run it where the app's DB + Temporal settings live
(the ``agentos-api`` pod). Exit code 2 when a dispatch failed (the superseded rows stay
superseded; re-run the derivation for those documents). Exit 3: Temporal unreachable,
checked BEFORE any write.
"""
from __future__ import annotations

import argparse
import asyncio
import json
import logging
from typing import Any

logger = logging.getLogger(__name__)


async def _client() -> Any:
    """The app's Temporal client settings (host, namespace, payload codec); raises if absent."""
    from temporalio.client import Client

    from services.api.config import get_temporal_host, get_temporal_namespace
    from services.runtime.perf.payload_codec import build_data_converter

    host = get_temporal_host()
    if not host:
        raise RuntimeError("AGENTOS_TEMPORAL_HOST is not set — cannot start the derivation")
    return await Client.connect(host, namespace=get_temporal_namespace(),
                                data_converter=build_data_converter())


async def _start(tenant_id: str, document_id: int) -> dict[str, Any]:
    """Start ``KbDeriveKnowledgeWorkflow`` for one document — the canonical derive path."""
    from temporalio.exceptions import WorkflowAlreadyStartedError

    from services.api._kb_upload import TASK_QUEUE
    from services.runtime.kb_derive_workflow import KB_DERIVE_WORKFLOW

    from .faq_regen import ACTOR

    client = await _client()
    workflow_id = f"kb-derive-{tenant_id}-{document_id}"
    payload = {"tenant_id": tenant_id, "document_id": int(document_id), "actor": ACTOR}
    try:
        await client.start_workflow(KB_DERIVE_WORKFLOW, payload, id=workflow_id,
                                    task_queue=TASK_QUEUE)
    except WorkflowAlreadyStartedError:
        return {"started": False, "reason": "already_running", "workflow_id": workflow_id}
    return {"started": True, "reason": "started", "workflow_id": workflow_id}


def temporal_dispatch(tenant_id: str, document_id: int) -> dict[str, Any]:
    try:
        return asyncio.run(_start(tenant_id, document_id))
    except (RuntimeError, OSError, ValueError) as exc:  # connect / RPC failure: report it
        logger.error("faq_regen: dispatch failed for %s/%s: %s", tenant_id, document_id, exc)
        return {"started": False, "reason": f"dispatch_failed: {type(exc).__name__}"}


def _print(report: dict[str, Any]) -> None:
    verb = "sẽ xử lý" if report["dry_run"] else "đã xử lý"
    print(f"FAQ máy sinh trượt cổng mới: {report['selected']} ({verb})")
    print(f"  theo lý do:   {report['by_reason']}")
    print(f"  theo tenant:  {report['by_tenant']}")
    print(f"  theo thao tác: {report['by_action']}")
    for item in report["items"]:
        kept = f" (giữ #{item['kept_faq_id']}, {item['score']:.3f})" if item["kept_faq_id"] else ""
        print(f"  {item['tenant_id']} doc#{item['document_id']} faq#{item['faq_id']} "
              f"{item['action']} · {item['reason']}{kept} · {item['question'][:80]}")
    if report.get("skipped"):
        print(f"  KHÔNG kiểm được (mục nguồn lệch hash — chạy kb_reingest --apply trước): "
              f"{len(report['skipped'])} FAQ · {report['skipped_by_reason']} · "
              f"{report['skipped_by_document']}")
    for d in report["dispatched"]:
        print(f"  sinh lại {d['tenant_id']} doc#{d['document_id']}: {d['reason']}")
    if report["dry_run"]:
        print("dry-run: chưa ghi gì — chạy lại với --apply để ghi")


def main(argv: list[str] | None = None) -> int:
    from .faq_regen import run
    from .kb_reingest import connection

    parser = argparse.ArgumentParser(
        prog="python -m services.runtime.knowledge.faq_regen_cli",
        description="Regenerate untouched machine FAQs that fail the R-3/R-4 gate.")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--dry-run", action="store_true", default=True,
                      help="list + counts only, write nothing (default)")
    mode.add_argument("--apply", action="store_true", help="supersede/flag and re-derive")
    parser.add_argument("--tenant", default=None, help="limit to one tenant_id")
    parser.add_argument("--document-id", type=int, nargs="+", default=None,
                        help="limit to these kb_document ids")
    parser.add_argument("--json", action="store_true", help="print the raw report")
    args = parser.parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    if args.apply:
        # Fail BEFORE any write: superseding rows with no queue to re-derive them would
        # leave their sections without FAQ until someone notices.
        try:
            asyncio.run(_client())
        except (RuntimeError, OSError, ValueError) as exc:
            print(f"Temporal không khả dụng — không ghi gì: {exc}")
            return 3
    with connection() as conn:
        report = run(conn, tenant_id=args.tenant, document_ids=args.document_id,
                     dry_run=not args.apply, dispatch=temporal_dispatch)
    if args.json:
        print(json.dumps(report, ensure_ascii=False, indent=2, default=str))
    else:
        _print(report)
    return 2 if any(not d.get("started") and d.get("reason") != "already_running"
                    for d in report["dispatched"]) else 0


if __name__ == "__main__":
    raise SystemExit(main())


__all__ = ["main", "temporal_dispatch"]
