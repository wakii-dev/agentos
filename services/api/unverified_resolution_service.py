"""API-facing ER-3 service over PostgreSQL repository and protected vault."""
from __future__ import annotations

import base64
import hashlib
import hmac
import json
from typing import Any
from uuid import uuid4

from psycopg import Error as PsycopgError
from services.runtime.unverified_payload_vault import protect_payload
from services.runtime.unverified_resolution_repository import (
    AcceptedAnswer, ResolutionConflict, UnverifiedResolutionRepository,
)

from .unverified_resolution_models import (
    AnswersRequest, MaskedValue, QuestionCounts, QuestionEntity, QuestionField,
    QuestionItem, QuestionsResponse,
)


class ResolutionNotAvailable(Exception):
    def __init__(self, reason: str = "not_requested") -> None:
        self.reason = reason


class ResolutionStorageError(Exception):
    pass


def opaque_actor_id(actor: str, secret: bytes) -> str:
    """Stable audit identity without exposing username/email to audit SSE."""
    return hmac.new(secret, actor.encode(), hashlib.sha256).hexdigest()[:24]


def _canonical(value: Any) -> bytes:
    return json.dumps(value, sort_keys=True, ensure_ascii=False,
                      separators=(",", ":"), default=str).encode()


def _cursor_encode(question_id: str, secret: bytes) -> str:
    payload = question_id.encode()
    return base64.urlsafe_b64encode(
        payload + hmac.new(secret, payload, hashlib.sha256).digest()
    ).decode().rstrip("=")


def _cursor_decode(cursor: str | None, secret: bytes) -> str | None:
    if cursor is None:
        return None
    try:
        raw = base64.urlsafe_b64decode(cursor + "=" * (-len(cursor) % 4))
        payload, signature = raw[:-32], raw[-32:]
        if len(signature) != 32 or not hmac.compare_digest(
            signature, hmac.new(secret, payload, hashlib.sha256).digest()
        ):
            raise ValueError
        return payload.decode()
    except (ValueError, UnicodeDecodeError) as exc:
        raise ValueError("invalid cursor") from exc


class UnverifiedResolutionService:
    def __init__(self, repository: UnverifiedResolutionRepository, *, vault,
                 audit_store, audit_secret: bytes):
        self._repository = repository
        self._vault = vault
        self._audit_store = audit_store
        self._audit_secret = audit_secret

    def list_questions(self, *, tenant_id: str, run_id: str, status: str | None,
                       kind: str | None, cursor: str | None,
                       page_size: int) -> QuestionsResponse:
        after = _cursor_decode(cursor, self._audit_secret)
        try:
            rows = self._repository.list_questions(
                tenant_id, run_id, state=status, kind=kind,
                after_question_id=after, limit=page_size + 1,
            )
        except PsycopgError as exc:
            raise ResolutionStorageError from exc
        page, more = rows[:page_size], len(rows) > page_size
        items = [self._public_question(row) for row in page]
        try:
            counts_raw = self._repository.count_questions(tenant_id, run_id)
        except PsycopgError as exc:
            raise ResolutionStorageError from exc
        counts = QuestionCounts.model_validate({
            key: counts_raw.get(key, 0) for key in QuestionCounts.model_fields
        })
        next_cursor = _cursor_encode(page[-1]["question_id"], self._audit_secret) if more else None
        return QuestionsResponse(run_id=run_id, status="available", items=items,
                                 counts=counts, next_cursor=next_cursor)

    @staticmethod
    def _public_question(row: dict[str, Any]) -> QuestionItem:
        identity = row.get("identity_json") if isinstance(row.get("identity_json"), dict) else {}
        masked = row.get("masked_display_json") if isinstance(row.get("masked_display_json"), dict) else {}
        field = identity.get("field")
        entity = identity.get("entity")
        offered = masked.get("offered_value")
        if not isinstance(offered, dict) and isinstance(masked.get("display"), str):
            offered = {"display": masked["display"], "masked": True}
        masked_entity = masked.get("entity") if isinstance(masked.get("entity"), dict) else {}
        candidates = masked.get("candidates", masked_entity.get("candidates", []))
        return QuestionItem(
            question_id=row["question_id"], version=row["version"], kind=row["kind"],
            step_id=row["step_id"],
            field=QuestionField.model_validate(field) if isinstance(field, dict) else None,
            entity=QuestionEntity.model_validate(entity) if isinstance(entity, dict) else None,
            offered_value=MaskedValue.model_validate(offered) if isinstance(offered, dict) else None,
            candidates=candidates if isinstance(candidates, list) else [],
            reason_code=row["reason_code"], allowed_actions=list(row["allowed_actions_json"]),
            state=row["state"],
        )

    def accept_answers(self, *, tenant_id: str, run_id: str, actor: str,
                       request: AnswersRequest) -> dict:
        """Accept through the repository's resolution+outbox atomic transaction.

        The API deliberately never starts Temporal directly: ``queued`` is returned
        only after ``accept_batch`` commits both the immutable batch and its durable
        outbox work item. The background dispatcher owns delivery and retries.
        """
        actor_hash = opaque_actor_id(actor, self._audit_secret)
        resolution_id = f"res_{uuid4().hex}"
        request_dump = request.model_dump(mode="json")
        request_hash = hashlib.sha256(_canonical(request_dump)).hexdigest()
        accepted: list[AcceptedAnswer] = []
        for answer in request.answers:
            dumped = answer.model_dump(mode="json", exclude_none=True)
            protected = {key: dumped[key] for key in ("value", "target_entity_id", "comment")
                         if key in dumped}
            ciphertext = None
            if protected:
                ciphertext = protect_payload(self._vault, protected)
            accepted.append(AcceptedAnswer(
                question_id=answer.question_id, question_version=answer.question_version,
                action=answer.action, protected_payload_encrypted=ciphertext,
                payload_sha256=hashlib.sha256(_canonical(protected)).hexdigest(),
                provenance="human_confirmed" if answer.action == "accept_offered" else None,
            ))
        try:
            row = self._repository.accept_batch(
                tenant_id, run_id, resolution_id=resolution_id,
                idempotency_key=request.idempotency_key, request_sha256=request_hash,
                actor_id=actor_hash, answers=accepted,
            )
        except PsycopgError as exc:
            raise ResolutionStorageError from exc
        actual_id = row["resolution_id"]
        payload = {"resolution_id": actual_id, "status": "queued",
                   "accepted_question_ids": [a.question_id for a in request.answers]}
        # actor=None prevents Store.audit copying username into emitted SSE data.
        self._audit_store.audit(
            run_id=run_id, actor=None, tenant_id=tenant_id,
            event_type="resolution.queued",
            payload={"resolution_id": actual_id, "status": "queued",
                     "question_count": len(request.answers), "actor_id": actor_hash},
        )
        return payload


__all__ = ["ResolutionConflict", "ResolutionNotAvailable", "ResolutionStorageError",
           "UnverifiedResolutionService", "opaque_actor_id"]
