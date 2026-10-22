"""A tiny synthetic v2 dataset — one row per behaviour the ETL must get right.

Used by this package's tests and by the runbook's rehearsal step. Every row exists to
cover a specific path, listed here so a reader can tell data from decoration:

* ``tenants`` — ``frt`` **and** a legacy ``ho`` both present, so the merge (``ho`` → ``frt``, TD-1202) genuinely
  folds two source rows onto one destination key (2 → 1) and the reconciliation's
  fold arithmetic is exercised rather than assumed.
* ``user_domain_assignments`` — the same grant under ``frt`` and ``ho``: a fold on a
  **composite** key, where last-writer-wins must match the upsert. Its values are
  RBAC *ranks* (``lead``/``operator``/…), not skill types: verified identical CHECK
  vocabularies on both sides, so ``archetype`` → ``skill_type`` is a pure rename.
* ``agents`` — ``wk-2`` carries NULL ``description`` / ``created_at`` / ``updated_at``
  (v2 allows it, v3 does not) to exercise the destination-default null-fill; both
  archetypes are in the v3 ``skill_types`` seed, because ``skills.skill_type`` is a
  real FK.
* ``workflows`` — one ``active`` (must translate to ``published``) and one ``draft``;
  one with a NULL ``description``; ``wf-2`` (``fptshop``) uses ``wk-2`` so the
  worker/skill home-tenant rule (TD-1202) has a used and an unused row.
* ``workflow_versions`` — no tenant column in v2: both rows must inherit their
  parent workflow's (merged) tenant through the plan's ``select_exprs``.
* ``runs`` / ``run_steps`` — one shift inside the 90-day window and one **200 days**
  old, which must NOT cross over (ADR-0069 §4), along with its steps.
* ``kb_*`` — a coherent collection → document → section → chunk/FAQ chain so the real
  v3 foreign keys are satisfied, with ids carried verbatim so the ``BIGSERIAL``
  sequence advance can be checked.
* ``agent_recordings`` — ``source_key`` set, which is what the artifact copy keys on.

No real names, hostnames or credentials: synthetic by construction (rules §9).
"""
from __future__ import annotations

import datetime as _dt

from services.runtime.etl_v2.source_sample_kb import KB_EXPECTED_ROWS, KB_SAMPLE, vec

_NOW = _dt.datetime(2026, 10, 1, 8, 30, tzinfo=_dt.timezone.utc)
IN_WINDOW = _NOW - _dt.timedelta(days=3)
#: Older than the 90-day shift window — the row that must stay in v2.
OUT_OF_WINDOW = _NOW - _dt.timedelta(days=200)

#: Source table → rows, in insert (dependency) order.
SAMPLE: dict[str, list[dict[str, object]]] = {
    "tenants": [
        {"slug": "fptshop", "display_name": "FPT Shop", "status": "active",
         "created_at": _NOW, "updated_at": _NOW},
        {"slug": "frt", "display_name": "FPT Retail", "status": "active",
         "created_at": _NOW, "updated_at": _NOW},
        {"slug": "ho", "display_name": "Head Office", "status": "active",
         "created_at": _NOW, "updated_at": _NOW},
    ],
    "domains": [
        {"slug": "tax", "name": "Thuế", "created_at": _NOW, "updated_at": _NOW},
        {"slug": "treasury", "name": "Ngân quỹ", "created_at": _NOW, "updated_at": _NOW},
    ],
    "departments": [
        {"slug": "tax-team", "name": "Phòng Thuế", "domain": "tax",
         "display_order": 10, "created_at": _NOW, "updated_at": _NOW},
        {"slug": "treasury-team", "name": "Phòng Ngân quỹ", "domain": "treasury",
         "display_order": 20, "created_at": _NOW, "updated_at": _NOW},
    ],
    "agents": [
        {"agent_id": "wk-1", "display_name": "An Thuế", "archetype": "extractor",
         "owner_role": "tax.lead", "version": "1.0.0", "status": "active",
         "risk_level": "normal", "config_json": {"mode": "strict"},
         "description": "Đọc hoá đơn", "created_at": _NOW, "updated_at": _NOW},
        # NULLs v2 permitted and v3 does not — the null-fill path.
        {"agent_id": "wk-2", "display_name": "Bình Đối soát", "archetype": "reconcile",
         "owner_role": "treasury.lead", "version": "0.2.0", "status": "active",
         "risk_level": "normal", "config_json": None, "description": None,
         "created_at": None, "updated_at": None},
    ],
    "user_domain_assignments": [
        {"username": "finance.lead", "tenant_id": "frt", "domain_id": "tax",
         "archetype": "lead", "created_by": "platform.admin", "created_at": _NOW},
        # Same grant under the legacy 'ho' spelling → folds into 'frt' with the row above.
        {"username": "finance.lead", "tenant_id": "ho", "domain_id": "tax",
         "archetype": "lead", "created_by": "platform.admin", "created_at": _NOW},
        {"username": "treasury.staff", "tenant_id": "fptshop", "domain_id": "treasury",
         "archetype": "operator", "created_by": "platform.admin", "created_at": _NOW},
    ],
    "workflows": [
        # Both workflows pass the ONE v2 converter (workforce_seed.v2_import: routed by
        # v2_mapping.json to an fptshop finance worker, v3 activities, valid skill spec) —
        # only converted workflows cross (TD-1206). wf-1 uses wk-1, wf-2 uses wk-2, so
        # both recordings follow them.
        {"id": "wf-1", "name": "Đối soát ví điện tử", "description": "Hằng ngày",
         "version": "1.2.0", "domain": "finance", "owner_role": "treasury.lead",
         "definition_json": {"steps": [{"id": "s1", "agent_id": "wk-1"}]}, "status": "active",
         "created_by": "finance.lead", "tenant_id": "fptshop",
         "published_at": _NOW, "created_at": _NOW, "updated_at": _NOW},
        {"id": "wf-2", "name": "Tờ khai thuế", "description": None,
         "version": "0.1.0", "domain": "finance", "owner_role": "tax.lead",
         # uses wk-2 (tenant_home) and carries a v2 agent_spec the converter turns into a
         # v3 skill_spec (TD-1206)
         "definition_json": {"steps": [
             {"id": "s0", "agent_id": "wk-2"},
             {"id": "s1", "config": {"agent_spec": {
                 "agent_id": "lay_to_khai", "mission": "Lấy tờ khai thuế", "inputs": [],
                 "outputs": [{"name": "data", "type": "table"}], "version": 1,
                 "archetype": "fetch", "operations": [{"id": "op_f", "kind": "fetch", "params": {
                     "source": "recording", "recording_id": "rec-2"}}]}}}]},
         "status": "draft", "created_by": "tax.lead",
         "tenant_id": "fptshop", "created_at": None, "updated_at": None},
    ],
    "workflow_versions": [
        {"id": "wfv-1", "workflow_id": "wf-1", "version": "1.0.0",
         "definition_json": {"steps": []}, "published_by": "finance.lead",
         "published_at": _NOW, "changelog": "khởi tạo"},
        {"id": "wfv-2", "workflow_id": "wf-1", "version": "1.2.0",
         "definition_json": {"steps": [{"id": "s1"}]}, "published_by": "finance.lead",
         "published_at": _NOW, "changelog": None},
    ],
    "agent_recordings": [
        {"id": "rec-1", "agent_id": "wk-1", "tenant_id": "frt", "version": 1,
         "recorded_steps": [{"action": "click"}], "recorded_at": _NOW,
         "recorded_by": "finance.lead", "status": "active",
         "source_key": "recordings/rec-1.json", "target_url": "https://example.com/a",
         "dynamic_param_config": []},
        {"id": "rec-2", "agent_id": "wk-2", "tenant_id": "fptshop", "version": 1,
         "recorded_steps": [{"action": "type"}], "recorded_at": _NOW,
         "recorded_by": "treasury.staff", "status": "draft",
         "source_key": "recordings/rec-2.json", "dynamic_param_config": []},
    ],
    "kb_collection": [
        {"id": 1, "tenant_id": "frt", "name": "Chính sách nhân sự",
         "source_type": "manual", "freshness_ttl": 86400, "created_at": _NOW},
    ],
    "kb_document": [
        {"id": 11, "collection_id": 1, "source_uri": "s3://kb/hr.pdf",
         "content": "Nội dung tài liệu", "hash": "h1", "version": 1,
         "title": "Quy định nghỉ phép", "status": "ready", "doc_code": "HR-01",
         "object_key": "kb/ho/hr.pdf", "mime_type": "application/pdf",
         "category_id": 11, "allow_download": False, "quality_flags": [],
         "doc_date": _dt.date(2026, 1, 15), "doc_date_kind": "effective",
         # kb_document_doc_date_span_chk (identical in v2 and v3): a doc_date
         # requires both a kind and a non-blank span.
         "doc_date_span": "2026-01-15/2026-12-31",
         "created_at": _NOW, "updated_at": _NOW},
    ],
    "kb_document_audience": [
        {"document_id": 11, "tenant_id": "frt", "kind": "all", "value": "*"},
    ],
    "kb_section": [
        {"id": 21, "document_id": 11, "tenant_id": "frt",
         "section_path": "1.1", "content_hash": "sh1", "ord": 0},
    ],
    "kb_chunk": [
        {"id": 31, "document_id": 11, "ord": 0, "text": "Nghỉ phép 12 ngày/năm",
         "metadata": {"page": 1}, "section_path": "1.1", "page_from": 1,
         "section_id": 21, "embedding": vec(31)},
        {"id": 32, "document_id": 11, "ord": 1, "text": "Nghỉ không lương",
         "metadata": {}, "section_path": "1.2", "page_from": 2, "section_id": 21,
         "embedding": vec(32)},
    ],
    "kb_faq": [
        {"id": 41, "tenant_id": "frt", "question": "Nghỉ phép bao nhiêu ngày?",
         "answer": "12 ngày/năm", "answer_spans": [], "source_document_id": 11,
         "section_id": 21, "section_path": "1.1", "origin": "manual",
         "status": "published", "published_by": "hr.lead", "published_at": _NOW,
         "paraphrases": [], "needs_review": False, "revision": 1,
         "approval_stage_id": 1, "source_unanswered_id": 51, "section_ord": 0,
         "embedding": vec(41), "created_at": _NOW, "updated_at": _NOW},
    ],
    "runs": [
        {"run_id": "run-in", "workflow_id": "wf-1", "workflow_version": "1.2.0",
         "status": "succeeded", "started_at": IN_WINDOW,
         "finished_at": IN_WINDOW + _dt.timedelta(minutes=4),
         "inputs_json": {"date": "2026-09-28"}, "outputs_json": {"matched": 10},
         "workspace": "ws-1", "initiator": "finance.lead", "tenant_id": "frt"},
        {"run_id": "run-old", "workflow_id": "wf-1", "workflow_version": "1.0.0",
         "status": "succeeded", "started_at": OUT_OF_WINDOW,
         "finished_at": OUT_OF_WINDOW + _dt.timedelta(minutes=2),
         "inputs_json": {}, "workspace": "ws-0", "initiator": "finance.lead",
         "tenant_id": "frt"},
    ],
    "run_steps": [
        {"run_id": "run-in", "step_id": "s1", "step_type": "extract",
         "status": "succeeded", "started_at": IN_WINDOW,
         "finished_at": IN_WINDOW + _dt.timedelta(minutes=1),
         "inputs_json": {}, "outputs_json": {"rows": 10}},
        {"run_id": "run-in", "step_id": "s2", "step_type": "reconcile",
         "status": "succeeded", "started_at": IN_WINDOW + _dt.timedelta(minutes=1),
         "finished_at": IN_WINDOW + _dt.timedelta(minutes=4),
         "inputs_json": {}, "outputs_json": {"matched": 10}},
        # Belongs to the out-of-window shift: must not cross over either.
        {"run_id": "run-old", "step_id": "s1", "step_type": "extract",
         "status": "succeeded", "started_at": OUT_OF_WINDOW,
         "finished_at": OUT_OF_WINDOW + _dt.timedelta(minutes=2),
         "inputs_json": {}},
    ],
}

SAMPLE.update(KB_SAMPLE)  # kb-v2-port: v2-only KB data (source_sample_kb)

#: Rows the ETL must move, per entity, given :data:`SAMPLE` and a 90-day window.
#: Written out rather than computed so a change in behaviour has to be acknowledged
#: here (and reviewed) instead of silently re-deriving its own expectation.
EXPECTED_DESTINATION_ROWS: dict[str, int] = {
    "tenants": 2,                   # legacy ho folded into frt
    "domains": 2,
    "org_units": 2,
    "workers": 2,
    "user_domain_assignments": 2,   # one composite-key fold
    "workflows": 2,
    "workflow_versions": 2,
    "skills": 2,
    "skill_recordings": 2,
    "kb_collection": 1,
    "kb_document": 1,
    "kb_document_audience": 1,
    "kb_section": 1,
    "kb_chunk": 2,
    "kb_faq": 1,
    # Derived knowledge (plan_knowledge_derived): 1:1 copies with no translation
    # beyond the tenant merge — exercised against the REAL v2 snapshot (spec
    # v3-v2-parity P-5: 5.290 applicability · 2.187 facts … reconciled), not here.
    "kb_scope": 0, "kb_entity_type": 0, "kb_attribute_registry": 0, "kb_entity": 0,
    "kb_applicability": 0, "kb_fact": 0, "kb_relation": 0, "kb_conflict": 0,
    "kb_faq_revision": 0, "kb_faq_feedback": 0, "kb_intent_example": 1,
    **KB_EXPECTED_ROWS,
    "runs": 1,                      # the 200-day-old shift stays in v2
    "run_steps": 2,                 # its step stays with it
}

__all__ = ["EXPECTED_DESTINATION_ROWS", "IN_WINDOW", "OUT_OF_WINDOW", "SAMPLE"]
