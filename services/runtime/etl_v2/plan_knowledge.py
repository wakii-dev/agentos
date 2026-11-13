"""Plan rows for the data half: knowledge (text · chunk · FAQ) · shift history.

Data only — see ``plan.py`` for provenance and the split rationale (rules §6.2).
Columns deliberately not carried are declared per entity in ``dropped_columns``
(R-25); the v2-only columns T-2 ported are mapped as optional (an older v2 lacks them).
"""
from __future__ import annotations

from services.runtime.etl_v2.plan_workforce import TS
from services.runtime.etl_v2.spec import TENANT_MERGE, EntitySpec

# ── Group 4: knowledge — text · chunk · FAQ ─────────────────────────────────
# v2 and v3 are column-identical here (after kb-v2-port T-2), so the maps are 1:1
# apart from the GENERATED columns v3 computes itself.
KNOWLEDGE: tuple[EntitySpec, ...] = (
    EntitySpec(
        entity="kb_collection",
        append_only="document container; v2 @5daf8ee6 has no DELETE path "
        "(documents retire instead)",
        group="knowledge",
        src_table="kb_collection",
        dst_table="kb_collection",
        key=("id",),
        column_map={"id": "id", "tenant_id": "tenant_id", "name": "name"},
        optional_column_map={
            "source_type": "source_type",
            "freshness_ttl": "freshness_ttl",
            "created_at": "created_at",
        },
        value_maps={"tenant_id": TENANT_MERGE},
        serial_pk="id",
        unique_keys=(("tenant_id", "name"),),
        # No watermark: v2 has no updated_at here and created_at misses a rename.
        notes="UNIQUE (tenant_id, name): the ho→frt merge can collide two same-named "
        "collections. That raises rather than silently merging knowledge from two "
        "legal entities — the runbook has the pre-cutover dedupe query.",
    ),
    EntitySpec(
        entity="kb_document",
        group="knowledge",
        src_table="kb_document",
        dst_table="kb_document",
        key=("id",),
        column_map={"id": "id", "collection_id": "collection_id"},
        # status is carried 1:1: v3 has every v2 state, incl. ``ocr_review`` (the
        # "Chờ duyệt OCR" queue). Guarded by value_map_check + the status
        # distribution reconcile (spec kb-faq-admin-restore R-8).
        optional_column_map={
            "source_uri": "source_uri",
            "content": "content",
            "hash": "hash",
            "version": "version",
            "doc_code": "doc_code",
            "title": "title",
            "status": "status",
            "effective_from": "effective_from",
            "effective_to": "effective_to",
            "supersedes_id": "supersedes_id",
            "object_key": "object_key",
            "mime_type": "mime_type",
            "error_code": "error_code",
            "owner_contact": "owner_contact",
            "external_id": "external_id",
            "doc_date": "doc_date",
            "doc_date_kind": "doc_date_kind",
            "doc_date_span": "doc_date_span",
            # v2-only columns (kb-v2-port R-26; T-2 added them to v3).
            "provenance": "provenance",
            "allow_download": "allow_download",
            "external_url": "external_url",
            "category_id": "category_id",
            "quality_flags": "quality_flags",
            "broken_space_ratio": "broken_space_ratio",
            **TS,
        },
        # kb/<tenant>/… — the tenant segment follows TENANT_MERGE in the row and in
        # the copied object (objects.py), through the same function (R-27).
        object_keys={"object_key": 1},
        id_refs={"collection_id": "kb_collection", "category_id": "kb_category",
                 "supersedes_id": "kb_document"},
        dropped_columns={
            "source_id": "points at kb_source, which stays in v2 (NOT_MIGRATED): a carried "
            "id would name an unrelated v3 connector",
            "sync_run_id": "points at kb_sync_run, which stays in v2 (NOT_MIGRATED)",
        },
        retire=("status", "archived"),
        serial_pk="id",
        watermark_column="updated_at",
        notes="The 'văn bản' of the group; tenant comes via kb_collection. Rows are "
        "streamed in id order so the supersedes_id self-reference always points at an "
        "already-inserted (older, lower-id) row.",
    ),
    EntitySpec(
        entity="kb_section",
        group="knowledge",
        src_table="kb_section",
        dst_table="kb_section",
        key=("id",),
        column_map={
            "id": "id",
            "document_id": "document_id",
            "tenant_id": "tenant_id",
            "content_hash": "content_hash",
        },
        optional_column_map={"section_path": "section_path", "ord": "ord"},
        value_maps={"tenant_id": TENANT_MERGE},
        id_refs={"document_id": "kb_document"},
        serial_pk="id",
        unique_keys=(("document_id", "ord"),),
        # AD-S4-5: v2 re-ingest rebuilds sections; a vanished one is archived, never
        # deleted (kb_faq references it). Written rows are backed by a live v2 row.
        constants={"status": "active"},
        retire=("status", "archived"),
        notes="Required before kb_faq: kb_faq.section_id REFERENCES kb_section(id).",
    ),
    EntitySpec(
        entity="kb_chunk",
        group="knowledge",
        src_table="kb_chunk",
        dst_table="kb_chunk",
        key=("id",),
        column_map={"id": "id", "document_id": "document_id", "text": "text"},
        optional_column_map={
            "ord": "ord",
            "metadata": "metadata",
            "section_id": "section_id",
            "section_path": "section_path",
            "page_from": "page_from",
            "embedding": "embedding",
        },
        dropped_columns={"tsv": "GENERATED in v3 (rebuilt from text on insert)"},
        id_refs={"document_id": "kb_document", "section_id": "kb_section"},
        serial_pk="id",
        # AD-S4-3: v2 re-ingest rebuilds chunks under new ids; (document_id, ord) is the
        # natural key a new v2 chunk succeeds a vanished one by (no DB constraint — the
        # id map only joins on it). A row the pass writes is backed by a LIVE v2 row, so
        # it is (re)activated; --retire-missing archives mapped chunks whose v2 row is
        # gone. Never deleted (rules §5.2); every serving reader filters on status.
        unique_keys=(("document_id", "ord"),),
        constants={"status": "active"},
        retire=("status", "archived"),
        notes="'embedding' IS carried (kb-v2-port R-28: same e5-base model, revision and "
        "768 dims on both sides); 'reembed --check' gates it after the pass.",
    ),
    EntitySpec(
        entity="kb_document_audience",
        group="knowledge",
        src_table="kb_document_audience",
        dst_table="kb_document_audience",
        key=("document_id", "kind", "value"),
        column_map={"document_id": "document_id", "tenant_id": "tenant_id",
                    "kind": "kind", "value": "value"},
        value_maps={"tenant_id": TENANT_MERGE},
        id_refs={"document_id": "kb_document"},
        # AD-S4-5: a revoked v2 audience row is archived ⇒ the ACL predicate drops it.
        constants={"status": "active"},
        retire=("status", "archived"),
        notes="Who may read a document. Without it every migrated document is "
        "invisible to retrieval (RBAC-in-SQL), so the KB would 'answer nothing'.",
    ),
    EntitySpec(
        entity="kb_faq",
        group="knowledge",
        src_table="kb_faq",
        dst_table="kb_faq",
        key=("id",),
        column_map={
            "id": "id",
            "tenant_id": "tenant_id",
            "question": "question",
            "answer": "answer",
        },
        optional_column_map={
            "answer_spans": "answer_spans",
            "source_document_id": "source_document_id",
            "section_id": "section_id",
            "section_path": "section_path",
            "origin": "origin",
            "status": "status",
            "effective_from": "effective_from",
            "effective_to": "effective_to",
            "published_by": "published_by",
            "published_at": "published_at",
            "reject_reason": "reject_reason",
            "paraphrases": "paraphrases",
            "needs_review": "needs_review",
            "needs_review_reason": "needs_review_reason",
            "source_content_hash": "source_content_hash",
            "edited_by": "edited_by",
            "edited_at": "edited_at",
            "retract_reason": "retract_reason",
            "revision": "revision",
            "embedding": "embedding",
            # v2-only columns (kb-v2-port R-26).
            "review_note": "review_note",
            "approval_stage_id": "approval_stage_id",
            "section_ord": "section_ord",
            "source_unanswered_id": "source_unanswered_id",
            "near_dup_of": "near_dup_of",
            "near_dup_score": "near_dup_score",
            "needs_dup_review": "needs_dup_review",
            **TS,
        },
        value_maps={"tenant_id": TENANT_MERGE},
        id_refs={
            "source_document_id": "kb_document", "section_id": "kb_section",
            "approval_stage_id": "kb_approval_stage",
            "source_unanswered_id": "kb_unanswered", "near_dup_of": "kb_faq",
        },
        serial_pk="id",
        retire=("status", "archived"),
        watermark_column="updated_at",
    ),
)

# ── Group 5: shift history, most recent 90 days ─────────────────────────────
RUNS: tuple[EntitySpec, ...] = (
    EntitySpec(
        entity="runs",
        group="runs",
        src_table="runs",
        dst_table="runs",
        key=("run_id",),
        column_map={
            "run_id": "run_id",
            "workflow_id": "workflow_id",
            "status": "status",
            "started_at": "started_at",
        },
        optional_column_map={
            "workflow_version": "workflow_version",
            "finished_at": "finished_at",
            "inputs_json": "inputs_json",
            "outputs_json": "outputs_json",
            "error": "error",
            "workspace": "workspace",
            "initiator": "initiator",
            "tenant_id": "tenant_id",
        },
        value_maps={"tenant_id": TENANT_MERGE},
        # TD-1206: shifts of workflows that crossed only; a run on a v2 version whose
        # label was appended in v3 follows the new label.
        where="started_at >= %(cutoff)s AND workflow_id = ANY(%(kept_workflows)s)",
        transforms={"workflow_version": "appended_run_version_label"},
        watermark_column="started_at",
        notes="ADR-0069 §4: older shifts stay in v2 read-only. workflow_version is "
        "carried as text; workflow_version_id stays NULL because v2 runs never "
        "referenced workflow_versions.id.",
    ),
    EntitySpec(
        entity="run_steps",
        group="runs",
        src_table="run_steps",
        dst_table="run_steps",
        key=("run_id", "step_id"),
        column_map={
            "run_id": "run_id",
            "step_id": "step_id",
            "step_type": "step_type",
            "status": "status",
            "started_at": "started_at",
        },
        optional_column_map={
            "finished_at": "finished_at",
            "inputs_json": "inputs_json",
            "outputs_json": "outputs_json",
            "log_json": "log_json",
            "error": "error",
        },
        # v2 run_steps has no tenant column; inherit the parent shift's tenant.
        select_exprs={
            "tenant_id": "(SELECT r.tenant_id FROM runs r WHERE r.run_id = s.run_id)"
        },
        value_maps={"tenant_id": TENANT_MERGE},
        # Scoped to the same window as its parent: run_steps.run_id REFERENCES
        # runs(run_id), so a step whose run was filtered out has no parent row.
        where="run_id IN (SELECT run_id FROM runs WHERE started_at >= %(cutoff)s "
        "AND workflow_id = ANY(%(kept_workflows)s))",
        dropped_columns={"id": "v2 serial; v3 assigns its own, rows are addressed by "
                         "(run_id, step_id)"},
        watermark_column="started_at",
        notes="Destination PK is BIGSERIAL but the natural key is (run_id, step_id) — "
        "that is the UNIQUE constraint the upsert targets, so a re-run updates in "
        "place instead of appending a second step row. The v2 'id' is not carried.",
    ),
)

