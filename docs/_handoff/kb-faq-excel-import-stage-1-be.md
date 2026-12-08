# kb-faq-excel-import — Stage 1 BACKEND done (T-2, T-3)
> Issue #2736 · branch `feat/2736-kb-faq-excel-import` · NOT committed, NOT staged.

## Files (line counts)
| File | Lines | Change |
|---|---|---|
| `services/api/_kb_faq_manual.py` | 285 | NEW. The read-only half of the manual add: `prepare_document` (document-level checks) / `build_context` / `open_document`, `prepare_manual` (row-level checks → `ManualPlan`), `ManualContext`, `grounding`, `duplicate_warnings`, and the pure section-path resolver `fold_path` + `resolve_section_path`. |
| `services/api/_kb_faq_db.py` | 301 (was 371) | `create_manual` = `prepare_manual` + the unchanged write part. New kwargs: `hold_for_review=False`, `revision_note="tạo thủ công"`, `ctx=None`. The moved helpers were deleted here. `prepare_document` / `prepare_manual` were added to `__all__`. |
| `services/api/_kb_faq_import.py` | 405 | NEW (T-3). `parse_file`, `build_plan` (pure read, rollback), `apply_plan` (re-reads the file, one transaction), `template_xlsx`, `NothingToApplyError`, `RowRefusedError`. |
| `services/api/routes_kb_faq_import.py` | 116 | NEW. `POST /kb/faq/import` and `GET /kb/faq/import-template`, both behind `require_faq_edit`. |
| `services/api/routes_kb_faq_lifecycle.py` | 136 | Adds the import of `routes_kb_faq_import` and one `include_router` line. |
| `services/tests/test_kb_faq_import.py` | 353 | NEW PG test on the real HTTP surface. |

The split into `_kb_faq_manual.py` is the option the handoff allowed. With everything in `_kb_faq_db.py` the file would have gone past 500 lines.

## T-2: how `create_manual` was split
- `prepare_document(conn, tenant, *, document_id, actor, roles, hold_for_review, override_reason)` runs the document-level checks once:
  - the document is open for FAQ (`rule_add_faq` → 409 `DOCUMENT_NOT_ELIGIBLE`);
  - the document has a scope (422);
  - the caller holds a level in the document's department (`scope_roles` → 403 `FORBIDDEN_DEPARTMENT` / `ADMIN_READ_ONLY`);
  - the chain resolves (`resolve_chain().require()` → 409 `STAGE_AMBIGUOUS`);
  - a platform admin is read-only (`ADMIN_READ_ONLY`);
  - the entry stage and the override rule.
- `prepare_manual(..., ctx=None, strict=True)` runs the row-level checks:
  - question and answer are not empty;
  - the section exists;
  - the grounding verdict;
  - the backlog id;
  - the exact duplicate (`find_existing`).

  Without `ctx`, the document-level checks run inside it in the original order, so `POST /kb/faq` behaves as before. No existing test was edited. With `strict=False` (used by the import), a refused gate is returned in `plan.verdict` instead of raising.
- `hold_for_review=True`:
  - entry = `entry_after_creator(...) or chain[-1]`;
  - with an EMPTY chain, the FAQ becomes a `candidate` with `approval_stage_id = NULL`;
  - `published` is always False;
  - a non-empty `override_reason` raises a `ValueError`, which maps to 422 `VALIDATION_ERROR`.
- The journal `detail` stays "FAQ thêm thủ công" for the single add. For the import it is "FAQ nhập từ tệp …, dòng N".

## Final API shape
This matches the handoff contract with no deviations. Notes on behaviour:
- File errors (extension, size, columns, 0 rows, more than 300 rows, unreadable file) are checked before any DB read, so they win over document errors.
- A row refused while writing returns `reason`:
  - `grounding_blocked` when the gate refused it;
  - `refused` when the engine raised a `ValueError` or `PermissionError` (message in `detail`);
  - `write_failed` for any other exception. The exception is logged; `detail` is a generic Vietnamese text.
- `duplicate_in_file` is a **skip**, not an error. The first line wins, so the author has nothing to fix (the reason is in a code comment in `_classify`). Two lines match when they have the same `question_key` and the same resolved section; a line without a section matches any section, mirroring `find_existing`.
- `grounding_blocked` detail = the gate message, plus "Gợi ý: để trống Mục nguồn hoặc chọn khoản con." when the line named a section.
- `warnings` is always `[]` in preview. On apply, `near_duplicate` comes from `create_manual`'s `NEAR_DUPLICATE` warning.
- Line numbers:
  - `.xlsx`: the sheet row number. The header is detected in the first 10 rows (usually row 1). Blank rows are ignored but still counted.
  - `.csv`: pandas drops wholly blank lines, so the line number counts non-blank lines. This is documented in the module docstring.
- Log line per request: `kb faq import preview|apply tenant document total new actor`, plus `kb faq import tenant document created actor` on apply. No question or answer text is logged.

## kb_notify finding
`kb_notify.emit` writes an outbox row in `kb_job_run` INSIDE the caller's transaction. It also adds the tenant to the `_EMITTED` ContextVar. `faq_errors` calls `flush_emitted()` only after `call()` returns. A failed apply raises out of `run()`, so the flush is skipped, and `apply_plan` rolls back before raising, so the outbox rows are gone.

What remains is a stale tenant entry in `_EMITTED` for that context. The next flush in the same context would start a delivery thread that finds no pending rows for this import. That is harmless, and no event can be delivered for a rolled-back FAQ. There is no discard API in `kb_notify`, and none is needed. Nothing was added.

## Requirement → test (`services/tests/test_kb_faq_import.py`)
| R | Tests |
|---|---|
| R-2 | `test_the_template_round_trips_through_csv_io` (4 headers via `read_excel_robust`, Content-Disposition), `test_the_template_needs_the_faq_edit_permission` |
| R-3 | `test_preview_names_every_reason_and_writes_nothing` (every reason with its exact line, blank row ignored, `question` cut to 120 characters, summary, `kb_faq` count unchanged), `test_a_section_matches_by_the_end_of_its_path` |
| R-4 | `test_apply_creates_one_waiting_faq_per_valid_line`, `test_a_fault_on_the_third_write_rolls_back_the_whole_file` (monkeypatches `faq_store.insert_faq` → 422 `FAQ_IMPORT_ROW_REFUSED` line 4, 0 FAQ, 0 revisions), `test_apply_revalidates_the_file_instead_of_trusting_the_preview`, `test_apply_with_nothing_new_is_refused` |
| R-5 | `test_an_author_import_waits_at_the_next_stage` (candidate @ `chain[1]`), `test_a_final_stage_import_still_waits_at_the_final_stage` (candidate @ `chain[-1]`). The kb.lead single add still publishes: existing `test_kb_faq_governance::test_manual_add_enters_after_the_creators_level`. |
| R-6 | `test_platform_admin_is_read_only_for_the_import`, `test_a_lead_of_another_department_cannot_import`, `test_a_removed_document_takes_no_import` (409), `test_an_unknown_document_is_a_validation_error` |
| R-7 | `test_more_than_300_rows_is_refused`, `test_only_xlsx_and_csv_are_accepted[.xls, .txt]`, `test_a_missing_required_column_is_a_file_error`, `test_the_file_name_is_reduced_to_its_basename` (`../x.xlsx` → `x.xlsx`), `test_a_csv_file_is_read_the_same_way` |
| R-8 | `test_each_revision_names_the_file_and_the_line`. This reads `faq_store.list_revisions` directly instead of `GET /kb/faq/{id}/revisions`, because that route needs `kb.admin` and the test's author client may not hold it. |

## Verification run on this machine
- `python -m py_compile` of the 5 backend modules: exit 0.
- `python -m ruff check` of the 5 modules and the test file: "All checks passed!".
- Import check: `_kb_faq_db`, `routes_kb_faq_import` and `routes_kb_faq` import cleanly and every `__all__` name resolves. `/kb/faq/import` (POST) and `/kb/faq/import-template` (GET) are registered on `routes_kb_faq.router`. `import-template` is registered BEFORE `GET /kb/faq/{faq_id}`.
- Pure smoke script (`%TEMP%\k2736be\smoke.py`, outside the repo): **32/32 OK**. It covers:
  - the template round trip through csv_io to exactly the 4 headers and 1 example row at line 2;
  - header aliases with and without diacritics, `*`, and English names;
  - CSV with and without a BOM;
  - refusal of `.xls`, an empty file, a missing column, a header-only file, 301 rows (csv and xlsx) and more than 2 MiB; 300 rows accepted;
  - xlsx line numbers equal sheet rows;
  - the DB-free reasons (missing_question, missing_answer, too_long, too_many_paraphrases);
  - the section matcher: exact match, exact beating suffix, folding with `>` and `/`, unique suffix, several matches → detail, no match → detail, blank, extra spaces.

## UNVERIFIED
- **All PG tests are unrun.** The harness is PG-only and has to run on EKS. Owner's terminal: `scripts/test-eks.sh` with `services/tests/test_kb_faq_import.py test_kb_faq_routes.py test_kb_faq_approval.py test_kb_faq_governance.py`.
- Assumptions to watch in that run:
  - the seeded `LEAVE_DOC` has a section whose text contains "12 ngày" and has a non-empty `section_path`;
  - the `hr.approver` role lacks `kb.faq.edit` (template 403 test);
  - starlette passes `../x.xlsx` through as the upload filename (if it strips it first, the assertion still holds).
- `bash scripts/lint-guardrails.sh --staged` was not run, because nothing may be staged in this stage.
- The 300-row timing on apply (one embedding call per row) is measured in Stage 2.
