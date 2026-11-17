# dev-api-startup-probe — done (issue #2230)

> Spec `docs/specs/dev-api-startup-probe.html` (§Tasks + §Autonomous Decisions updated). Nothing committed, nothing deployed, no cluster writes.

## Files changed
| File | Change |
|---|---|
| `services/runtime/store_boot.py` | new `boot_step` (context manager + decorator), `boot_step_begin` / `boot_step_end`; `store_with_retry` is decorated as step `store.connect_migrate` (covers api AND worker) |
| `services/runtime/migrations/__init__.py` | `apply()`: when `pg_try_advisory_lock` misses, ONE WARNING naming the holder(s) (pid, application_name, addr, state) via `_ADVISORY_HOLDERS_SQL`; docstrings/comments shortened to stay at 500 LOC |
| `services/api/_app_bootstrap.py` | `@boot_step("bootstrap_store")`, `@boot_step("seed_registries")`; 2 comments shortened (500 LOC) |
| `services/api/app.py` | step `routers` (begin/end around router imports + include), `with boot_step("lifespan.sse_bridge")`; 1 comment shortened (500 LOC) |
| `infra/helm/agentos-api/templates/deployment.yaml` + `values.yaml` | new values-driven `startupProbe` (`/health:8000`, 5s × 60 = 300s, timeout 3s, `startupProbe.enabled`) |
| `infra/helm/agentos-worker/templates/deployment.yaml` + `values.yaml` | hardcoded startupProbe (40 × 5s) → values-driven, 60 × 5s = 300s on `/health:9101` |
| `services/tests/test_boot_step_timing.py` (new, 7 tests) · `services/tests/test_startup_probe_render.py` (new, 5 tests) | tests |
| `docs/specs/dev-api-startup-probe.html` | §Tasks, §Autonomous Decisions |

Log shape (logger `agentos.store_boot`): `boot_step=<name> phase=start` · `boot_step=<name> phase=done duration_s=1.23` · `boot_step=<name> phase=failed duration_s=… error=<Type>: <msg>` (ERROR, then re-raised).

## Evidence: where the stall sat
- A healthy boot today (pod `agentos-api-79d484f954-tdxm5`, `kubectl logs`) runs: `DB connection pool ready` 13:19:31.619 → `Registered tool …` 31.811 → migration logs 31.91–31.97 → template/usecase/domain-pack seeds → 33.0–35.4 router imports → `seed_registries` lines.
- `DB connection pool ready` is logged from inside `Store.__init__` → `ensure_schema` → first pooled connection. The very next thing is `migrations.apply()`'s advisory-lock poll (`pg_try_advisory_lock(0x41474F50)`, `time.sleep(2)`, deadline 120s), then the DDL.
- The incident pod logged nothing after pool-ready for ~100s at ~1m CPU, and DB showed **no blocked sessions**. That fits the poll exactly: `pg_try_advisory_lock` never blocks a backend (nothing shows up as a waiter), the pod sleeps (no CPU), and it logs nothing (silent before this change). The 120s deadline is longer than liveness (15s + 6 × 10s ≈ 75s), so the pod was SIGKILLed before the fail-loud RuntimeError could fire. DDL blocked on `lock_timeout=60s` would have shown as a blocked session and raised at 60s, so it fits worse.
- Who held the lock is **not proven**. The incident pods are gone, and Log Center rejects writes (403 in the current log). Today: `pg_locks` has 0 advisory locks (read-only `exec … python -c`). Possible holders: another booting process (worker / worker-browser `Store()`, the api `migrate-db` init container of a parallel pod, a helm migrate Job), or an orphaned session from a SIGKILLed pod whose TCP had not been reaped yet. The new WARNING prints the holder's pid/application_name/addr the next time this happens.

## Boot steps after the DB pool is ready (api), and their bounds
| Step (log name) | Can block on | Bound |
|---|---|---|
| `store.connect_migrate`: pool warm | PG connect | `pool.wait(timeout=10s)`; store_with_retry 8 attempts, backoff ≤30s |
| ↳ migration advisory lock | another holder of 0x41474F50 | polled, 120s, then RuntimeError (now + WARNING with holder) |
| ↳ DDL (`_apply_all`) | relation locks | `lock_timeout=60s` per statement; `statement_timeout` default OFF |
| `bootstrap_store` (phase4b/4c, templates, usecase teams, domain packs) | DB locks | no `lock_timeout` on pool connections (only `idle_in_transaction` 60s) |
| `routers` (imports + include) | CPU only (~2.3s observed) | — |
| `seed_registries` (tools, skill types, roster, vendor profiles, KB checks; demo seed / pack sync run in threads) | `vendor_profiles.seed_profiles` takes `pg_advisory_xact_lock(hashtext('vendor_profiles.seed'))` | **unbounded** (blocking advisory lock, no lock_timeout on the pool) |
| `lifespan.sse_bridge` | Redis connect/ping | owned by the Redis gateway; timeout **not checked** |
| Temporal client | — | not at api boot (lazy, `_get_temporal_client`) |
| Keycloak/JWKS, LLM | — | none found on the api boot path (grep of the boot modules) |

Step 4 decision: I added no new timeout. The wait that matches the incident already has a 120s bound with a loud failure; what was missing was a log line and probe headroom, and both are now in place. Remaining candidates are listed under Open questions.

## Gate outputs
```
helm lint infra/helm/agentos-api  --set-string secrets.AGENTOS_DB_URL=postgresql://placeholder → 1 chart(s) linted, 0 chart(s) failed
helm lint infra/helm/agentos-worker --set-string secrets.AGENTOS_DB_URL=postgresql://placeholder → 1 chart(s) linted, 0 chart(s) failed
diff api render HEAD→now:  402a403,409 > startupProbe: httpGet {path: /health, port: 8000} periodSeconds: 5 timeoutSeconds: 3 failureThreshold: 60
diff worker render HEAD→now: only the startupProbe block (comment lines + failureThreshold 40 → 60)
overlays (values-local / values-dev-eks / values-perf) render with 1 startupProbe each; startupProbe.enabled=false → 0
  (values-prod-eks fails at HEAD too: externalSecrets.db.host required — unrelated)
pytest -q -p no:cacheprovider --noconftest test_boot_step_timing.py test_startup_probe_render.py test_store_boot.py test_probes_pdb_render.py → 33 passed
red-when-reverted (HEAD copy of each file put back, then restored):
  migrations/__init__.py → 2 failed · _app_bootstrap.py → 1 failed · store_with_retry decorator → 1 failed · helm api+worker → 3 failed
wider set (22 test files touching boot/migrations, --noconftest): 40 failed / 178 errors at HEAD and with this change, identical
  FAILED/ERROR list (diff empty). All need PG (`connection … /tmp/.s.PGSQL.5432 failed`), so pre-existing, not from this change.
ruff check (6 py files) → All checks passed!  (ruff format is not a repo gate; HEAD files are unformatted too)
sizes: app.py 500 · _app_bootstrap.py 500 · migrations/__init__.py 500 · store_boot.py 169 · tests 147 / 62 (budget 500/800)
scripts/lint-guardrails.sh (whole repo) → no finding on touched files · scripts/secret-scan.sh (touched files) → BLOCK=0 WARN=0 CLEAN
```

## Not verified
- PG-backed suite on EKS (`scripts/test-eks.sh`): it launches a Job, which is a cluster write and is banned here.
- The api `app.py` steps (`routers`, `lifespan.sse_bridge`) have no unit test: importing `services.api.app` needs a live DB. Checked with `py_compile` + ruff only. The first boot after deploy shows them in `kubectl logs`.
- Deploy + a real boot (forbidden here). Next step: `./scripts/deploy-fast.sh --helm api worker`. Expect `boot_step=… phase=done` lines in `kubectl logs` and `startupProbe` in `kubectl get deploy agentos-api -o yaml`.

## Open questions
1. `vendor_profiles.seed_profiles` takes a blocking `pg_advisory_xact_lock` with no bound. Should it be bounded (`SET LOCAL lock_timeout` or `pg_try_advisory_xact_lock` + deadline)? It is not the incident step (it runs after the migrations, which never logged), so I left it unchanged.
2. Should the api/worker pool connections carry a `lock_timeout` for the boot seeds? This would change runtime-wide session options, so it needs your decision.
3. Do you want finer timing inside `bootstrap_store` / `seed_registries` (one step each for phase4b, phase4c, templates, …)? It needs LOC room: `_app_bootstrap.py` is at its 500 budget, so it means a split.
4. Should the migration lock wait (120s) be shorter than the probe budget minus the rest of the boot? With 300s of startup grace it now fails loud in time, so I kept it.
5. Pass 1 review in the spec's Reviewer Log is still open (Claude, after implement).
