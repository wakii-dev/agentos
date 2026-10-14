"""Durable envelope for one KB source sync (spec T-15, R-19; ADR-0055 §1/§2).

Three steps, in the only order that keeps the report honest:

1. ``kb_sync_source`` — list the source, classify against ``kb_sync_state``,
   download + hash + stage the changed records to MinIO, archive the deleted ones.
2. one **child** :class:`~services.runtime.kb_ingest_workflow.KbIngestWorkflow` per
   staged record — the EXISTING ingest path (Part A parse → sections/chunks →
   audience/applicability → supersede by ``(source_id, external_id)`` → FAQ
   derivation). A child workflow rather than an inline activity call so each
   document keeps its own retry + heartbeat budget, and so a document that cannot
   be parsed fails alone instead of failing the whole sync.
3. ``kb_sync_commit`` — per-record state, the run report, and the cursor. Last,
   because the cursor may only advance once the records inside the window have
   actually been ingested.

Determinism: the body touches no clock, no randomness and no I/O; activities and
the child workflow are referenced BY NAME so the workflow sandbox never imports the
activity registry (same rule as ``kb_ingest_workflow``). ``test_kb_source_sync``
asserts the literals still match the registered names, so the indirection cannot rot.
"""
from __future__ import annotations

from datetime import timedelta
from typing import Any

from temporalio import workflow
from temporalio.common import RetryPolicy
from temporalio.exceptions import ActivityError, ChildWorkflowError

#: Registered activity names. MUST equal the constants in
#: ``services.runtime.activities.kb_sync`` (asserted in tests).
KB_SYNC_ACTIVITY_NAME = "kb_sync_source"
KB_SYNC_COMMIT_ACTIVITY_NAME = "kb_sync_commit"

#: Child workflow started per staged record. MUST equal
#: ``kb_ingest_workflow.KB_INGEST_WORKFLOW``.
KB_INGEST_CHILD_WORKFLOW = "KbIngestWorkflow"

#: Workflow type name the API starts.
KB_SYNC_WORKFLOW = "KbSyncSourceWorkflow"

#: Listing + downloading up to ``MAX_STAGED_PER_RUN`` documents from a slow
#: on-prem system is minutes, not seconds. The activity heartbeats, so a lost
#: worker is detected within ``SYNC_HEARTBEAT_TIMEOUT`` regardless of this ceiling.
SYNC_TIMEOUT = timedelta(minutes=30)
SYNC_HEARTBEAT_TIMEOUT = timedelta(minutes=2)

#: Bookkeeping only (DB writes) — short, and must not be given up on.
COMMIT_TIMEOUT = timedelta(minutes=5)

#: Retry TRANSIENT faults only. A bad config, a missing scope or a cross-tenant id
#: is deterministic: retrying burns the queue and delays the ``failed`` report the
#: admin screen needs.
SYNC_RETRY = RetryPolicy(
    initial_interval=timedelta(seconds=10),
    backoff_coefficient=2.0,
    maximum_interval=timedelta(minutes=2),
    maximum_attempts=3,
    non_retryable_error_types=[
        "ValueError",              # payload / source validation
        "ConnectorConfigError",    # config rejected by the JSON Schema
        "ObjectKeyError",          # staged key outside the tenant prefix
        "PermissionError",
    ],
)

#: The commit must land even if the DB blipped — it is what closes the run row.
COMMIT_RETRY = RetryPolicy(
    initial_interval=timedelta(seconds=5),
    backoff_coefficient=2.0,
    maximum_interval=timedelta(minutes=1),
    maximum_attempts=5,
    non_retryable_error_types=["ValueError", "PermissionError"],
)


@workflow.defn(name=KB_SYNC_WORKFLOW)
class KbSyncSourceWorkflow:
    """Sync one ``kb_source``: stage changes, ingest each, then report."""

    @workflow.run
    async def run(self, payload: dict[str, Any]) -> dict[str, Any]:
        plan = await workflow.execute_activity(
            KB_SYNC_ACTIVITY_NAME,
            payload,
            start_to_close_timeout=SYNC_TIMEOUT,
            heartbeat_timeout=SYNC_HEARTBEAT_TIMEOUT,
            retry_policy=SYNC_RETRY,
        )
        results = []
        for index, item in enumerate(plan.get("staged") or []):
            results.append(await self._ingest_one(payload, plan, index, item))
        commit = await workflow.execute_activity(
            KB_SYNC_COMMIT_ACTIVITY_NAME,
            {
                "tenant_id": plan.get("tenant_id") or payload.get("tenant_id"),
                "source_id": plan.get("source_id") or payload.get("source_id"),
                "run_id": plan.get("run_id") or payload.get("run_id"),
                "results": results,
                "counts": plan.get("counts") or {},
                "errors": plan.get("errors") or [],
                "next_cursor": plan.get("next_cursor"),
                "pending_remaining": plan.get("pending_remaining") or 0,
            },
            start_to_close_timeout=COMMIT_TIMEOUT,
            retry_policy=COMMIT_RETRY,
        )
        return {
            "run_id": plan.get("run_id"), "status": commit.get("status"),
            "counts": commit.get("counts") or {},
            "errors": commit.get("errors") or [],
            "archived_ids": plan.get("archived_ids") or [],
            "pending_remaining": plan.get("pending_remaining") or 0,
        }

    async def _ingest_one(self, payload: dict, plan: dict, index: int,
                          item: dict) -> dict[str, Any]:
        """One child ingest. A failure is RECORDED, never propagated.

        One unparseable document (a scanned PDF, an unsupported format) must not
        abort a sync that successfully brought in the other 199 — the per-record
        error lands in the run report instead, which is exactly the surface
        ADR-0055 §2 asks for.
        """
        base = {
            "external_id": item.get("external_id"),
            "content_hash": item.get("content_hash"),
            "verdict": item.get("verdict") or "updated",
            "restore": bool(item.get("restore")),
            "record": item.get("record") or {},
        }
        child_id = f"kb-sync-{plan.get('run_id')}-{index}-{workflow.info().run_id[:8]}"
        try:
            result = await workflow.execute_child_workflow(
                KB_INGEST_CHILD_WORKFLOW, item.get("payload") or {}, id=child_id,
            )
        except (ActivityError, ChildWorkflowError) as exc:
            workflow.logger.warning("kb sync ingest failed for %s: %s",
                                    item.get("external_id"), exc)
            return {**base, "status": "failed", "error": f"{type(exc).__name__}: {exc}"}
        document_id = (result or {}).get("document_id")
        return {
            **base,
            "status": "ready" if document_id else "failed",
            "document_id": document_id,
            "error": None if document_id else "ingest returned no document",
        }


KB_SYNC_WORKFLOWS = [KbSyncSourceWorkflow]

__all__ = [
    "COMMIT_RETRY", "COMMIT_TIMEOUT", "KB_INGEST_CHILD_WORKFLOW",
    "KB_SYNC_ACTIVITY_NAME", "KB_SYNC_COMMIT_ACTIVITY_NAME", "KB_SYNC_WORKFLOW",
    "KB_SYNC_WORKFLOWS", "KbSyncSourceWorkflow", "SYNC_HEARTBEAT_TIMEOUT",
    "SYNC_RETRY", "SYNC_TIMEOUT",
]
