# kb-v2-port S2 · T-14 — document store, categories, worklist, feedback, unanswered (API + stores)

> Spec `docs/specs/kb-v2-port.html` T-14 (R-16, R-17, R-18) · v2 `frt-aix-bo` @ `a51e47ba` · 2026-10-21 · not committed, not deployed.
> Harness components: Context (document store, admin-area gazetteer), Governance (worklist, feedback review, lifecycle journal, admin audit), Security (formula-injection guard, audience re-check on `/source`, tenant-scoped reads).

## Method
v2 files copied verbatim, renamed with `scripts/codemod/apply_naming_map.py` (`contracts/naming-map.json`), then the v3 edits below. The v3 copies of `routes_kb_admin.py`, `_kb_db.py` and `source_store.py` had only fork-era code (no v3-only behaviour; v3's `/source` route moved to `routes_kb_doc_detail` exactly as in v2), so the v2 versions replace them.

## Files
**Owned:** `services/api/{routes_kb_admin,routes_kb_doc_detail,routes_kb_doc_link,routes_kb_categories,routes_kb_worklist,routes_kb_feedback,routes_kb_unanswered,_kb_db,_kb_docs_db,_kb_jobs_db,_kb_categories_db,_kb_worklist_db}.py`, `services/runtime/ai/{kb_feedback_store,kb_category_classify}.py`, `services/runtime/knowledge/{doc_lifecycle_journal,entity_seed_admin_area,source_store}.py`.
**Tests (ported):** `_kb_doc_fixtures.py`, `test_kb_{admin_counts,categories,category_classify,doc_link,documents_admin,feedback_admin,quarantine_list,unanswered_export}.py`, `test_redactor_gazetteer.py`.
**Outside the list (additive, disclosed):** `services/api/_app_bootstrap.py::include_v3_routers` registers `routes_kb_unanswered` (v2 registered it in `app.py`, which is at its 500-LOC budget; the test pins exactly one registration, not under `routes_kb_admin`).

## v3 edits on top of v2
| Change | Why | Red when reverted |
|---|---|---|
| `entity_seed_pham_vi` → `entity_seed_admin_area`; type `pham_vi` → `admin_area` (`ADMIN_AREA_TYPE`, `seed_admin_area`, cache key `admin_area_gazetteer`) | R-18, rules §13.1 | — |
| `ensure_admin_area_type()` inserts the `kb_entity_type` row (`ON CONFLICT DO NOTHING`) before seeding | the T-2 migration still seeds only `pham_vi`; FK would fail every seed | 13 failed + 13 errors in `test_redactor_gazetteer` |
| `kb_category_classify.CLASSIFY_TOTAL` = `ai.metrics.KB_CATEGORY_CLASSIFY` (T-3 declares the series) | duplicate registration crashed collection | collection error |
| `source_store.archive_document/restore_document(actor=, actor_role=)` + `faq_lifecycle.sync_for_document` + `doc_lifecycle_journal.journal` (v2) | S1 red `test_kb_gate_log_document` | TypeError |
| **New** `doc_lifecycle_journal.journal_admin_patch`, called from `_kb_db.update_document`: a PATCH that archives / restores / recategorizes writes `kb_gate_log` (`document_archived/_restored/_recategorized`, actor); a no-op re-send writes nothing | v2 gap: PATCH changed lifecycle with zero journal rows | `TestPatchJournal` 2 red |
| **New** `_kb_docs_db.audit_admin_write` → `audit_events` (same door as T-12 `_audit_stage_write`) on `POST /kb/collections`, `PATCH /kb/documents/{id}`, `POST /kb/documents/link`, `POST/PATCH /kb/categories`, `POST/PATCH /kb/scopes`; after commit, not best-effort | rule "admin writes audited" | `TestAdminWritesAudited` red |
| `test_kb_doc_link::test_the_same_link_twice_is_detectable` reads `find_duplicate(...)["id"]` (+ asserts `status`) | v2 R-29 changed `find_duplicate` to return a dict; the v2 test was stale (stricter now, not looser) | — |

## Routes (all under `/kb/`, no `/api` prefix; RBAC default-deny; for T-15 OpenAPI and T-17 UI)
Errors use `HTTPException(status, {"error": CODE, "detail"|"fields": …})` inside the v3 problem envelope.

| Method · path | Perm | Request | Response |
|---|---|---|---|
| GET `/kb/collections` | kb.admin | — | `{collections: [...]}` |
| POST `/kb/collections` | kb.admin | `{name(1..120), source_type="manual"}` | collection row · audit `kb.collection.create` |
| POST `/kb/documents` | kb.admin | multipart: `file`, `title`, `doc_code`, `collection_name`, `effective_from`, `effective_to`, `scope_ids`(JSON, required), `audience`(JSON), `owner_contact`, `supersedes_id`, `category_id` | `{document_id: null, job_id, status: "processing", category_id}`; 422 `fields.category_id` |
| GET `/kb/documents` | kb.admin | `status, q, scope_id, category_id, effective=current\|expired\|future, limit, offset` | `{documents: [Doc], count, total, limit, offset}` |
| GET `/kb/documents/{id}` | kb.admin | — | `Doc + processing{chunk_count, section_count, faq_total, faq_published, faq_candidate, status, provenance…}`; 404 `DOCUMENT_NOT_FOUND` |
| PATCH `/kb/documents/{id}` | kb.admin | `{title, effective_from, effective_to, clear_effective_to, status∈{archived,ready}, audience, scope_ids, allow_download, category_id, clear_category, external_url(http/https), clear_external_url}` | `Doc + {retracted_faq_ids, retract_reason}`; 409 `DOCUMENT_IN_OCR_REVIEW`; 422; journal + audit `kb.document.patch {document_id, fields}` |
| GET `/kb/documents/{id}/source` | kb.read | — | `{document_id, url, view_url, download_url\|null, expires_in, mime_type, title, doc_code, external_url}` (presigned; audience re-checked; 404 not 403) |
| GET `/kb/documents/{id}/content` | kb.admin | `limit, offset` | `{document_id, sections[], count, limit, offset, total, chunk_total}` |
| GET `/kb/documents/{id}/dependents` | kb.admin | — | `{document_id, faq_published, faq_total, facts}` |
| POST `/kb/documents/link` | kb.admin | `{url, mode=auto\|ingest\|link_only, title, collection_name, doc_code, audience, scope_ids, effective_from, effective_to, owner_contact, category_id}` | `{mode, document_id, job_id, status, external_url, reason, reason_text, document}`; 422 `LINK_ADDRESS_BLOCKED` (SSRF); audit `kb.document.link` |
| POST `/kb/documents/{id}/ocr-review` | kb.admin | (T-7, `routes_kb_ocr`, mounted here) | — |
| GET `/kb/jobs/{job_id}` | kb.admin | — | `{job_id, document_id, status, error_code, filename, title, created_at, document_status, document_error_code, document_title}`; 404 `JOB_NOT_FOUND` |
| GET `/kb/scopes` | kb.admin | `include_archived` | `{scopes: [...]}` |
| POST `/kb/scopes` · PATCH `/kb/scopes/{id}` | kb.admin | `{label, business_unit, aliases[], source_department_codes[]}` · `{label, aliases, source_department_codes, status}` | scope row · audit `kb.scope.write`; 404 `SCOPE_NOT_FOUND` |
| GET `/kb/categories` | kb.read | `include_archived, limit` | `{categories: [{id, tenant_id(null=shared), slug, label, ord, status, owner_contact, owner_department_slug, created_at, updated_at}], count, statuses}` |
| POST `/kb/categories` | kb.admin | `{slug, label, ord, status, owner_contact, owner_department_slug}` (upsert; shared slug ⇒ tenant override) | category row · audit `kb.category.write` |
| PATCH `/kb/categories/{id}` | kb.admin | `{label, ord, status, owner_contact, owner_department_slug}` (slug not patchable) | row · audit; 404 `CATEGORY_NOT_FOUND`; 409 `CATEGORY_IS_SHARED` |
| POST `/kb/categories/suggest` | kb.admin | `{title, text(≤50k), document_id?}` | `{suggestion: {slug, reason, model} \| null}` (never applied; feature `kb.category_classify`, tier from config) |
| GET `/kb/worklist/counts` | kb.admin | — | `{counts: {faq, unanswered, feedback, documents, quarantine}}` (absent key ⇒ 0) |
| GET `/kb/tables` | kb.admin | `status=quarantined, limit, cursor` | `{items[], next_cursor, has_more}` |
| GET `/kb/feedback` | kb.admin | `value∈{1,-1}, reason, from, to, cursor, limit` | `{feedback: [{id, conversation_id, answer, citations, verdict, tier, intent, feedback, feedback_note, feedback_reason, created_at, standalone_question, scope_id, user_sub, conversation_title, question}], next_cursor, has_more, reasons}` |
| GET `/kb/feedback/summary` | kb.admin | same filters | `{total, up, down, no_reason, by_reason{…}, reasons}` |
| GET `/kb/unanswered` | kb.admin | `limit, include_resolved, date_from, date_to (VN business day, inclusive), reason, category_id` | `{unanswered: [{id, question_redacted, reason, stopped_at_tier, top_score, created_at, resolved_at, category_id, category_label}], count, total, limit, reasons}` |
| GET `/kb/unanswered/export` | kb.admin | `format=xlsx\|csv` + same filters | attachment (ASCII dated filename); formula-injection guard on every text cell; 422 `BACKLOG_EXPORT_TOO_LARGE` over the cap; download must go through the BFF cookie session |

Feedback reasons: `wrong_info, missing_info, irrelevant, hard_to_understand, other` (the write `POST /kb/messages/{id}/feedback` lives in `routes_kb_chat`, T-11, via `kb_feedback_store.set_feedback`).
Sub-routers mounted by `routes_kb_admin`: `routes_kb_sources`, `routes_kb_ocr` (T-7), `routes_kb_shorthand` (T-13), `routes_kb_doc_detail`, `routes_kb_categories`, `routes_kb_doc_link`, `routes_kb_worklist`. `routes_kb_feedback` is mounted by `routes_kb_faq` (T-12), `routes_kb_unanswered` by `_app_bootstrap`.

## Gates (PG 5434, `-n 0`)
- The 8 S1 reds: `test_kb_ocr_wiring` ×5, `test_kb_ocr_faq_trigger::test_the_ocr_route_is_still_a_registered_status_writer`, `test_kb_ingest_interrupted::…test_the_admin_endpoint_reports_the_failure`, `test_kb_gate_log_document::…test_archive_then_restore_journal` → **17 passed** (incl. the rest of `test_kb_ocr_wiring`).
- All 55 test files that import/hit an owned module: **1258 passed, 1 skipped, 0 failed** (an earlier run had 27 reds in T-11's chat path: `set_feedback`, conversation search, `next_step`, NER fail-loud; all green after T-11's files landed).
- ruff clean on every touched file; `scripts/lint-guardrails.sh` PASSED WITH WARNINGS, none in a touched file; size budgets OK (`routes_kb_admin` 397/400, `_kb_db` 500/500, `_kb_docs_db` 477/500).

## For the orchestrator (ledger candidates)
- **P2 data:** `migrations/kb_entity_layer.ENTITY_TYPE_SEED` still seeds `pham_vi` (T-2), and the ETL (T-9) copies v2 `kb_entity.type='pham_vi'` rows unchanged. Map `pham_vi → admin_area` in the ETL and swap the seed, else migrated gazetteer rows are invisible to the redactor (fail-closed: more masking, no leak).
- **P3:** `routes_kb_admin.py` (397) and `_kb_db.py` (500) are at budget; the next addition must split.
- **P3:** category AI-classify runs on whatever tier `kb.category_classify` resolves to; the H100 tier mapping (ADR-0078) is config (T-16/T-24).
