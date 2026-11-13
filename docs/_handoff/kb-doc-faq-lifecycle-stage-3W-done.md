# kb-doc-faq-lifecycle — Stage S3W done (wiring + regressions)

> Spec `docs/specs/kb-doc-faq-lifecycle.html` (not edited) · 2026-10-27 · no commit · shared git
> index untouched (guardrails / secret scan on a private `GIT_INDEX_FILE`).
> Reads: stage-1, 2-B/C/E, 3-D/F/G/H handoffs.

## Design: one event tier instead of N call-site copies
NEW `services/runtime/knowledge/kb_events.py` (≈200 LOC, no module-level knowledge imports ⇒ no
cycles) is the ONE place event writers call; every function runs in the caller's transaction:
- `after_serving_change(conn, tenant, doc, *, actor, cutover=True)` = `serving_gate.recompute`
  → `kb_warnings.on_serving_state` (BR-06 a) → `replacement.after_event` (deferred cutover).
  `cutover=False` inside `replacement` (it IS the cutover).
- `faq_decided(conn, tenant, row, *, level, decision, actor, reason_code, note)` =
  `faq_quality_metrics.record_decision` (D-11) + BR-15 (`stage_approved`/`submitted` ⇒
  `faq_waiting_lead`; level-2 `rejected` ⇒ `faq_changed_by_lead`). `lead_changed` (edit),
  `waiting_for_lead`, `level1_author` (latest `stage_approved|submitted` journal actor),
  `chain_level`.
- `generation_done` (ai_no_faq + `ai_no_faq` / `faq_waiting_author`), `processing_failed`.
- Notices only for lifecycle-managed documents; the counter counts every decision.
  Dedupe keys: waiting-lead = document + DB day; changed-by-lead = faq + action + revision;
  generation / processing = document + `file_revision`.

## Work items
| # | Fix | Where | Test (red when reverted — mutation-checked) |
|---|---|---|---|
| 1 | Managed doc live ⇔ `status='ready'` ∧ lifecycle ∈ `LIVE_LIFECYCLE` (pending_effective, effective); legacy NULL keeps status+window. SQL twin `NOT_LIVE_SQL` changed the same way (gauge = sweep). `_DOC_SQL` reads `lifecycle_status`. | `knowledge/faq_gate.py:130,364` · `knowledge/faq_unservable.py:45` | `test_kb_lifecycle_wiring::test_a_pending_effective_document_keeps_its_faq_through_sync_and_sweep` (py AND sql mutation red), `…ended_managed_document_is_not_live…` |
| 2 | FAQ decision ⇒ `recompute_serving` → `kb_events.after_serving_change` (cutover in the same transaction). `actor` threaded from approve / cancel / remove / manual add / edit / doors. | `faq_approval.py:203`; callers `faq_delete.py`, `_kb_faq_db.py`, `_kb_faq_doors.py:150` | `…test_approving_the_last_faq_of_a_deferred_replacement_cuts_over_at_once` |
| 3 | Resume path writes `content` + `hash` (column is `hash`) of THIS run on the same row (re-upload UC6 / OCR edit / retry). | `knowledge/ingest.py:322` | `…test_a_resumed_ingest_stores_the_new_text_on_the_same_row` |
| 4 | `update_document` (PATCH /kb/documents/{id}): managed doc + any of effective_from / effective_to / clear_effective_to / status ⇒ **409 `USE_LIFECYCLE_ROUTE`** (`message_vi` names `/dates` + `/remove`). Metadata still allowed; legacy rows unchanged. | `api/_kb_db.py:255-262` (file kept at 500: two comments shortened) | `…test_patch_refuses_dates_and_status_of_a_managed_document` ×4, `…keeps_metadata_on_managed_and_dates_on_legacy…` |
| 5 | F's rule: not serving ⇒ keep `empty_faq_since` iff active=0 ∧ status ready ∧ lifecycle ∈ `EMPTY_FAQ_B_STATES`, else NULL. C's 23 tests green. | `knowledge/serving_gate.py:92-99` | `…test_recompute_keeps_the_scan_marker_of_a_not_serving_document_with_no_faq` |
| 6 | `on_serving_state` after EVERY event recompute (via `after_serving_change`: faq_approval, faq_delete ×2, `_kb_faq_db` ×2, doors, `doc_lifecycle.transition:230`, `doc_lifecycle_actions:182,275`, `replacement:195,234,298,316`). BR-15: waiting-lead (level-1 approve, manual add by Cấp 1), changed-by-lead (Cấp 2 cancel `faq_delete.py:147`, Cấp 2 edit `_kb_faq_db.py:351`), ai_no_faq / waiting-author (`activities/kb_derive.py:113`, after `publish_derived`, before commit), processing_error (`ingest.py:419`, `activities/kb_ingest.py:324`, kept at 500). | as listed | `…removing_the_last_approved_faq_notifies_the_leads_at_once`, `…level_one_approval_waits_for_the_lead_and_is_counted`, `…lead_cancelling_what_level_one_approved_tells_that_person`, `…generation_sets_ai_no_faq_or_tells_the_uploader`, `…a_failed_ingest_of_a_managed_document_notifies` |
| 7 | `record_decision` at `_advance` (`faq_approval.py:299`, level = chain position), cancel (`faq_delete.py:147`, level 1/2, code), remove (`:180`, level 2, `retracted`, `HR_GO_LE`), manual add (`_kb_faq_db.py:256`, `published`/`submitted`). | via `kb_events.faq_decided` | `…level_one_approval…counted`, `…lead_cancelling…` (counter asserts) |
| 8 | `approve_document`: a map was given and a batch row is absent ⇒ `ValueError` ⇒ 422 `VALIDATION_ERROR` (checked before the page is written; whole transaction rolls back). `row_versions=None` = internal caller (`approval_seed`) keeps the legacy bump. `/cancel` + `/remove`: `row_version` optional in pydantic, enforced by `require_row_version` ⇒ shared 422 envelope. | `faq_approval.py:413`; `api/routes_kb_faq_lifecycle.py:52,59,83,91` | `…approve_document_refuses_a_row_missing_from_row_versions`; `test_kb_faq_actions_matrix::test_a_write_without_row_version_is_422_in_the_shared_envelope` (+cancel, +remove) |
| 9 | Root cause (58 reds, ONE group, all `IdCollisionError` on `kb_approval_stage`, not 6 — every ETL file using the sample): D-3 converged v3's floor (draft-review archived @ord 1030, author-review @10) but the ETL still carried v2's `draft-review/hr.operator/ord 10` as-is ⇒ matches v3 row 1 by key and row 4 by ord. Not a fixture problem — a real v2 run would hit it, and adopting it would REVIVE the 3-step chain. Fix at the ETL translate layer: ONE D-3 row rule `kb_doc_faq_lifecycle_data.converged_stage` (same shape `converge_chain` gives in-DB rows), applied through `EntitySpec.transforms` (`kb_stage_{stage_key,role,label,can_edit,granularity,status}`): active draft-review ⇒ author-review/kb.author at its ord; lead-review ⇒ kb.lead; director-release ⇒ archived. ETL intent kept (ids mapped, FAQ refs follow). | `migrations/kb_doc_faq_lifecycle_data.py:58`, `etl_v2/transforms.py:51`, `etl_v2/plan_knowledge_v2.py:77` | 121/121 `test_etl_v2_*` (was 58 failed); NEW `test_etl_v2_kb_port::test_a_v2_chain_stage_lands_in_the_two_level_chain` (FAQ waits at author-review) |
| 10 | `KB_LIFECYCLE_WORKFLOWS` added to `_registered_workflows` + expected set ⇒ `KbLifecycleDailyWorkflow` sandbox-validated (12 passed vs 11 on base). Remaining red `test_the_list_covers_every_workflow_group…` = `VENDOR_OAUTH_WORKFLOWS` only — **pre-existing**: same failure on `tmp/wt-base-check` (origin/ci `6a9d13aa`, 1 failed 11 passed, file not edited there). | `tests/test_worker_workflows_sandbox.py` | — |

## 11. Other gap / call-site items in the stage handoffs
| Source | Item | Status |
|---|---|---|
| D-6 | daily job calls `apply_dates` then `run_due_cutovers` | done by F (verified in `activities/kb_lifecycle.py`) |
| D-7 (P2) | serving predicate `effective_to >= CURRENT_DATE` inclusive vs BR-08 | not changed — the lifecycle flip governs; ledger at S5 |
| F-3 | BR-15 call sites | done (item 6). Not wired: `faq_promote` (cache promotion is not a generation run) |
| F-4 | seed `ai_quality_recipients` per tenant | T-11 (data, not code) |
| F | `kb_warnings.scan_empty_faq` drift repair keeps calling `serving_gate.recompute` directly | intentional: drift is reported by the digest, not as an "immediate" notice |
| G | 4 counter call sites | done (item 7) |
| H-3 | approve_document unversioned rows | done (item 8) |
| H S4 | cancel/remove 422 envelope | done (item 8) |
| B | `approval_consistency` counts `hr.*` as orphan editors (report-only false positive) | ledger at S5 (P3) |
| B | `faq_lifecycle` re-export of `delete_faq` | cosmetic, ledger at S5 (P3) |
| C | TD row for the legacy `lifecycle_status IS NULL` predicate branch | ledger at S5 (text in stage-2-C handoff) |
| E | `uploader_username` on upload + re-upload | verified done by D (`classify_after_ingest`, `reupload_apply`) |
| S1 | `_schema_assert.KB_LAYER_COLUMNS` canary | optional, not done |
| D-5, F (T-8), G (T-8), H (T-8/T-9), B (T-9) | contracts + UI | **stage 4** |

## Exit gate (`:5434`, mutex, `-n 0`, sequential chunks)
All 203 `services/tests/test_kb_*.py` in 4 chunks + `test_etl_v2_*` + `test_worker_workflows_sandbox` + `test_rbac_matrix`:
| Chunk | Result |
|---|---|
| kb 1/4 | **1661 passed** |
| kb 2/4 | **1037 passed, 4 skipped** (after the fix below; first run 7 failed in `test_kb_faq_governance.py`) |
| kb 3/4 | 1605 passed, **3 failed**: `test_kb_openapi_route_coverage` ×2 (stage 4, T-8) · `test_kb_settings_admin::TestFaqVariantSettings::test_put_variant_is_audited_and_read_by_the_generator` — **pre-existing, order-dependent**: same chunk (49 files present on base) on clean `tmp/wt-base-check` (origin/ci) → the same 1 failure; file alone → 46/46 green here |
| kb 4/4 | **960 passed, 1 skipped** |
| etl + sandbox + rbac | 172 passed, **1 failed** = sandbox `VENDOR_OAUTH_WORKFLOWS` (pre-existing, item 10) |
| new | `test_kb_lifecycle_wiring.py` 16/16; `test_etl_v2_*` 121/121 (+1 new) |

**Regression found by the gate and fixed:** `test_kb_faq_governance.py` ×7 (5×500, 2 knock-on) — its
`recompute_calls` double returned `None` where `serving_gate.recompute` returns a `ServingState`;
`after_serving_change` now reads the state. Fixed the DOUBLE to honour the contract (returns an inert
`ServingState`, still records calls) → 44/44.

Mutation check (each fix reverted ⇒ its test red): items 1 (py + sql), 2, 3, 4, 5, 6 (BR-06 a,
waiting-lead, processing_error), 7, 8, 9 — all RED, 12/12.
`ruff check` 24 changed files: clean. `lint-guardrails.sh --staged` + `secret-scan.sh --staged` on a
private `GIT_INDEX_FILE` holding the S3W files: **ALL CLEAN / CLEAN** (shared index: 0 staged).
Sizes: `faq_approval.py` 498 · `_kb_db.py` 500 · `activities/kb_ingest.py` 500 · `faq_gate.py` 495 ·
`kb_events.py` new ~200 · `worker.py` / `faq_publish.py` / `app.py` / `routes_kb_admin.py` /
`faq_store.py` / `metrics.py` untouched.

## Files changed in S3W
NEW `knowledge/kb_events.py`, `tests/test_kb_lifecycle_wiring.py`, this handoff · `knowledge/{faq_gate,
faq_unservable, serving_gate, faq_approval, faq_delete, doc_lifecycle, doc_lifecycle_actions,
replacement, ingest}.py` · `activities/{kb_derive,kb_ingest}.py` · `api/{_kb_db,_kb_faq_db,
_kb_faq_doors,routes_kb_faq_lifecycle}.py` · `etl_v2/{transforms,plan_knowledge_v2}.py` ·
`migrations/kb_doc_faq_lifecycle_data.py` · tests `test_etl_v2_kb_port.py`,
`test_worker_workflows_sandbox.py`, `test_kb_faq_actions_matrix.py`, `test_kb_faq_governance.py`.

## Autonomous decisions
1. Event fan-out lives in ONE module (`kb_events`), not repeated per call site.
2. Notices only for lifecycle-managed documents (legacy rows would flood the outbox); counter counts all.
3. Waiting-for-lead = one notice per document per day; author of a lead change = latest
   `stage_approved|submitted` journal actor, skipped when it is the lead themself.
4. `ai_no_faq` = no ACTIVE AI/LEAD-origin FAQ after generation (all gate-rejected counts as 0).
5. `approve_document(row_versions=None)` (internal seed) keeps the legacy bump; any HTTP map must cover
   every row.
6. ETL: v2 chain rows are converged (D-3) on the way in rather than refused — refusing would block every
   v2 → v3 run, adopting as-is would revive the 3-step chain.

## Remaining for stage 4 (contracts + UI)
- `contracts/`: every route added on this branch (`/kb/faq/{id}/cancel|remove`, `/kb/documents/{id}/dates|remove|reupload|replacement/*|ocr-text`, `/kb/warnings*`, `/kb/quality/*`, `/kb/admin/*`), new document fields, `row_version` required on every FAQ write, NEW error codes `USE_LIFECYCLE_ROUTE` (409 on PATCH /kb/documents/{id}) — then `test_kb_openapi_route_coverage` goes green.
- UI: Portal must use `/dates` + `/remove` for managed documents (PATCH now 409s), send `row_version`/`row_versions` everywhere, show warnings / notifications / quality.
