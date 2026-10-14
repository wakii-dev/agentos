# kb-platform-wave3 — W3-db done (TD-0315: DB pool)

> Agent W3-db · 2026-10-11 · branch `feat/khoipd-kb-policy-chatbot` · **NOT committed** (Stage-2 owns review→scan→commit).
> Reads: `docs/_handoff/kb-platform-wave3.md`. Shares working tree with W3-guardctx/vllm/spec (no file overlap — see §Conflict).

## TASK
TD-0315: a KB chat turn held ONE pooled DB connection for the whole SSE stream (across every LLM wait),
so ~12 concurrent turns exhausted the pool (acquire-timeout → direct-connect fallback → event-loop
starvation → `/healthz` 51/75 fail, p95 62s @ c12 in wave2). Fix = never hold a pooled connection while
waiting on the model + sane pool default + pool metrics.

## ROOT CAUSE (§13.3, written to TD-0315)
`routes_kb_chat.kb_chat` opened `kb_connection()` (`get_store()._conn()`→`pooled_connection`) before
`_prepare_turn` and released it only at stream end → held across guard-input/rewrite/compose-stream/
output-guard. `_compose_once` committed the *transaction* before the stream but NOT the *connection*.
Audit (`ai/audit`→`Store()._conn()`) + guard_event already pooled + short-lived (point b already met).
Deployed pool was **10** (chart, not code-default 5); Postgres `max_connections=100`.

## FIX
- **(a) parking turn connection** — new `services/api/_kb_turn_conn.py::kb_turn_connection` + `_ParkingConn`:
  leases a pooled conn LAZILY, RETURNS it on every `commit()`/`rollback()`, re-leases on next DB op.
  Wired into `kb_chat` (route) only; short KB CRUD routes keep `_kb_db.kb_connection`.
  - `kb_answer_stages.rewrite_phase`: read history → `commit()` (park) → rewrite model call (no DB).
  - `_compose_once`: existing pre-stream `commit()` now also parks (comment added).
  - guard in/out hold no conn: `get_guard_policy` is sot_cached → allowed verdict touches no DB (lazy proxy).
  - read-your-writes preserved: every write committed before the conn is returned.
- **(b)** audit/guard-event already pooled + short-lived — unchanged.
- **(c)** `config.get_db_pool_max_size` default **5→20** (≥ llm_max_concurrency 8 + headroom), in place (config.py at ceiling 1178, no new lines); `agentops-api` chart `dbPool.maxSize 10→20` + `values-local.yaml dbPool.maxSize:20` (kind). Worker left at 10 (not a KB server; protects max_connections).
- **(d)** `db_pool`: counter `agentops_db_pool_acquire_timeout_total` (inc on acquire-fallback) + collector gauges `agentops_db_pool_{size,available,in_use,requests_waiting}` from `get_stats()` at scrape; fail-safe (no-op if prometheus missing). Live on `/metrics`.

## FILES CHANGED (W3-db slice)
- `services/api/_kb_turn_conn.py` (NEW, 118 LOC) · `services/runtime/db_pool.py` (+metrics, 486 LOC)
- `services/api/routes_kb_chat.py` · `services/runtime/ai/kb_answer_stages.py` (499 LOC)
- `services/api/config.py` (default 20, in place) · `services/tests/conftest.py` (stale comment 5→20)
- `infra/helm/agentops-api/values.yaml` + `values-local.yaml` (pool 20)
- `services/tests/test_kb_turn_connection.py` (NEW, 11 tests) · `docs/techdebt/TECHDEBT.md` (TD-0315)

## BOUNDARY / CONTRACT
No API/SSE/DB shape changed. The only boundary touched is the `turn.conn` object: `_ParkingConn` supports
`cursor/commit/rollback/transaction/execute` (+ `__getattr__` delegation) — the exact psycopg surface the
cascade + guard + store use. One value (a KB turn) traced E2E through the kind ingress load test.

## EXIT GATE (commands)
- `bash tmp/pgtest.sh services/tests/test_kb_turn_connection.py` → **11 passed**.
- regression (PG kind): db_pool + kb cascade/cache/guard/conversation/routes/faq/rewrite/evidence +
  llm_service(_stream)/concurrency + guard engine/context/surfaces/source_routes/persona + load_test unit
  → **262 passed/4 skipped** then **281 passed** (two batches).
- `helm template agentops-api -f values-local.yaml` → `AGENTOPS_DB_POOL_MAX_SIZE=20` (prod values.yaml also 20; worker 10).
- deploy: `./scripts/deploy-fast.sh --helm api worker` → `FAST_NO_BUILD=1 ./scripts/deploy-fast.sh api worker`; pod env `AGENTOPS_DB_POOL_MAX_SIZE=20`, healthz 200, `/metrics` has pool gauges, import OK, restart=0.
- **load test wave3-db** `--levels 1,4,8,12,16 --duration-s 60` → `data/knowledge-base/load/runs/20261011-wave3-db/`:

| c | p50 | p95 | rps | err | healthz_err | healthz_max |
|---|-----|-----|-----|-----|-------------|-------------|
| 1 | 0.49 | 0.71 | 1.43 | 0% | 0/59 | 0.35s |
| 4 | 0.55 | 0.77 | 5.61 | 0% | 0/60 | 0.04s |
| 8 | 1.19 | 1.72 | 6.06 | 0% | 0/60 | 0.09s |
| 12 | 2.00 | **2.60** | 5.88 | 0% | **0/60** | 0.13s |
| 16 | 2.69 | 4.95 | 5.64 | 0% | **0/58** | 2.41s |

`agentops_db_pool_acquire_timeout_total=0` whole run · `requests_waiting=0` · LLM `rejected=0` · pod restart=0.
**vs wave2 @c12: p95 62s→2.6s, rps 0.23→5.88, healthz 51/75-fail→0.** DB pool is no longer the saturation point through c16.
(Tool prints `saturated@8` — ARTIFACT of the fast baseline p95 0.71s; not DB-pool: 0 err/0 healthz-fail/0 acquire-timeout to c16. Remaining ceiling = LLM/ollama throughput → TD-0306/vLLM, W3-vllm.)

## SECURITY SCAN
`secret-scan.sh --staged` CLEAN (BLOCK=0/WARN=0; 11 INFO = whitelisted test placeholder DSNs). `lint-guardrails.sh --staged` PASS (5 WARN = intentional fail-safe `except` in db_pool, consistent with "pool never breaks DB access"; 0 BLOCK; all files within size budget).

## CONFLICT CHECK
Did NOT touch W3-guardctx files (`kb_answer.py`, `ai/guard/*`, `chat_agent*`) — those appear in the shared
working tree's `git diff` as W3-guardctx's concurrent edits. `kb_answer_cache.py` needed no change.

## FOR STAGE-2 / FOLLOW-UPS
- Not committed. Flip TD-0315 → Done after commit/MR.
- Optional: Context7 — no new deps added (prometheus_client already a dep); `unverified`-free.
- The `kb_load_test` tool's p95-ratio saturation heuristic is misleading when the baseline is fast; consider
  an absolute-threshold or acquire-timeout/healthz-based signal (not in scope; note for W3-spec/enterprise plan).
