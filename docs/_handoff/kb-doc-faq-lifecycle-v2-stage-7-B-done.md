# kb-doc-faq-lifecycle v2 — Stage S7 · Agent B · T-14 done (lifecycle rules + permissions + old paths)

> Spec `docs/specs/kb-doc-faq-lifecycle.html` v2 (R-25…R-36 · D-16, D-17, D-20, D-21, D-22, D-24) ·
> reads `kb-doc-faq-lifecycle-v2-stage-6-A-done.md`, `-stage-6-B-done.md`. Worktree `tmp/wt-kb-lifecycle`,
> branch `feat/kb-doc-faq-lifecycle`. **Not committed.** New files are untracked (orchestrator `git add`).

## Location (rules §13.1)
Harness: **Governance** (department gate, eval, chain shape, permissions, closed doors), **Validation**
(required date/code, QMS 422, duplicate check), **Orchestration** (daily job SLA reminder + schedule re-arm,
source sync off). Templates followed: `department_access.scope_roles` (gate), `routes_kb_lifecycle_admin._write`
(config write + audit), `kb_warnings._LIST_SQL` (one more warning kind), `doc_lifecycle.InvalidTransition`
(409 with code), `_kb_upload.validate_lifecycle_upload` (the ONE upload door).

## Files changed
| File | Change |
|---|---|
| `services/runtime/knowledge/department_access.py` | R-25: no "no department ⇒ by role" branch — `department=None` ⇒ `DepartmentDenied(code=DEPARTMENT_REQUIRED)`; `eval` ⇒ `FORBIDDEN_DEPARTMENT` for everyone (admin too). `pending_counts` lost its unowned branch. New `scope_roles_any` (display-only roles across the token's departments, for the floor chain's `can_act`). New const `CODE_DEPARTMENT_REQUIRED` |
| `services/runtime/knowledge/kb_claims.py` | D-17: `kb/eval/*` groups and an `eval` SSO department grant nothing (`grants_levels`); `KbAuthority.levels_for(None or 'eval') == ∅` |
| `services/runtime/knowledge/chain_shape.py` | **new** — D-16: `guard_create` / `guard_patch` raise 409 `CHAIN_FIXED` (`approval_chain.ChainStateError`) when the resolved chain IS the 2-level chain and the write adds / removes (archives) a step or changes `role` / `sod_mode`. Label / ord / can_edit / granularity pass. Another chain shape (tenant/category with its own chain) stays configurable |
| `services/api/routes_kb_approval.py` | wires `chain_shape` into `POST/PATCH /kb/approval/stages`; `_scoped` for no category = `scope_roles_any` (docstrings trimmed to stay at 400) |
| `services/api/routes_kb_categories.py` | R-26: POST/PATCH need `kb.config`; R-25: `required_department()` ⇒ 422 `DEPARTMENT_REQUIRED` (missing / blank / not kebab-case); omitted owner keeps the slug's current one; a PATCH that clears it, or of a legacy own row without one, is 422. `_guard_owner_change` removed (whole write is kb.config now) |
| `services/api/routes_kb_admin.py` | R-26: `POST /kb/scopes`, `PATCH /kb/scopes/{id}` need `kb.config`; upload passes `category_id` + `file_sha256` to `ingest_payload` |
| `services/api/_kb_lifecycle_admin_db.py` | `SETTING_KEYS` += `faq_review_sla_business_days` (int 1..30), `role_label_author` / `role_label_lead` (non-blank, ≤ 60 chars, per department); `SCHEDULE_SETTINGS` = `daily_job_cron`, `daily_job_timezone` are written on the SHARED row (one schedule per deployment); `put_setting` returns `previous_value` |
| `services/api/routes_kb_lifecycle_admin.py` | job-hour PUT writes, re-arms `kb-lifecycle-daily`, then commits; any Temporal error ⇒ rollback + 503 `SCHEDULE_UPDATE_FAILED`. Audit payload carries `previous_value` (old/new, R-27) |
| `services/runtime/activities/kb_lifecycle.py` | `schedule_from(conn)`, `apply_lifecycle_schedule(client, cron, zone)` (create-or-update, raises); `arm_kb_lifecycle_job` uses them; reminders step emits `faq_over_sla` |
| `services/runtime/knowledge/kb_warnings.py` | (unowned file, the warnings list of R-32) new kind `faq_over_sla` + `SETTING_FAQ_SLA`, `_faq_over_sla` grouping |
| `services/runtime/knowledge/kb_notify.py` | event `faq_over_sla` (recipients uploader + Cấp 2, template); `emit` suppresses every event of an `eval` document / department (counter outcome `suppressed_eval`) |
| `services/runtime/knowledge/doc_lifecycle_rules.py` | **new** — `require_effective_from` / `require_doc_code` (422 `EFFECTIVE_FROM_REQUIRED` / `DOC_CODE_REQUIRED`, `MissingRequired`), `validate_dates` (moved, re-exported by `doc_lifecycle_actions`), `is_lifecycle`, `refuse_lifecycle_rewrite` (409 `LIFECYCLE_DOC_IMMUTABLE`) |
| `services/runtime/knowledge/doc_lifecycle_actions.py` | date edit never clears the effective date (past allowed); re-upload refused on a document without one; imports the rules module (size 479) |
| `services/api/_kb_upload_rules.py` | **new** (split from `_kb_upload` for the 500 budget, re-exported there) — `validate_lifecycle_upload` (+ date/code required, replacement target in the new document's department ⇒ 403, records the file hash), `file_sha256`, `record_file_sha256` |
| `services/api/_kb_upload.py` | `ingest_payload(..., category_id=, file_sha256=)`; `LINK_MODES` → `LINK_MODE_FETCH = "auto"`; reason texts reworded (no "chỉ lưu liên kết") |
| `services/api/routes_kb_doc_link.py` | R-33: read once; unreadable ⇒ 422 `QMS_UNREADABLE`, nothing stored; `mode=link_only` ⇒ 422; date/code required before any fetch; `qms_unreadable()` |
| `services/api/_kb_docs_db.py` | `processing_warning` on every document read (`with_processing_warning`); `create_link_only_document` **removed** (dead after R-33) |
| `services/runtime/knowledge/replacement.py` | `duplicates(..., department=, file_sha256=)` scoped to the department, same-file = parsed-text hash OR uploaded-file SHA-256; `warnings_for` passes the doc's department + latest job hash; `validate_target(..., department=)` ⇒ `DepartmentDenied(FORBIDDEN_DEPARTMENT)` |
| `services/api/routes_kb_doc_lifecycle.py` | new `POST /kb/documents/duplicate-check`; re-upload records the file hash |
| `services/runtime/knowledge/faq_actions.py` | chain branch never offers `restore` / `acknowledge`; `cancel_codes()` adds `cancel_by` / `cancel_level` to every FAQ row of `actions_for_rows` |
| `services/api/_kb_faq_doors.py` | (split of `_kb_faq_db`) HTTP `retract` / `restore` / `acknowledge` under a chain ⇒ 409 `RETRACT_DISABLED` / `RESTORE_DISABLED` / `ACKNOWLEDGE_DISABLED` (`request-changes` already 409 `SEND_BACK_DISABLED`). Internal callers (`roles=None`) unchanged |
| `services/runtime/knowledge/kb_reingest.py`, `faq_regen.py` | D-20: lifecycle documents refused — asked by id ⇒ `InvalidTransition(LIFECYCLE_DOC_IMMUTABLE)`; in a sweep ⇒ reported (`lifecycle_refused` / skip reason `lifecycle_doc_immutable`), untouched |
| `services/api/routes_kb_sources.py` | R-35: `refuse_source_write()` first in POST / PATCH / credential / sync ⇒ 409 `SOURCE_SYNC_DISABLED`. Reads kept. No schedule ever started a sync (pinned by test) |
| `services/runtime/migrations/kb_lifecycle_v2.py` | shared seed categories get a department (`seed_category_department`, probe `ownerless == 0`); `kb_ingest_job.file_sha256` + partial index (KB half, probed) |
| `services/runtime/knowledge/faq_delete.py`, `routes_kb_faq_lifecycle.py`, `test_kb_faq_approval.py` | R-36 text `HR_GO_LE` → `GO_LE` (grep: only the migration + vocab comment + v2 schema test keep it) |

Tests: **new** `test_kb_lifecycle_v2_rules.py`, `test_kb_lifecycle_v2_documents.py`; fixtures `_kb_doc_fixtures.py`
(`CONFIG` = test-only kb.config holder of fptshop registered in `SEED_USERS`; `category()` posts as it with the slug's
shared owner; `upload()` sends date + code), `_kb_faq_support.py` (`DEPT`/`CATEGORY`, `file_under_hr`, `as_hr`,
`no_chain`, test-only `HR_EDITOR` = kb.lead of `hr` via the SSO departments claim); updated: approval, governance,
workflow, routes, list, lifecycle_doors, actions_matrix, approval_chain_category, admin_write_errors, authorization_claims,
categories, config_permission, documents_admin, doc_link, doc_lifecycle, lifecycle_admin (strict keys assertion
**restored** `== set(settings["keys"])`), lifecycle_review_fixes, lifecycle_reads, notify, ocr_wiring, reset, routes,
source_routes (autouse fixture lifts the 409 so the KEPT connector code stays tested), faq_gate, tone_observe_only,
approval_release_paging (reviewers act in `hr`).

## API contract (for S8 / T-18 — OpenAPI + TS)
All KB error bodies: `{"detail": {"error": <CODE>, "message_vi"?, "detail"?, ...}}`; RBAC gate 403 = problem JSON
`{code: "PERMISSION_DENIED", permission: "kb.config"}`.

| Method · path | Change |
|---|---|
| `POST /kb/categories`, `PATCH /kb/categories/{id}` | permission **kb.config** (was kb.admin). 422 `{error: "DEPARTMENT_REQUIRED", detail: string}`. Body unchanged (`owner_department_slug?: string`). GET unchanged (kb.read) |
| `POST /kb/scopes`, `PATCH /kb/scopes/{id}` | permission **kb.config**. GET unchanged (kb.admin) |
| `POST /kb/approval/stages`, `PATCH /kb/approval/stages/{id}` | + 409 `{error: "CHAIN_FIXED", status: "", detail, message_vi}` |
| `GET /kb/approval/chain` (no `category`) | `stages[].can_act` / `can_edit_here` = the caller's levels in ANY token department (was: role alone) |
| `GET /kb/admin/lifecycle-settings` | `keys` += `faq_review_sla_business_days`, `role_label_author`, `role_label_lead` (rows seeded by T-13) |
| `PUT /kb/admin/lifecycle-settings/{key}` | body `{value, department_slug?}`. `faq_review_sla_business_days`: int 1..30; `role_label_*`: string, non-blank, ≤ 60 (per department). Response row + **`previous_value`** (JSON value or null). `daily_job_cron` / `daily_job_timezone`: writes the shared row (`shared: true`), re-arms the schedule; 503 `{error: "SCHEDULE_UPDATE_FAILED", message_vi}` (old value kept) |
| `POST /kb/documents` (multipart) | `effective_from` (YYYY-MM-DD) and `doc_code` **required**: 422 `{error: "EFFECTIVE_FROM_REQUIRED" \| "DOC_CODE_REQUIRED", detail, message_vi}`. `supersedes_id` in another department than `category_id` ⇒ 403 `{error: "FORBIDDEN_DEPARTMENT", detail, message_vi}` |
| `POST /kb/documents/link` | `mode` only `"auto"` (else 422 `VALIDATION_ERROR` `fields.mode`); 422 `EFFECTIVE_FROM_REQUIRED` / `DOC_CODE_REQUIRED` (before any fetch); unreadable ⇒ 422 `{error: "QMS_UNREADABLE", reason: "link_fetch_unreachable" \| "link_fetch_auth_required" \| "link_fetch_redirected" \| "link_fetch_oversize" \| "link_fetch_not_a_document", reason_text: string, message_vi: string}`; 422 `LINK_ADDRESS_BLOCKED` unchanged. Success `{mode: "ingest", document_id: null, job_id, status: "processing", external_url, reason: null, reason_text: null, document: null}`. **No `link_only` response any more** |
| `POST /kb/documents/duplicate-check` **(new)** | perm kb.admin. Body `{category_id: int ≥ 1, doc_code?: string ≤ 120, sha256?: string /^[0-9a-fA-F]{64}$/}`. 200 `{department: string, duplicates: [{document_id: int, display_code: string \| null, title: string, doc_code: string \| null, lifecycle_status: string \| null, match: ("same_file" \| "same_code")[], suggest_replacement: bool, message_vi: string}], count: int}`. 422 `VALIDATION_ERROR` (`fields.category_id`), 422 `DEPARTMENT_REQUIRED` |
| `PATCH /kb/documents/{id}/dates` | 422 `EFFECTIVE_FROM_REQUIRED` (cannot be cleared; past allowed) |
| `POST /kb/documents/{id}/reupload` | 422 `EFFECTIVE_FROM_REQUIRED` when the document has no effective date (fix with UC11 first) |
| every document read (`GET /kb/documents`, `/{id}`, documents returned by lifecycle / OCR writes) | + `processing_warning: {pages_unextracted: int, tables_quarantined: int} \| null`; `duplicate_warnings` now department-scoped + file-hash aware |
| every FAQ row (`GET /kb/faq`, `/kb/approval/queue`, document FAQ lists) | + `cancel_by: "AUTHOR" \| "LEAD" \| null`, `cancel_level: "CAP_1" \| "CAP_2" \| null`; `allowed_actions` never `restore` / `acknowledge` under a chain |
| `POST /kb/faq/{id}/retract` · `/restore` · `/acknowledge` | under a chain 409 `RETRACT_DISABLED` / `RESTORE_DISABLED` / `ACKNOWLEDGE_DISABLED` (`/request-changes` 409 `SEND_BACK_DISABLED`); unchanged without a chain |
| FAQ / document writes | 403 `DEPARTMENT_REQUIRED` (row whose category has no department) and 403 `FORBIDDEN_DEPARTMENT` on `eval` (admin included) |
| `POST /kb/sources`, `PATCH /kb/sources/{id}`, `PUT /kb/sources/{id}/credential`, `POST /kb/sources/{id}/sync` | 409 `{error: "SOURCE_SYNC_DISABLED", message_vi}`; GETs unchanged |
| `GET /kb/warnings`, `/kb/warnings/counts` | new kind `faq_over_sla`: item `{kind, document_id, display_code, title, uploader_username, category_id, department_slug, since (ISO), sla: int, count: int, faq: [{faq_id, display_seq, question}]}` |

Not in OpenAPI (internal): notify event `faq_over_sla`; Python `LINK_MODES` removed.

## app.py / migration lines needed
None. No new router (`duplicate-check` lives on `routes_kb_doc_lifecycle.router`, already mounted); the migration
changes are inside `kb_lifecycle_v2` (already registered).

## Tests (PG :5434, mutex, `-n 0`)
- New: `test_kb_lifecycle_v2_rules.py` + `test_kb_lifecycle_v2_documents.py` (+ the 5 files fixed last) →
  **176 passed, 0 failed** (33.9 s).
- Targeted (55 files touched by T-14): run 1 (before test updates) 224 failed / 32 errors → run 3 **376 passed, 6 failed**
  (all 6 = other agents', listed in Open items 1).
- Full `services/tests/test_kb*.py` + `test_etl_v2_*.py` + `test_upload_bounded_read.py` (233 files):
  **18 failed, 6029 passed, 5 skipped** (856.7 s); 11 of the 18 were T-14 fixtures (`test_kb_faq_gate` ×6,
  `test_kb_tone_observe_only` ×4, `test_kb_approval_release_paging` ×1) — fixed and re-run green (above). The other
  **7 are not T-14** (Open items 1). TD-2164 did not fire in this order.
- `ruff check` on every changed file: clean. `lint-guardrails.sh --staged` on a throwaway index holding the 49 files:
  **ALL CLEAN** (size budgets: routes_kb_approval 400, routes_kb_admin 400, approval test 800, chain-category test 797).
- Designed red-when-removed (each asserts the new refusal, so reverting the rule turns it red; not re-run with the
  rule reverted in this stage): `test_no_department_is_refused_not_governed_by_role_alone`, `test_eval_grants_nothing…`,
  `test_stage_post_that_changes_the_shape_is_409`, `test_a_schedule_failure_keeps_the_old_hour`,
  `test_unreadable_link_is_422_and_stores_nothing`, `test_duplicate_check_stays_inside_the_department`,
  `test_every_source_write_is_409`, `test_historical_doors_answer_409_under_a_chain`.

## Autonomous decisions
1. **Seed category departments** (spec silent): `human-resources`, `payroll-benefits` → `hr` (the same mapping
   `scripts/seed_db.py` and the HR role labels use); every other shared seed row → a department whose id is its own slug
   (`finance-accounting`, `administration`, `legal-contracts`, `sales-customer-service`, `information-technology`,
   `payments-invoicing`, `travel-expenses`, `other`). Nobody holds a level there until SSO grants it ⇒ fail-closed
   (read-only) and resolvable (kb.config re-points). Only rows with NO owner are filled — an admin's choice is never overwritten.
2. **`eval`** is dropped at the claim layer (`kb_claims`), so it is refused everywhere (visible departments, scope roles,
   my-permissions) — one rule, not per route. Notifications of an eval document are suppressed in `kb_notify.emit`.
3. **Job hour = one deployment value**: one Temporal Schedule per deployment ⇒ `daily_job_cron/timezone` PUT writes the
   shared row (the row the worker arms at boot). Before, a tenant row was written that neither boot nor the schedule read.
4. **Pages not extracted (D-24)**: source = the existing `kb_document.quality_flags.image_pages_unread` (written at ingest
   by `doc_quality.record_parse_flags`); no new column.
5. **Pre-upload file match**: `kb_document.hash` hashes parsed TEXT, the browser can only hash the FILE ⇒ new
   `kb_ingest_job.file_sha256` recorded by every upload door (file, link, re-upload); matched via `kb_ingest_job.document_id`.
6. **Order of checks**: required fields → URL → fetch (link); department-required check before the chain-closed check
   only for doors that check the department first (unchanged); closed historical doors answer 409 before the department 403.
7. **FAQ SLA "since"** = the FAQ's last `kb_gate_log` entry (stage move / edit), else `created_at`; FAQ at Mở or Chờ duyệt
   (`candidate` / `changes_requested` with a stage). Reminder: one per document per day while over SLA.
8. Floor-chain `can_act` (no category) uses the caller's levels in any token department — a display aid; every write
   re-checks the row's department.

## Open items / for the orchestrator
1. **Other agents' reds seen in the full run (not T-14, 7):** `test_kb_retire_status` flags `services/api/_kb_worklist_db.py`
   reading `kb_section` without `row_active` (S7-E); `test_kb_admin_write_errors::test_blanking_the_expansion…`
   (`EXPANSION_REQUIRED` vs `VALIDATION_ERROR`), `test_kb_response_projection::…/kb/shorthand` and
   `test_upload_bounded_read::test_kb_shorthand_import_oversize_is_413` (`DICTIONARY_FORBIDDEN`) — S7-D (dictionary
   permissions need a department level; their fixtures); `test_kb_openapi_route_coverage` ×2 — routes not yet in
   `agentos-core.yaml` (`/kb/chat-switch*` of S7-C and **`POST /kb/documents/duplicate-check`** of T-14) ⇒ S8 / T-18.
2. **Unowned-department SQL outside my files** still has the "no owner ⇒ visible" branch: `faq_store.list_faq`
   (`coalesce(cat.owner_department_slug,'') = ''`), `doc_actions` list SQL, `faq_quality_facets`, `faq_quality_sql`,
   `kb_warnings._visible(include_unowned)`. With every category owned they only match documents WITHOUT a category
   (still possible: category is applied by PATCH after the ingest). Ledger candidate (P2): carry `category_id` in the
   ingest payload so a document is born with its department, then drop those branches.
3. Contracts (S8): every row of the table above; `kb_document.status` enum keeps `link_only` only for legacy rows.
4. **No FAQ export exists** — `cancel_by` / `cancel_level` are on the API rows; an export, when built, reads `cancel_codes()`.
5. `chain_shape` treats a resolved chain as "lifecycle" when its keys→roles equal `TWO_LEVEL_CHAIN`; a category that was
   given its own chain (floor steps archived for it) is configurable — that is how `test_kb_approval_chain_category` keeps
   exercising the kept code.
6. ETL v2→v3 skip rule for owner-less categories (S6-B) is unaffected; seed categories are not ETL'd.
