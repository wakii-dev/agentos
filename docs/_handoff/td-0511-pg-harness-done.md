# TD-0511 — PG test harness: mass `server closed the connection unexpectedly` under `-n 4`

> Status: **DONE**. Gate metric `server closed the connection unexpectedly`: **1964 → 0**.
> Scope: test harness only (+ one additive test seam in the migration guard). No product behaviour change.
> Not committed / not pushed / kind cluster untouched, per task constraints.

---

## 1. Symptom and how it was reproduced

`pytest services -n 4` against `agentos-test-pg` (127.0.0.1:5434, Docker Desktop macOS) reported
~1.7k `psycopg.OperationalError`, the PG server logged no crash, and stale clone databases piled up.

Reproduced on the full suite (baseline, before any change):

```
77 failed, 11023 passed, 69 skipped, 53 warnings, 1805 errors in 1506.50s (0:25:06)
OperationalError ......................... 3634
server closed the connection unexpectedly  1964
```

A 63-file / 929-test batch did **not** reproduce it (0 connection errors) — the failure is
scale/rate dependent, so every measurement below is from the full suite plus a fixed
929-test batch used as a controlled probe.

## 2. What the evidence ruled out

| Hypothesis | Evidence against |
|---|---|
| PG crash / OOM | `RestartCount=0`, `OOMKilled=false`, no `signal`/`PANIC`/recovery lines in 222k log lines |
| `max_connections` (100) exhausted | peak concurrent backends measured **11**; zero `too many clients already` |
| Mid-query connection drops | **1964 / 1964** failures are `connection failed: …` i.e. at *establishment*; `consuming input failed` = **0** |
| "Server logs are clean, so the server was fine" | `log_connections=off`, `log_min_messages=warning` — a refused connection is never logged. Absence of logs was not evidence of health |

The container log did show the real shape of the problem: **7111** `FATAL: database "…" does not exist`
(5524 `agentos_flip_gw<N>_<hex>` + 1365 `agentos_t_<hex>` — i.e. clients talking to *already-dropped
per-test clones*) and **99 592** `checkpoint starting: immediate force wait`.

## 3. Root causes (measured, not inferred)

### RC-1 — four fresh admin connections per test
`services/tests/conftest.py`, autouse fixture `_pg_flip_per_test_isolation` (pre-fix lines 592–655)
opened a **new** admin connection for each of: `_flip_ensure_template()` (uncached, plus a
cluster-wide `pg_advisory_lock(811311)` round-trip), `CREATE DATABASE … TEMPLATE`,
`pg_terminate_backend`, and `DROP DATABASE` — the last two in `_pg_terminate_and_drop`
(pre-fix conftest lines 624–645), which used **two** separate connections.

Measured on the fixed 929-test batch via `pg_stat_database.sessions` on the persistent `postgres` DB:
**4.01 admin connections per test** ⇒ ≈ 45 000 TCP handshakes per full run from the fixture alone.

### RC-2 — the schema-apply guard is defeated by per-test clone DSNs
`services/runtime/store.py:187-189` — `PgStore.__init__` calls `ensure_schema(self.dsn, self._conn)`,
guarded "once per process **per DSN**" (`services/runtime/migrations/_apply_guard.py`). The harness
hands every test a *fresh clone DSN*, and `services/conftest.py:23-41`
(`_reset_migration_apply_cache`) clears that cache around every test on top of it. `Store()` is built
in ~11 places per request path, so each test re-ran the full idempotent DDL sweep.
Measured: `test_admin_users.py` cost **214** connections before, **128** after pre-marking.

### RC-3 — no connection pooling, so every DB operation is a new TCP connection (dominant cause)
`services/tests/conftest.py` forced `AGENTOS_DB_POOL_ENABLED=false` (pre-fix line 151), while
production defaults it **on** (`services/api/config.py:637-647`, `config_fallback.py:125`).
Every `pooled_connection()` therefore fell through to `_direct_connection()` →
a brand-new `psycopg.connect()`.

Measured with `log_connections=on`: **~175 new connections/second**.

**Proof this is a RATE limit, not a count limit:** after fixing RC-1 + RC-2 the suite got **2.6×
faster (25:06 → 10:40) and the handshake failures went UP (538 → 3216)** — the same work compressed
into less time. Connection *establishment* (Docker Desktop's published-port path plus the
single-threaded postmaster accept loop) is the bottleneck; concurrent backend count never mattered.

### RC-4 — clone databases leaked
`_pg_terminate_and_drop` swallowed every exception. A background thread still holding the clone made
`DROP DATABASE` fail silently, so clones accumulated (the baseline run alone left **82**
`agentos_flip_*` + **12** `agentos_t_*`). A hard-killed worker (SIGKILL/timeout) skipped teardown
entirely and left clones forever.

### RC-5 — half-migrated template race (pre-existing, found while fixing RC-1)
`_flip_ensure_template` released `pg_advisory_lock(811311)` immediately **after** `CREATE DATABASE`
and migrated afterwards, so a concurrent worker could observe "template exists" and clone a
**partially migrated** template. This is the origin of the 3094 `ERROR: relation "…" does not exist`
lines in the container log.

## 4. Fixes

| # | Fix | Where |
|---|---|---|
| F1 | All admin statements run on **one long-lived autocommit connection per worker process**, with a reconnect-once retry scoped strictly to connection-level errors (never a SQL error, so a test failure can never be masked or a DDL double-applied) | `services/tests/_pg_admin.py` (new) |
| F2 | `ensure_template` memoised per process, and the advisory lock now **held across the migration**; also verifies `schema_migrations` so a template left half-built by a crashed run is re-migrated instead of reused | `_pg_admin.ensure_template` |
| F3 | `DROP DATABASE … WITH (FORCE)` (PG13+) — one statement instead of terminate+drop, immune to straggler sessions; failures recorded in `DROP_FAILURES` and reported at session end instead of swallowed | `_pg_admin.drop_clone` |
| F4 | `pytest_sessionfinish` sweeps **only this worker's own** orphan names (`agentos_flip_<worker>_%`, `agentos_t_<worker>_%`, `agentos_tmpl_<pid>`) and closes the admin connection. `pg_store` clone names made worker-scoped so they are attributable | `conftest.pytest_sessionfinish` |
| F5 | Fresh clones are marked already-migrated, skipping the redundant DDL sweep. Applied **only** to databases just cloned from a migrated template — never to a reused DB a test may have altered, so the ancestor `_reset_migration_apply_cache` safety net is untouched | `conftest._pg_mark_clone_migrated` + new `migrations.mark_applied()` |
| F6 | **Connection pooling enabled in the harness** (`AGENTOS_DB_POOL_ENABLED=true`, `MAX_SIZE=8`, `TIMEOUT_S=5`) — matching the production default. `pooled_connection` already degrades to a direct connect on `PoolTimeout`, so the original "`-n0` → PoolTimeout hang" motivation for disabling it cannot recur | `conftest._ensure_test_db_url` |
| F7 | Each clone's pool is closed before its database is dropped (pools are cached per-DSN forever; otherwise every test leaks a connection and leaves a pool pointed at a dropped DB) | `conftest._pg_close_pool_for` |

### Files changed
```
services/tests/_pg_admin.py                   NEW  239 LOC  admin connection + clone lifecycle
services/tests/test_pg_admin_harness.py       NEW  251 LOC  regression guards (9 tests)
services/tests/conftest.py                      M  889 LOC  (budget 800, legacy ceiling 1270 → passes)
services/runtime/migrations/_apply_guard.py     M           + mark_applied() test seam (additive)
services/runtime/migrations/__init__.py         M           + mark_applied re-export
```
`mark_applied()` is the only product-file change: purely additive, symmetric with the existing
`reset_applied_cache()` test seam, and **not called from any production path** — the guard's
production contract (first `PgStore(dsn)` per process migrates) is unchanged.

## 5. Measurements — before vs after

Full suite, `pytest services -n 4`, same container, clone DBs cleaned before each run:

| Metric | Before | After | Δ |
|---|---|---|---|
| `server closed the connection unexpectedly` | **1964** | **0** | **−100 %** |
| `psycopg.OperationalError` (total lines) | 3634 | 18 | −99.5 % |
| errors | 1805 | 8 | −99.6 % |
| passed | 11 023 | **12 819** | +1796 |
| failed | 77 | 83 | +6 (net; see §6) |
| skipped | 69 | 69 | — |
| wall clock | 25:06 | 17:56 | −29 % |
| admin connections **per test** (929-test batch) | **4.01** | **0.099** | −97.5 % |
| new connections **per second** (batch, `log_connections`) | **~175** | **~7.9** | −95 % |
| leftover clone DBs after the run | 82 `flip` + 12 `t` | **0** clones | leak closed |

The 6 remaining `flip` databases are the 5 per-worker default DBs plus the shared template — all
intentional and reused; zero per-test clones leak.

Residual 18 `OperationalError` lines (9 unique) are all
`FATAL: database "agentos_flip_…" does not exist` — a background thread outliving its test and
reconnecting after the clone was dropped. They are swallowed by best-effort product paths and
**cause no test failure** (verified: the only `does not exist` inside a FAILURES traceback refers to
`agentos_test`, see §7). Left as-is rather than adding speculative machinery.

## 6. Remaining failures — all pre-existing, zero regressions

83 failures remain. Classified by re-running the suspects **in isolation on a clean `HEAD` worktree**
(`git worktree add --detach tmp/wt-head HEAD`) versus this branch:

```
MY BRANCH : 6 failed, 124 passed, 8 errors in  59.27s
CLEAN HEAD: 6 failed, 124 passed, 8 errors in 180.64s
diff (failing on mine but not HEAD): <empty>   ← no regressions
```

The `failed` count rose 77 → 83 because **1796 more tests now actually execute** instead of dying as
connection `errors` (1805 → 8); pre-existing reds that were previously masked now surface honestly as
`failed`. Every one of the 11 "new" names was confirmed failing identically on clean `HEAD`.

Grouped remaining failures (top files): `test_worker_result_failure.py` (8),
`test_worker_memory_activation.py` (7), `test_admin_users.py` (7), `test_routes_intake.py` (6),
`test_marketing_personas.py` (4), `test_intake_sheet_pick_route.py` (4),
`test_diagnosis_goals_api.py` (3), then 35 files with 1–2 each.
Full list: `tmp/td0511/pool_failed.txt`.

## 7. Separate finding (candidate ledger entry, not fixed here)

The DSN used for the harness (`…:5434/agentos_test`) names a database that **does not exist** on this
container (`pg_database` holds `agentos_etl`, `agentos_intent_eval`, `agentos_rev0`, `postgres`, the
`agentos_flip_*` set — no `agentos_test`). The harness is unaffected because it swaps the database
name per worker/clone, but the handful of tests that connect to the raw `AGENTOPS_TEST_PG_URL`
(e.g. `services/tests/test_migration_ddl_guards.py:100,119,126`) fail with
`FATAL: database "agentos_test" does not exist`. This matches the 36 such lines in the container log
and is already in the baseline failed list — pre-existing, out of scope for TD-0511.

## 8. Gate results

| Gate | Result |
|---|---|
| full `pytest services -n 4`, handshake `OperationalError` | **0** ✅ |
| before/after totals pasted | ✅ §5 |
| remaining failed list | ✅ §6, all proven pre-existing on clean `HEAD` |
| `bash scripts/lint-guardrails.sh` | **PASSED WITH WARNINGS** (61 warnings, byte-identical to pre-change) ✅ |
| `ruff check` on changed files | **All checks passed** ✅ |
| `ruff check services/` repo-wide | 18 errors — **identical count on clean `HEAD` worktree**, none in changed files ✅ |
| regression tests red when fix reverted | ✅ reverting connection-reuse + `WITH (FORCE)` → 3 of 9 fail; restored → 9 pass |
| no commit / push / deploy / kind contact | ✅ |

`services/tests/test_pg_admin_harness.py` pins each load-bearing property: one connection for N admin
statements, reconnect-once on a dead socket, **no** retry of a real SQL error, template memoisation,
lock-held-across-migration ordering, half-built-template re-migration, `WITH (FORCE)`, recorded drop
failures, and sweep `keep`/pattern safety.
