"""Plan rows for derived knowledge (scope applicability, facts, entities, intent examples).

Without these the migrated KB answers but cannot scope ("Cần chọn phạm vi") or use the
facts v2 already extracted. Same schema on both sides; ``kb_intent_example`` vectors
(incl. the v2-only ``embedding_folded``) are carried (kb-v2-port R-28).
"""

from __future__ import annotations

from services.runtime.etl_v2.spec import TENANT_MERGE, EntitySpec
from services.runtime.migrations.kb_entity_layer import ENTITY_TYPE_RENAMES, NAME_FOLD_SQL

#: v2 entity-type ids renamed in v3 (``pham_vi`` → ``admin_area``, T-14). ONE source:
#: the migration that moves already-seeded v3 rows owns the list.
ENTITY_TYPES = dict(ENTITY_TYPE_RENAMES)

#: ``subject_kind`` → the entity whose id ``subject_id`` holds.
_SUBJECTS = {"document": "kb_document", "faq": "kb_faq", "fact": "kb_fact",
             "table": "kb_table"}
#: ``kb_conflict.subject_a/b`` prefixes (``faq_publish`` / ``supersede`` write them).
_CONFLICT_SUBJECTS = {k: v for k, v in _SUBJECTS.items() if k != "table"}

# Derived knowledge v2 already computed (scope applicability, facts, entities…).
# Same schema on both sides; generated from the live catalogues 2026-10-17 (spec v3-v2-parity P-5).
KNOWLEDGE_DERIVED: tuple[EntitySpec, ...] = (
    EntitySpec(
        entity="kb_scope",
        group="knowledge",
        src_table="kb_scope",
        dst_table="kb_scope",
        key=("id",),
        column_map={"id": "id", "tenant_id": "tenant_id"},
        optional_column_map={
            "business_unit": "business_unit",
            "label": "label",
            "aliases": "aliases",
            "source_department_codes": "source_department_codes",
            "status": "status",
            "created_at": "created_at",
            "updated_at": "updated_at",
            "parent_id": "parent_id",
        },
        value_maps={"tenant_id": TENANT_MERGE},
        id_refs={"parent_id": "kb_scope"},
        serial_pk="id",
        unique_keys=(("tenant_id", "business_unit"),),
        retire=("status", "archived"),
        watermark_column="updated_at",
    ),
    EntitySpec(
        entity="kb_entity_type",
        append_only="type vocabulary; v2 @5daf8ee6 has no DELETE path",
        group="knowledge",
        src_table="kb_entity_type",
        dst_table="kb_entity_type",
        key=("type",),
        column_map={"type": "type"},
        optional_column_map={"label": "label", "status": "status", "created_at": "created_at"},
        value_maps={"type": ENTITY_TYPES},
    ),
    EntitySpec(
        entity="kb_attribute_registry",
        append_only="attribute vocabulary; v2 @5daf8ee6 has no DELETE path",
        group="knowledge",
        src_table="kb_attribute_registry",
        dst_table="kb_attribute_registry",
        key=("key",),
        column_map={"key": "key"},
        optional_column_map={
            "label": "label",
            "value_type": "value_type",
            "unit_hint": "unit_hint",
            "status": "status",
            "created_at": "created_at",
        },
    ),
    EntitySpec(
        entity="kb_entity",
        group="knowledge",
        src_table="kb_entity",
        dst_table="kb_entity",
        key=("id",),
        column_map={"id": "id", "tenant_id": "tenant_id"},
        optional_column_map={
            "type": "type",
            "canonical_name": "canonical_name",
            "aliases": "aliases",
            "aliases_folded": "aliases_folded",
            "status": "status",
            "created_at": "created_at",
            "updated_at": "updated_at",
        },
        dropped_columns={"name_folded": "GENERATED in v3 (from canonical_name)"},
        value_maps={"tenant_id": TENANT_MERGE, "type": ENTITY_TYPES},
        serial_pk="id",
        # v3 is UNIQUE on the GENERATED name_folded: compare the folded name.
        unique_keys=(("tenant_id", "type", "canonical_name"),),
        unique_match={"canonical_name": ("name_folded", NAME_FOLD_SQL)},
        retire=("status", "archived"),
        watermark_column="updated_at",
    ),
    EntitySpec(
        entity="kb_fact",
        group="knowledge",
        src_table="kb_fact",
        dst_table="kb_fact",
        key=("id",),
        column_map={"id": "id", "tenant_id": "tenant_id"},
        optional_column_map={
            "attribute": "attribute",
            "value": "value",
            "unit": "unit",
            "value_type": "value_type",
            "section_id": "section_id",
            "evidence_span": "evidence_span",
            "status": "status",
            "published_by": "published_by",
            "published_at": "published_at",
            "reject_reason": "reject_reason",
            "created_at": "created_at",
            "updated_at": "updated_at",
            "subject_entity_id": "subject_entity_id",
            "attribute_key": "attribute_key",
        },
        value_maps={"tenant_id": TENANT_MERGE},
        id_refs={"section_id": "kb_section", "subject_entity_id": "kb_entity"},
        serial_pk="id",
        retire=("status", "archived"),
        watermark_column="updated_at",
    ),
    EntitySpec(
        entity="kb_relation",
        group="knowledge",
        src_table="kb_relation",
        dst_table="kb_relation",
        key=("id",),
        column_map={"id": "id", "tenant_id": "tenant_id"},
        optional_column_map={
            "subject_entity_id": "subject_entity_id",
            "predicate": "predicate",
            "object_entity_id": "object_entity_id",
            "object_literal": "object_literal",
            "object_unit": "object_unit",
            "object_type": "object_type",
            "source_document_id": "source_document_id",
            "section_id": "section_id",
            "evidence_span": "evidence_span",
            "status": "status",
            "created_at": "created_at",
            "updated_at": "updated_at",
        },
        value_maps={"tenant_id": TENANT_MERGE},
        id_refs={"subject_entity_id": "kb_entity", "object_entity_id": "kb_entity",
                 "source_document_id": "kb_document", "section_id": "kb_section"},
        serial_pk="id",
        retire=("status", "archived"),
        watermark_column="updated_at",
    ),
    EntitySpec(
        entity="kb_conflict",
        group="knowledge",
        src_table="kb_conflict",
        dst_table="kb_conflict",
        key=("id",),
        column_map={"id": "id", "tenant_id": "tenant_id"},
        optional_column_map={
            "scope_id": "scope_id",
            "attribute": "attribute",
            "subject_a": "subject_a",
            "subject_b": "subject_b",
            "status": "status",
            "resolved_by": "resolved_by",
            "resolved_at": "resolved_at",
            "created_at": "created_at",
            "kind": "kind",
            "detail": "detail",
        },
        value_maps={"tenant_id": TENANT_MERGE},
        id_refs={"scope_id": "kb_scope"},
        token_refs={"subject_a": _CONFLICT_SUBJECTS, "subject_b": _CONFLICT_SUBJECTS},
        sorted_pair=("subject_a", "subject_b"),
        serial_pk="id",
        unique_keys=(("tenant_id", "attribute", "subject_a", "subject_b"),),
        # AD-S4-5: a vanished v2 conflict is set to 'archived' (kb_retire_status widens
        # the CHECK); the gate only reads 'open', admin lists exclude 'archived'.
        retire=("status", "archived"),
        notes="No watermark: status/resolution change without a timestamp column.",
    ),
    EntitySpec(
        entity="kb_faq_revision",
        group="knowledge",
        src_table="kb_faq_revision",
        dst_table="kb_faq_revision",
        key=("id",),
        column_map={"id": "id", "tenant_id": "tenant_id"},
        optional_column_map={
            "faq_id": "faq_id",
            "revision": "revision",
            "question": "question",
            "answer": "answer",
            "answer_spans": "answer_spans",
            "paraphrases": "paraphrases",
            "origin": "origin",
            "status": "status",
            "effective_from": "effective_from",
            "effective_to": "effective_to",
            "edited_by": "edited_by",
            "note": "note",
            "created_at": "created_at",
        },
        value_maps={"tenant_id": TENANT_MERGE},
        id_refs={"faq_id": "kb_faq"},
        serial_pk="id",
        unique_keys=(("faq_id", "revision"),),
        retire=("status", "archived"),
    ),
    EntitySpec(
        entity="kb_intent_example",
        group="knowledge",
        src_table="kb_intent_example",
        dst_table="kb_intent_example",
        key=("id",),
        column_map={"id": "id", "tenant_id": "tenant_id"},
        optional_column_map={
            "intent": "intent",
            "text": "text",
            "origin": "origin",
            "created_at": "created_at",
            "embedding": "embedding",
            "embedding_folded": "embedding_folded",
        },
        dropped_columns={"text_folded": "GENERATED in v3 (unaccented text)"},
        value_maps={"tenant_id": TENANT_MERGE},
        serial_pk="id",
        unique_keys=(("tenant_id", "intent", "text"),),
        # AD-S4-5: v2 re-derives intent examples; a vanished one is archived.
        constants={"status": "active"},
        retire=("status", "archived"),
    ),
)

#: Rows that point at entities planned LATER than ``KNOWLEDGE_DERIVED`` (``kb_table``,
#: ``kb_message``): they run after the chat group so every target is mapped first.
KNOWLEDGE_LINKS: tuple[EntitySpec, ...] = (
    EntitySpec(
        entity="kb_applicability",
        group="knowledge",
        src_table="kb_applicability",
        dst_table="kb_applicability",
        key=("subject_kind", "subject_id", "scope_id"),
        column_map={
            "subject_kind": "subject_kind",
            "subject_id": "subject_id",
            "scope_id": "scope_id",
            "tenant_id": "tenant_id",
        },
        optional_column_map={},
        value_maps={"tenant_id": TENANT_MERGE},
        id_refs={"scope_id": "kb_scope"},
        poly_refs={"subject_id": ("subject_kind", _SUBJECTS)},
        # AD-S4-5: v2 deletes scope links on edit; a vanished one is archived and every
        # scope reader filters ``status = 'active'`` (contract: test_kb_retire_status).
        constants={"status": "active"},
        retire=("status", "archived"),
    ),
    EntitySpec(
        entity="kb_faq_feedback",
        append_only="feedback events; v2 @5daf8ee6 has no DELETE path",
        group="knowledge",
        src_table="kb_faq_feedback",
        dst_table="kb_faq_feedback",
        key=("id",),
        column_map={"id": "id", "tenant_id": "tenant_id"},
        optional_column_map={
            "faq_id": "faq_id",
            "helpful": "helpful",
            "message_id": "message_id",
            "created_at": "created_at",
        },
        value_maps={"tenant_id": TENANT_MERGE},
        id_refs={"faq_id": "kb_faq", "message_id": "kb_message"},
        serial_pk="id",
        watermark_column="created_at",
        notes="Append-only. message_id is a soft reference: a message outside the chat "
        "window is not migrated, so the link becomes NULL (counted in the report).",
    ),
)

__all__ = ["ENTITY_TYPES", "KNOWLEDGE_DERIVED", "KNOWLEDGE_LINKS"]
