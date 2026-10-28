# kb-doc-faq-lifecycle — Senior review pass 1 (2026-10-27)

> Spec `docs/specs/kb-doc-faq-lifecycle.html` · ADR-0097 · all stage handoffs · diff = `git diff $(git merge-base HEAD origin/ci)` + untracked (111 tracked files, ~60 new). No commit, no kind, tests on PG :5434 (mutex), `-n 0`. Spec not edited.

## Scope (code + wired + tested + E2E)

| R / T | | Gap |
|---|---|---|
| R-1 R-2 R-3 R-5 R-7 R-8 R-9 R-10 R-10b R-11 R-13 R-14 R-15 R-17 R-18 R-19 R-21 R-22 R-24 | ✅ | — |
| R-4 | ✅ after fix | queue LIMIT, PATCH metadata, replacement confirm, unowned-category admin (fixed below) |
| R-6 | ❌ (headline) | golden strict −7.1 pt vs 10-23; KB tiers 0.9721 = 0.9721, 0 non-serving citations. Cause = intent tier on `ci`, not this branch (stage-5 proof by diff only) — **B decides** |
| R-12 | ⚠️ | unit ✅; UC3/UC4 not E2E on kind (OCR image path unavailable) |
| R-16 | ✅ after fix | events were only sent by the 00:05 job (no `flush` caller) |
| R-20 | ✅ | Playwright lane 20/20; guides VN/EN updated |
| R-23 | ✅ after fix | `--apply` had no environment guard |
| T-1…T-9, T-12 | ✅ | — |
| T-10 | ⚠️ | = R-6 / R-12 above |
| T-11 | ⬜ | orchestrator (tracker, TECHDEBT, CI runbook incl. worker `AGENTOS_KEYCLOAK_ADMIN_CLIENT_SECRET`) |

## Findings fixed (each with a RED-when-reverted test)

| Sev | Where | Issue → fix |
|---|---|---|
| P1 | `department_access.pending_for_stage` / `faq_store.list_faq` | dept filter ran AFTER `LIMIT` → empty/short R-4 queue. Filter in SQL (`departments=`); dead `filter_visible` removed |
| P1 | `routes_kb_admin.patch_document` | metadata/category PATCH on a lifecycle doc: no dept check, no admin read-only, no `row_version` → `doc_lifecycle_actions.guard_metadata_patch` (current + target dept, D-15, bump) |
| P1 | `replacement.confirm` | Cấp 2 of dept A could cut over dept B's document → Cấp 2 of the OLD doc's dept required |
| P1 | `kb_notify` | `flush` never called → BR-15 notices up to 24 h late. `emit` records the tenant (ContextVar); `faq_errors` / `doc_errors` / `kb_derive` / ingest-failure paths call `flush_emitted` after commit (daemon thread; job stays backstop) |
| P1 | `kb_events.processing_failed` (+`doc_lifecycle.classify_failed_upload`) | a fresh upload failing before `mark_ready` stayed unmanaged → UC12 remove refused, BR-15 notice skipped. Classified on failure |
| P1 | `auth.principal_from_claims` | IdP username `seed:*` bypassed every dept check (`is_system_actor`) → 401 |
| P2 | `department_access.scope_roles` | admin without level could write where the category has no owner dept → `ADMIN_READ_ONLY` |
| P2 | `_kb_faq_doors.retract` (no chain) | no `recompute_serving` in the tx → added |
| P2 | `kb_notify.deliver_pending` | outcomes committed with the caller → resend after a step failure/retry; now claim 1 row + commit per send |
| P2 | `routes_kb_doc_lifecycle.reupload` | FAQ clear committed before the job row → one commit |
| P2 | `doc_lifecycle_actions.rule_remove` | remove while `processing` let ingest land on a terminal row (pairing CHECK crash for OCR) → 409 `DOCUMENT_PROCESSING` |
| P2 | `kb_acl_predicates.document_serving` | safety net served lifecycle docs ON `effective_to` (BR-07: first day not in force) → `>` for lifecycle rows, legacy unchanged |
| P2 | `routes_kb_quality` | `kb.read` (every employee) read AI metrics of unowned categories → `kb.admin` |
| P2 | `scripts/kb_reset.py` | `--apply` only refused `*agentops*` → allowed only in `development` / `ci` (`classify_environment`) |
| P2 | ui-v2 `kbFaqLabels` | journal showed raw `overridden` / `submitted` / `stage_approved` / removal codes → labels |
| P3 | ui-v2 `kbFaqApi.deleteFaq` | dead client to a removed route (R-2) → removed |

Tests: `test_kb_lifecycle_review_fixes.py` (9), `test_kb_notify.py` +2, `test_kb_reset.py` +4, `kbLabels.test.ts` +6; `test_kb_faq_approval.py` admin test now expects `PermissionError` (same `ADMIN_READ_ONLY` code).

## Open — needs B (not patched)

1. **P1** `kb.author` / `kb.lead` hold `kb.admin`, which gates `POST/PATCH /kb/approval/stages`. A Cấp 1 can re-role the final stage and publish their own FAQ (audited). This was already true for `hr.operator` on `ci`; the spec's Autonomous Decision opened lifecycle config to `kb.admin`. Proposal: a `kb.config` key (platform.admin) for chain + lifecycle config.
2. **P2 two clocks**: the job uses GMT+7 (`business_today`), but the predicate, `db_today`, upload classification and date checks use the DB `CURRENT_DATE` (GMT). Between 00:00 and 07:00 VN a fresh upload dated today is classified Chờ hiệu lực, and a doc the job made effective is hidden. Fix = one clock (session `TimeZone` or business date into SQL).
3. **P2 §11.3**: the shared (no-department) threshold row checks every document as well as the department rows, so a looser department threshold cannot loosen. Tried per-department expansion; 6 stage-G tests encode tenant-wide semantics → reverted, B to choose.

## Boundary (both sides read)

| Contract | |
|---|---|
| 23 new routes ↔ `agentos-core.yaml` ↔ `kbLifecycleApi.ts` / `kbFaqApi.ts` | ✅ (generated clients in sync; `contracts/check.sh` fails only because nothing is committed) |
| 409 STALE_VERSION · 422 GATE_BLOCKED · 403 FORBIDDEN_DEPARTMENT / ADMIN_READ_ONLY ↔ FE | ✅ |
| lifecycle 8 · review 5 · origin 4 · removal 7 · allowed_actions ↔ labels | ✅ (journal verbs fixed) |
| write `result.document` = bare row vs FE type `KbLifecycleDocumentDetail` | ⚠️ P3, unread by FE |
| `kb_claims` ↔ `docs/integrations/kb-authorization-claims.md` | ✅ (malformed group → rule 2 fallback is the documented contract) |
| Temporal workflow ↔ activities, `kb_notify` ↔ `notifications.send_text` | ✅ |

## Freshness

| Lib | Pin | Installed `.venv` | Latest | |
|---|---|---|---|---|
| temporalio | 1.34.0 | **1.30.0** | 1.34.0 | ⚠️ tests run on 1.30; re-install venv |
| new libraries | none | | | ✅ |

## Tests

- FE `npm run check:fe` ✅ · `vitest` 1624/1624.
- PG run 1 (all `test_kb_*` + auth + rbac + sandbox + guard): 5764 passed / 10 failed. 6 quality + 1 admin = my changes (reverted / test updated). 2 pre-existing on a clean baseline worktree (`test_worker_workflows_sandbox` VENDOR_OAUTH, `test_guard_surfaces[intent]`). 1 order-dependent (`test_kb_settings_admin` variant prompt) passes alone.
- PG run 2 (same set, after fixes): **5770 passed, 3 failed, 5 skipped**. The 3 failures: the 2 that also fail on the clean baseline, plus the order-dependent `test_kb_settings_admin` (passes alone). No net-new failure.

## TECHDEBT proposals (not written)

P1 kb.config split (open 1) · P2 one business clock (open 2) · P2 threshold semantics (open 3) · P2 category written at upload (uncategorised window: any `kb.lead` by role may act) · P2 `kb_notify` dedupe needs a unique index (race) + directory lookup cache per delivery · P2 OCR SLA counted from `updated_at` · P2 order-dependent `test_kb_settings_admin` red in the full KB run · P3 worklist tab badge counts every department · P3 upload picker / `validate_target` lets a doc of another department be chosen (confirm now refuses) · P3 OCR-edit ingest error → 500 · P3 `faq_quality_metrics._zone` silent UTC fallback · P3 `request_changes` still in `allowed_actions` without a chain (FE hides) · P3 venv temporalio 1.30.

## Verdict

**CHƯA SẴN SÀNG**: open 1 (P1, B decision), R-6 headline (B decision), T-11, and the Playwright lane must be re-run after these fixes (admin can no longer PATCH a lifecycle document).

## Pass 1 decisions — fixes (2026-10-27)

The orchestrator decided the three open items. All three are implemented; each has a test that fails when the fix is reverted (checked by reverting and re-running). Nothing committed, kind not touched, spec not edited.

### 1. P1 — new permission `kb.config`: lifecycle configuration is platform.admin only

- `services/api/permissions.py`: `kb.config` = `("platform.admin",)`, admin-floor. `kb.admin` / `kb.faq.edit` are unchanged, so kb.author, kb.lead and the hr.* roles can still upload, edit and decide inside the chain. Seeded by `rbac_permissions._seed` (code default). `_kb_rbac_converge` needs no change: its targets come from the code default.
- **Writes moved to `kb.config`:** `POST`/`PATCH /kb/approval/stages` (`routes_kb_approval.CONFIG`); `POST`/`PATCH /kb/admin/cancel-reasons`, `POST`/`PATCH /kb/admin/quality-thresholds`, `PUT /kb/admin/lifecycle-settings/{key}` (`routes_kb_lifecycle_admin.CONFIG`). Changing a category's `owner_department_slug` also needs `kb.config`, because the owner department decides which department's chain approves (`routes_kb_categories._guard_owner_change`). Re-posting the same owner is not a change, and label/contact writes stay on `kb.admin`. **Reads are unchanged** (`kb.admin`). Denials use the canonical 403 `PERMISSION_DENIED` with `permission: "kb.config"`.
- Contracts: only the descriptions of the 9 operations changed (`agentos-core.yaml`). No response shape changed. `make contracts-gen` was re-run and produces the same output when run twice.
- Portal: `LifecycleConfigShared.useCanConfigure()` reads the existing `/auth/me` `capabilities` (`useCapability("kb.config")`, fail-open as before). Without `kb.config`:
  - **Chuỗi duyệt**: the create form, the SoD select and the archive buttons are hidden, and a read-only note is shown.
  - **Cấu hình vòng đời**: the 3 sections are view-only.
  - **Danh mục**: the department input is disabled.
  - The 403 message names `kb.config` or `kb.admin` according to the `permission` field in the problem.
- User guides VN and EN are updated.
- Tests:
  - `test_kb_config_permission.py` (20). Reverting the routes to `kb.admin` gives 9 red.
  - `test_rbac_matrix.py`: `kb.config` added to the expected map and to the admin class.
  - `test_kb_categories.py`: the 2 owner-department cases now run as platform admin.
  - vitest: `LifecycleConfigTab` +3, `ApprovalStagesTab` +2, `CategoriesTab` +2.
- E2E: `kb-uat` UAT-10.4 already accepts both the label and the select. In `kb-lifecycle` the admin test still opens the config tab; it runs as platform admin, so it is editable. **The Playwright lanes were not re-run** (no kind).

### 2. P2 — one business date (BR-08, Asia/Ho_Chi_Minh)

- New module `services/runtime/knowledge/business_date.py`:
  - `BUSINESS_DATE_SQL` = `business_date_sql("now()")`, which is `((now()) AT TIME ZONE <tz>)::date`. `<tz>` is the PLATFORM row of `kb_lifecycle_setting.daily_job_timezone`, falling back to the `DEFAULT_TIMEZONE` constant. It is an uncorrelated sub-select, so it is evaluated once per statement.
  - `business_today(conn=None, now=None)`: with a connection the database answers, using the same clock as the predicate.
  - `business_timezone(conn)`. An unknown zone raises an error instead of silently using UTC.
- Wired into:
  - `kb_acl_predicates.document_serving` (new `today_sql=` parameter), which covers `KB_ACL_PREDICATES` (hybrid search) and the FAQ tier;
  - `kb_faq_sql.FAQ_SQL` (the FAQ effective window);
  - `faq_unservable.NOT_LIVE_SQL`;
  - `kb_events.waiting_for_lead` (the dedupe day);
  - `_kb_docs_db._EFFECTIVE_SQL` (admin filters);
  - `doc_lifecycle.db_today` (BR-07 upload and date-edit checks, `doc_actions`, `doc_lifecycle_actions`) and `faq_lifecycle._db_today`;
  - `kb_warnings.business_today` (job day, warnings, expiring-soon and OCR SLA);
  - `faq_gate.verify_source_live` (default zone when no connection is passed);
  - `faq_quality_metrics._zone` (metric windows; the P3 silent-UTC fallback is gone, and `faq_quality_sql.TIMEZONE_SQL` was removed);
  - `routes_kb_quality.breaches`.
- No `CURRENT_DATE` is left in non-test code under `services/`.
- **Autonomous decision:** one platform clock (the shared setting row), because the daily job is a single schedule for all tenants. A tenant-level `daily_job_timezone` row can still be written but is ignored, which was already true for the job. TECHDEBT proposal: reject or hide that tenant-level row.
- Tests: `test_kb_business_date.py` (8), with the clock pinned to 2030:
  - at 23:30 UTC a document effective "today VN" is served;
  - at 23:59 VN a document expiring tomorrow is served, and it is not served at 06:30 VN on its expiry day;
  - no `CURRENT_DATE` is left in the serving SQL;
  - the Python callers return the same date;
  - the platform setting is the source of the zone;
  - an unknown zone fails;
  - the metric window is +07:00.
  - Reverting the predicate to `CURRENT_DATE` gives 3 red.

### 3. P2 — §11.3 threshold precedence: department > tenant > shared

- `faq_quality_metrics.check_thresholds`: tenant still beats shared through `THRESHOLDS_SQL` (`DISTINCT ON` per department and metric). A row with no department now judges every department **except** those with their own row for that metric. This uses a new `xdepts` parameter (`exclude_departments`) on `compute`/`documents` and on `faq_quality_sql` `_DECIDED` / `REMOVED_UNDECIDED_SQL`. A department threshold can now loosen as well as tighten.
- The stage-3-G tests were kept unchanged. They encode the tenant-wide total for departments that have no row of their own, and that is still the semantics. With the per-department expansion tried in pass 1 they went red; with exclusion all of them pass.
- New tests in `test_kb_faq_quality_metrics_api.py` (+2): a looser hr row stops the hr breach and the general row counts only fin (1/2, not 6/11); departments without their own row are still judged (5/9). Reverting gives 2 red.

### Gates (2026-10-27, after the three fixes)

| Gate | Result |
|---|---|
| `test_kb_*.py` + `test_rbac_matrix.py` + `test_auth*.py` (219 files, 4 chunks, PG :5434 with the lock, `-n 0`) | 1762 passed · 1223 passed · 1492 passed + 1 failed + 4 skipped · 1356 passed + 1 skipped = **5833 passed, 1 failed, 5 skipped** |
| the 1 failure | `test_kb_golden_build.py::test_the_source_file_is_byte_stable`. It passes when re-run alone (17/17). This branch does not touch it or its module (`kb_golden_synth_parse`); two PDF renders differ by 1 byte when the run crosses a second boundary, so it is flaky. TECHDEBT proposal P3. `test_kb_settings_admin` passed this time. |
| `cd services/ui-v2 && npm run check:fe` | exit 0 |
| `npx vitest run` | 183 files, **1631/1631** |
| `make contracts-gen` | ok; regenerated twice, identical output |
| `ruff check` (every changed or new `.py`) | All checks passed |
| `lint-guardrails.sh --staged` on a private temporary index | PASSED WITH WARNINGS (5 pre-existing `except Exception` in `scripts/seed_db.py` and `knowledge/metrics.py`) |

### Not done / open

- The Playwright lanes (`kb`, `kb-lifecycle`, `parity`) must be re-run on kind (orchestrator, kind lock).
- TECHDEBT proposals: P3 tenant-level `daily_job_timezone` is ignored (single platform clock); P3 flaky `test_kb_golden_build` byte-stable test.

## Pass 2 — 2026-10-27

Pass 2 re-checked every pass-1 fix and the 3 decision fixes, and tried to break each one. Nothing committed, kind not touched, spec not edited.

### Verified closed

- **`kb.config`**: all 7 config write routes and the category owner change are gated by `kb.config`; nothing else writes those tables (grep of every `INSERT`/`UPDATE`). `capabilities_for` → `/auth/me` → `useCanConfigure` agree, and the FE sends `owner_department_slug` only when it is not empty. The permission comes from the `platform.admin` role, so it is still BYOT.
- **Business date**: no `CURRENT_DATE` or `date.today()` left in KB code. SQL and Python use one zone; the job day and `configured_schedule` read the same platform row.
- **Replacement**: confirming a cutover needs Cấp 2 of the OLD document's department.
- **Notify flush**: delivery reads only committed rows (`SKIP LOCKED`), so a flush after a rollback sends nothing.
- **PATCH on a lifecycle document**: the department guard holds, and changing dates or status returns 409 `USE_LIFECYCLE_ROUTE`.
- **`seed:*`** username is refused (same prefix as `is_system_actor`). **`kb_reset --apply`** runs only in `development` / `ci`.
- **Thresholds**: precedence is correct when filtering by department.

### Finding fixed

| Sev | Where | Issue → fix |
|---|---|---|
| P1 | `routes_kb_categories.create_category` | `POST` of a SHARED slug without `owner_department_slug` created this tenant's override with NO owner, so the slug's new documents were routed to "no department" without `kb.config`. An omitted owner now inherits the owner the slug resolves to today. Test `test_rewording_a_shared_category_keeps_its_owner_department` is red when the fix is reverted (checked). |

### Tests

- PG :5434 (mutex, `-n 0`), 219 files in 4 chunks: **5835 passed, 0 failed, 5 skipped**.
- FE: `check:fe` exit 0; vitest **1631/1631**.
- ruff clean.

### P3 proposals (TECHDEBT, not written)

- A Cấp 1 may create an unowned category and file documents in it, so any `kb.lead` can decide on them.
- Moving the category of a SERVING document only needs a level, not Cấp 2.
- The admin `effective=current/expired` filters use the inclusive `effective_to` bound for lifecycle rows (serving uses an exclusive bound).

### Verdict

**SẴN SÀNG** for the reviewed scope: 0 P0–P2 open. Excluded: T-11, the Playwright re-run on kind, R-6 (pre-existing on `ci`), R-12 OCR E2E.
