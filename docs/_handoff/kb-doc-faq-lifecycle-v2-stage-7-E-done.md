# kb-doc-faq-lifecycle v2 — Stage S7 · Agent E · T-17 done (read tabs by department, Dashboard AI, answer source)

> Spec `docs/specs/kb-doc-faq-lifecycle.html` v2 (R-37, R-38, R-39 · OQ-15, OQ-16 · D-23). Reads S6-A/S6-B handoffs.
> Branch `feat/kb-doc-faq-lifecycle`, worktree `tmp/wt-kb-lifecycle`. **Not committed.** New files are `git add -N`.

## Location (rules §13.1)
Harness: **Governance** (who reads which department's rows). One rule, `knowledge/read_scope.py`, built on the existing
helper `department_access.visible_departments` (called read-only; `department_access.py` NOT edited). It is applied **in SQL
before `LIMIT`** by every read tab. Template: `department_access.pending_counts` (same predicate shape) and the
`faq_quality_sql` `depts`/`xdepts` binds.

## Files changed
| File | Change |
|---|---|
| `services/runtime/knowledge/read_scope.py` | **new** (56 LOC). `visible()` = `visible_departments` minus `eval` for non-admin (D-17). `predicate(column)` is the SQL fragment: unknown department ⇒ visible (OQ-15). `bind()`. `DEFAULT_EXCLUDED={"eval"}` (OQ-16) |
| `services/api/_kb_read_scope.py` | **new** (29 LOC). `scope(conn, p, department=None)` → visible set, or 403 `FORBIDDEN_DEPARTMENT` |
| `services/runtime/knowledge/gate_log_read.py` | **new** (46 LOC). Department-scoped `list_gate_log` (see "Gate log" below) |
| `services/api/routes_kb_quality.py` | uses `_kb_read_scope`. `eval` is excluded when no `department` is given. `excluded_departments` added to responses |
| `services/runtime/knowledge/faq_quality_metrics.py` | `check_thresholds(..., exclude_departments=None)` (OQ-16 for breaches). Default = previous behaviour |
| `services/runtime/ai/kb_feedback_store.py` | `list_feedback` / `summarize_feedback(..., departments=None)`. Joins the first stored citation (`_SOURCE_JOIN`). `answer_source()`, `SOURCE_FAQ/DOCUMENT/NONE`. ⚠ **Not in my file list:** it is the canonical feedback store, and filtering in SQL had to happen here. No other S7 agent lists it |
| `services/api/routes_kb_feedback.py` | passes `departments` to both reads |
| `services/api/routes_kb_unanswered.py` | department predicate in the one `_filters` (list, `total` and export). New row fields. 398 LOC (≤ 400) |
| `services/api/_kb_worklist_db.py` | every badge counter is scoped (`tab_counts(..., departments=)`). The quarantine list is scoped and gets document fields + a `document_id` filter. The badge and the list share `_QUARANTINE_FROM/_WHERE` |
| `services/api/routes_kb_worklist.py` | passes scope; `GET /kb/tables?document_id=` |
| `services/tests/test_kb_read_scope.py` | **new**, 10 tests |
| `services/tests/test_kb_unanswered_export.py` | autouse fixture: ADMIN (`finance.lead`) token carries `/kb/hr/lead`, because its rows are filed under `hr` and the tab is now scoped |

## API shape (for S8 / T-18 — exact)
All routes keep path, method and permission (`kb.admin`; a `kb.read`-only caller gets 403 `PERMISSION_DENIED`). Admin
(`platform.admin`) = all departments. Cấp 1 / Cấp 2 = departments where the token has a level, plus rows with no
department. `eval` is never visible to non-admin.

**`GET /kb/feedback`**: each item in `feedback[]` gains:
- `department_slug: string | null`. null = the turn cites no department.
- `answer_source: {kind: "faq"|"document"|"none", faq_id: int|null, faq_code: string|null, document_id: int|null, document_code: string|null, doc_code: string|null}`
  - `faq_code` = `VB-YYYY-NNNNN-Fnnn` (null while the FAQ has no `display_seq`).
  - `document_code` = `kb_document.display_code` (`VB-…`).
  - `doc_code` = the official number carried in the citation.
  - `kind` = `faq` when the first citation has `faq_id`; else `document` when it has `document_id`; else `none`.

Same department filter on **`GET /kb/feedback/summary`** (shape unchanged).

**`GET /kb/unanswered`** (and `/export`, same filter): rows gain:
- `department_slug: string|null` (null = "chưa phân loại")
- `created_faq_id: int|null`
- `created_faq_code: string|null`
- `created_faq_status: string|null` (raw `kb_faq.status`; newest FAQ with `source_unanswered_id` = row)

`total` is scoped. `reasons` is not (codes only). The export columns are unchanged.

**`GET /kb/tables?status=quarantined`**:
- new query param `document_id` (int ≥ 1, optional; 422 if < 1).
- items gain `document_id: int|null`, `document_display_code: string|null`, `document_title: string|null`, `department_slug: string|null`.

**`GET /kb/worklist/counts`**: every badge (faq, unanswered, feedback, documents, quarantine) is scoped like its list.

**`GET /kb/quality/metrics`**, **`/metrics/documents`**, **`/breaches`**:
- new response field `excluded_departments: string[]`. It is `["eval"]` when no `department` is given, `[]` when one is.
- `?department=<slug outside scope>` → **403** `{detail: {error: "FORBIDDEN_DEPARTMENT", department, message_vi}}` (`eval` included, for non-admin).
- `/breaches` always excludes `eval`.
- The "Vượt cổng" tile = existing `gate_overridden: {ai, all}` of `/kb/quality/metrics` (R-52). No new field.

`/kb/quality/facets`: unchanged. The admin's `departments` lists `eval`, so the admin can pick it.

## Gate log: needs a line outside my files (B-owned / 500-LOC file)
`GET /kb/gate-log` is in `services/api/routes_kb_faq.py` (S7-B) and reads `faq_store.list_gate_log`. `faq_store.py` is at exactly
500 LOC and B may edit it. I did not touch either file. Lines needed (orchestrator, after S7):
1. `services/runtime/knowledge/faq_store.py`: replace the body of `list_gate_log` with a re-export,
   `from .gate_log_read import list_gate_log`. The keyword `departments=None` defaults to the previous behaviour, and the
   existing tests call it without that keyword. The function adds `department_slug` to each row.
2. `services/api/routes_kb_faq.py::list_gate_log`: call
   `gate_log_read.list_gate_log(conn, tenant_of(p), decision=decision, limit=kbdb.clamp_limit(limit), departments=_kb_read_scope.scope(conn, p))`.
   Response: `entries[]` gains `department_slug`.
A row's department = owner of `coalesce(g.document_id, faq.source_document_id)`. Sub-tabs (R-52) map onto the existing
`?decision=`: Duyệt cấp 1 `stage_approved`, Duyệt cấp 2 `published`, Huỷ `rejected`, Gỡ `retracted`, Vượt cổng `overridden`.
"Cổng chặn" has **no** decision of its own in the vocabulary (`knowledge_policy_kb_derived.GATE_DECISIONS` +
`_kb_vocab` waves: published, rejected, retracted, restored, superseded, changes_requested, submitted, stage_approved,
created, reingested, recategorized, deleted, overridden). It needs a definition (for example a gate `rejected` with a
system actor, or a multi-value `decision` filter) from the orchestrator / S9. **Open item.**

No `app.py` line and no migration are needed.

## Tests (PG :5434, mutex, `-n 0`)
- `test_kb_read_scope.py`: **10 passed**. Red-when-reverted was checked: with the predicate disabled and the eval exclusion
  removed, **7 of 10 go red**. The 3 that stay green are the eval-group test (B's `department_access` already drops `eval`;
  mine is defence in depth), the closed-surface test and the FAQ-code test.
- Affected set, 14 files (`test_kb_read_scope`, `_unanswered_export`, `_feedback_admin`, `_feedback_lane_seeding`,
  `_feedback_regression_fixture`, `_faq_quality_metrics`, `_faq_quality_metrics_api`, `_admin_counts`, `_quarantine_list`,
  `_gate_log_document`, `_lifecycle_reads`, `_openapi_route_coverage`, `_table_verify`, `_message_dims`):
  **240 passed, 3 failed**. None of the 3 comes from my files:
  - `test_kb_openapi_route_coverage` ×2 — `/kb/chat-switch*` routes (S7-C) are not in the contract yet (S8).
  - `test_kb_lifecycle_reads::test_facets_are_distinct_values_in_the_callers_scope` — the admin facets `departments` now
    list shared-seed departments (administration, finance-accounting, …). `faq_quality_facets` is unchanged and the admin
    scope is `None` before and after my change, so this comes from the concurrent category/department seeding (S7-B /
    orchestrator). Expected list needs updating there.
- Also seen in an earlier run, from S7-B's `department_access` D-17 change (not mine):
  `test_kb_lifecycle_review_fixes::{test_admin_without_a_level_is_read_only_even_without_an_owner_department,
  test_a_failed_first_ingest_is_managed_and_its_uploader_may_remove_it}` (`DEPARTMENT_REQUIRED`) and
  `test_kb_routes::test_collection_and_scope_crud` (403, R-26 `kb.config`).
- `ruff check` on the 12 changed files: All checks passed. `lint-guardrails.sh --staged` on a throwaway index with the 12 files: **ALL CLEAN**.

## Autonomous decisions
1. **Rows with no department are seen by every reader of the tab.** This covers no category, a category without owner, and a
   turn with no citation. It follows OQ-15 (B's default) and the convention already in `visible_departments` /
   `pending_counts` / the quality SQL. One rule for all tabs (D-23).
2. **Feedback department** = stored `kb_message.category_id` (the first cited document's category, written by
   `kb_turn_outcome.dimensions`), else the category of the first cited document. `answer_source` uses the same first
   citation (R-39: read from what is stored, not recomputed).
3. `eval` is stripped from non-admin read scope here too (D-17 defence in depth; B also does it in `department_access`).
4. Breaches on the Dashboard exclude `eval` as well (OQ-16 applied to the whole Dashboard). The daily job (T-6) still calls
   `check_thresholds` without `exclude_departments`, so its behaviour is unchanged. Orchestrator: decide whether the job
   should also skip `eval`.
5. Unanswered → FAQ link (R-52 "Đã tạo VB-…-Fnnn · trạng thái") is served on the T-17 route because the route is mine. The
   status is raw `kb_faq.status`; the screen labels it.

## Open items
- Gate log wiring (2 lines above), for the orchestrator / S7-B.
- Facets expected list in `test_kb_lifecycle_reads` (owner of the seeding change).
- `/kb/warnings` is not department-scoped. R-37 does not list it, and per R-48 it only feeds the chip on the Văn bản tab.
  Not touched.
