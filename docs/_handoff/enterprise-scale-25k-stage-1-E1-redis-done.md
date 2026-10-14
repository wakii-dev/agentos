# enterprise-scale-25k — Stage 1, E1-redis — DONE

> Agent: **E1-redis** · Task **T-15 + client-part of R-11** (Redis key convention + per-purpose
> gateway + audit/fix of every key site). Verified on code + kind PG 2026-10-11.

## Scope delivered (all ✅)
1. **`services/runtime/redis_keys.py`** (NEW) — the ONE place building keys. Convention
   `<feature>:v<n>:<tenant>:<…>`; free text always sha256-hashed; hard `MAX_KEY_LEN` cap
   (hash-fold); per-feature TTL constants; schema versions (bumpable to age out a keyspace);
   bounded-reverse-index cap. Pure strings — no client, no I/O, no env reads.
2. **`services/runtime/cache.py`** (REWRITE) — per-purpose clients
   `get_cache_client()` / `get_lock_client()` / `get_pubsub_client()` resolving Settings URLs
   (`redis_cache_url`/`redis_lock_url`/`redis_pubsub_url`) with fallback to `REDIS_URL`;
   **Sentinel-aware** master discovery when `settings.redis_sentinels` set (R-11); socket
   timeouts + `health_check_interval`; fail-safe `None` on outage + metric
   `agentops_redis_errors_total{purpose}`. **Backward-compat kept:** `get_redis_client(url=None)`
   = cache client (memory/store + rate_limiter callers unchanged); `reset_cache_client()` resets
   all purposes. Also hosts the shared **bounded reverse-index** helpers
   (`reverse_index_add/members/remove/drop`, SPOP-trim + TTL) and `best_effort_expire`.
3. **Migrated all key builders** to `redis_keys` + fixed violations:
   - `ai/answer_cache.py` — lookup/signature/doc-index via redis_keys; doc→keys reverse index
     now **bounded** (`cache.reverse_index_add`); `CACHE_SCHEMA_VERSION = rk.ANSWER_SCHEMA_VERSION` (v1→**v2**).
   - `ai/answer_cache_semantic.py` — sem-index/embedding keys via redis_keys; scope→keys index **bounded**.
   - `ai/singleflight.py` — `sf:v1:lock:` / `sf:v1:res:` via redis_keys; default gateway → **lock client**.
   - `ai/kb_rewrite_cache.py` — `kbrw:v2:` via redis_keys; cache client.
   - `ai/guard/engine.py` — ONLY `_cache_key` (→ `guard:v2:…`) + `_redis` (→ cache client). No logic change.
   - `sot_cache.py` — entry/version keys via redis_keys (format byte-stable); **version counter now has
     a 30d GC-backstop TTL** (R-17); cache client.
4. **Audit table** → `docs/specs/enterprise-scale-25k.html` §Verification (every key site: pattern,
   type, TTL, bound, purpose, status). T-15 marked ✅ in Tasks.

## Boundary contract (for other agents)
- **Gateway API** (import from `services.runtime.cache`): `get_cache_client()`, `get_lock_client()`,
  `get_pubsub_client()` → `redis.Redis`-like client **or `None`** (fail-safe; callers MUST degrade).
  `get_redis_client(url=None)` still works (= cache client). All are process-singletons; `url` arg
  on `get_redis_client` makes a one-off client (tests/explicit).
- **Key API** (import from `services.runtime.redis_keys`): `answer_lookup_key`, `answer_signature_key`,
  `answer_doc_index_key`, `answer_semantic_index_key`, `answer_embedding_key`, `guard_verdict_key`,
  `rewrite_key`, `singleflight_lock_key`, `singleflight_result_key`, `sot_entry_key`,
  `sot_version_key`, `short_term_memory_key` + TTL/version constants. **Any new Redis key MUST be
  built here** (R-17 single source).
- **Reverse-index API**: `cache.reverse_index_add(client, key, member, *, ttl, max_members=None)` /
  `reverse_index_members` / `reverse_index_remove` / `reverse_index_drop` — use these for ANY
  doc→keys / scope→keys SET so it stays bounded + TTL'd. `cache.best_effort_expire(client,key,ttl)`
  for coordination keys that must carry a TTL without disturbing the write path.
- **E1-bus (SSE pub/sub)**: use `get_pubsub_client()` (own instance, won't be LRU-flushed).
- **E1-quota**: rate-limit counters should use `get_cache_client()`/`get_lock_client()` instead of a
  self-built client so they inherit Sentinel HA (see ledger).

## Settings consumed (from Stage 0 `kb_serving_settings.py`, unchanged by me)
`redis_cache_url`, `redis_lock_url`, `redis_pubsub_url`, `redis_sentinels` (comma `host:port`),
`redis_sentinel_master`. Plus existing `REDIS_URL` fallback via `config.get_redis_url()`.

## Verification (exit gate — commands run)
- **Task command** `bash tmp/pgtest.sh test_answer_cache* test_singleflight* test_guard_* test_kb_*rewrite* test_sot* test_cache* -q`:
  **298 passed, 2 failed, 1 error** (74s). The 2 failed + 1 error are **NOT E1-redis** (proven below).
- **E1-redis-touched files only** (`test_cache test_answer_cache test_singleflight test_kb_rewrite_gate
  test_kb_rewrite_switch test_sot_cache test_sot_cache_l1_bound test_guard_engine test_kb_answer_cache_wiring`):
  **131 passed, 0 failed** ✅.
- **Code-health guardrails** (`lint-guardrails.sh --staged` on my files): **ALL CLEAN** (size budgets,
  config-scatter, CORS, SQLite, path-traversal, bare-except, file-reader, boot-DB).
- New tests: key convention (format/version/length/tenant/hash), gateway per-purpose + REDIS_URL
  fallback + conn-kwargs + singleton + reset, **Sentinel master discovery (mock)**, fail-safe None +
  metric, reverse-index **bounded under 10k inserts**, **TTL>0 on every write path**
  (answer/guard/rewrite/singleflight/sot).

## Context7 (verified 2026-10-11)
- `redis-py` `/redis/redis-py` (latest v6.4.0; repo pins `redis>=5.0` — Sentinel supported since 2.x,
  not bumped: out of scope + no breaking need). Sentinel API confirmed: `redis.sentinel.Sentinel(
  [(host,port)], socket_timeout=…, sentinel_kwargs=…).master_for(name, db=, socket_timeout=,
  decode_responses=True)`; plain `redis.Redis.from_url(url, decode_responses=True, socket_timeout,
  socket_connect_timeout, health_check_interval)`. `redis` NOT installed in the test venv ⇒ gateway
  lazy-imports it and tests inject fakes via `sys.modules` / the gateway seam.

## Ledger / notes for orchestrator (NOT E1-redis bugs — do not attribute to this branch)
- **TD (new, out of scope):** `services/runtime/ai/llm_breaker.py` and `services/api/_teams_rate_limit.py`
  build their OWN `redis.from_url` client (bypass the gateway ⇒ **not Sentinel-aware**, R-11 gap).
  Fix: route through `cache.get_lock_client()`/`get_cache_client()`. Owners: ai / E1-quota. (All their
  keys DO have TTL — not a correctness bug, an HA gap.)
- **TD (compliant, optional):** `services/runtime/memory/store.py` `stm:` keys are compliant (TTL +
  tenant + 1 entry/key) but not yet versioned via `redis_keys`; `redis_keys.short_term_memory_key`
  provided for a future adopt (out of E1-redis file scope).
- **Pre-existing red (NOT mine):** `test_sot_closeout_a1.py::TestBuilderKinds::test_kinds_from_validator`
  fails on **clean HEAD** too (`op_kinds` includes `extract` — builder/validator concern, unrelated to
  Redis). Proven via `git stash -u` baseline run.
- **Other-agent red (NOT mine):** `test_guard_surfaces.py::test_surface_runs_output_guard[kb_chat-
  services.runtime.ai.kb_answer_stages]` — **passes on clean HEAD**, fails with the shared working tree
  because **E1-stream's in-progress `kb_answer_stages.py` (T-14)** no longer calls `guard.check_output`.
  I do not touch `kb_answer_stages.py`. For E1-stream to resolve.
- **Env flake:** the xdist 15-worker run intermittently ERRORs 1 guard_policy test on the shared kind
  Postgres (`CREATE DATABASE` race — the repo already retries this); it passes in isolation. Not a
  logic failure.

## Files changed (E1-redis)
NEW: `services/runtime/redis_keys.py`, `services/tests/test_cache.py`.
MOD: `services/runtime/cache.py`, `services/runtime/sot_cache.py`,
`services/runtime/ai/{answer_cache,answer_cache_semantic,singleflight,kb_rewrite_cache}.py`,
`services/runtime/ai/guard/engine.py`,
`services/tests/{test_answer_cache,test_sot_cache,test_sot_cache_l1_bound,test_kb_answer_cache_wiring}.py`,
`docs/specs/enterprise-scale-25k.html` (§Verification audit + T-15 ✅).
No commit (per stage rules).
