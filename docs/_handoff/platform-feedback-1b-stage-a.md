# platform-feedback 1b — Stage A done (T-14 + T-15, R-16) · GitLab #1819

Branch `feat/1819-platform-feedback-retention` (off `ci`). Nothing committed or staged; the real index was never touched (contracts-check and secret-scan ran on a temporary `GIT_INDEX_FILE`).

## Decisions
- **Scheduling:** `artifact_retention.expire_all` already runs every day: `triggers/daily_jobs.run_ocr_expiry_for_day` → schedule `job:workflow-ocr-expiry`, cron `30 2 * * *`, `claim_day` once a day. So `expire_all` now calls `feedback.retention.expire_attachments` after the OCR and artifact sweeps, and its result gains a `feedback` key. No new job, activity, workflow or schedule was added, so `test_dwf_trigger_daily_jobs.py` did not need to change. This is the path AD-30 prefers, so the spec text was not edited.
- **Converge:** `platform_feedback.converge_checks(conn)` runs from `platform_feedback.apply_postgres`, so `migrations/__init__.py` is unchanged at 500 LOC. It is generic over every vocabulary CHECK of the three tables. It reads the catalog without taking locks (`pg_get_constraintdef`) and compares the quoted value set with `_status_vocab`. A CHECK that differs or is missing gets `DROP CONSTRAINT IF EXISTS` + `ADD` under the same explicit name (precedent: `kb_retire_status`). A database that is already converged is only read, never changed.
- **Sweep (`services/runtime/feedback/retention.py`, new):** candidates are platform-wide `active` attachments where `created_at < now-90d`, OR the report is `closed` now and its latest `status_changed→closed` event is older than `now-30d`. The join also matches `tenant_id`. `reason` is `age` or `closed`; age wins when both apply.
  - Order for each row: `attachments.scoped_key` (new public helper; `_scoped` now wraps it) → `delete_object` → `UPDATE … status='expired' WHERE attachment_id AND tenant_id AND status='active'` → audit `feedback.attachment_expired` in the row's tenant, actor `system`, payload ids + reason only → `agentos_feedback_attachments_expired_total{reason}`.
  - An out-of-scope key or an S3 `ClientError`/`BotoCoreError` leaves the row in place and moves `agentos_feedback_attachments_expire_skipped_total{reason=out_of_scope|delete_failed}`. A failed delete is retried the next day.
  - Pages are keyset over `(created_at, attachment_id)` with `BATCH=500`, so skipped rows cannot block the rest. At most `MAX_PER_RUN=5000` rows per run; the result's `more` flag says whether rows were left for the next run.
- **Config** (`config_run_limits.py`): `get_feedback_attachment_retention_days()` (90) and `get_feedback_closed_retention_days()` (30) use `_at_least_one`: clamped to at least 1, and junk falls back to the default. They are not re-exported from `config_tunables`, which is near its size budget.
- **EN copy:** `feedback.detail.expired-attachments` is "Attachments past their storage period and deleted: {n}.". formatjs rejects an EN plural when VI uses a plain `{n}` argument.

## Files changed
- **BE:** `services/api/config_run_limits.py`, `services/api/routes_feedback.py` (settings limits), `services/runtime/feedback/{__init__.py (ATTACHMENT_STATUSES), attachments.py (scoped_key), store.py (detail.expired_attachments), retention.py (new)}`, `services/runtime/migrations/{_status_vocab.py, platform_feedback.py}`, `services/runtime/artifact_retention.py`, `services/runtime/triggers/daily_jobs.py` (docstring only).
- **Contract:** `contracts/openapi/agentos-core.yaml`, regenerated `contracts/generated/{ts/openapi.ts, python/openapi_models.py}`.
- **Tests:** `services/tests/test_feedback_retention.py` (new), `test_platform_feedback_migration.py` (+6), `test_feedback_api.py` (settings + detail key sets).
- **FE:** `components/feedback/{FeedbackPanel.tsx, FeedbackDetailModal.tsx}`, `lib/{feedbackTypes.ts, auditEventCatalog.ts, feedbackApi.test.ts}`, test fixtures (`FeedbackPanel.test.tsx`, `FeedbackButton.test.tsx`, `feedbackFiles.test.ts`, `pages/MyFeedback.test.tsx`), `i18n/en/{feedback,admin}.json`, `i18n/vi.json` (from `npm run i18n:extract`: 3 ids).
- **Docs:** `docs/guide/user-guide.html`, `docs/guide/agentops-user-guide.html` (one retention paragraph each).
- **Not touched:** agent B's files.

## Contract shape
- `FeedbackDetail.expired_attachments`: integer ≥0, **required**.
- `FeedbackSettings.limits.attachment_retention_days` and `closed_retention_days`: integer ≥1, **required**.

## Verification (run here)
- ruff on the 13 changed py files: `All checks passed!`
- `PYTHONPATH=. .venv/bin/python -m pytest --noconftest -o addopts='' -q` on the retention, migration, feedback_api, feedback_store, gov2, s2b and dwf_daily_jobs tests: **104 passed, 132 errors, 0 failed**.
  - Errors are all environment: 124 `fixture 'pg_store'/'pg_conn' not found`, 6 TestClient teardown, 2 `AGENTOS_DB_URL must be set`.
  - The retention and migration tests that need PostgreSQL have **NOT run**. There is no PG path locally (P3.2), so they must run via `bash scripts/test-eks.sh` on the EKS Job. This includes the converge-on-an-old-DB test and every R-16 acceptance case: 91 d, closed 31/29 d, reopened, latest close, out-of-scope, run twice, daily job once a day, and the detail count.
- `npm run check:fe`: exit 0 (lint, tokens, i18n, tsc, tsc e2e).
- vitest (feedback, MyFeedback, feedbackApi, auditEventCatalog): 176 passed, 1 failed. The failure is the known #1794 missing labels: `approval.auto_rule.{disabled,enabled,needs_attention}`, `http.client.connect`, `pack.catalog.reseed`. No `feedback.*` label is missing.
- `make contracts-check` (temporary index): `[contracts/check] OK`.
- `bash scripts/lint-guardrails.sh | tail -1`: `FAILED: 1 error(s), 333 warning(s)`. The one error is agent B's file (`test_feedback_redaction_paths.py:111`, legacy-name `agent`). `--staged` over my files only gives `PASSED WITH WARNINGS` (2 bare-except lines in `store.py` that already existed and re-raise).
- `scripts/secret-scan.sh` (staged, my 30 files): `BLOCK=0 WARN=0 INFO=0 CLEAN`. copy-jargon: OK.
- Sizes: `FeedbackPanel.tsx` 195 and `FeedbackDetailModal.tsx` 84 (≤300) · `auditEventCatalog.ts` 498 (≤500) · `retention.py` 152 · `platform_feedback.py` 156 · `store.py` 454 · `routes_feedback.py` 250 (≤400) · `migrations/__init__.py` 500 (unchanged) · `test_feedback_retention.py` 368 · `test_feedback_api.py` 502 (≤800).

## Open for the orchestrator
- Run the PG lane on EKS for `test_feedback_retention.py`, `test_platform_feedback_migration.py`, `test_feedback_api.py`, `test_gov2_retention.py` and `test_s2b_ocr_retention.py`.
- Spec §Tasks T-14/T-15: set the status after the PG lane passes.
