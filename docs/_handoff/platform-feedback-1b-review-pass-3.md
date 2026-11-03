# Orphan-sweep cutoff, fourth sweep and union converge (platform-feedback 1b follow-up, #1819) — review pass 3

> Senior review (G8) · 2026-11-04 · worktree `tmp/wt-1819`, branch `fix/1819-feedback-orphan-cutoff`, base `origin/ci` (already contains MR !310) · diff = `git diff` (6 files) · input: `platform-feedback-1b-review-pass-2.md`.

This follow-up closes the three pass-2 findings. `expire_orphans` now deletes a row-less feedback object only once its `LastModified` is past the R-16 attachment bound (90 d, from `get_feedback_attachment_retention_days`), not 24 h. It runs as its own fourth sweep, `feedback_orphans`, in `expire_all`, so a listing failure no longer erases the row sweep's tally. `converge_checks` rewrites a drifted CHECK to `wanted ∪ live`, and only re-emits live values that match `[a-z0-9_]{1,64}`. Each fix has a test, and each of those tests goes red when its fix is reverted (mutation-checked here).

Watch for: no blocking issues. Two P3 doc nits were patched during this review: AD-30's body still said "24 giờ", and a `#:` doc-comment was attached to the wrong constant. One residual risk is accepted by design: when the row lookup is wrong, an orphan delete at 90 d also hits objects that R-16 itself would keep (see below).

**Verdict**: APPROVED

## High-level view

Pass 2 asked for the orphan cutoff to be tied to the R-16 age bound. It now is. The only change in behaviour is that a real orphan, meaning an upload whose INSERT failed, lives up to 90 d instead of 1 d. That still meets R-16's promise.

`expire_orphans` now resolves its own defaults (`client`, `bucket`, `now`, `attachment_days`) the same way `expire_attachments` does. `expire_all` passes it `now`, `client` and `bucket` by keyword, and the signature accepts exactly those. The daily-job result gains a top-level `feedback_orphans` key and a fourth `sweeps` entry, and `feedback.orphans` disappears. Only tests read `job_days.result`. No route, worker or ui-v2 code reads those keys, so nothing downstream breaks.

The converge DDL stays safe. Wanted values come from `_status_vocab` (code-controlled, the same as `in_list`). Live values are filtered before they are re-emitted. The rewritten CHECK is a superset of wanted, so the next probe sees no drift and the rewrite is idempotent. A live value outside the token pattern is dropped, which makes the ADD fail loudly against rows that hold it. It does not widen silently.

<details>
<summary>Issues (2, both patched in this pass)</summary>

1. **[P3] AD-30 body still says 24 h** (confirmed, `docs/specs/platform-feedback.html` AD-30, pass-1 addendum). The design cell said "`LastModified` cũ hơn 24 giờ", which contradicted the pass-2 note in the same row. Patched to the 90-day R-16 bound, with the pass-1 value kept as history.
2. **[P3] Misattached doc-comment** (confirmed, `feedback/retention.py`). Once `ORPHAN_GRACE` was removed, its `#:` rationale block documented `ORPHAN_MAX_PER_RUN` instead. Patched: the rationale is now a plain `#` comment, and `ORPHAN_MAX_PER_RUN` has its own `#:` line.

</details>

<details>
<summary>Details</summary>

### Residual risk of the age-bound cutoff (accepted)

The cutoff limits the damage from a wrong "no row" answer. It does not remove that damage. Two cases still differ from what R-16 would do on its own. First, a `removed` attachment keeps its object by design (AD-30: "removed = người dùng gỡ, còn object"). If its row is invisible (a shared bucket, RLS FORCE), the object is deleted at 90 d. Second, two environments that share a bucket with different `AGENTOS_FEEDBACK_ATTACHMENT_RETENTION_DAYS` values delete each other's objects at the smaller bound (likely). Both need a misconfiguration that is already abnormal. Pass 2 recommended exactly this cutoff, so this pass records the risk and does not raise a finding. The real fix for shared buckets is a per-environment bucket or key prefix, which is out of scope for #1819.

### Fourth sweep wiring

The order is `ocr → artifacts → feedback → feedback_orphans`. The orphan listing therefore runs after the row sweep's deletes, and a key whose row was just marked `expired` is still "known" (the lookup matches any status), so nothing is double-counted. The PG test `test_the_daily_job_runs_the_feedback_sweep_once_a_day` uses the real clock, so the orphan sweep runs inside it. Its 400-day object has a row, and the shared `FakeS3` already handled the orphan listing before this change, because pass 1 called the orphan sweep from inside the feedback step. On the PG lane that test should behave as before (likely, not run here). `attachment_days or _days()[0]` treats 0 as "use the default", the same as `expire_attachments`.

### Tests

Run here with `pytest --noconftest` on `test_feedback_retention.py` and `test_platform_feedback_migration.py`: 31 passed, 29 errors. All the errors come from missing PG fixtures (`AGENTOPS_TEST_PG_URL` is not available here). The same result holds after the patches. `ruff check` passes on all five Python files.

Mutation checks, each reverted afterwards:

- Cutoff set back to 24 h: `test_an_orphan_younger_than_the_retention_bound_is_kept` fails.
- Converge set back to `check_clause` (exactly `wanted`): `test_converge_keeps_an_extra_live_value_while_adding_a_missing_one` fails.
- Token filter removed: `test_a_non_identifier_live_value_is_never_re_emitted_into_ddl` fails.
- Fourth sweep removed from `expire_all`: 5 sweep tests fail.

The existing orphan tests were moved to 91-day ages, so they still exercise deletion rather than passing vacuously.

Not tested: the converge union against a real PG catalog (the `pg_get_constraintdef` format; covered only by the fake connection); `expire_orphans` resolving its own `client` and `bucket` defaults (every test injects both); the PG lane for `test_gov2_retention.py` and `test_s2b_ocr_retention.py` with the fourth sweep.

</details>

<details>
<summary>File map</summary>

- `services/runtime/feedback/retention.py`: `ORPHAN_GRACE` removed; `expire_orphans` uses the R-16 age cutoff, resolves its own defaults and no longer runs from `expire_attachments`.
- `services/runtime/artifact_retention.py`: `expire_all` runs `feedback_orphans` as a fourth independent sweep.
- `services/runtime/migrations/platform_feedback.py`: `_live_values`, `_widened_clause` (`wanted ∪ live`, token-filtered); converge uses them.
- `services/tests/test_feedback_retention.py`: 90-day ages, a test that a young orphan is kept, a test that the row sweep no longer runs the orphan sweep, 4-sweep isolation and shape.
- `services/tests/test_platform_feedback_migration.py`: union converge and DDL-injection filter tests.
- `docs/specs/platform-feedback.html`: Changelog, AD-30 note (and the 24 h → 90 d body fix from this pass), Reviewer Log Pass 9.

Full diff: `git -C tmp/wt-1819 diff origin/ci`.

</details>
