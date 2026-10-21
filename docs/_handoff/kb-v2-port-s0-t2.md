# kb-v2-port S0 · T-2 — schema (11 v2 KB migrations + `tenants.parent_slug`) (done)

> Spec `docs/specs/kb-v2-port.html` T-2 (R-19, R-26) · v2 source `frt-aix-bo` @ `a51e47ba` · 2026-10-21 · not committed, not deployed.
> Harness components: Orchestration (migration registry), Validation (schema canary, fail-loud), Security (FRT parent read boundary, RLS on every new table).

## Files
| File | Change |
|---|---|
| `services/runtime/migrations/kb_shorthand.py` | **new** (v2 port). Owns the shorthand vocabulary (`STATUSES`, `SOURCES`, `KINDS`, `DEFAULT_KIND`) — v2 imported it from `ai/kb_shorthand_store.py`, which v3 does not have yet. |
| `…/kb_feedback_wave.py` | **new**. `kb_category` (+10 shared seed rows), Δ columns on `kb_document`/`kb_faq`/`kb_message`, `kb_shorthand.kind` CHECK. **One writer** of `kb_faq_status_chk`, `kb_faq_revision_status_chk`, `kb_gate_log_decision_chk`, with their FINAL vocabularies. |
| `…/kb_quality_wave2.py` | **new**. `kb_approval_stage` in **final shape** (`category_id`, `sod_mode` in the CREATE; per-chain `uq_kb_approval_stage_key/_ord` + `idx_kb_approval_stage_lookup` created final), 3-stage shared seed, Δ columns, section FKs `ON DELETE SET NULL`, backfills. **One writer** of `kb_message_outcome_chk` (incl. `infra_error`). |
| `…/_kb_rbac_converge.py` | **new**: R-20 RBAC convergence split out of wave 2 (500-LOC), body unchanged. |
| `…/kb_harness_hardening.py` | **new**. `kb_faq_variant` (+HNSW, RLS), near-dup columns, `kb_message.category_id/department_codes`. One replacement of the inline `kb_message_verdict_check`. |
| `…/kb_table.py` | **new**. `kb_table`, `kb_table_row` (+GIN, RLS); replaces inline `kb_applicability` subject_kind CHECK (admits `table`). Owns `TABLE_STATUSES`/`QUARANTINE_REASONS` (v2 imported them from `knowledge/table_verify.py`). |
| `…/kb_intent_folded.py` | **new**, unchanged from v2 (`text_folded` GENERATED, `embedding_folded`, partial HNSW). |
| `…/kb_governance_wave3.py` | **new**. Role-id + `sod_mode` CHECKs, `kb_category.owner_contact/owner_department_slug`. v2's in-place index widening + duplicate pre-check removed (keys are created final in wave 2). |
| `…/kb_governance_wave4.py`, `…/kb_faq_delete_wave4.py` | **new, verify-only**: keep their constants (v2 import surface), write NO DDL, raise `RuntimeError` if the single writer's CHECK does not admit their verbs. |
| `…/kb_shorthand_group.py`, `…/kb_category_wave4.py` | **new**, v2 bodies (ADR refs renumbered 0072→0078, 0073→0079). |
| `…/_kb_vocab.py` | **new**: every widened KB vocabulary in one place + `FINAL_CHECKS` (constraint → table, column, ONE writer, vocabulary) + `constraint_admits()`. |
| `…/knowledge_policy_kb.py` | v2 v7 port (OCR review: `kb_document.provenance`, `ocr_review`, `kb_gate_log.subject_kind` + `document`); `SCHEMA_VERSION` 6→7; `kb_document_status_chk` written once with `DOC_CHECK_STATUSES` (+`incomplete`,`link_only`). |
| `…/kb_entity_layer.py` | v2 port: `SCOPE_TREE_BACKFILL_SQL` + `backfill_scope_tree()` (eval seeder reuse). |
| `…/tenants.py` | `parent_slug` + FK → `tenants(slug)` + `tenants_parent_not_self` CHECK + `idx_tenants_parent` + seed fptshop/long_chau → frt. |
| `…/_schema_assert.py` | **new**: post-migrate canary moved out of `__init__` (budget) + KB requirements. |
| `…/__init__.py` | Registers the 11 steps at the end of `_apply_all`, in v2 order; re-exports the canary. 497 → 453 LOC. |
| `services/tests/test_kb_v2_port_schema.py` | **new**, 19 tests. |
| `services/tests/test_migration_registry_split.py` | Order snapshot + the 11 KB steps. |
| `services/tests/conftest.py` | not changed (no shared helper was needed). |

## Tables and columns added
- **v2-only tables (7):** `kb_shorthand`, `kb_category`, `kb_category_suggestion`, `kb_approval_stage`, `kb_faq_variant`, `kb_table`, `kb_table_row`. All have RLS enabled (same policy shape as v2), `TIMESTAMPTZ`, soft-delete via `status`, and only cascade derived children (`kb_faq_variant`, `kb_table_row`).
- **Δ columns:** `kb_document` provenance, allow_download, external_url, category_id, quality_flags, broken_space_ratio · `kb_faq` review_note, approval_stage_id, section_ord, source_unanswered_id, near_dup_of, near_dup_score, needs_dup_review · `kb_intent_example` text_folded, embedding_folded · `kb_message` feedback_reason, outcome, outcome_reason, next_step, category_id, department_codes · `kb_unanswered` category_id · `kb_gate_log` approval_stage_id, actor_role · `kb_shorthand` kind, source_document_id, group_id · `kb_category` owner_contact, owner_department_slug · `tenants` parent_slug.
- **Final CHECKs (one writer each, `_kb_vocab.FINAL_CHECKS`):** `kb_document_status_chk` (knowledge_policy_kb) · `kb_faq_status_chk`, `kb_faq_revision_status_chk`, `kb_gate_log_decision_chk` (kb_feedback_wave) · `kb_message_outcome_chk` (kb_quality_wave2) · `kb_message_verdict_check` (kb_harness_hardening).

## Migration ids (registry order, after `_apply_workflow_owner_backfill_postgres`)
`_apply_kb_shorthand_postgres` → `_apply_kb_feedback_wave_postgres` → `_apply_kb_quality_wave2_postgres` → `_apply_kb_harness_hardening_postgres` → `_apply_kb_table_postgres` → `_apply_kb_intent_folded_postgres` → `_apply_kb_governance_wave3_postgres` → `_apply_kb_governance_wave4_postgres` → `_apply_kb_faq_delete_wave4_postgres` → `_apply_kb_shorthand_group_postgres` → `_apply_kb_category_wave4_postgres`. `tenants.parent_slug` rides the existing `_apply_tenants_postgres`; the v7 KB policy changes ride `_apply_knowledge_layer_postgres` (version stamp 7).

## Autonomous decisions (deviations from a 1:1 v2 copy)
1. **One final writer per widened CHECK** (R-26). v2 re-widened `kb_gate_log_decision_chk` 4×, FAQ status 2×, outcome 2×, doc status 2×. Now each is written once; governance-wave-4 and faq-delete-wave-4 only verify. All v2 constant names and values are kept and re-exported.
2. **`kb_approval_stage` created final** (category_id, sod_mode, per-chain keys). This is the "widened `uq_kb_approval_stage_*` directly" item from the diff report.
3. **`parent_slug` seed is one-shot.** v2 re-ran `UPDATE … WHERE parent_slug IS NULL` on every boot. That silently re-parented a tenant an admin had un-parented. Now the seed runs only in the same block that creates the column.
4. Vocabularies whose v2 owner module is not ported yet (`kb_shorthand_store`, `knowledge/table_verify`) now live in the migration. **T-13/T-7 must import them from `migrations.kb_shorthand` / `migrations.kb_table` and must not re-spell them.**
5. `kb_query_norm.SYNONYMS` is not in v3 yet. The seed writes abbreviations only and logs a warning. The first boot after T-13 adds `SYNONYMS` seeds them (`ON CONFLICT DO NOTHING`).

## Verification (PG `agentos-test-pg` :5434, `-n 0`)
- `python -m services.runtime.migrate` on fresh scratch DB `kbport_t2_scratch`: pass 1 rc 0, pass 2 rc 0. The full schema signature (1523 columns, 453 constraints, 439 indexes, 34 policies, seed counts, `kb.*` RBAC rows) is **byte-identical** between the two passes.
- **Upgrade path:** DB `kbport_t2_upgrade` migrated by HEAD code (KB v6, inline narrow CHECKs), then by this tree twice. Both rc 0, idempotent, and the schema is **identical to the fresh DB** (0 differing columns, constraints, indexes or policies).
- **Red-when-removed:** each of the 9 DDL steps (and the `parent_slug` DDL) was removed in turn on a fresh DB, and `migrations.apply` raised each time. The canary names the missing objects (e.g. `missing: kb_table, kb_table_row`). The 2 verify-only steps are pinned by `test_kb_steps_registered_in_v2_order` + the registry snapshot.
- `pytest services/tests/test_kb_v2_port_schema.py -n 0`: **19 passed**.
- Regression (migration*, kb_*, tenant*, rbac*, etl_v2*, fresh_db, s26a, session_policy; 83 files): **1977 passed, 0 failed** (216 s).
- `ruff`: clean on every file I added or changed, except 2 findings that are also on HEAD (`_apply_guard.py` F401, `kb_entity_layer.py` F541) and that I left alone.
- `scripts/lint-guardrails.sh` (whole repo): PASSED WITH WARNINGS. The T-20 legacy-name gate passes, with 0 SQL renames. My only warning is in the existing `test_migration_registry_split.py` env read.

## Debt / notes for the orchestrator (ledger is yours)
- **RBAC:** the R-20 convergence adds `hr.operator/hr.lead/hr.approver` to the `kb.admin` and `kb.faq.edit` rows (where `updated_by='seed'`), matching v2. The v3 code default (`permissions._AUTHORING_GROUP`) does not include them. Whoever owns `permissions.py` should decide whether the code default becomes `_KB_AUTHORING_GROUP`, so that the DB and the code agree.
- **T-16:** a cycle longer than self-parent is not refused in the DB (v2 same); the `/admin/tenants` write path must refuse it.
- **T-13:** `kb_shorthand_store` imports the vocabulary from `migrations.kb_shorthand`, and the port also adds `kb_query_norm.SYNONYMS`. **T-7:** `table_verify` imports `TABLE_STATUSES` and `QUARANTINE_REASONS` from `migrations.kb_table`.
- **Shared template:** the 5434 template `agentos_flip_tmpl` was re-migrated in place by this tree, which is additive. Other branches' code re-migrates it idempotently.
- Pre-existing ruff findings: `migrations/_apply_guard.py:50` and `migrations/kb_entity_layer.py:115` (both on HEAD).
