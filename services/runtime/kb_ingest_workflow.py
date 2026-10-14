"""Durable wrapper workflow for KB document ingest (spec T-6; D-5, ADR-0047 §4).

Why a workflow at all: the repo's generic activity dispatch is driven by
``RunWorkflow``, which is a *run* over a workflow definition — far more machinery
than "parse and embed one uploaded file". Temporal has no supported way to
execute a bare activity without a workflow, so this is the minimum durable
envelope: ONE ``execute_activity`` call with an explicit timeout and retry
policy, and nothing else. The workflow id doubles as the KB ingest job id the
upload endpoint returns.

Determinism: the body touches no clock, no randomness and no I/O, and it refers
to the activity BY NAME (:data:`KB_INGEST_ACTIVITY_NAME`) rather than importing
the activity module — importing ``services.runtime.activities`` inside the
workflow sandbox would pull the whole registry (boto3/pandas) into a sandboxed
import. ``test_kb_routes`` asserts the literal still matches
``activities.kb_ingest.KB_INGEST_ACTIVITY``, so the indirection cannot rot.
"""
from __future__ import annotations

from datetime import timedelta
from typing import Any

from temporalio import workflow
from temporalio.common import RetryPolicy
from temporalio.exceptions import ActivityError

#: Registered Temporal activity name. MUST equal
#: ``services.runtime.activities.kb_ingest.KB_INGEST_ACTIVITY`` (asserted in tests).
KB_INGEST_ACTIVITY_NAME = "kb_ingest_document"

#: Second activity: derive FAQ + facts and run the publish gate (spec T-17).
#: MUST equal ``services.runtime.activities.kb_derive.KB_DERIVE_ACTIVITY``.
KB_DERIVE_ACTIVITY_NAME = "kb_derive_knowledge"

#: Workflow type name used by the API when starting the job.
KB_INGEST_WORKFLOW = "KbIngestWorkflow"

#: A 200-page PDF parse + chunk + embed on CPU is minutes, not seconds. Generous
#: ceiling; the activity itself fails loud long before this on a real fault.
INGEST_TIMEOUT = timedelta(minutes=30)

#: Derivation is one short LLM call per section plus DB writes. Bounded separately so
#: a slow model cannot consume the ingest budget.
DERIVE_TIMEOUT = timedelta(minutes=20)

#: Heartbeat windows (TD-0278). Both activities now ping ``activity.heartbeat``
#: from a background task while their blocking work runs in a thread
#: (``activities._heartbeat.heartbeating``, default every 20s), so a worker lost to
#: an HPA scale-down / rollout / OOM is detected within THIS window instead of
#: after ``start_to_close_timeout`` (30 / 20 minutes) — the difference between a
#: retry in two minutes and a job that looks stuck for half an hour.
#: Comfortably above the heartbeat interval even after the SDK's own throttling
#: (``max_heartbeat_throttle_interval`` 60s).
INGEST_HEARTBEAT_TIMEOUT = timedelta(minutes=2)
DERIVE_HEARTBEAT_TIMEOUT = timedelta(minutes=2)

#: Retry only TRANSIENT faults. A bad object key, an unsupported format or a
#: missing applicability scope are deterministic input errors — retrying them
#: burns the queue and delays the ``failed`` status the admin screen needs.
INGEST_RETRY = RetryPolicy(
    initial_interval=timedelta(seconds=5),
    backoff_coefficient=2.0,
    maximum_interval=timedelta(minutes=1),
    maximum_attempts=3,
    non_retryable_error_types=[
        "ValueError",            # payload validation (dates, scope_ids, audience)
        "ObjectKeyError",        # key does not belong to the tenant (TD-0198)
        "SourceParseError",      # unsupported / corrupt document
        "PermissionError",
    ],
)


#: Derivation retries transient model/DB faults only. A ``ValueError`` here means the
#: document does not belong to the tenant — deterministic, never retried.
DERIVE_RETRY = RetryPolicy(
    initial_interval=timedelta(seconds=10),
    backoff_coefficient=2.0,
    maximum_interval=timedelta(minutes=2),
    maximum_attempts=2,
    non_retryable_error_types=["ValueError", "PermissionError"],
)


@workflow.defn(name=KB_INGEST_WORKFLOW)
class KbIngestWorkflow:
    """Execute ``kb_ingest_document``, then derive knowledge from the result."""

    @workflow.run
    async def run(self, payload: dict[str, Any]) -> dict[str, Any]:
        result = await workflow.execute_activity(
            KB_INGEST_ACTIVITY_NAME,
            payload,
            start_to_close_timeout=INGEST_TIMEOUT,
            heartbeat_timeout=INGEST_HEARTBEAT_TIMEOUT,
            retry_policy=INGEST_RETRY,
        )
        # Derivation is BEST-EFFORT: a document with no FAQ is fully usable (T2 answers
        # it from the chunks), so a model outage must not fail an upload that already
        # succeeded. The outcome is reported inside the result for the admin screen.
        document_id = (result or {}).get("document_id")
        if not document_id or (result or {}).get("skipped"):
            return {**(result or {}), "derive": {"skipped": True}}
        try:
            derived = await workflow.execute_activity(
                KB_DERIVE_ACTIVITY_NAME,
                {"tenant_id": payload.get("tenant_id"), "document_id": document_id},
                start_to_close_timeout=DERIVE_TIMEOUT,
                heartbeat_timeout=DERIVE_HEARTBEAT_TIMEOUT,
                retry_policy=DERIVE_RETRY,
            )
        except ActivityError as exc:
            workflow.logger.warning("kb derive failed for document %s: %s",
                                    document_id, exc)
            return {**result, "derive": {"skipped": True, "error": type(exc).__name__}}
        return {**result, "derive": derived}


KB_INGEST_WORKFLOWS = [KbIngestWorkflow]

__all__ = [
    "DERIVE_HEARTBEAT_TIMEOUT", "DERIVE_RETRY", "DERIVE_TIMEOUT",
    "INGEST_HEARTBEAT_TIMEOUT", "INGEST_RETRY", "INGEST_TIMEOUT",
    "KB_DERIVE_ACTIVITY_NAME", "KB_INGEST_ACTIVITY_NAME", "KB_INGEST_WORKFLOW",
    "KB_INGEST_WORKFLOWS", "KbIngestWorkflow",
]
