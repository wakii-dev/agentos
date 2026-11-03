# Feedback attachment retention + system-id shielding in feedback paths (platform-feedback 1b, #1819) — review pass 1

> Senior review (G8) · 2026-11-04 · worktree `tmp/wt-1819`, branch `feat/1819-platform-feedback-retention`, base `origin/ci` · diff = `git diff` + untracked (`.venv`, `node_modules` symlinks excluded) · spec `docs/specs/platform-feedback.html` R-16, R-17, AD-30, AD-31, T-14…T-17.

The change adds a daily retention sweep for feedback attachments (R-16). An `active` attachment is expired when it is older than 90 days, or when its report is `closed` and its latest `status_changed → closed` event is more than 30 days old. Expiring deletes the object, flips the row to a new `expired` status, then writes an audit row and bumps a metric. The sweep is appended to `artifact_retention.expire_all`, which is the body of the once-per-day `job:workflow-ocr-expiry`. A `converge_checks` migration step widens the attachment-status CHECK on DBs that already exist. For R-17, `url`/`route` path segments shaped like system ids are swapped for private-use placeholders around redaction, in both `redaction.py` and `redact.ts`.

Watch for: the feedback sweep runs last in `expire_all`, so an OCR or artifact sweep failure skips R-16 for the day, and a feedback failure discards the job's recorded result (confirmed). `converge_checks` rewrites a CHECK on any set difference, narrowing as well as widening. A future vocabulary removal would therefore become a boot-time ADD CONSTRAINT failure on every pod (confirmed). Orphan objects under `tenants/<t>/feedback/` are never swept (confirmed).

**Verdict**: APPROVED — 0 P0, 0 P1; 3 P2 + 5 P3 to patch this cycle or ledger (G8 loop).

## High-level view

The sweep is DB-row driven, not prefix-listing. It walks `active` rows with a keyset over `(created_at, attachment_id)`, up to 5,000 rows per run. Every key is re-checked through `attachments.scoped_key`, the same check the readers use, before anything is deleted. The candidate SQL handles the spec cases correctly. The single status writer (`store.py:340`) always records the `status_changed` event in the same transaction, so the closed-since anchor exists. Delete-before-update fails safe: the worst case is an `active` row whose object is gone, and the next day's run retries it. The sweep's bucket matches the write path, because objects only exist when `AGENTOS_S3_BUCKET` is set.

Hooking into `expire_all` follows AD-30 and keeps `claim_day`: one claim per day, no retry on failure. The cost is coupling. R-16 only runs if the two S3-listing sweeps before it succeed. If it fails itself, the job loses the recorded result of the OCR and artifact deletes that already happened.

The migration probe is lock-free and runs under the advisory-locked runner. Parsing `pg_get_constraintdef` with a quoted-literal regex is sound for this vocabulary. The flaw is the rule: it converges on exact set equality, while the repo precedent (`kb_sod_self_edit.schema_complete`) only widens.

R-17 shielding is leak-safe. Only whole path segments of hex with at least one `a-f` letter are kept. Input that already contains a private-use character is redacted unshielded, so a placeholder cannot be forged. Host, query and fragment are still redacted. A 15-case corpus gave identical Python and TS `SAFE_ID` results, but no test pins the two lists together.

Field-by-field, the contract (`expired_attachments`, `limits.*_retention_days`) matches the store, route, generated models and FE types, and `contracts-gen` is a fixed point. The spec §Tasks rows were not updated.

<details>
<summary>Issues (8)</summary>

1. **[P2] R-16 coupled to the OCR/artifact sweeps** (confirmed, `artifact_retention.py:310-313`). An OCR or artifact exception skips feedback expiry for the day. A feedback exception leaves `job_days.result` NULL for deletes that already happened. Retry cannot recover either case, because the day is already claimed. Run the three sweeps independently, collect the errors, and re-raise one aggregate error at the end. Add a test with one sweep failing.
2. **[P2] `converge_checks` narrows as well as widens** (confirmed, `migrations/platform_feedback.py:123`). `set(live) != set(wanted)` also fires on a superset. An image whose vocabulary drops a value that rows still hold would DROP the wide CHECK, then fail ADD CONSTRAINT validation inside `apply`, on every pod boot (CrashLoop). Converge only when `wanted ⊄ live`, as `kb_sod_self_edit` does. Leave narrowing to an explicit data migration and add a superset-catalog test.
3. **[P2] Orphan feedback objects never expire** (confirmed, `attachments.py:138`; `retention.py` is row-driven). Objects left behind by a failed DB write (`record_orphans`) have no row, and no sweep covers `tenants/<t>/feedback/`. These are exactly the screenshots and recordings R-16 is meant to bound. Add a `LastModified` sweep of `feedback/` keys with no row, or ledger it (G10) with the orphan metric as the trigger.
4. **[P3] No Python ⇄ TS parity test for `SAFE_ID_PREFIXES`/`SAFE_ID`** (confirmed, `redaction.py:91`, `redact.ts:48`). Parity holds today (checked by hand), but nothing catches a prefix added on one side only. Add a pytest that parses the TS array, or a shared JSON fixture of accepted and rejected segments run by both suites.
5. **[P3] Spec §Tasks T-14…T-16 still ⬜, no Reviewer Log entry for 1b** (confirmed). G1.10 requires the sync in the same commit. Mark them ✅ code + unit test (PG lane pending, as for T-1…T-13), append `Pass 8` to the Reviewer Log, and sync GitLab #1819.
6. **[P3] `tally["more"]` is true on an exact fit** (confirmed, `retention.py:145`). With exactly `max_rows` due rows, the result says "more left" when nothing is. Peek one row past the limit, or derive the flag from the last page.
7. **[P3] Candidate query has no supporting index** (likely). It filters `status='active'`, orders by `(created_at, attachment_id)` and runs a correlated `max()` over events. Each page therefore does a sequential scan and sort of `platform_feedback_attachments`. Add `(status, created_at, attachment_id)` with `CREATE INDEX IF NOT EXISTS`, or ledger it.
8. **[P3] Client keeps ids in console-error filenames, server re-masks them** (likely, `diagnostics.ts:104`). The client runs `redactUrl` on `ev.filename` and folds the result into `console[].message`. The server redacts `message` as free text without shielding, so a UUID whose last group is all digits still ends up as `…-«CCCD_n»`. This is outside R-17's url/route scope. Accept it and record it in AD-31.

</details>

<details>
<summary>Details</summary>

### Where the feedback sweep sits in the daily OCR job

```
run_ocr_expiry_for_day ── claim_day(job:workflow-ocr-expiry, day)  (committed first)
        └─ expire_all
             ├─ expire_page_images   (S3 list per tenant)      ─┐ any raise ⇒ later
             ├─ expire_artifacts     (S3 list per tenant/run)  ─┤ sweeps never run
             └─ feedback.expire_attachments  (DB rows, NEW)    ─┘
        └─ UPDATE job_days SET result   (skipped when anything above raised)
```

Per row, `ClientError`/`BotoCoreError` is absorbed (`delete_failed`). DB errors propagate: from `candidates`, from the UPDATE, and from `store.audit`. That matches the module's "errors propagate, day claimed, failure visible" contract, but two consequences are new. First, R-16 is a privacy promise the panel states to users, and it now depends on two sweeps that list whole tenant trees in S3. Those sweeps are more failure-prone than a bounded DB query. Second, a feedback failure leaves `job_days.result` NULL on a day when OCR and artifact objects really were deleted. A Temporal retry gets `already_ran`, so neither case recovers until the next day. The same applies to an audit failure after the UPDATE commits: the row stays `expired` without an audit record, and the run aborts.

### Candidate SQL

```sql
WHERE a.status = 'active' AND (a.created_at, a.attachment_id) > (:after_at, :after_id)
  AND (a.created_at < :age_cutoff
       OR (f.status = 'closed' AND (SELECT max(e.created_at) FROM platform_feedback_events e
            WHERE e.feedback_id = f.feedback_id AND e.kind = 'status_changed'
              AND e.to_status = 'closed') < :closed_cutoff))
```

`max()` makes the latest close count. A reopened report fails `f.status = 'closed'`. A `closed` report without a close event would fall back to the age rule (NULL comparison), but the single writer rules that case out. If a "remove attachment" writer lands later (no code writes `removed` today), the sweep's guard, `status='active'` on the UPDATE, would run only after the delete. An object a person removed in between would then be deleted without an audit record. The delete needs a pre-check at that point.

### `converge_checks` on existing databases

The probe covers only the three feedback tables' `_status_vocab` columns. DROP and ADD commit together under the advisory lock and the 60 s `lock_timeout`. ADD validates under ACCESS EXCLUSIVE, which is trivial at this size. The PG test and the fake-catalog tests show that a second apply is catalog-identical.

The hazard is the superset case. Once `expired` rows exist, any later image that carries `converge_checks` but not `expired` fails migration on every boot. The immediate rollback target, `origin/ci`, has no `converge_checks`, so it is safe. The risk applies to the next vocabulary change and to blue/green between branches. The probe also skips the `contype = 'c'` and namespace filters that `kb_lifecycle_v2._condef` applies. It is unambiguous today only because the constraint names are explicit.

### R-17 placeholder shielding

The prefix list matches the ids the code actually mints: `run_`/`appr_`/`fb*_`/`wfv_` with 16 hex, `wf_`/`sess_`/`skl_`/`rec_`/`conv_` with 12 hex, and `wk_` with 14 hex. It covers the Portal routes `/runs/:id`, `/workflows/:id`, `/feedback/:feedbackId`, `/kb-chat/:conversationId`, `/recording-studio/...`, `/teams/:sessionId`. A random 16-hex id that is all digits (p ≈ 5·10⁻⁴) is still masked, which is the safe direction. A digit run inside an id that also has letters (`conv_0912345678ab`) is kept on purpose. The corpus parity run covered upper- and lower-case UUIDs, an all-digit UUID, prefixed ids with and without letters, an id that is too short, an unknown prefix, and a hyphenated id. Two harmless asymmetries remain. Python's `_unshield_ids` raises IndexError (fail-loud) on an unexpected placeholder where TS maps it to `""`, and the forging guard makes both unreachable. The console-filename gap is issue 8.

### Test coverage

PG-only (not run here): age; closed 31 vs 29 days; reopen; latest close; out-of-scope key; S3 failure with next-day retry; audit tenant and metric; idempotent rerun; keyset not starved; `max_rows`; detail count; daily job claimed once. Pure: delete-before-update order, rowcount 0 skips the audit, key-scope cases, config bounds, the converge fake catalog, 19 path-redaction cases, and the vitest R-17 cases.

Not tested: a failure in any `expire_all` sweep and its effect on the others or on `job_days.result`; a superset catalog in `converge_checks`; cross-language prefix parity; orphan objects under `feedback/`.

Run here: vitest (feedback, MyFeedback, feedbackApi), 10 files, 170 passed. `npm run check:fe` OK (i18n 6217/6217, tsc). ruff on the changed and new Python files: clean. `lint-guardrails.sh` passed with warnings. `make contracts-gen` is a fixed point (`contracts-check` only reports the uncommitted diff). `pytest --noconftest`: 30 passed, 28 errors, all from the missing PG fixture. The PG lane and E2E did not run (known, accepted).

</details>

<details>
<summary>File map</summary>

- `services/runtime/feedback/retention.py` (new): R-16 sweep (candidates SQL, delete → update → audit/metric, keyset, bound).
- `services/runtime/artifact_retention.py`: `expire_all` calls the feedback sweep last.
- `services/runtime/triggers/daily_jobs.py`: docstring only.
- `services/runtime/feedback/attachments.py`: `scoped_key` extracted for readers and the sweep.
- `services/runtime/feedback/__init__.py`, `migrations/_status_vocab.py`: `expired` attachment status.
- `services/runtime/migrations/platform_feedback.py`: `converge_checks` and its call in `apply_postgres`.
- `services/runtime/feedback/store.py`: `detail` returns `expired_attachments`.
- `services/runtime/feedback/redaction.py`: `SAFE_ID`, `_shield_ids`/`_unshield_ids` for `url`/`route`.
- `services/api/config_run_limits.py`, `services/api/routes_feedback.py`: two retention-day getters, published in settings limits.
- `contracts/openapi/agentos-core.yaml` and generated py/ts: `expired_attachments`, two limits.
- `services/ui-v2/src/components/feedback/redact.ts`: client mirror of the id shielding.
- `FeedbackPanel.tsx`, `FeedbackDetailModal.tsx`, `lib/feedbackTypes.ts`: retention line, expired count, types.
- `i18n/{vi,en/*}.json`, `lib/auditEventCatalog.ts`: copy and the audit label.
- `docs/guide/user-guide.html`, `docs/guide/agentops-user-guide.html`: retention paragraph (VI/EN).
- `docs/specs/platform-feedback.html`: R-16/R-17, AD-30/31, T-14…T-17, OQ answers, Pass 7.
- Tests: `test_feedback_retention.py` (new), `test_feedback_redaction_paths.py` (new), `test_platform_feedback_migration.py`, `test_feedback_api.py`, FE tests.

Full diff: `git -C tmp/wt-1819 diff` plus the untracked files in `git status --short`.

</details>
