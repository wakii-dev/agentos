"""Generic producer seam persisting deterministic ER-3 questions."""
from __future__ import annotations

from typing import Any, Mapping

from .session_vault import SessionVault
from .unverified_payload_vault import protect_payload
from .unverified_question_projector import from_grounding, from_reconciliation_frame
from .unverified_resolution_repository import QuestionRecord, UnverifiedResolutionRepository


def persist_unverified_questions(
    *, store: Any, run_id: str, step_id: str, outputs: Mapping[str, Any],
    operations: list[dict[str, Any]], op_outputs: Mapping[str, Any],
) -> int:
    run = store.get_run(run_id)
    snapshot = run.get("inputs") if isinstance(run, dict) else None
    options = snapshot.get("_execution_options") if isinstance(snapshot, dict) else None
    if not isinstance(options, dict) or options.get("unverified_resolution") is not True:
        return 0
    if options.get("reconciliation_projection") is not True:
        return 0
    tenant_id = str(run.get("tenant_id") or "")
    if not tenant_id or not getattr(store, "dsn", None):
        return 0
    source_revision = f"{run_id}:{step_id}"
    projected = []
    if outputs.get("content_kind") == "structured_data":
        projected.extend(from_grounding(outputs, source_revision))
    for value in outputs.values():
        if isinstance(value, dict) and value.get("content_kind") == "structured_data":
            projected.extend(from_grounding(value, source_revision))
    for op in operations:
        if op.get("kind") == "reconcile":
            projected.extend(from_reconciliation_frame(
                op_outputs.get(str(op.get("id") or "")), source_revision,
                list((op.get("params") or {}).get("key") or []),
            ))
    repository = UnverifiedResolutionRepository(store.dsn)
    vault = SessionVault()
    from services.api.unverified_resolution_config import settings
    existing = repository.list_questions(
        tenant_id, run_id, limit=settings.questions_per_run_max
    )
    fingerprints = {row["fingerprint_sha256"] for row in existing}
    projected = [item for item in projected if item.fingerprint not in fingerprints]
    remaining = max(0, settings.questions_per_run_max - len(existing))
    if remaining == 0:
        return 0
    projected = projected[:remaining]
    for item in projected:
        encrypted = (protect_payload(vault, item.offered_payload)
                     if item.offered_payload is not None else None)
        repository.project_question(tenant_id, run_id, QuestionRecord(
            item.question_id, source_revision, step_id, item.kind, item.fingerprint,
            item.identity, item.masked_display, encrypted, item.reason_code,
            item.allowed_actions,
        ))
    return len(projected)


__all__ = ["persist_unverified_questions"]
