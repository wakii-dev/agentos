"""Plan rows for the KB data v2 grew after the import point (kb-v2-port R-26).

Provenance: the column lists are the v2 ``origin/ci`` @ ``a51e47ba`` shape. They were
read from a v3 database migrated with the 11 ported v2 KB migrations (kb-v2-port T-2),
which the data diff report (§a) and T-2's schema check show to be column-identical to
v2 for every table below; the Δ columns were cross-checked against the v2 migration
sources by name.

What is here
============
* :data:`KB_PREREQ` — tables other KB rows point at, so they run FIRST:
  ``kb_category`` (← document, message, unanswered, approval stage),
  ``kb_approval_stage`` (← FAQ), ``kb_unanswered`` (← FAQ ``source_unanswered_id``).
* :data:`KB_V2_ONLY` — the rest of the v2-only feature tables and the audit trail.
* :data:`KB_CHAT` — chat history, last ``AGENTOS_ETL_RUN_WINDOW_DAYS`` (90) days
  (OQ-7): a conversation crosses over when it changed in the window or holds a message
  from it, and then with ALL its messages, so no thread arrives half-empty.
* :data:`GUARD` — tenant guard-policy overrides and the redacted guard events of the
  same window.
* :data:`NOT_MIGRATED` — every other ``kb_*`` / ``guard_*`` v2 table, with the reason.

Seeded tables: v3 migrations seed shared ``kb_category`` / ``kb_approval_stage`` rows
exactly as v2 did. The ids are carried (other rows reference them); ``ownership``
adopts a seed row only when it agrees on the natural key, and fails loud otherwise.
``kb_shorthand`` and ``guard_policy`` are keyed on their natural key instead — nothing
references their ids.
"""
from __future__ import annotations

from services.runtime.etl_v2.spec import TENANT_MERGE, EntitySpec

_CREATED = {"created_at": "created_at"}
_TS = {"created_at": "created_at", "updated_at": "updated_at"}
_ARCHIVE = ("status", "archived")

#: Chat window (OQ-7). ``%(cutoff)s`` is bound by the engine; never interpolated.
_CONVERSATION_IN_WINDOW = (
    "updated_at >= %(cutoff)s OR id IN "
    "(SELECT m.conversation_id FROM kb_message m WHERE m.created_at >= %(cutoff)s)"
)

KB_PREREQ: tuple[EntitySpec, ...] = (
    EntitySpec(
        entity="kb_category",
        group="knowledge",
        src_table="kb_category",
        dst_table="kb_category",
        key=("id",),
        column_map={"id": "id", "slug": "slug", "label": "label"},
        optional_column_map={
            "tenant_id": "tenant_id", "ord": "ord", "status": "status",
            "owner_contact": "owner_contact", "owner_department_slug": "owner_department_slug",
            **_TS,
        },
        value_maps={"tenant_id": TENANT_MERGE},
        serial_pk="id",
        unique_keys=(("tenant_id", "slug"),),
        retire=_ARCHIVE,
        watermark_column="updated_at",
        # kb-doc-faq-lifecycle D-17: v3 refuses a category without its owning department.
        # B: no KB data migration (wiped + re-uploaded) ⇒ a v2 category without one is
        # skipped with its documents / FAQs / messages and reported, never invented.
        required={"owner_department_slug": "kb_category_owner_department_chk (R-25)"},
    ),
    EntitySpec(
        entity="kb_approval_stage",
        group="knowledge",
        src_table="kb_approval_stage",
        dst_table="kb_approval_stage",
        key=("id",),
        column_map={"id": "id", "stage_key": "stage_key", "role": "role"},
        optional_column_map={
            "tenant_id": "tenant_id", "label": "label", "can_edit": "can_edit",
            "ord": "ord", "granularity": "granularity", "status": "status",
            "category_id": "category_id", "sod_mode": "sod_mode", **_TS,
        },
        value_maps={"tenant_id": TENANT_MERGE},
        serial_pk="id",
        id_refs={"category_id": "kb_category"},
        # D-3 (kb-doc-faq-lifecycle): v2's 3-step chain arrives as the 2-level chain.
        transforms={c: f"kb_stage_{c}" for c in ("stage_key", "role", "label", "can_edit",
                                                   "granularity", "status")},
        unique_keys=(("tenant_id", "category_id", "stage_key"),
                     ("tenant_id", "category_id", "ord")),
        retire=_ARCHIVE,
        watermark_column="updated_at",
    ),
    EntitySpec(
        entity="kb_unanswered",
        append_only="event log of unanswered questions; v2 @5daf8ee6 has no DELETE path",
        group="knowledge",
        src_table="kb_unanswered",
        dst_table="kb_unanswered",
        key=("id",),
        column_map={"id": "id", "tenant_id": "tenant_id",
                    "question_redacted": "question_redacted", "reason": "reason"},
        optional_column_map={
            "stopped_at_tier": "stopped_at_tier", "top_score": "top_score",
            "resolved_at": "resolved_at", "category_id": "category_id", **_CREATED,
        },
        value_maps={"tenant_id": TENANT_MERGE},
        id_refs={"category_id": "kb_category"},
        serial_pk="id",
        notes="The curation backlog, carried whole (no window): kb_faq."
        "source_unanswered_id points into it. Text is already redacted in v2.",
    ),
)

KB_V2_ONLY: tuple[EntitySpec, ...] = (
    EntitySpec(
        entity="kb_category_suggestion",
        append_only="HITL verdict events; v2 @5daf8ee6 has no DELETE path",
        group="knowledge",
        src_table="kb_category_suggestion",
        dst_table="kb_category_suggestion",
        key=("id",),
        column_map={"id": "id", "tenant_id": "tenant_id",
                    "suggested_slug": "suggested_slug", "verdict": "verdict"},
        optional_column_map={"document_id": "document_id", "chosen_slug": "chosen_slug",
                             "actor": "actor", "model": "model", **_CREATED},
        value_maps={"tenant_id": TENANT_MERGE},
        id_refs={"document_id": "kb_document"},
        serial_pk="id",
    ),
    EntitySpec(
        entity="kb_faq_variant",
        group="knowledge",
        src_table="kb_faq_variant",
        dst_table="kb_faq_variant",
        key=("id",),
        column_map={"id": "id", "tenant_id": "tenant_id", "faq_id": "faq_id",
                    "text": "text"},
        optional_column_map={"source": "source", "embedding": "embedding", **_CREATED},
        value_maps={"tenant_id": TENANT_MERGE},
        id_refs={"faq_id": "kb_faq"},
        serial_pk="id",
        unique_keys=(("faq_id", "text"),),
        notes="Vector carried (R-28); reembed --check gates it after the pass.",
        # AD-S4-5: v2 deletes these on edit; a vanished one is archived.
        constants={"status": "active"},
        retire=("status", "archived"),
    ),
    EntitySpec(
        entity="kb_shorthand",
        append_only="dictionary rows change status, never vanish; v2 @5daf8ee6 has no DELETE path",
        group="knowledge",
        src_table="kb_shorthand",
        dst_table="kb_shorthand",
        key=("tenant_id", "term"),
        conflict_target="(COALESCE(tenant_id, '')), term",
        column_map={"term": "term", "expansion": "expansion"},
        optional_column_map={
            "tenant_id": "tenant_id", "kind": "kind", "status": "status",
            "source": "source", "note": "note", "created_by": "created_by",
            "source_document_id": "source_document_id", **_TS,
        },
        dropped_columns={
            "id": "addressed by (tenant_id, term); v3 seeds the shared dictionary with "
            "its own ids and nothing references kb_shorthand.id",
            "group_id": "derived label (min id of the synonym component) that "
            "migrations.kb_shorthand_group recomputes from v3 ids on every boot",
        },
        value_maps={"tenant_id": TENANT_MERGE},
        id_refs={"source_document_id": "kb_document"},
        watermark_column="updated_at",
    ),
    EntitySpec(
        entity="kb_table",
        group="knowledge",
        src_table="kb_table",
        dst_table="kb_table",
        key=("id",),
        column_map={"id": "id", "tenant_id": "tenant_id", "table_key": "table_key"},
        optional_column_map={
            "section_id": "section_id", "title": "title", "measure": "measure",
            "unit": "unit", "axes": "axes", "row_count": "row_count", "status": "status",
            "quarantine_reason": "quarantine_reason", "source_hash": "source_hash", **_TS,
        },
        value_maps={"tenant_id": TENANT_MERGE},
        id_refs={"section_id": "kb_section"},
        serial_pk="id",
        unique_keys=(("tenant_id", "table_key", "section_id"),),
        retire=_ARCHIVE,
        watermark_column="updated_at",
    ),
    EntitySpec(
        entity="kb_table_row",
        group="knowledge",
        src_table="kb_table_row",
        dst_table="kb_table_row",
        key=("id",),
        column_map={"id": "id", "table_id": "table_id", "tenant_id": "tenant_id"},
        optional_column_map={
            "keys": "keys", "keys_folded": "keys_folded", "value_text": "value_text",
            "value_num": "value_num", "evidence_span": "evidence_span", "row_ord": "row_ord",
        },
        value_maps={"tenant_id": TENANT_MERGE},
        id_refs={"table_id": "kb_table"},
        serial_pk="id",
        # AD-S4-5: v2 deletes these on edit; a vanished one is archived.
        constants={"status": "active"},
        retire=("status", "archived"),
    ),
    EntitySpec(
        entity="kb_gate_log",
        append_only="audit log; v2 @5daf8ee6 has no DELETE path",
        group="knowledge",
        src_table="kb_gate_log",
        dst_table="kb_gate_log",
        key=("id",),
        column_map={"id": "id", "tenant_id": "tenant_id",
                    "subject_kind": "subject_kind", "decision": "decision"},
        optional_column_map={
            "subject_id": "subject_id", "document_id": "document_id",
            "section_path": "section_path", "reason_code": "reason_code",
            "detail": "detail", "gate_version": "gate_version", "actor": "actor",
            "approval_stage_id": "approval_stage_id", "actor_role": "actor_role",
            **_CREATED,
        },
        value_maps={"tenant_id": TENANT_MERGE},
        id_refs={"document_id": "kb_document", "approval_stage_id": "kb_approval_stage"},
        poly_refs={"subject_id": ("subject_kind", {
            "faq": "kb_faq", "fact": "kb_fact", "document": "kb_document"})},
        serial_pk="id",
        watermark_column="created_at",
        notes="Governance audit trail (append-only), carried whole. A subject v2 "
        "hard-deleted has no mapping: subject_id becomes NULL (counted).",
    ),
)

KB_CHAT: tuple[EntitySpec, ...] = (
    EntitySpec(
        entity="kb_conversation",
        group="knowledge",
        src_table="kb_conversation",
        dst_table="kb_conversation",
        key=("id",),
        column_map={"id": "id", "tenant_id": "tenant_id", "user_sub": "user_sub"},
        optional_column_map={"title": "title", "scope_id": "scope_id", "status": "status",
                             **_TS},
        value_maps={"tenant_id": TENANT_MERGE},
        minted_pk="id",
        id_refs={"scope_id": "kb_scope"},
        where=_CONVERSATION_IN_WINDOW,
        retire=_ARCHIVE,
        watermark_column="updated_at",
    ),
    EntitySpec(
        entity="kb_message",
        append_only="chat transcript; v2 @5daf8ee6 has no DELETE path (the conversation retires)",
        group="knowledge",
        src_table="kb_message",
        dst_table="kb_message",
        key=("id",),
        column_map={"id": "id", "conversation_id": "conversation_id",
                    "tenant_id": "tenant_id", "role": "role", "content": "content"},
        optional_column_map={
            "citations": "citations", "verdict": "verdict", "tier": "tier",
            "intent": "intent", "feedback": "feedback", "feedback_note": "feedback_note",
            "scope_id": "scope_id", "standalone_question": "standalone_question",
            "clarify_options": "clarify_options", "feedback_reason": "feedback_reason",
            "outcome": "outcome", "outcome_reason": "outcome_reason",
            "next_step": "next_step", "category_id": "category_id",
            "department_codes": "department_codes", **_CREATED,
        },
        value_maps={"tenant_id": TENANT_MERGE},
        minted_pk="id",
        id_refs={"conversation_id": "kb_conversation", "scope_id": "kb_scope",
                 "category_id": "kb_category"},
        json_refs={"citations": {"chunk_id": "kb_chunk", "document_id": "kb_document",
                                 "faq_id": "kb_faq"}},
        where="conversation_id IN (SELECT c.id FROM kb_conversation c WHERE "
        "c.updated_at >= %(cutoff)s OR c.id IN (SELECT m.conversation_id FROM "
        "kb_message m WHERE m.created_at >= %(cutoff)s))",
        notes="No watermark: feedback / outcome are written after created_at.",
    ),
    EntitySpec(
        entity="kb_citation",
        append_only="answer evidence log; v2 @5daf8ee6 has no DELETE path",
        group="knowledge",
        src_table="kb_citation",
        dst_table="kb_citation",
        key=("id",),
        column_map={"id": "id", "run_id": "run_id", "chunk_id": "chunk_id"},
        optional_column_map={"score": "score", **_CREATED},
        id_refs={"chunk_id": "kb_chunk"},
        serial_pk="id",
        watermark_column="created_at",
    ),
)

GUARD: tuple[EntitySpec, ...] = (
    EntitySpec(
        entity="guard_policy",
        group="knowledge",
        src_table="guard_policy",
        dst_table="guard_policy",
        key=("tenant_id", "surface"),
        conflict_target="(COALESCE(tenant_id, '')), surface",
        column_map={"tenant_id": "tenant_id", "surface": "surface"},
        optional_column_map={
            "version": "version", "categories": "categories",
            "allow_examples": "allow_examples", "fail_closed": "fail_closed",
            "support_contact": "support_contact", "status": "status",
            "updated_by": "updated_by", "updated_at": "updated_at",
        },
        dropped_columns={"id": "addressed by (tenant_id, surface); v3 keeps its own id"},
        value_maps={"tenant_id": TENANT_MERGE},
        where="tenant_id IS NOT NULL",
        retire=_ARCHIVE,
        notes="Tenant overrides only: the platform default (tenant_id NULL) is seeded "
        "by v3 from default_policy.json and must not be overwritten by v2's copy.",
    ),
    EntitySpec(
        entity="guard_event",
        append_only="guard audit log; v2 @5daf8ee6 has no DELETE path",
        group="knowledge",
        src_table="guard_event",
        dst_table="guard_event",
        key=("id",),
        column_map={"id": "id", "tenant_id": "tenant_id", "surface": "surface",
                    "direction": "direction", "action": "action"},
        optional_column_map={
            "category": "category", "source": "source", "text_redacted": "text_redacted",
            "model": "model", "latency_ms": "latency_ms", "turn_id": "turn_id",
            "policy_version": "policy_version", "status": "status", **_CREATED,
        },
        value_maps={"tenant_id": TENANT_MERGE},
        serial_pk="id",
        where="created_at >= %(cutoff)s",
        watermark_column="created_at",
        notes="Redacted guard audit, same 90-day window as chat history.",
    ),
)

#: Every other v2 ``kb_*`` / ``guard_*`` table, with the reason it stays in v2.
#: ``coverage`` aborts on a table that is in neither the plan nor this map, and the
#: report prints each one with its source row count.
NOT_MIGRATED: dict[str, str] = {
    "kb_ingest_job": "upload job history; the documents it produced migrate as "
    "kb_document, and its object_key points at v2 staging uploads",
    "kb_source": "connector configuration; credential_ref is bound to v2's vault, so a "
    "connector is re-created in v3 (0 rows on v2 local; count in the report)",
    "kb_sync_run": "run history of kb_source connectors (see kb_source)",
    "kb_sync_state": "cursor state of kb_source connectors (see kb_source)",
    "kb_schema_state": "v3-owned schema version stamp, written by v3 migrations",
}

#: Groups whose source tables must ALL be planned or listed in NOT_MIGRATED.
TABLE_COVERED_GROUPS: tuple[str, ...] = ("knowledge",)
TABLE_PREFIXES: tuple[str, ...] = ("kb_", "guard_")
#: Groups whose tenants must already be v3 tenants with a /chains/<tenant> group (R-29).
TENANT_GATED_GROUPS: tuple[str, ...] = ("knowledge",)

__all__ = [
    "GUARD",
    "KB_CHAT",
    "KB_PREREQ",
    "KB_V2_ONLY",
    "NOT_MIGRATED",
    "TABLE_COVERED_GROUPS",
    "TABLE_PREFIXES",
    "TENANT_GATED_GROUPS",
]
