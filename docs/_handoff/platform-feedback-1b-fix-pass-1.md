# platform-feedback 1b — fix pass 1 (review 1b pass 1, 8 findings) · GitLab #1819

Branch `feat/1819-platform-feedback-retention`. All 8 findings fixed. G4.3 order followed: each finding was reproduced by a new test that fails on the old code, fixed once at its own layer, then re-measured on the whole related suite.

## Fixes

1. **[P2] Sweeps are independent** (`artifact_retention.py`, `triggers/daily_jobs.py`).
   - Root cause: `expire_all` called the three sweeps one after another, so the first exception skipped the others and threw away the result.
   - Fix: `expire_all` now runs OCR, artifacts and feedback each inside its own `try`. The result gains `sweeps: {name: "ok" | "error: <Type>: <msg>"}`.
   - Any failure raises `RetentionSweepError(result, failed)` after all three have run. The error message lists the failed sweeps.
   - `run_ocr_expiry_for_day` catches that one error type, writes `exc.result` to `job_days.result`, then re-raises it. The day stays claimed and the failure stays visible.
   - When every sweep succeeds, the return shape is the old one plus `sweeps`.
   - Tests: parametrized for each of the three sweeps failing, plus all-ok, plus the daily job recording the result and re-raising (fake sweeps, fake store).
2. **[P2] Converge only widens** (`migrations/platform_feedback.py`).
   - The rewrite now happens only when the CHECK is missing or `wanted ⊄ live`, so a superset is left alone.
   - The probe now filters `con.contype = 'c' AND rel.relnamespace = current_schema()::regnamespace`.
   - Tests: a superset catalog causes no ALTER and no commit; the probe SQL carries both filters.
3. **[P2] Orphan objects** (`feedback/retention.py::expire_orphans`).
   - Tenants are found with `artifact_retention.child_names("tenants/")`. Each prefix is built with `object_key_scope.tenant_key_prefix(t, "feedback")`, and listing uses `artifact_retention.list_pages`.
   - An object is deleted only if no `platform_feedback_attachments.object_key` row exists for it (any status) and its `LastModified` is older than `ORPHAN_GRACE` (24 h).
   - At most `ORPHAN_MAX_PER_RUN` (1000) deletes per run; `more` says whether any were left.
   - Each delete is logged as a warning and counted in `agentos_feedback_orphan_objects_deleted_total`. There is no audit row, because there is no DB row to attach it to. An S3 error is counted in `failed` and the sweep continues.
   - `expire_attachments` calls it at the end and returns its tally as `result["orphans"]`.
   - Tests: fake S3 covering an old orphan, a young one, a known key and another area; the per-run bound; a delete failure; and the call from the feedback step.
4. **[P3] Python ⇄ TS parity.** New shared fixture `services/ui-v2/src/components/feedback/__fixtures__/safe-id-cases.json` (`prefixes`, `keep`, `mask`; hex/UUID shapes only).
   - pytest checks `SAFE_ID_PREFIXES == prefixes` and the `SAFE_ID.fullmatch` result for every keep and mask entry.
   - vitest does the same with `SAFE_ID.test`.
   - The all-digit cases are generated inside both tests, not stored in the fixture.
5. **[P3] Spec** `docs/specs/platform-feedback.html`:
   - T-14…T-16: ✅ code + unit test (PG lane pending). T-17: 🔄.
   - AD-30 note: per-sweep isolation, orphan sweep, index, widen-only converge.
   - AD-31 note: the parity fixture, and finding 8 recorded as accepted.
   - New Changelog row and Reviewer Log "Pass 8 — 2026-11-04 (1b review pass 1 + fix)".
   - The HTML parses well-formed (no unclosed tags).
6. **[P3] `more`.** Each page now fetches `want + 1` rows and processes only `want`. `more` is true only when the run stopped at `max_rows` and the peeked row exists.
   - The pure `_FakeStore` now orders rows the way the SQL `ORDER BY` does. It did not before, which hid keyset bugs.
   - Tests: exact fit (2 rows, `max_rows` 2) gives `more=False`; 3 rows gives `True`; 4 rows with `BATCH` 2 are fully drained.
7. **[P3] Index.** `CREATE INDEX IF NOT EXISTS idx_platform_feedback_attachments_status_created ON platform_feedback_attachments (status, created_at, attachment_id)` added to `STATEMENTS`. Tests: a pure check that the statement is declared, and a PG check that the index exists.
8. **[P3]** Accepted and recorded in AD-31 (see 5).

## Revert-red (each fix temporarily reverted, then restored)
- #1 (old `expire_all`): `5 failed, 4 passed, 24 deselected, 1 error`
- #2 (`!=` rule): `1 failed, 21 deselected`
- #3 (orphan call removed): `1 failed, 2 passed, 31 deselected`
- #6 (old `more` / no peek): `1 failed, 3 passed, 30 deselected`
- After restoring: `27 passed, 29 errors` (PG fixtures only).

## Verification (verbatim)
- ruff on the 7 changed .py files: `All checks passed!`
- pure pytest over the 8 files: `161 passed, 1 warning, 133 errors in 11.09s`. 0 failed.
  - Errors: 109 `fixture 'pg_store' not found`, 16 `fixture 'pg_conn' not found`, 4 `AGENTOS_DB_URL must be set`, 6 TestClient teardown in `test_feedback_api.py` (environment issue, already present at Stage A).
  - This is +1 error against Stage A, from the new PG index test.
- `npx vitest run src/components/feedback`: `Test Files 8 passed (8) · Tests 161 passed (161)`
- `npm run check:fe`: exit 0
- `bash scripts/lint-guardrails.sh | tail -1`: `PASSED WITH WARNINGS: 333 warning(s)`. None of the warnings are in the changed files.
- `scripts/secret-scan.sh` on the 10 changed files: `BLOCK=0 WARN=0 INFO=0 CLEAN`
- Sizes: `artifact_retention.py` 349, `daily_jobs.py` 156, `platform_feedback.py` 166, `feedback/retention.py` 216 (all ≤500); `test_feedback_retention.py` 546, `test_platform_feedback_migration.py` 329, `test_feedback_redaction_paths.py` 147, `redact.test.ts` 161 (all ≤800); spec 475.

## Not run
- The PG lane and E2E on EKS. These cover the R-16 acceptance cases, the converge on a real old DB, the new index test, and the PG job-days path.
