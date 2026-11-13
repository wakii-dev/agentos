# kb-doc-faq-lifecycle — Stage 1 done (T-1, agent S1-A)

> Spec: `docs/specs/kb-doc-faq-lifecycle.html` · Date 2026-10-27 · No commit (orchestrator commits).
> **Exit-gate verdict: PARTIAL** — own tests + guardrails + ruff green; 47 existing approval-chain
> tests go red BY DESIGN (D-3 changes the seeded chain + its roles) and must be migrated by S2-B
> (list below). Spec §Tasks T-1 therefore NOT flipped to ✅.

## Files changed
| File | Change |
|---|---|
| `services/runtime/migrations/kb_doc_faq_lifecycle.py` (NEW, 413 LOC) | DDL (6 tables + kb_document/kb_faq columns + CHECKs + indexes), lock-free `schema_complete`, `apply_postgres` |
| `services/runtime/migrations/kb_doc_faq_lifecycle_data.py` (NEW, 211 LOC) | catalogue seeds, one-shot 2-level chain convergence (`run_one_shot` → `converge_chain`), chain/role constants |
| `services/runtime/migrations/__init__.py` | registered `_apply_kb_doc_faq_lifecycle_postgres(conn)` LAST in `_apply_all` (file kept at 500 LOC: canary comment merged to 1 line) |
| `services/runtime/migrations/_kb_vocab.py` | lifecycle vocabularies + 5 `FINAL_CHECKS` rows (writer `kb_doc_faq_lifecycle`); `DECISION_OVERRIDDEN` added to `GATE_DECISIONS_WITH_DELETE` |
| `services/runtime/migrations/kb_feedback_wave.py` | **outside brief list, needed**: `_EXPECTED_VOCABULARY` probes `overridden`, so an already-migrated DB re-writes `kb_gate_log_decision_chk` via its ONE writer (no second writer) |
| `services/runtime/migrations/_kb_rbac_converge.py` | `KB_LEVEL_ROLES`, `KB_RIGHTS_ROLES` — seeded `kb.admin` / `kb.faq.edit` rows converge to include kb.author / kb.lead |
| `services/api/auth.py` | `kb.author`, `kb.lead` in `VALID_ROLES` |
| `services/api/permissions.py` | **outside brief list, needed**: `_KB_HR_GROUP` += kb.author, kb.lead (code default = SOURCE; otherwise an admin "reset to default" or a RBAC write without them makes both stages unactionable — `approval_consistency` 422) |
| `services/api/legacy_role_map.py` | **outside brief list, needed**: import-time guard `_assert_map_covers_valid_roles` requires every VALID_ROLE mapped → `kb.author→("kb","operator")`, `kb.lead→("kb","lead")` |
| `infra/keycloak/realm-export.json`, `agentos-realm.template.json` | realm roles + groups kb.author / kb.lead (drift test realm == VALID_ROLES); kind seed users `hr.operator` += kb.author, `hr.lead` += kb.lead |
| `services/tests/test_kb_doc_faq_lifecycle_schema.py` (NEW) | 29 tests |
| `services/tests/test_kb_v2_port_schema.py` | shared-chain count now "2 active" (was 3 rows) |
| `services/tests/test_rbac_matrix.py` | expected `_KB_HR` default tuple += kb.author, kb.lead |

## Schema added (all idempotent; soft-delete; TIMESTAMPTZ; RLS like `kb_approval_stage`)
**kb_document** — `lifecycle_status TEXT` (CHECK `kb_document_lifecycle_status_chk` ∈ DOC_LIFECYCLE_STATUSES or NULL) ·
`serving BOOL NOT NULL DEFAULT FALSE` · `serving_since TIMESTAMPTZ` (`kb_document_serving_since_chk`: serving ⇒ since NOT NULL; write-once = code, T-3) ·
`empty_faq_since TIMESTAMPTZ` · `ai_no_faq BOOL NOT NULL DEFAULT FALSE` · `uploader_username TEXT` · `file_revision INT NOT NULL DEFAULT 1` ·
`replace_confirmed BOOL` (NULL = no replacement) · `row_version BIGINT NOT NULL DEFAULT 1` (`kb_document_counters_chk` ≥1) ·
`display_code TEXT` (`kb_document_display_code_chk` `^VB-[0-9]{4}-[0-9]{5,}$`; UNIQUE `uq_kb_document_display_code (collection_id, display_code)`).
D-1 pairing `kb_document_lifecycle_ocr_pair_chk`: `lifecycle_status IS NULL OR ((lifecycle_status='ocr_review') = (status='ocr_review'))`
→ **T-4 MUST write `status` and `lifecycle_status` in the SAME UPDATE** (e.g. OCR approve: status ready + lifecycle pending_effective/effective together; today's `doc_ingest.resolve_ocr_review` only sets status — fine for NULL-lifecycle rows, violates for classified rows).

**kb_faq** — `origin_kind` (∈ FAQ_ORIGIN_KINDS) · `ai_model_version` · `prompt_version` · `source_kind` (TEXT/OCR) · `row_version BIGINT NOT NULL DEFAULT 1` ·
`display_seq INT` (UNIQUE `uq_kb_faq_display_seq (source_document_id, display_seq)`) · `first_decided_at TIMESTAMPTZ` + `first_decision` (∈ published/rejected; pair CHECK both-or-neither) ·
`cancel_by_level SMALLINT` (huy_boi: 1 = kb.author, 2 = kb.lead) · `cancel_stage SMALLINT` (cap_duyet_khi_huy 1/2) · `cancel_reason_code TEXT` (shape `^[A-Z][A-Z0-9_]*$`, soft ref to kb_cancel_reason.code) ·
`cancel_note TEXT` (≤500, needs a code; `KHAC` ⇒ note required) · `cancel_revision INT` · `cancel_edited_before BOOL` · `removal_code` (∈ FAQ_REMOVAL_CODES) · `removal_note` (≤500, needs code) ·
`gate_override JSONB` (object with keys by/at/reason/verdict, reason 1..500 chars). Canceller username = `kb_gate_log.actor` of the `rejected` row (no extra column, D-6 list kept).
Cancel-attribute immutability (R-7) is NOT a DB trigger — T-2 enforces in code (or adds a trigger in its own change).

**New tables**: `kb_department_member(id, tenant_id NOT NULL, department_slug [slug CHECK], username, kb_role ∈ {kb.author,kb.lead}, status active/archived, created_at, updated_at, updated_by DEFAULT 'seed', created_by)` — UNIQUE active (tenant, dept, lower(username)) ·
`kb_cancel_reason(id, tenant_id NULL=shared, code, label, counts_for_ai, ocr_only, requires_note, ord, status, audit)` UNIQUE (coalesce(tenant,''), code) ·
`kb_quality_threshold(id, tenant_id, department_slug NULL=all, metric ~ '^(M[1-9]a?|REASON_SHARE)$', period ∈ {document,week}, max_ratio NUMERIC(6,4) 0..1, min_count, status, audit)` ·
`kb_lifecycle_setting(id, tenant_id, department_slug, key snake_case, value JSONB, audit)` ·
`kb_job_run(id, tenant_id, job, started_at, finished_at, outcome ∈ {running,ok,partial,failed} (finished_at NULL ⇔ running), detail JSONB)` ·
`kb_display_seq(tenant_id, scope ∈ {document,faq}, scope_key, last_value, updated_at, PK(tenant_id, scope, scope_key))` — **counter choice: ONE table for both** (document: scope_key = year; faq: scope_key = source document id). Allocate:
`INSERT INTO kb_display_seq (tenant_id, scope, scope_key, last_value) VALUES (%s,%s,%s,1) ON CONFLICT (tenant_id, scope, scope_key) DO UPDATE SET last_value = kb_display_seq.last_value + 1, updated_at = NOW() RETURNING last_value` (row lock serialises; numbers never reused).
Tenancy of kb_document lives on kb_collection, so DB uniqueness of display_code is per collection; per-tenant uniqueness is by construction of the counter.

**Seeds (tenant NULL, WHERE NOT EXISTS per key)**: 9 cancel reasons (SAI_NOI_DUNG, KHONG_CO_TRONG_VB, THIEU_Y, KHONG_HUU_ICH, TRUNG_LAP, DIEN_DAT_KEM, LOI_OCR [counts_for_ai=false, ocr_only], NHAY_CAM [counts_for_ai=false], KHAC [requires_note]) ·
thresholds §11.3 (M8 document 0.40/5, M1 week 0.25/50, M3 week 0.10/50, REASON_SHARE week 0.50/1, M9 week 0.30/20) ·
settings (ocr_sla_business_days=2, expiry_notice_days=7, daily_job_cron "5 0 * * *", daily_job_timezone "Asia/Ho_Chi_Minh").

## 2-level chain (D-3) — single writer explained
`kb_quality_wave2.SEED_STAGES` is left untouched (legacy seeder, `WHERE NOT EXISTS` by key). `kb_doc_faq_lifecycle_data.converge_chain` is the ONE writer of the final shape, run ONCE per DB (marker = `kb_job_run` row `job='migration.kb_doc_faq_lifecycle', outcome='ok'`, detail = counts) so a later admin edit is never reverted:
- every chain group (floor + every tenant/category override): active `draft-review` → archived, its `ord` moved +1000 (per-chain ord key covers archived rows), and a new `author-review` (kb.author, per_question, can_edit, sod_mode off) takes its ord; the archived row KEEPS its key, so the legacy seeder never re-inserts it (tested);
- every active `director-release` → archived (never deleted); every active `lead-review` → role kb.lead, label "Trưởng bộ phận kiểm duyệt", can_edit, per_question;
- the floor (tenant NULL, category NULL) is guaranteed both levels. Other stage keys (admin's own) are untouched.
Result on fresh AND upgraded DB: floor active = [author-review(kb.author, ord 10), lead-review(kb.lead, ord 20)]; draft-review + director-release archived.

## Constants later stages import (never re-spell)
- `services.runtime.migrations._kb_vocab`: `DOC_LIFECYCLE_STATUSES`, `DOC_LIFECYCLE_TERMINAL`, `LIFECYCLE_*` (8), `FAQ_ORIGIN_KINDS` + `ORIGIN_AI/LEAD/MANUAL_AUTHOR/MANUAL_LEAD`, `FAQ_SOURCE_KINDS` + `SOURCE_TEXT/OCR`, `FAQ_REMOVAL_CODES` + `REMOVAL_*` (HR_GO_LE, CLEAR_TAI_LAI_FILE, CASCADE_VB_GO, CASCADE_HET_HL, CASCADE_THAY_THE, CASCADE_TU_CHOI_THAY_THE, MIGRATED), `FAQ_FIRST_DECISIONS`, `APPROVAL_LEVELS`, `DECISION_OVERRIDDEN`, `LIFECYCLE_GATE_DECISIONS`.
- `services.runtime.migrations.kb_doc_faq_lifecycle_data`: `STAGE_AUTHOR`/`STAGE_LEAD`, `ROLE_AUTHOR`/`ROLE_LEAD`, `TWO_LEVEL_CHAIN`, `LEGACY_ROLE_EQUIVALENTS = {"hr.operator": "kb.author", "hr.lead": "kb.lead"}` (**for T-2 `department_access` / `approval_chain.may_act`**: stage roles are now kb.*, so hr.* tokens only keep acting if T-2 honours this map), `SEED_CANCEL_REASONS`, `SEED_QUALITY_THRESHOLDS`, `SEED_LIFECYCLE_SETTINGS`, `MIGRATION_JOB`.
- `services.runtime.migrations.kb_doc_faq_lifecycle`: `DEPARTMENT_MEMBER_ROLES`, `ROW_STATUSES`, `JOB_OUTCOMES`, `DISPLAY_SEQ_SCOPES`, `THRESHOLD_PERIODS`, `NOTE_MAX_CHARS` (500).
- `services.runtime.migrations._kb_rbac_converge`: `KB_LEVEL_ROLES`, `KB_RIGHTS_ROLES`.

## Autonomous decisions / B decisions
- **B decision 2026-10-27 (scope change, via orchestrator): NO data mapping of existing rows** — HR KB documents + FAQs on local and CI are wiped and re-uploaded. R-23 / OQ-4 mapping dropped: no lifecycle/origin/serving/cancel/removal backfill, no display-number backfill, no moving FAQ off archived stages. Every new column is nullable or defaulted and every CHECK admits old-shape rows (no `NOT VALID` needed); test `test_applies_twice_over_old_shape_rows_without_rewriting_them` pins it. **Spec R-23 / "Bảng ánh xạ" / OQ-4 rows need updating by the orchestrator** (spec not edited by S1).
- `first_decided_at IS NULL` on a decided row = excluded from M1–M9 (no metric provenance) — no extra flag column.
- kb.author / kb.lead get exactly hr.operator / hr.lead's KB rights (kb.admin + kb.faq.edit + kb.read baseline). Splitting "config" from "operate" (OQ-7 / D-15 ADMIN_READ_ONLY) is enforced by T-2 `department_access`, not by narrower permission keys.
- Legacy role map: kb.* → domain `kb` (department-agnostic).
- Realm: kb.* granted only to the repo's kind seed users hr.operator / hr.lead; no live Keycloak called. `kb_department_member` NOT seeded (per-tenant data; T-11 seeds HR members on CI; kind/demo seed also needed before E2E — note for T-10/T-11).

## Tests
Command (mutex :5434, `-n 0`):
`AGENTOPS_TEST_PG_URL=postgresql://agentos:agentos@127.0.0.1:5434/agentos_test .venv/bin/python -m pytest services/tests/test_kb_doc_faq_lifecycle_schema.py services/tests/test_kb_v2_port_schema.py services/tests/test_rbac_matrix.py -n 0 -q`
→ new file **29 passed**; with v2-port schema + rbac matrix: all green.

Touched-module regression set (32 files: v2-port schema, migration registry, tenant-member converge, rbac role reconciliation/hr/matrix, kb approval/chain/consistency/workflow/delete/paging/doors, provision realm, admin users, sot guard, authz evaluator, fresh-db migrate, gate log, contact routing, ingest dedup, faq routes, next-step, shorthand group, turn outcome, client roles, marketing personas, infra wiring, keycloak profile, synonyms, domain packs):
**541 passed, 48 failed.** Clean baseline (detached worktree at HEAD, same set minus the new file): **534 passed, 1 failed** (`test_sot_guard.py::test_no_raw_os_environ_outside_config_home` — pre-existing, files `ai/eval/kb_faq_golden_{run,build}.py`, not touched here).
The other **47 are caused by D-3 (intended)**: the floor chain is no longer draft-review → lead-review → director-release with hr.* roles. They assert the 3-step shape / act as hr.operator·hr.lead·hr.approver at stage level. **S2-B (T-2) must migrate them** (honour `LEGACY_ROLE_EQUIVALENTS` in `may_act` and/or re-seed a 3-step chain in those fixtures where the test is about generic chain mechanics):
```
test_kb_faq_approval.py::test_the_shared_chain_is_seeded_as_data
test_kb_faq_approval.py::test_only_the_stage_role_may_push_forward
test_kb_faq_approval.py::test_granularity_is_enforced_from_data_in_both_directions
test_kb_faq_approval.py::test_per_document_release_moves_the_whole_set_in_one_decision
test_kb_faq_approval.py::test_two_level_chain_is_a_data_edit
test_kb_faq_approval.py::test_no_chain_configured_keeps_the_historical_direct_publish
test_kb_faq_approval.py::test_can_edit_false_blocks_rewriting_at_that_stage
test_kb_faq_approval.py::test_the_stage_role_may_edit_and_the_edit_never_publishes
test_kb_faq_approval.py::test_a_role_outside_the_chain_cannot_edit_a_pending_faq
test_kb_faq_approval.py::test_a_sent_back_row_is_still_in_its_stage_queue
test_kb_faq_approval.py::test_reject_needs_a_reason_and_leaves_the_row_unservable
test_kb_faq_approval.py::test_submit_puts_a_rejected_faq_back_at_stage_one
test_kb_faq_approval.py::test_restore_and_acknowledge_cannot_bypass_the_chain
test_kb_faq_approval.py::test_chain_endpoint_is_the_only_source_of_steps
test_kb_faq_approval.py::test_queue_can_be_narrowed_to_one_document
test_kb_faq_approval.py::test_the_permission_opens_the_surface_and_the_stage_decides_the_step
test_kb_faq_approval.py::test_revoking_the_grant_closes_the_WHOLE_faq_surface
test_kb_faq_approval.py::test_faq_from_an_unanswered_question_resolves_it_only_after_the_final_stage
test_kb_approval_chain_category.py::test_a_category_chain_governs_its_category_and_the_floor_governs_the_rest
test_kb_approval_chain_category.py::test_the_more_specific_row_wins_per_stage_key_and_keeps_the_loser_as_an_alias
test_kb_approval_chain_category.py::test_a_category_with_no_chain_of_its_own_falls_back_to_the_floor
test_kb_approval_chain_category.py::test_sod_lets_a_DIFFERENT_person_decide_the_next_step
test_kb_approval_chain_category.py::test_sod_off_is_the_default_and_changes_nothing
test_kb_approval_chain_category.py::test_the_surface_lists_the_configuration_with_its_vocabularies
test_kb_approval_chain_category.py::test_hr_can_edit_step_edits_then_sends_on_when_four_eyes_is_off
test_kb_approval_chain_category.py::test_no_self_edit_step_refuses_the_editor_and_lets_another_person_decide
test_kb_approval_consistency.py::test_a_stage_whose_role_lost_the_permission_is_counted_once
test_kb_approval_consistency.py::test_the_blocked_gauge_is_the_number_of_frozen_faq
test_kb_approval_consistency.py::test_a_warning_names_the_stage_the_role_and_the_frozen_count
test_kb_approval_consistency.py::test_the_admin_override_does_not_mask_a_broken_stage
test_kb_approval_consistency.py::test_a_repaired_grant_sends_the_gauges_back_to_zero
test_kb_approval_consistency.py::test_orphan_editors_names_roles_that_own_no_active_stage
test_kb_approval_consistency.py::test_startup_check_reports_the_broken_stage_without_repairing_it
test_kb_approval_consistency.py::test_a_watched_rbac_write_that_breaks_the_chain_answers_422_but_is_applied
test_kb_approval_consistency.py::test_the_migration_keeps_every_shipped_stage_role_legal
test_kb_faq_workflow.py::test_editing_a_sent_back_faq_returns_it_to_candidate
test_kb_faq_workflow.py::test_the_stage_approval_releases_a_fix_and_clears_the_note
test_kb_faq_delete.py::TestSoftDelete::test_delete_flips_status_and_journals_once
test_kb_faq_delete.py::TestSoftDelete::test_delete_records_the_reason
test_kb_faq_delete.py::TestSoftDelete::test_row_survives_the_delete_no_hard_delete
test_kb_faq_delete.py::TestSoftDelete::test_deleted_faq_is_not_served
test_kb_faq_delete.py::TestSoftDelete::test_second_delete_is_a_no_op
test_kb_faq_delete.py::TestDeletePermission::test_role_that_may_act_may_delete
test_kb_faq_delete.py::TestRestoreDoesNotResurrect::test_document_archive_then_restore_leaves_deleted_faq_deleted
test_kb_faq_delete.py::TestRestoreDoesNotResurrect::test_restore_for_document_skips_deleted_rows
test_kb_approval_release_paging.py::test_a_document_release_moves_every_question_even_past_one_page
test_kb_faq_lifecycle_doors.py::test_at_a_no_self_edit_step_the_author_cannot_approve_their_own_faq
```

Other gates: `ruff check` on all changed .py → All checks passed. `git add -N` + `bash scripts/lint-guardrails.sh --staged` → ALL CLEAN (intent-to-add reset afterwards).
Sizes: kb_doc_faq_lifecycle.py 413, kb_doc_faq_lifecycle_data.py 211, migrations/__init__.py 500 (budget 500).

## Left for later stages
- T-2: `LEGACY_ROLE_EQUIVALENTS` consumption; cancel-attribute immutability; row_version 409 STALE_VERSION; `gate_override` writer + `kb_gate_log` `overridden` row; migrate the 47 red tests.
- T-3: sole writer of `serving` / `serving_since` (write-once) + `empty_faq_since`.
- T-4: write `lifecycle_status` together with `status` (pairing CHECK); retire `restore_for_document`-style resurrection; `uploader_username`, `file_revision`, `replace_confirmed`.
- T-5: `origin_kind`, `ai_model_version`, `prompt_version`, `source_kind` at creation; display numbers via `kb_display_seq` allocator above (and `display_code` at upload — T-4).
- T-6: `kb_job_run` rows (`job` shape `^[a-z0-9][a-z0-9_.-]*$`), read `kb_lifecycle_setting`.
- Optional: add the new columns to `_schema_assert.KB_LAYER_COLUMNS` (canary) — not done (file outside list); `kb_doc_faq_lifecycle.schema_complete` + FINAL_CHECKS canary already cover them.
