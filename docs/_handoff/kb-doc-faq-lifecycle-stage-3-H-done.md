# kb-doc-faq-lifecycle — Stage 3 / agent H done (buttons = endpoints · row_version · config API · kb_reset · demo seed)

> Spec `docs/specs/kb-doc-faq-lifecycle.html` (R-4, R-12/R-25, R-17, R-23, D-5, D-7, D-12, D-15) · 2026-10-27 ·
> No commit, spec NOT edited, shared git index untouched (guardrails ran on a private `GIT_INDEX_FILE`).

## Files
| File | Change |
|---|---|
| `services/runtime/knowledge/faq_actions.py` (186) | `FAQ_ACTIONS` = edit · approve · cancel · remove · override_gate · retract · restore · acknowledge · request_changes. `allowed_actions(row, chain, roles, *, is_editor, duties=None)` — `roles` are DEPARTMENT-SCOPED (`None` = refused by department / admin read-only). NEW `actions_for_rows(conn, tenant, rows, *, actor, roles, is_editor)`: one context query (row_version, origin_kind, cancel/removal codes, document serving, owner department), strict chain per category (`resolve_chain().require()`, ambiguous ⇒ `[]`), scope per department, SoD + four-eyes per passed step. |
| `services/api/_kb_faq_list.py` | **outside brief list, needed (the caller)**: `GET /kb/faq` stamps rows via `actions_for_rows` (rows now also carry `row_version` + lifecycle facts). |
| `services/api/routes_kb_approval.py` (400) | `row_version` REQUIRED on approve · reject · submit (body optional, version mandatory); `row_versions` REQUIRED (non-empty) on document approve; queue rows carry `row_version` + `allowed_actions`. |
| `services/api/routes_kb_faq.py` (394) | `row_version` REQUIRED on PATCH · retract · restore · acknowledge · request-changes (`RowVersionBody`). |
| `services/api/_kb_faq_http.py` | `require_row_version()` → 422 `{error: VALIDATION_ERROR, fields: {row_version: "bắt buộc"}, message_vi}` (shared envelope, not pydantic's). |
| `services/api/_kb_faq_db.py` (368) + NEW `_kb_faq_doors.py` (192) | §6.2 split: request_changes / submit / retract / restore / acknowledge moved to `_kb_faq_doors`, re-exported by `_kb_faq_db` (still the one module routes call). Each door: department rule + version claim; `restore` refuses a `published` row (409); `acknowledge` refuses a row without `needs_review` (409); no-chain `retract` now checks the department (was a gap). |
| `services/api/routes_kb_lifecycle_admin.py` (274) + NEW `_kb_lifecycle_admin_db.py` (363) | Config API below. |
| NEW `scripts/kb_reset.py` (480) | R-23 tool below. |
| `scripts/seed_db.py` | `seed_kb_departments()` — kind/demo only (`AGENTOS_SEED_DEMO_PACKS`). |
| tests | NEW `test_kb_faq_actions_matrix.py` (226), `test_kb_lifecycle_admin.py` (30), `test_kb_reset.py` (9), `_kb_faq_support.py` (`rv` helper). Updated with intent kept: `test_kb_faq_routes.py` (6 reds → level-2 holder; retract-under-chain is final), `test_kb_faq_list.py` (4), and `row_version` threaded through `test_kb_faq_{governance,workflow,approval,lifecycle_doors}.py`, `test_kb_approval_chain_category.py` (**outside list, needed — row_version now required**). |

## allowed_actions (2-level chain; asserted as `EXPECTED` in the matrix test, every cell driven through its endpoint)
| State \ caller | Cấp 1 member | Cấp 2 member | other-department lead / platform.admin |
|---|---|---|---|
| Mở | edit · approve · cancel | edit · approve · override_gate · cancel | — |
| Mở, owner-lock (origin LEAD / doc serving) | — | edit · approve · override_gate · cancel | — |
| Chờ duyệt | — | edit · approve · override_gate · cancel | — |
| Đã duyệt | — | edit · override_gate · remove (+ acknowledge if needs_review) | — |
| pre-lifecycle retracted (no code) | — | restore | — |
| Huỷ / Đã gỡ | — | — | — |
No chain configured: historical set (edit, retract, request_changes, restore, acknowledge). `override_gate` = may resend approve/PATCH with `override_gate` + reason (final-stage holder). Withheld ⇒ endpoint 4xx; offered ⇒ 200 (226 cases).

## Config API (all `kb.admin` permission — same key as `/kb/approval/stages`; D-15 admin configures)
| Method · path | Body | Notes |
|---|---|---|
| GET `/kb/admin/department-members?department=&include_archived=` | — | `{members, total, roles, statuses}` |
| POST `/kb/admin/department-members` | `{department_slug, username, kb_role}` | upsert the ONE active row (re-post = change level) |
| PATCH `/kb/admin/department-members/{id}` | `{kb_role?, status?}` | archive = soft delete; re-activate while another active row exists ⇒ 409 `MEMBER_ALREADY_ACTIVE` |
| GET/POST `/kb/admin/cancel-reasons` · PATCH `/{id}` | `{code, label, counts_for_ai, ocr_only, requires_note, ord, status}` | shared defaults read-only (409 `ROW_IS_SHARED`); POST same code = tenant override (disable a default = `status: archived`); `code` immutable; `KHAC` always active + note-required (422); list adds `shared`, `seeded`, `seeded_codes`, `always_active` |
| GET/POST `/kb/admin/quality-thresholds` · PATCH `/{id}` | `{metric, period, max_ratio, min_count, department_slug?, status}` | metric `^(M[1-9]a?|REASON_SHARE)$`, period document/week, ratio 0..1 |
| GET `/kb/admin/lifecycle-settings` · PUT `/{key}` | `{value, department_slug?}` | keys = seeded 4; `ocr_sla_business_days` int 1..30, `expiry_notice_days` int 0..90, `daily_job_cron` 5-field cron (bounds checked), `daily_job_timezone` IANA zone; cron/timezone tenant-wide only |
Errors `{error, message_vi}`: 422 VALIDATION_ERROR · 404 `*_NOT_FOUND` · 409 ROW_IS_SHARED / MEMBER_ALREADY_ACTIVE · 403 **SELF_GRANT_FORBIDDEN** (nobody writes their own membership). Every write commits then audits `audit_events` `kb.{department_member|cancel_reason|quality_threshold|lifecycle_setting}.write`. Overrides are what the readers use (`faq_delete.cancel_reason`, `kb_warnings.lifecycle_setting`, `faq_quality_sql.THRESHOLDS_SQL`) — tested.

## kb_reset (R-23)
`.venv/bin/python scripts/kb_reset.py [--tenant X ...] [--apply] [--actor NAME] [--json]` — dry run by default (counts per table × tenant, roots per tenant × category, detaches, MinIO object count, golden kept); refuses an `agentops` DSN (exit 2).
Deletes: `kb_document` of selected tenants whose category ≠ `eval-faq-golden` + their `kb_faq` (and FAQ without source doc), then the closure over the **FK graph read from `pg_constraint`** (sections, chunks, citations, facts, tables/rows, relations, variants, revisions, feedback, audiences, sync state…) + declared soft links (`SOFT_REFERENCES`: gate log, applicability, conflicts `document:/faq:/fact:`, ingest jobs, category suggestions, faq display counters). Kept rows pointing at wiped ones are detached (shorthand `source_document_id`, golden `near_dup_of`); a NOT NULL one ⇒ refuse. One transaction → no-new-orphan post-check → `audit_events kb.reset.apply` per tenant → COMMIT → MinIO deletes via `services.infra.s3_client` (failures listed, exit 3). Second run = 0 rows, no audit. Hard delete is intentional (B), tool only — no runtime import. A completeness test fails when a new `*document_id`/`faq_id`/`subject_id` column has neither FK nor declaration.

## Demo seed mapping (kind only, `AGENTOS_SEED_DEMO_PACKS=1`, `scripts/seed_db.py` init container)
Department `hr` owns `human-resources`, `payroll-benefits` (set only where `owner_department_slug IS NULL`; shared rows ⇒ also Long Châu, which has no HR members on kind). Members (tenant `fptshop`): `hr.operator` = kb.author (Cấp 1), `hr.lead` = kb.lead (Cấp 2), written through `upsert_member` (actor `seed`), only if the person has NO row in that department (an admin archive is never undone). CI members = Portal / T-11.

## Autonomous decisions
1. Config permission = `kb.admin` (precedent: chain config) + no-self-grant guard; a stricter "platform.admin only for members" would leave fptshop without any admin on kind (admin.platform is long_chau) → **OQ for B** if stricter is wanted.
2. `submit` / `request_changes` engines take no version: the door claims first (the engine bumps once more — harmless).
3. `approve_document`: `row_versions` must be present; rows absent from the map are still claimed without a check (engine `faq_approval`, not mine) — **ledger candidate**.
4. Settings have no status column ⇒ no delete of an override; cron/timezone tenant-wide.
5. `kb_reset` detaches curated shorthand instead of deleting it; chat history (`kb_conversation`/`kb_message`/`kb_unanswered`) and `kb_entity` are not KB-document data and are kept; citations of wiped chunks are deleted (FK).

## For S4 / S5
- **Cancel/remove routes** (`routes_kb_faq_lifecycle.py`, not mine) still use pydantic-required `row_version` ⇒ their 422 is the legacy `{"detail":[…]}` shape; switch to `require_row_version` for one envelope (2-line change).
- **T-8 contracts** (stage 4): new admin routes, `row_version` required on every FAQ write, `actions` vocabulary, list/queue rows `row_version`.
- **T-9 FE**: render `cancel` / `remove` / `override_gate`; `retract`/`request_changes` only appear without a chain; send `row_version` from the list row.
- **T-11 runbook**: deploy → `kb_reset.py` (dry run, read counts) → `--apply --actor <name>` → upload → hybrid FAQ.

## Tests / exit gate (mutex :5434, `-n 0`)
- New: matrix **226**, admin config + seed **30**, kb_reset **9** — all green.
- Gate set = every `services/tests/test_kb_*.py` (202 files) + `test_dwf_lib_set_published`, `test_skill_work_routes`,
  `test_unverified_resolution_persistence_pg`, `test_rbac_matrix`, `scripts/ci/tests/test_seed_db_pg_only.py`, in 3 chunks:
  **1993 + 1729 (+4 skipped) + 1591 (+1 skipped) passed, 2 failed**. Files edited while the gate ran were re-run: 240 passed.
- The 2 reds = `test_kb_openapi_route_coverage.py` (`every_registered_kb_route_is_in_the_contract`,
  `a_removed_contract_path_is_reported`): routes not yet in `contracts/` — already red after S2-B (cancel/remove),
  now also the `/kb/admin/*` routes; owned by stage 4 (T-8), file excluded from my scope by the brief.
- `ruff check` on every touched file: clean. `lint-guardrails.sh --staged` via private `GIT_INDEX_FILE`: PASSED
  (2 warnings = pre-existing `except Exception` in `scripts/seed_db.py` lines I did not write). Size: routes ≤ 400
  (`routes_kb_approval.py` = 400), `test_kb_faq_approval.py` = 800 (the `rv` helper moved to `_kb_faq_support.py`).
- Mutation checks: breaking `allowed_actions` turns the matrix red (7/7 cases); dropping one `SOFT_REFERENCES` entry
  turns the completeness + apply tests red.
