# Feedback attachment retention + system-id shielding (platform-feedback 1b, #1819) — review pass 2

> Senior review (G8) · 2026-11-04 · worktree `tmp/wt-1819`, branch `feat/1819-platform-feedback-retention`, base `origin/ci` · diff = `git diff` + untracked (`.venv`, `node_modules` symlinks excluded) · inputs: `platform-feedback-1b-review-pass-1.md`, `platform-feedback-1b-fix-pass-1.md`.

All 8 pass-1 findings are fixed, and each fix has a test. `expire_all` now runs the OCR, artifact and feedback sweeps independently. `run_ocr_expiry_for_day` records every sweep's outcome in `job_days.result`, then re-raises one `RetentionSweepError`. `claim_day` still runs first and is never released, and the Temporal activity keeps `maximum_attempts=1`, so a failed day stays failed and visible. `converge_checks` now only widens. A new `expire_orphans` deletes objects under `tenants/<t>/feedback/` that have no row once they are 24 h old. The keyset index, the peek-based `more` flag, the shared Python/TS `SAFE_ID` fixture and the spec sync are all in.

Watch for: `expire_orphans` decides to delete from a negative DB lookup ("no row has this key") after only 24 h (confirmed). That fails open whenever the lookup is wrong for a reason other than a real orphan, for example a bucket shared by two environments, or RLS made FORCE later. `artifact_retention` itself rejects this rule: it keeps objects of unknown runs ("never guess"). Smaller points: an orphan-listing failure throws away the row sweep's tally (confirmed), and converge can still narrow when the live CHECK both lacks a value and has an extra one (confirmed).

**Verdict**: APPROVED — 0 P0, 0 P1; 1 P2 + 2 P3 to patch this cycle or ledger (G8 loop).

## High-level view

On success, the OCR job's result only gains a `sweeps` key, and the existing GOV2/S2b assertions (`deleted`, `artifacts`, `skipped`) still match. Two things change on failure. An OCR exception now surfaces as `RetentionSweepError` instead of its original type, which no caller catches. The artifact sweep also runs after an OCR failure instead of being skipped.

The orphan sweep's scoping is sound. It lists only `tenant_key_prefix(t, "feedback")` for validator-clean tenant names, and keeps any key that has a row in any status, `removed` included. It deletes at most 1000 objects per run. `object_key` is byte-identical to the S3 key. Upload precedes the INSERT by only a request's length in both `create` and `add_reply`, so the in-flight race is covered. The weak point is the rule itself: a missing row counts as proof of an orphan, and a wrong answer irreversibly deletes a user's live screenshot.

Widen-only converge removes pass 1's superset CrashLoop. It still narrows when the live CHECK both lacks a wanted value and holds an extra one.

<details>
<summary>Issues (3)</summary>

1. **[P2] Orphan sweep deletes on a negative lookup after 24 h** (confirmed, `feedback/retention.py` `ORPHAN_GRACE`, `expire_orphans`). The orphan test is "no row anywhere in this DB has this key". So a DB that cannot see the row (a second environment on the same bucket, RLS FORCE in the future, a lookup against the wrong DB) wipes live attachments a day after upload. Set the orphan cutoff to the attachment retention bound (`get_feedback_attachment_retention_days()`, 90 d) instead of 24 h. A false negative can then only delete what R-16's age rule would have deleted anyway, and real orphans are still bounded by R-16. Add a test that an object of 2 days with no row is kept.
2. **[P3] Orphan-sweep failure discards the feedback row tally** (confirmed, `retention.py` `expire_attachments` → `expire_orphans`). A `list_objects_v2` or `_known_keys` exception propagates after rows were already expired. `job_days.result.feedback` then holds only the error, not the expired counts (the per-row audits still exist). Run `expire_orphans` as a fourth sweep in `expire_all`, or wrap it and record the error under `feedback.orphans`.
3. **[P3] Converge narrows in the mixed case** (confirmed, `migrations/platform_feedback.py::converge_checks`). If the live CHECK lacks a wanted value and also holds an extra one (two branches each adding a value, then a blue/green flip), it is rewritten to exactly `wanted`. That drops the extra value, and ADD fails validation on rows that hold it. Rewrite to `live ∪ wanted`, or keep the current rule and add a superset+missing test that pins the behaviour.

</details>

<details>
<summary>Details</summary>

### Pass-1 fixes, verified

Each fix was checked against the code and its test. Fix 1 has parametrized one-failing-sweep tests for all three sweeps, an all-ok shape test, and a test that the job records the result and re-raises. Fix 2 has a superset test (no ALTER, no commit) and a check that the probe SQL carries the new filters. Fix 3 covers old, young, known and other-area objects, the per-run bound, a failed delete, and the call from the feedback step. For fix 4, both suites assert the prefixes and the keep/mask cases. Fix 6 tests an exact fit, one over, and a batch multiple, and the fake store now orders rows like the SQL. Fix 7 has a pure check that the index is declared and a PG check that it exists. Fixes 5 and 8 are spec changes, and both are present.

`claim_day` semantics hold. The claim commits before any sweep runs, a second firing returns `already_ran`, and `WorkflowOcrExpiryWorkflow` runs the activity with `maximum_attempts=1`. A re-raised aggregate error therefore fails that day's workflow without being retried into a silent `already_ran` success. If the `job_days` UPDATE itself fails, the DB error replaces the sweep error, the same as before the change.

### Why the orphan rule fails open

```
row sweep (R-16):  DB row says "due"          ──► delete      lookup wrong ⇒ nothing deleted (fail-safe)
orphan sweep:      DB says "no row for key"   ──► delete      lookup wrong ⇒ live objects deleted (fail-open)
artifact sweep:    DB says "unknown run"      ──► KEEP + count  (module's own "never guess" rule)
```

`_known_keys` runs `SELECT object_key … WHERE object_key = ANY(%s)` without a tenant filter. Today this works because RLS on these tables is ENABLE without FORCE (TD-0437) and the app connection bypasses it. If FORCE is ever turned on, the candidate query returns nothing and is harmless, while `_known_keys` returns nothing and every feedback object older than 24 h gets deleted. The same happens when two deployments point at one bucket. The chart defaults (`agentos-api` and `agentos-worker` `values.yaml`, `values-on-prem.yaml`) all ship `AGENTOS_S3_BUCKET: "agentos-artifacts"`, so any two environments installed from defaults on the same object store would delete each other's attachments. Raising the cutoff to the R-16 age bound limits the worst case to "deleted at 90 d, as R-16 promises anyway". The real-orphan case still meets R-16, and no extra state is needed.

Listing is not bounded: every run walks the full `feedback/` tree of every tenant, with one `ANY()` query per 1000-key page. With a 90-day bound on the data this costs less than the existing OCR/artifact listings. It does add to the 30-minute `start_to_close_timeout` that all three sweeps now share.

### Test coverage

Run here: `pytest --noconftest` on `test_feedback_retention.py`, `test_platform_feedback_migration.py` and `test_feedback_redaction_paths.py`: 68 passed, 29 errors, all from missing PG fixtures. `npx vitest run src/components/feedback/redact.test.ts`: 53 passed. The full conftest needs `AGENTOPS_TEST_PG_URL`, so `test_gov2_retention.py` and `test_s2b_ocr_retention.py` (PG) did not run. Their fake S3 `_Store` supports the delimiter listing and delete that the new feedback/orphan steps use, so they should stay green on the PG lane, provided the migrated template contains the feedback tables.

Not tested: a days-old object with no visible row (the P2 scenario; today it is deleted); multi-page orphan listing (`_ListingS3` never truncates); an invalid tenant folder name under `tenants/`; an orphan-listing exception and its effect on the feedback tally; converge with a CHECK that is both missing a value and holding an extra one.

</details>

<details>
<summary>File map</summary>

- `services/runtime/artifact_retention.py`: `RetentionSweepError`; `expire_all` runs 3 isolated sweeps and adds `sweeps`.
- `services/runtime/triggers/daily_jobs.py`: records the partial result, then re-raises.
- `services/runtime/feedback/retention.py`: peek-based `more`; `expire_orphans` and `_known_keys`/`_orphan_pages`.
- `services/runtime/migrations/platform_feedback.py`: widen-only probe with `contype`/schema filters; retention index.
- `services/ui-v2/src/components/feedback/__fixtures__/safe-id-cases.json` (new): R-17 parity cases.
- `services/tests/test_feedback_retention.py`, `test_platform_feedback_migration.py`, `test_feedback_redaction_paths.py`, `redact.test.ts`: tests for the fixes.
- `docs/specs/platform-feedback.html`: AD-30/31 notes, T-14…T-17 status, Changelog, Pass 8.
- Unchanged since pass 1: contract, store `detail`, routes, FE components, i18n, guides (see the pass-1 file map).

Full diff: `git -C tmp/wt-1819 diff origin/ci` plus the untracked files in `git status --short`.

</details>
