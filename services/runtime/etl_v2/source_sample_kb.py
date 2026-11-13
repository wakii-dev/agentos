"""Synthetic v2 rows for the KB data added by kb-v2-port (R-25…R-29).

Merged into ``source_sample.SAMPLE``. One row per behaviour, as in that module:

* ``kb_category`` id 1 / ``kb_approval_stage`` id 1 — v2 copies of rows v3's own
  migrations SEED with the same id and natural key ⇒ ``ownership`` must ADOPT them.
  Both categories carry an owning department, which v3 requires (D-17); a category
  without one is skipped (``required``, pinned in ``test_etl_v2_required``).
* tenant ``frt`` everywhere ⇒ the ADR-0062 merge to ``ho`` applies to the new
  entities too; the document key in the legacy spelling ``kb/ho/…`` becomes ``kb/frt/…`` (R-27, TD-1202).
* chat: ``conv-in`` changed inside the window (with one message OLDER than the window,
  which must still cross over — threads are never split); ``conv-old`` did not, and
  stays in v2 with its message (OQ-7).
* ``guard_policy``: the platform default (``tenant_id`` NULL) must NOT cross over;
  the tenant override must. ``guard_event``: one in, one out of the window.
* ``kb_ingest_job`` — a NOT_MIGRATED table with a row, so the report's count is real.
* vectors: 768-d, deterministic, so the checksum covers the carried embeddings.

Synthetic by construction — no real names, documents or credentials (rules §9).
"""
from __future__ import annotations

import datetime as _dt

_NOW = _dt.datetime(2026, 10, 1, 8, 30, tzinfo=_dt.timezone.utc)
_IN = _NOW - _dt.timedelta(days=3)
_OUT = _NOW - _dt.timedelta(days=200)


def vec(seed: int) -> str:
    """A deterministic 768-d vector literal (pgvector text format)."""
    return "[" + ",".join(f"{((seed * 31 + i) % 97) / 97:.4f}" for i in range(768)) + "]"


KB_SAMPLE: dict[str, list[dict[str, object]]] = {
    "kb_category": [
        {"id": 1, "tenant_id": None, "slug": "human-resources", "label": "Nhân sự",
         "ord": 10, "status": "active", "owner_department_slug": "hr",
         "created_at": _NOW, "updated_at": _NOW},
        {"id": 11, "tenant_id": "frt", "slug": "leave-policy", "label": "Nghỉ phép",
         "ord": 20, "status": "active", "owner_department_slug": "hr",
         "created_at": _NOW, "updated_at": _NOW},
    ],
    "kb_approval_stage": [
        {"id": 1, "tenant_id": None, "stage_key": "draft-review", "label": "Soạn thảo",
         "role": "hr.operator", "can_edit": True, "ord": 10,
         "granularity": "per_question", "status": "active", "sod_mode": "off",
         "created_at": _NOW, "updated_at": _NOW},
    ],
    "kb_unanswered": [
        {"id": 51, "tenant_id": "frt", "question_redacted": "Hỏi về [PERSON]",
         "reason": "no_answer", "top_score": 0.2, "category_id": 11, "created_at": _NOW},
    ],
    "kb_intent_example": [
        {"id": 91, "tenant_id": "frt", "intent": "kb_question", "text": "nghỉ phép",
         "origin": "seed", "created_at": _NOW, "text_folded": "nghi phep",
         "embedding": vec(91), "embedding_folded": vec(92)},
    ],
    "kb_category_suggestion": [
        {"id": 101, "tenant_id": "frt", "document_id": 11,
         "suggested_slug": "leave-policy", "chosen_slug": "leave-policy",
         "verdict": "accepted", "actor": "hr.lead", "created_at": _NOW},
    ],
    "kb_faq_variant": [
        {"id": 111, "tenant_id": "frt", "faq_id": 41, "text": "Được nghỉ mấy ngày?",
         "source": "paraphrase", "embedding": vec(111), "created_at": _NOW},
    ],
    "kb_shorthand": [
        {"id": 7, "tenant_id": None, "term": "nv-etl", "expansion": "nhân viên",
         "kind": "abbreviation", "status": "active", "source": "admin",
         "created_at": _NOW, "updated_at": _NOW, "group_id": None},
        {"id": 8, "tenant_id": "frt", "term": "np-etl", "expansion": "nghỉ phép",
         "kind": "synonym", "status": "active", "source": "admin",
         "created_at": _NOW, "updated_at": _NOW, "group_id": 8},
    ],
    "kb_table": [
        {"id": 61, "tenant_id": "frt", "section_id": 21, "table_key": "leave-days",
         "title": "Số ngày nghỉ", "axes": ["grade"], "row_count": 1,
         "status": "published", "source_hash": "th1",
         "created_at": _NOW, "updated_at": _NOW},
    ],
    "kb_table_row": [
        {"id": 71, "table_id": 61, "tenant_id": "frt", "keys": {"grade": "A"},
         "keys_folded": {"grade": "a"}, "value_text": "12", "value_num": 12,
         "evidence_span": "12 ngày", "row_ord": 0},
    ],
    "kb_gate_log": [
        {"id": 81, "tenant_id": "frt", "subject_kind": "faq", "subject_id": 41,
         "decision": "published", "actor": "hr.lead", "approval_stage_id": 1,
         "actor_role": "hr.lead", "created_at": _NOW},
    ],
    "kb_conversation": [
        {"id": "conv-in", "tenant_id": "frt", "user_sub": "u-1", "title": "Nghỉ phép",
         "status": "active", "created_at": _OUT, "updated_at": _IN},
        {"id": "conv-old", "tenant_id": "frt", "user_sub": "u-2", "title": "Cũ",
         "status": "active", "created_at": _OUT, "updated_at": _OUT},
    ],
    "kb_message": [
        {"id": "m-1", "conversation_id": "conv-in", "tenant_id": "frt", "role": "user",
         "content": "Nghỉ phép bao nhiêu ngày?", "citations": [], "outcome": "answered",
         "created_at": _OUT},
        {"id": "m-2", "conversation_id": "conv-in", "tenant_id": "frt",
         "role": "assistant", "content": "12 ngày/năm", "citations": [{"chunk_id": 31}],
         "verdict": "answered", "category_id": 11,
         "created_at": _IN},
        {"id": "m-old", "conversation_id": "conv-old", "tenant_id": "frt",
         "role": "user", "content": "Câu cũ", "citations": [], "created_at": _OUT},
    ],
    "kb_citation": [
        {"id": 121, "run_id": "m-2", "chunk_id": 31, "score": 0.9, "created_at": _NOW},
    ],
    "guard_policy": [
        {"id": 1, "tenant_id": None, "surface": "*", "version": 1, "categories": [],
         "allow_examples": [], "fail_closed": True, "status": "active",
         "updated_by": "seed", "updated_at": _NOW},
        {"id": 2, "tenant_id": "frt", "surface": "kb_chat", "version": 3,
         "categories": [{"id": "pay"}], "allow_examples": [], "fail_closed": True,
         "status": "active", "updated_by": "hr.admin", "updated_at": _NOW},
    ],
    "guard_event": [
        {"id": 131, "tenant_id": "frt", "surface": "kb_chat", "direction": "input",
         "category": "pay", "action": "block", "source": "model",
         "text_redacted": "[REDACTED]", "policy_version": 3, "created_at": _IN},
        {"id": 132, "tenant_id": "frt", "surface": "kb_chat", "direction": "input",
         "category": "pay", "action": "block", "source": "model",
         "text_redacted": "[REDACTED]", "policy_version": 3, "created_at": _OUT},
    ],
    "kb_ingest_job": [{"id": "job-1", "tenant_id": "frt"}],
}

#: Destination rows per new entity, given :data:`KB_SAMPLE` and a 90-day window.
KB_EXPECTED_ROWS: dict[str, int] = {
    "kb_category": 2, "kb_approval_stage": 1, "kb_unanswered": 1,
    "kb_category_suggestion": 1, "kb_faq_variant": 1, "kb_shorthand": 2,
    "kb_table": 1, "kb_table_row": 1, "kb_gate_log": 1,
    "kb_conversation": 1,           # conv-old stays in v2
    "kb_message": 2,                # conv-in's whole thread, incl. its old message
    "kb_citation": 1,
    "guard_policy": 1,              # the platform default stays v3's own
    "guard_event": 1,               # the 200-day-old event stays in v2
}

__all__ = ["KB_EXPECTED_ROWS", "KB_SAMPLE", "vec"]
