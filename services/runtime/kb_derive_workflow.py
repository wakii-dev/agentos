"""Durable envelope for derivation ALONE — one document, no re-ingest (spec
``kb-harness-wave-3`` R-18 / T-21).

Why this workflow exists at all. Derivation is normally the SECOND activity of
:class:`~services.runtime.kb_ingest_workflow.KbIngestWorkflow`, and for a text-layer
document that is the only moment it is ever needed. A scanned document is different:
ingest reaches ``ocr_review``, so ``kb_derive_knowledge`` skips it
(``reason='ocr_review'`` — it must not propose FAQ from text no human has released),
and the text only becomes derivable LATER, when a ``kb.admin`` approves the OCR. At
that moment there is nothing left to ingest — the sections and chunks already exist —
so the ONLY thing missing is a second run of the derive activity. Hence the
narrowest possible envelope: one ``execute_activity`` and nothing else.

Deliberately NOT one of the alternatives:

* **not inline in the HTTP handler** — derivation is one blocking LLM call per
  section (``faq_gen.propose_for_sections``); a 40-section document runs for minutes
  and would hang, then time out, the approval request;
* **not** :class:`KbIngestWorkflow` — that would re-parse, re-chunk and re-embed text
  that is already stored, and would re-run the supersede grounds the approval has
  just applied;
* **not a copy of the derive logic** — the activity, its gate, its timeouts and its
  retry policy are REUSED (imported below), so there is exactly one derivation path
  in the system and a change to the gate cannot miss this caller.

Fail-loud, unlike the ingest workflow. There, derivation is best-effort because the
upload has already succeeded and a document with no FAQ is still fully usable. Here
derivation is the ENTIRE purpose of the run, so an activity failure fails the
workflow: the Temporal history is then the durable, visible record that this
document's FAQ never got generated (degrade-to-resolvable — an operator can re-run
it). Swallowing it would recreate exactly the silent-zero-FAQ bug R-18 closes.

Determinism: the body touches no clock, no randomness and no I/O, and refers to the
activity BY NAME (:data:`KB_DERIVE_ACTIVITY_NAME`) rather than importing the activity
module — importing ``services.runtime.activities`` inside the workflow sandbox would
pull the whole registry (boto3/pandas) in with it. ``test_kb_ocr_faq_trigger``
asserts the name still equals ``activities.kb_derive.KB_DERIVE_ACTIVITY``, so the
indirection cannot rot.
"""
from __future__ import annotations

from typing import Any

from temporalio import workflow

# Same activity, same budgets, same retry policy as the ingest path's derive step —
# imported, never re-declared, so there is ONE derivation contract (G5 DRY). This
# module is sandbox-safe to import: ``kb_ingest_workflow`` itself imports only
# temporalio + stdlib.
from .kb_ingest_workflow import (
    DERIVE_HEARTBEAT_TIMEOUT,
    DERIVE_RETRY,
    DERIVE_TIMEOUT,
    KB_DERIVE_ACTIVITY_NAME,
)

#: Workflow type name the API starts. Distinct from ``KbIngestWorkflow`` so the two
#: are tellable apart in the Temporal UI and in metrics: "FAQ were derived after an
#: OCR approval" is a different event from "a document was uploaded".
KB_DERIVE_WORKFLOW = "KbDeriveKnowledgeWorkflow"


@workflow.defn(name=KB_DERIVE_WORKFLOW)
class KbDeriveKnowledgeWorkflow:
    """Run ``kb_derive_knowledge`` for one already-ingested, already-ready document."""

    @workflow.run
    async def run(self, payload: dict[str, Any]) -> dict[str, Any]:
        """Derive knowledge for ``payload['document_id']``.

        Payload keys are the derive activity's own (``tenant_id``, ``document_id``,
        optional ``actor`` / ``mock``) — passed straight through, because this
        workflow adds durability, not semantics. The activity re-reads the document's
        status, so a document that left ``ready`` between the approval and this run
        is skipped by the SAME gate the ingest path uses, not by a second rule here.
        """
        result = await workflow.execute_activity(
            KB_DERIVE_ACTIVITY_NAME,
            payload,
            start_to_close_timeout=DERIVE_TIMEOUT,
            heartbeat_timeout=DERIVE_HEARTBEAT_TIMEOUT,
            retry_policy=DERIVE_RETRY,
        )
        return result or {}


KB_DERIVE_WORKFLOWS = [KbDeriveKnowledgeWorkflow]

__all__ = [
    "KB_DERIVE_ACTIVITY_NAME", "KB_DERIVE_WORKFLOW", "KB_DERIVE_WORKFLOWS",
    "KbDeriveKnowledgeWorkflow",
]
