# kb-doc-faq-lifecycle — Stage 3, agent D done (T-4: document lifecycle)

> Spec `docs/specs/kb-doc-faq-lifecycle.html` R-1, R-11, R-12, R-13, R-22, D-1, D-2, D-9, D-12 ·
> business doc §3, §5, §7, §9.1.1, §9.2.1, BR-02/07/09/10/11/12/13 · 2026-10-27 · no commit, spec not edited.

## Files
| File | Change |
|---|---|
| `services/runtime/knowledge/doc_lifecycle.py` (359) | contract implemented: `transition`, `apply_dates`, `run_due_cutovers` (+ `TRANSITIONS`, `CASCADE_CODE`, `retract_active_faq`, `classify_after_ingest`, `check/check_open/check_managed`, `state_by_date`, `db_today`, `load`). `transition` now RETURNS a dict (params unchanged). |
| `services/runtime/knowledge/doc_lifecycle_actions.py` (NEW, 379 — split for budget) | the people's doors: `acting_level` (department_access), `claim` (row_version), `edit_dates`, `remove`, `reupload_check/apply/counts`, `ocr_check/approve/reject/edit_prepare/edit_ingest`, `validate_dates` (BR-07) |
| `services/runtime/knowledge/replacement.py` (NEW, 330) | UC8: `validate_target`, `confirm`, `reject`, `cutover`, `after_event`, `run_due`; layer 1 `duplicates`, `warnings_for`, `propose` |
| `knowledge/doc_lifecycle_journal.py` | 9 lifecycle verbs + `LIFECYCLE_STATE_VERB` + `journal_event` (BR-14 JSON detail) — decisions reuse the existing CHECK vocabulary |
| `knowledge/doc_ingest.py` (500) | `mark_ready` → lifecycle classification (pairing CHECK handled); legacy supersede grounds never touch / are never run by a managed doc; `find_duplicate` ignores managed rows (layer 1 = warning); `resolve_ocr_review` refuses managed rows |
| `knowledge/supersede.py` | `apply_date_supersede`: managed doc ⇒ `proposal_ids` (kb_conflict), never a retire; managed peer skipped (`REASON_LIFECYCLE`) |
| `knowledge/kb_reingest.py` | batch re-ingest skips ended documents |
| `api/routes_kb_doc_lifecycle.py` (227) | 5 routes + `doc_errors` / `run_write` |
| `api/routes_kb_ocr.py` (341) | lifecycle branch of `POST …/ocr-review` + `PATCH …/ocr-text` |
| `api/_kb_docs_db.py` | `DOC_COLS` += lifecycle columns + `row_version`, `display_code`; `get_document` += `duplicate_warnings` |
| `api/_kb_upload.py` | `ingest_payload` → `validate_lifecycle_upload` (BR-07 + BR-09; refusal closes the job `failed`) |
| `tests/test_kb_ocr_wiring.py` | one OCR-decision call: Cấp 2 principal + `row_version` (spec behaviour change) |
| tests (NEW) | `test_kb_doc_lifecycle.py` 56 · `test_kb_doc_lifecycle_replacement.py` 22 · `test_kb_doc_lifecycle_api.py` 13 |
| `knowledge/supersede_cascade.py` | not changed (its retract is the legacy path; the lifecycle cascade is `doc_lifecycle.retract_active_faq`) |

## API contract (no `/api` prefix; envelope `{error, message_vi, detail}`; `kb.admin` gate, then level/department)
| Method · path | Body | 200 | Errors |
|---|---|---|---|
| PATCH `/kb/documents/{id}/dates` | `{effective_from?, effective_to?, clear_effective_to?, row_version}` | `{result:{document_id, transition}, document}` | 422 VALIDATION_ERROR (expiry ≤ today / ≤ effective / nothing changed) · 403 LEAD_ONLY (serving) / FORBIDDEN_LEVEL / FORBIDDEN_DEPARTMENT / ADMIN_READ_ONLY · 409 STALE_VERSION / DOCUMENT_TERMINAL / NOT_LIFECYCLE_MANAGED · 404 DOCUMENT_NOT_FOUND |
| POST `/kb/documents/{id}/remove` | `{reason, row_version}` | `{result:{from,to,retracted_faq,serving,journal_id}, document}` | 422 (no reason) · 403 LEAD_ONLY (UC12: uploader of a `failed` doc allowed) · 409 DOCUMENT_TERMINAL / STALE_VERSION |
| POST `/kb/documents/{id}/reupload` (multipart) | `row_version`, `confirm` (bool), `file` (when confirm) | preview: `{confirm_required:true, active_faq, manual_faq, message_vi:"Sẽ gỡ N FAQ, trong đó M FAQ thêm thủ công."}` · confirm: `{confirm_required:false, job_id, result:{cleared_faq, file_revision, row_version}}` | 403 LEAD_ONLY · 409 DOCUMENT_SERVING / INVALID_TRANSITION / STALE_VERSION · 422 file · 503 TEMPORAL_UNAVAILABLE (checked BEFORE anything is cleared) |
| POST `/kb/documents/{id}/replacement/confirm` | `{row_version}` | `{result:{outcome: cut_over\|deferred\|independent, old_id, new_id, new_serving, retracted_faq?}, document}` | 409 REPLACEMENT_NOT_READY / ALREADY_CONFIRMED / NOT_A_REPLACEMENT / REPLACEMENT_IN_PROGRESS · 403 LEAD_ONLY |
| POST `/kb/documents/{id}/replacement/reject` | `{reason, row_version}` | `{result: transition, document}` | 422 no reason · 409 REPLACEMENT_RESOLVED (already cut / old ended after confirm) |
| POST `/kb/documents/{id}/ocr-review` (managed doc) | `{decision: ready\|archived, note?, row_version}` | old shape + `lifecycle` (`gate_log_id` = journal row) | 422 row_version missing · 409 EXPIRY_PASSED / DOCUMENT_NOT_IN_OCR_REVIEW / STALE_VERSION · 403 level/department/admin. Pre-lifecycle docs keep the old path unchanged. |
| PATCH `/kb/documents/{id}/ocr-text` | `{text, row_version}` | `{document, status}` (re-chunked + re-embedded on the same row; stays `ocr_review`) | as OCR |
| GET `/kb/documents/{id}` | — | + `lifecycle_status, serving, serving_since, empty_faq_since, ai_no_faq, uploader_username, file_revision, replace_confirmed, row_version, display_code, duplicate_warnings[]` (`{document_id, display_code, title, doc_code, lifecycle_status, match:[same_file\|same_code], suggest_replacement, message_vi}`) | — |
| POST `/kb/documents` (upload, route untouched) | unchanged | unchanged | + 422 VALIDATION_ERROR (BR-07) / 409 REPLACE_TARGET_* / REPLACEMENT_IN_PROGRESS from `ingest_payload`; the recorded job is set `failed` |

## Transition table as implemented (`doc_lifecycle.TRANSITIONS`)
| from \ to | pending | effective | ocr_rejected | removed | expired | superseded | replace_rejected |
|---|---|---|---|---|---|---|---|
| ocr_review | ✓ (status→ready) | ✓ (status→ready) | ✓ (status→archived) | ✓ (archived) | ✗ | ✗ | ✓ if replacement (archived) |
| pending_effective | — | ✓ | ✗ | ✓ | ✗ | ✓ | ✓ if replacement |
| effective | ✓ | — | ✗ | ✓ | ✓ | ✓ | ✓ if replacement |
| any terminal | ✗ DOCUMENT_TERMINAL (no exit) |

Entry (`classify_after_ingest`, from `mark_ready`): image ⇒ `ocr_review` (both axes); text ⇒ by date. Re-upload / OCR edit put the row back to `processing` with the by-date lifecycle (pairing CHECK forbids `ocr_review`+`processing`); ingest re-classifies. Every transition: row lock, `row_version+1`, BR-02 cascade on terminal (`CASCADE_VB_GO` / `CASCADE_HET_HL` / `CASCADE_THAY_THE` / `CASCADE_TU_CHOI_THAY_THE`; `ocr_rejected` ⇒ `CASCADE_VB_GO` for a stray row), FAQ `retract_reason = code` (never restored by `restore_for_document`), facts retracted, one `kb_gate_log` row per FAQ + one per document (JSON detail from/to/row_version/reason), `serving_gate.recompute`, `replacement.after_event`.

## Cutover rules
- Upload with `supersedes_id`: target must be pending/effective with no other in-progress replacement (BR-09) — checked at upload (`ingest_payload`) and again at confirm. New doc gets `replace_confirmed = FALSE`.
- Confirm (Cấp 2): new must be processed (`status=ready`), pending/effective, ≥1 active FAQ, all Đã duyệt. Old ended ⇒ `independent`. Old open: new would serve OR old not serving ⇒ cutover now; else `deferred`.
- Cutover = `transition(old→superseded)` + `recompute(new)` in the caller's transaction (rollback test with injected failure).
- Deferred ⇒ cut by `after_event` (every lifecycle path of this slice: transitions incl. the daily `apply_dates`, dates edit) or by `run_due` (daily job); overdue = new Hiệu lực but not §3.1 → `{new_id, old_id, pending_faq_ids, as_of}`.
- Old ends during deferral ⇒ no cutover; new recomputed as independent.
- Same doc code / same file without a pick ⇒ warning (`duplicate_warnings`) + `kb_conflict` proposal (subjects `proposal:document:<id>`, invisible to the conflict gate). No silent replacement anywhere.

## Tests (mutex :5434, `-n 0`)
- New: 56 + 22 + 13 = **91 passed**. Every §7 row is a test (`test_s7_row1…row6`), plus BR-09, confirm/reject/deferred/idempotent run_due, rollback.
- Regression (91 files importing the touched modules / the ingest path / `/kb/documents`): **2295 passed, 2 skipped, 7 failed** →
  - `test_kb_ocr_wiring.py::test_job_of_a_document_awaiting_review_does_not_report_ready` — behaviour changed by spec (an uploaded doc is managed: OCR decision needs Cấp 1/2 + `row_version`); test updated (Cấp 2 principal + row_version) → green.
  - `test_etl_v2_ocr_status.py` ×6 — `IdCollisionError` on `kb_approval_stage` (S1 D-3 chain convergence). Proven NOT T-4: same 6 fail in a detached worktree holding every other agent's changes but none of mine (6 failed, 2 passed). Owner: S1/S2-B (ETL v2 idmap vs the 2-level chain).
- `test_kb_openapi_route_coverage` will list the new routes until T-8 adds contracts.
- `ruff` clean; `lint-guardrails --staged` (private index) ALL CLEAN; error-contract baseline pass.

## Autonomous decisions
1. **Managed = person's upload.** A document gets a lifecycle when it is ingested from a recorded `kb_ingest_job` (`created_by`) or already has one. Connector/pack/test ingests stay on the pre-lifecycle rule (served by S2-C's legacy branch) — keeps eval-golden + 1500 retrieval tests intact; ledger with S2-C's TD row.
2. Leaving `ocr_review` for an end writes `status='archived'` (pairing CHECK; same value the OCR reject always wrote). Other terminal transitions leave `status` as is (D-1).
3. Uploader comes from `kb_ingest_job.created_by` (the upload route is at its size cap and creates the row in the activity).
4. Gate-log decisions reuse the existing vocabulary (e.g. `dates_edited` → `recategorized`, `removed`/`expired` → `retracted`); the event is in `reason_code`.
5. Effective date stays optional (NULL ⇒ effective since upload); expiry is validated per BR-07 at upload and on edit (only a changed date is re-checked).
6. Layer-1 warnings are a field of the document detail, not a new endpoint (the upload is asynchronous).
7. OCR text edit re-chunks synchronously through `KnowledgeIngestor` (resume path, same row).

## Gaps for the orchestrator (outside my file list — P1 unless noted)
1. **`faq_gate.verify_source_live` is not lifecycle-aware** → `faq_lifecycle.sync_for_document` / `faq_unservable` sweep / `faq_publish` derive treat a `pending_effective` doc as "not live": approved FAQ of a Chờ hiệu lực document get retracted (restorable reason) by any sync, and derivation on it is gated. Proposed fix: for `lifecycle_status IS NOT NULL` ⇒ live iff `status='ready'` and lifecycle ∈ {pending_effective, effective} (window = serving predicate's job).
2. **`faq_approval.recompute_serving` does not call `replacement.after_event`** → a deferred cutover whose new doc enters serving through an FAQ approval waits for the daily job (both docs serve until then). One line: `replacement.after_event(conn, tenant_id, int(document_id), actor=…)` after the recompute.
3. **`knowledge/ingest.py` resume path does not refresh `kb_document.content/hash`** → after a UC6 re-upload the chunks are new but `content` (read by faq_gate.load_sections / date extraction) is the OLD text until fixed. Same generic fix `kb_reingest` already documents ("move the refresh into ingest.py beside the redaction step").
4. **`_kb_db.update_document` (PATCH /kb/documents/{id})** can still change dates / archive a managed doc, bypassing BR-07/BR-13 and the lifecycle — should 409 `USE_LIFECYCLE_ROUTE` for managed rows.
5. T-8 (H): contracts for the 5 new routes + `ocr-text` + new document fields (`test_kb_openapi_route_coverage` will list them).
6. T-6 (F): call `doc_lifecycle.apply_dates` THEN `run_due_cutovers` (both idempotent, caller commits); overdue list feeds BR-15.
7. P2: the serving predicate keeps `effective_to >= CURRENT_DATE` (inclusive) while BR-08 ends validity at 00:00 of the expiry date; the lifecycle flip by the job governs, the predicate is only the net.
