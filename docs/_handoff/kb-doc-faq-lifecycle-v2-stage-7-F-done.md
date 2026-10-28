# kb-doc-faq-lifecycle v2 — Stage S7 · Agent F · integration fixes done

> Spec `docs/specs/kb-doc-faq-lifecycle.html` v2 (R-37, R-52, OQ-16, D-17, D-23) · reads
> `-stage-7-B-done.md`, `-stage-7-D-done.md`, `-stage-7-E-done.md`. Worktree `tmp/wt-kb-lifecycle`,
> branch `feat/kb-doc-faq-lifecycle`. **Not committed.** One new file (untracked):
> `services/tests/test_kb_gate_log_origin.py`.

## Location (rules §13.1)
Harness: **Governance** (read-tab department scope on the gate journal, `eval` out of the daily
breach check) + **Validation** (retire contract on the quarantine read). Canonical paths reused:
`gate_log_read.list_gate_log` (the ONE journal read — `faq_store.list_gate_log` now delegates),
`_kb_read_scope.scope` (the ONE principal → departments binding), `read_scope.DEFAULT_EXCLUDED`
(the ONE OQ-16 list), `kb_acl_predicates.row_active` (the ONE retire predicate).

## Files changed
| File | Change |
|---|---|
| `services/runtime/knowledge/faq_store.py` | `list_gate_log` body → lazy delegate to `gate_log_read.list_gate_log(**kwargs)` (lazy: `department_access` imports `faq_store`, so a module-level import is circular). 500 → 488 LOC |
| `services/runtime/knowledge/gate_log_read.py` | + `origin` column/filter (`human` \| `system`), `ORIGIN_*`, `ORIGINS`; unknown origin ⇒ `ValueError` |
| `services/api/routes_kb_faq.py` | `GET /kb/gate-log` passes `departments=_kb_read_scope.scope(conn, p)` + new query param `origin`. 399 LOC (≤ 400) |
| `services/api/_kb_worklist_db.py` | quarantine list + badge: `(t.section_id IS NULL OR row_active('s'))` — fixes `test_kb_retire_status` contract |
| `services/runtime/activities/kb_lifecycle.py` | daily quality step: `check_thresholds(..., exclude_departments=read_scope.DEFAULT_EXCLUDED)` (OQ-16, same as Dashboard) |
| `services/tests/test_kb_gate_log_origin.py` | **new** — 4 tests (route scope, origin split, retired-section quarantine, daily job eval) |
| `services/tests/test_kb_lifecycle_job.py` | monkeypatched `check_thresholds` lambda accepts `**_kw` |
| `services/tests/test_kb_response_projection.py` | `/kb/shorthand` read with the dictionary Cấp 2 identity (`_kb_shorthand_fixtures._hdr(ADMIN)`, R-47) |
| `services/tests/test_upload_bounded_read.py` | shorthand import 413 test uses the same Cấp 2 identity |
| `services/tests/test_kb_faq_routes.py` | the 2 `/kb/gate-log` reads run as `HR_EDITOR` (Cấp 2 of `hr`, where `_seed_derived` files the document) instead of `finance.lead` (no level ⇒ R-37 scope hides the rows). Assertions unchanged |
| `services/tests/test_kb_admin_write_errors.py` | blanking test asserts `EXPANSION_REQUIRED` (R-46 code; still 422, row unchanged) |
| `docs/techdebt/TECHDEBT.md` | + TD-2166 (P2, department-less SQL branches), TD-2167 (P3, no FAQ export ⇒ cancel_by/level API-only) |

Not changed (already green after B's final state, verified by run): `test_kb_reset.py` (fixture
already updated; `scripts/kb_reset.py` untouched, golden `eval-faq-golden` handling intact),
`test_kb_lifecycle_reads::test_facets_are_distinct_values_in_the_callers_scope`,
`test_kb_lifecycle_review_fixes`, `test_kb_routes` — all pass in the targeted run (120 passed).

## API (S8: OpenAPI + TS) — `GET /kb/gate-log`
Permission unchanged (`kb.admin`). Query:
- `decision?: string` (unchanged)
- `origin?: "human" | "system"` **(new)**; any other value ⇒ 422 (FastAPI validation)
- `limit?: int` (unchanged, clamped)

Response `{entries: GateLogEntry[]}`; each entry = previous fields
(`id, subject_kind, subject_id, document_id, section_path, decision, reason_code, detail,
gate_version, actor, actor_role, approval_stage_id, stage_key, stage_label, created_at`) **plus**
- `department_slug: string | null` (owner department of `coalesce(document_id, faq.source_document_id)`; null = no department)
- `origin: "human" | "system"`

Scope: platform admin = all; Cấp 1/Cấp 2 = rows of their departments + rows with no department
(OQ-15); `eval` never for non-admin. Filtered in SQL before `LIMIT`.

### R-52 sub-tabs of "Nhật ký cổng" (S9 uses this mapping)
| Tab | Query |
|---|---|
| Duyệt cấp 1 | `decision=stage_approved` |
| Duyệt cấp 2 | `decision=published` |
| Huỷ | `decision=rejected&origin=human` |
| Gỡ | `decision=retracted` |
| **Cổng chặn** | `decision=rejected&origin=system` |
| Vượt cổng | `decision=overridden` |

Definition (from values already stored, no new decision word, no migration): `origin = 'human'`
when the row records an `approval_stage_id` OR a non-empty `actor_role` (every chain decision goes
through `faq_approval.journal`, which writes both; a Cấp 1/2 cancel in `faq_delete` always names its
stage), else `'system'` (the publish gate's own rejects in `faq_publish` — `_reject_faq`, protected
manual row, source/scope checks — write neither). The "Vượt cổng" tile on the Dashboard stays
`gate_overridden` of `/kb/quality/metrics` (E). Note: `published` also contains the gate's own
publish when a category has no chain (origin `system`); S9 may add `&origin=human` to "Duyệt cấp 2"
if only human releases should show — left to S9/B (no spec text either way).

## app.py / migration lines needed
None.

## Tests (PG :5434, mutex, `-n 0`)
- Targeted (10 files incl. reset, retire_status, read_scope, lifecycle_reads, lifecycle_review_fixes,
  routes, response_projection, upload_bounded_read, admin_write_errors, new file): **120 passed**.
- `test_kb_gate_log_origin.py` + `test_kb_lifecycle_job.py`: **15 passed**.
- Red-when-removed, checked: reverting the 4 fixes together (route scope → `None`, origin filter
  ignored, quarantine `row_active` → `TRUE`, job exclusion → `None`) turns **all 4 new tests + the
  retire-status contract test red** (5 failed); restored, green.
- **Full exit gate** — 228 files (`test_kb_*.py` + `test_etl_v2_*.py` + `test_upload_bounded_read.py`
  minus C's `test_kb_chat_switch.py`, `test_kb_chat_switch_channels.py`, `test_kb_chat_disconnect.py`,
  `test_kb_chat_intent_routes.py`, `test_kb_golden_run_password.py`, `test_kb_golden_switch.py`):
  **5 failed, 5986 passed, 5 skipped** (866.9 s). 2 of the 5 were mine (`test_kb_faq_routes` gate-log
  reads by a reader without a level — R-37 behaviour, fixture fixed; that file + 6 gate-log consumers
  re-run: **141 passed**). Remaining 3 = allowed: `test_kb_openapi_route_coverage` ×2 (S8) and
  TD-2164 (`test_kb_settings_admin::TestFaqVariantSettings::test_put_variant_is_audited_and_read_by_the_generator`).
  None attributable to C's in-progress edits in this run.
- `ruff check` on the 10 changed .py: clean. `lint-guardrails.sh --staged` on a throwaway index
  holding them: **ALL CLEAN**.

## Autonomous decisions
1. "Cổng chặn" = `rejected` + `origin=system` (stored stage/role), not a new decision word — no
   migration, no vocabulary change, one SQL expression in `gate_log_read`.
2. Quarantine: a held table whose section the ETL retired is left out of list AND badge (not
   joined-without-department, which would widen it to every reader).
3. Daily job reuses `read_scope.DEFAULT_EXCLUDED` rather than a second `{"eval"}` literal.

## Open items
- Contracts (S8): `origin` param + `department_slug`/`origin` fields on `/kb/gate-log`.
- "Duyệt cấp 2" vs gate auto-publish (see note above) — S9/B.
