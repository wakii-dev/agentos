"""Plan rows for the data half: knowledge (text · chunk · FAQ) · shift history.

Data only — see ``plan.py`` for provenance, the split rationale (rules §6.2) and the
list of columns deliberately not carried (``embedding`` is re-embedded in v3,
``tsv`` is GENERATED).
"""
from __future__ import annotations

from services.runtime.etl_v2.plan_workforce import TS
from services.runtime.etl_v2.spec import TENANT_MERGE, EntitySpec

# ── Group 4: knowledge — text · chunk · FAQ ─────────────────────────────────
# v2 and v3 are column-identical here, so the maps are 1:1 apart from the two
# derived columns v3 owns (embedding → re-embedded; tsv → GENERATED).
KNOWLEDGE: tuple[EntitySpec, ...] = (
    EntitySpec(
        entity="kb_collection",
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
        watermark_column="created_at",
        notes="UNIQUE (tenant_id, name): the frt→ho merge can collide two same-named "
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
        # v2 "chờ duyệt OCR" has no v3 state; "processing" keeps it out of retrieval
        # until a person finishes it (fail-safe, never served).
        value_maps={"status": {"ocr_review": "processing"}},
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
            "source_id": "source_id",
            "external_id": "external_id",
            "doc_date": "doc_date",
            "doc_date_kind": "doc_date_kind",
            "doc_date_span": "doc_date_span",
            "sync_run_id": "sync_run_id",
            **TS,
        },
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
        serial_pk="id",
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
        },
        serial_pk="id",
        notes="'embedding' is NOT carried (v3 re-embeds — ADR-0069 §4) and 'tsv' is a "
        "GENERATED column v3 rebuilds on insert. The chunk COUNT is reconciled.",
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
            **TS,
        },
        value_maps={"tenant_id": TENANT_MERGE},
        serial_pk="id",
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
        where="started_at >= %(cutoff)s",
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
        where="run_id IN (SELECT run_id FROM runs WHERE started_at >= %(cutoff)s)",
        watermark_column="started_at",
        notes="Destination PK is BIGSERIAL but the natural key is (run_id, step_id) — "
        "that is the UNIQUE constraint the upsert targets, so a re-run updates in "
        "place instead of appending a second step row. The v2 'id' is not carried.",
    ),
)

