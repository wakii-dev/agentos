# 2666 — stage 1b done (migrations.apply: short lock_timeout + whole-sweep retry)

Issue #2666 (P1), part B. Not committed (rule).

## Files
- `services/runtime/migrations/_lock_retry.py` (new, 134 LOC) — `apply_with_lock_retry(conn, apply_all, *, budget_seconds)`, `LOCK_TIMEOUT_SECONDS = 3`.
- `services/runtime/migrations/__init__.py` (498 → 497 LOC) — `apply` now calls `apply_with_lock_retry(conn, lambda: _apply_all(conn), budget_seconds=lock_wait_seconds)` in place of `SET lock_timeout='60s'` + `_apply_all`. Advisory lock, `release_session_lock`, `assert_required_schema`, `_apply_guard` untouched.
- `services/tests/test_migration_lock_retry.py` (new, 243 LOC).
- `services/tests/test_migration_lock_release.py` (round 2: expectation updated to the new contract, +1 failure-path test; 206 LOC).

## Error class (verified)
`psycopg.errors.LockNotAvailable`, SQLSTATE `55P03`, MRO `OperationalError → DatabaseError → Error`. Checked by running psycopg 3.3.9 (`uvx --with "psycopg[binary]"`): `LockNotAvailable.sqlstate == '55P03'`, `errors.lookup('55P03') is LockNotAvailable`. The repo already expects this class on a real lock timeout: `services/tests/test_migration_ddl_guards.py:126`, `test_session_remediations_migration_pg.py:517`. Only this class is retried; `DeadlockDetected`, `QueryCanceled` and everything else propagate at once (unit test).

## Choices
- `lock_timeout` 3s: precedent `ai/kb_answer_store.py:121`. A DDL never holds the queue longer than 3s, so the INSERTs behind it drain between attempts.
- Retry = `conn.rollback()` + WARNING (attempt, lock_timeout, step if known) + backoff + whole `_apply_all` again (idempotent; the session advisory lock stays held). Backoff = exponential with equal jitter: attempt n waits `c/2 + rand*c/2`, `c = min(8s, 0.5s * 2^(n-1))`, so replicas do not retry in lockstep.
- Budget = the existing `lock_wait_seconds` (default 120s), measured from when the advisory lock is acquired. One operator knob for "how long may a migration be blocked", no new env/flag. Stop when the remaining budget cannot fit the next backoff; worst case ≈ budget + one lock_timeout.
- On exhaustion: `RuntimeError` chained `from` the last `LockNotAvailable`, with attempts, elapsed, "table X / in module.func:line" when known (server `diag.table_name` or deepest `services.runtime.migrations*` frame), and a ready `pg_stat_activity` + `pg_blocking_pids` query and `pg_terminate_backend` hint. Raised inside `apply`'s try, so the advisory lock is freed.
- Added beyond the brief, for correctness: `lock_timeout` is session state and `db_pool._reset_role` does not reset it. The old 60s leaked to the next pool borrower, and a leaked 3s would turn ordinary row-lock waits >3s into errors. `_restore_lock_timeout` runs `RESET lock_timeout` in `finally` (success: inside the open txn, committed by the lock release; failure: rollback, RESET, commit; never raises).

## Tests (`services/tests/test_migration_lock_retry.py`)
Unit (no PG): `test_non_lock_error_is_not_retried_and_propagates_unchanged`, `test_lock_error_reruns_the_whole_sweep_after_rollback_and_warns`, `test_budget_exhaustion_raises_a_clear_error_naming_the_blocker_query`, `test_apply_routes_through_the_retry_and_keeps_the_lock_contract`.
Real PG (`pg_store` clone; blocker = session with `LOCK TABLE workers IN ACCESS SHARE MODE`; sweep stubbed to the incident's exact statement `ALTER TABLE workers ALTER COLUMN tenant_id DROP DEFAULT`, `LOCK_TIMEOUT_SECONDS` patched to 1):
- `test_apply_retries_a_blocked_sweep_and_succeeds_once_the_blocker_ends` (test 1: ≥1 retry WARNING, apply succeeds, advisory lock free)
- `test_apply_raises_within_the_budget_when_the_lock_is_never_released` (test 2: RuntimeError + `pg_blocking_pids`, cause LockNotAvailable, elapsed < budget+1+3, advisory lock free)
- `test_a_blocked_ddl_does_not_park_other_sessions_longer_than_lock_timeout` (test 4: third session's SELECT waits < 1+1.5s while the ALTER is queued)
Red without the fix: removing the retry makes tests 1/2/4 fail with a raw `LockNotAvailable`/the old 60s wait, and the unit retry tests fail.

## Gate results
- `uvx ruff check` on the 3 files: All checks passed.
- `python3 -m py_compile`: ok.
- `git add … && bash scripts/lint-guardrails.sh --staged; git reset -q`: ALL CLEAN (no BLOCK).
- `wc -l`: `__init__.py` 497 (budget 500), `_lock_retry.py` 134, test 243 (budget 800).
- Ran locally without PG (`uvx … pytest --noconftest`): the 4 unit tests above pass.

## NOT verified / for the orchestrator
1. The 3 real-PG tests were NOT run (no local PG, G13). Run on EKS: `bash scripts/test-eks.sh services/tests/test_migration_lock_retry.py services/tests/test_migration_lock_release.py services/tests/test_migration_advisory_lock.py -o addopts=''`. They depend on timing (blocker release at ~1.8s, lock_timeout 1s) and on `workers.tenant_id` existing (it does: `tenant_id_not_blank.TABLES`).
2. **Round 2 (done):** `services/tests/test_migration_lock_release.py` updated to the new contract, no assert loosened. The test is renamed `test_successful_apply_runs_the_expected_sql_sequence_without_rollback` ("old sequence" was no longer true). It still pins the full event list: `SELECT pg_try_advisory_lock, commit, SET lock_timeout = '<LOCK_TIMEOUT_SECONDS>s', commit, RESET lock_timeout, SELECT pg_advisory_unlock, commit`. The `3s` string is built from `_lock_retry.LOCK_TIMEOUT_SECONDS` (imported, no literal). Added `test_failed_apply_still_resets_lock_timeout_before_releasing_the_lock` (failure path: SET < RESET < unlock). Grep of `services/tests` for `60s`/`lock_timeout`: no other test asserts the apply command string. `test_migration_advisory_lock.py` and `test_migration_ddl_guards.py` never assert the SET string (the latter sets its own 200ms on a separate connection). `test_kb_policy_schema.py:217` sets its own 2s on a separate connection and is unaffected. So no other file changed.
3. The real `_apply_all` was never run under contention (stubbed to the incident DDL); which real statement is blocked first in prod is only named best-effort in the error.
4. Interaction with `migrate.py`'s two passes and with `ensure_schema` was not exercised; both go through the same `apply`, and nothing in them changed.

## Round 2 gate
- `uvx ruff check services/tests/test_migration_lock_release.py`: All checks passed. `py_compile` of it and `test_migration_lock_retry.py`: ok.
- Ran locally without PG (`uvx --with "psycopg[binary]" --with pytest pytest --noconftest -o addopts=''`): `test_migration_lock_release.py` 11 passed (all fake-connection, no PG); `test_migration_lock_retry.py` 4 unit tests passed (3 real-PG tests deselected).
- Needs PG, NOT run locally: the 3 real-PG tests in `test_migration_lock_retry.py`, plus `test_migration_advisory_lock.py` (skips without `AGENTOPS_TEST_PG_URL`) and `test_migration_ddl_guards.py` (PG).

## Round 3 (independent review: P1 + P2 + P3)

**P1 — phase4b/4c lost the old session `lock_timeout`.** `migrate.main` ran `apply → phase4b.apply_up → phase4c.apply_up → apply` on one connection; the lifespan (`services/api/_app_bootstrap.py` → `ensure_phase4b/4c`) also runs them. After round 1/2 `RESET` made their DDL wait forever. **P2 — RESET lived in the open transaction:** a failed `assert_required_schema` → `release_session_lock(failed=True)` rolled the RESET back while the committed `SET 3s` stayed → pool borrower got a 3s `lock_timeout`.

Fix (one source, shared layer; `_app_bootstrap.py` NOT touched):
- `_lock_retry.apply_with_lock_retry` → renamed **`run_with_lock_retry(conn, fn, *, budget_seconds=DEFAULT_BUDGET_SECONDS=120)`**, the single wrapper. `finally` → `_restore_lock_timeout`: rollback if the run failed, `RESET lock_timeout` **+ its own `commit()` on success AND failure** (success: the same commit also makes `fn`'s pending writes durable, so the canary now runs after the sweep is committed; DDL is idempotent, no behavior depends on rolling it back).
- `migrations.apply` → `run_with_lock_retry` (rename only).
- `migrations_phase4b._apply_postgres` / `migrations_phase4c._apply_postgres` now run their SQL through `run_with_lock_retry`. Grep of callers (non-test): `apply_up` (migrate.py ×2, `ai/eval/kb_golden_synth.py`, CLI `main`), `ensure_phase4b/4c` (lifespan `bootstrap_store`, CLI) all funnel into `_apply_postgres` ⇒ every path is bounded without editing `_app_bootstrap.py` or `migrate.py` (migrate.py unchanged). Budget 120s = apply's default `lock_wait_seconds`; no new env/flag.
- P3 `migrations/knowledge_layer.py`: `except LockNotAvailable: rollback; raise` before the broad `except Exception` (pgvector-unavailable warning + skip unchanged for every other error).

Not covered (out of FILES, flagged): `migrations_run.apply_up` (`migrations_run.py`, CLI + tests; runs `agentos_core` + phase4 SQL, never had a lock_timeout of its own) and ad-hoc callers of `_conn()` elsewhere.

Tests (`test_migration_lock_release.py`, `test_migration_lock_retry.py`; `FakePgConn` now models transactional SET/RESET):
1. `test_schema_assert_failure_cannot_roll_back_the_lock_timeout_reset`, `test_sweep_failure_rolls_back_then_resets_and_commits_lock_timeout` — RESET committed, `setting_committed is None` even when the canary raises.
2. `test_migrate_main_runs_phase4b_and_4c_under_the_short_lock_timeout` (migrate.main with the fake conn; records the live setting while phase4b/4c SQL executes; ends RESET); `test_phase4_ensure_paths_use_the_same_wrapper_and_retry` (ensure_phase4b/4c: short timeout, retried on LockNotAvailable, ends RESET).
3. `test_knowledge_layer_lets_a_lock_timeout_reach_the_retry_but_keeps_other_behaviour`.
Updated: `test_successful_apply_runs_the_expected_sql_sequence_without_rollback` (sequence now `…SET, commit, RESET, commit, unlock, commit`).
Red when the fix is removed (mutation run locally): phase4b back to a bare execute ⇒ the migrate.main + ensure tests fail; RESET without its own commit ⇒ 3 tests fail (incl. the sequence + canary test). knowledge_layer test is red without the `except LockNotAvailable` branch (swallowed ⇒ no raise).

Gate: `uvx ruff check` (7 files) All checks passed · `py_compile` ok · `git add … && lint-guardrails --staged` ALL CLEAN, `git reset -q` · `pytest --noconftest` (psycopg via uvx): **20 passed, 3 errors** = the 3 real-PG tests (need `pg_store`; not run, no local PG per G13; run on EKS as in item 1 above) · `wc -l`: `_lock_retry.py` 145, `__init__.py` 497, `migrations_phase4b.py` 135, `migrations_phase4c.py` 132, `knowledge_layer.py` 236, `test_migration_lock_retry.py` 334, `test_migration_lock_release.py` 288.
NOT verified: real PG for phase4b/4c under contention; the PG-backed `test_phase4b_tasks.py` / `test_phase4c_policy.py` / `test_migration_registry_split.py` (run on EKS).
