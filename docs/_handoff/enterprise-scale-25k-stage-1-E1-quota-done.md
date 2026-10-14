# enterprise-scale-25k — Stage 1 · E1-quota (T-2) — DONE

> Agent: **E1-quota** · Task **T-2** (R-8): one shared Redis token-bucket quota, per-user + per-tenant, 429 + Retry-After, applied to `/kb/chat` + `/ai/*`, replacing the in-memory per-process limiter. Branch `feat/khoipd-kb-policy-chatbot`. **No commit** (per stage rule).

## Files written (only my FILES-TO-WRITE)
| File | Change |
|---|---|
| `services/api/rate_limit_redis.py` | **NEW** (311 LOC) — the canonical quota component. |
| `services/api/routes_ai.py` | Removed the in-memory limiter (`_ai_rate`/`_AI_RATE_LIMIT`/`_ai_rate_check` + unused `import time`); applied `quota_guard` dependency to all 4 `/ai/*` routes (draft-workflow, suggest-config, explain-validation, chat). 398 LOC (< 400 route budget). |
| `services/api/routes_kb_chat.py` | Applied `quota_guard` dependency to `POST /kb/chat` only (not the GET routes). 317 LOC. |
| `services/tests/test_rate_limit_redis.py` | **NEW** (296 LOC, 14 tests). |

**Did NOT touch** `_teams_rate_limit.py`, `middleware/rate_limiter.py`, `config.py`, `kb_serving_settings.py`, `conftest.py` (out of my FILES / owned elsewhere).

## Canonical-path reuse (spec §Design line 344: "KHÔNG mint client thứ hai")
- Redis client comes **only** from the shared serving-tier gateway `services.runtime.cache.get_redis_client` — **no second Redis client minted**. (STAGE-0 note pointed at `_teams_rate_limit`/`get_redis_url`; the spec's canonical gateway is `cache.py`, which `get_redis_client` already wraps `get_redis_url` through, so this is the single instantiation point.)
- Key convention follows **R-17**: `quota:v1:<tenant>:<scope>:<id>:<window>` (`scope` ∈ `user`/`tenant`, `window` = epoch-minute). Built by `rate_limit_redis.quota_key(...)`. **E1-redis (T-15/`redis_keys.py`)**: please adopt/centralize this key there and have `rate_limit_redis` import it when `redis_keys.py` lands — I inlined the exact convention to avoid a hard cross-agent dependency this stage.

## API / boundary contract (429 — api-contract.md envelope kept)
On quota exceeded, `quota_guard` raises **HTTP 429** with:
- Header **`Retry-After: <seconds>`** (seconds to the current fixed-window reset, ≥ 1).
- Body (FastAPI `{detail: …}` envelope; `detail` is a dict, as KB routes already do):
  ```json
  {"detail": {"error": "RATE_LIMITED", "scope": "user|tenant",
              "retry_after": <int>, "message_vi": "<friendly VN>"}}
  ```
- `message_vi` is neutral/system Vietnamese copy for the FE (NOT the `kb_persona` assistant voice — rules §4.7 keeps persona copy in `kb_persona` only).

## Mechanism (R-8 / R-17)
- Fixed-window counter, atomic **INCR + EXPIRE-on-first** via a tiny Lua `eval` (every key gets a TTL in the same round-trip → R-17 "no un-TTL'd key"). Window length 60 s.
- Checks **per-user first, then per-tenant**; a user over their OWN limit does **not** consume the shared tenant budget (fairness, R-5).
- Settings (STAGE-0, read fail-safe via `getattr`): `quota_enabled` (default True), `quota_user_rpm` (20), `quota_tenant_rpm` (3000). No new settings needed.
- **Fail-safe (R-11/F2):** Redis unreachable OR any Redis op error ⇒ degrade to an in-process per-pod counter. **Documented tradeoff:** with Redis down the limit becomes per-pod, so N pods allow up to N× the configured rate (same degradation as the pre-existing `_teams_rate_limit` fallback). A quota check never raises a 5xx.
- Metric **`agentops_quota_decisions_total{scope,result}`** (`scope`∈{user,tenant}, `result`∈{allow,block}) — one sample per scope evaluated.

## Tests — `test_rate_limit_redis.py` (14 passed, PG lane)
Component: over-user-limit→block+retry_after; tenant-limit-across-distinct-users; **two pods sharing ONE Redis ⇒ limit NOT multiplied** (shared `_FakeRedis` double — real-Redis multi-pod proof is the Stage-2 kind E2E); **Redis-down per-pod fallback** (+ the documented 2× when 2 pods); Redis-op-error degrades (never raises); **tenant isolation**; user-over-limit-does-not-consume-tenant-budget (fairness); R-17 key format; window rollover resets; metric records scope/result. HTTP: 429 envelope + `Retry-After` + `message_vi`; disabled-flag no-op; **wiring** — real `/kb/chat` (user_rpm=0 ⇒ 429 before the turn runs) and real `/ai/chat` (3×200 then 429).

**Regression runs (no breakage):**
- `test_kb_routes` + `test_rbac_matrix` + `test_ai_draft_workflow`/`_v3`/`suggest`/`explain` + `test_builder_v3_endpoints` → **114 passed**.
- `test_config_sot_p5_clean` + `test_config_sot_p3` + `test_ai_gateway` + `test_guard_surfaces` → **143 passed**.
- Cross-test quota accumulation: **only `test_kb_routes` posts to `/kb/chat`** (10 calls, < 20/min) across all 41 `test_kb_*` files → the exit-gate `test_kb_*` set has no cross-test 429 risk. `test_rbac_matrix` touches neither `/ai` nor `/kb/chat` and I did not change the permission registry → unaffected.

## Guardrails / security
- `scripts/lint-guardrails.sh --staged` on my 4 files: PASS (sizes within budget; no config-scatter/CORS/SQLite/traversal). The one WARNING `routes_ai.py:396 except Exception` is **pre-existing** LLM error-handling I did not add (logs + returns a graceful body). (The `db_pool.py` BLOCK in that run belongs to **E1-data**'s concurrently-staged file, not mine.)
- `scripts/secret-scan.sh --staged`: **CLEAN** (BLOCK=0).

## Context7 (tech-freshness)
- **redis-py** `/redis/redis-py` v6.4.0 / v5.2.0: `eval(script, numkeys, *keys_and_args)` is current & non-deprecated — my call matches. redis-py suggests `register_script` *in practice*, but that is an EVALSHA/NOSCRIPT ergonomics helper; plain `EVAL` always ships the full ~90-byte script (no NOSCRIPT risk) and keeps the client lazily resolvable/injectable — rationale documented in the module. No NEW dependency added (`redis` via gateway, `prometheus_client`, FastAPI all pre-existing).

## FE 429 handling report (reported only — did NOT edit FE, per task)
`services/ui-v2/src/lib/sse.ts` + `components/kb/useKbChat.ts`: a 429 **IS handled gracefully** — `streamSse` throws `ApiError(429, statusText, body)`, `useKbChat.send` catches it → `setStreamError(err.message)` and clears the live turn (no crash). **BUT** it surfaces `err.message` = `"429 Too Many Requests"`, NOT the structured `message_vi`. The friendly VN text IS on the wire (`ApiError.body` = the JSON body); the FE just doesn't parse `detail.message_vi` out of it. **Action for E1-stream** (owns ui-v2 `KbChat`/`useKbChat`/`sse.ts`): in the `send` catch, if `err instanceof ApiError && err.status === 429`, parse `JSON.parse(err.body).detail.message_vi` and show that (+ optionally the `Retry-After`). Logged as follow-up, not blocking the BE contract.

## Tech-debt notes (for the ledger — not fixed in scope)
- **TD (P2, api): rate-limiter consolidation.** Three limiters now coexist: `rate_limit_redis` (this, conversational quota R-8), `middleware/rate_limiter.RateLimiter` (tenant_config-driven per-endpoint-group, fails OPEN/unlimited), `_teams_rate_limit.check_tenant_limit` (teams chat, hourly, per-pod fallback). They should converge on ONE component/path (R-8 generic mechanism). Out of T-2 scope + out of my FILES; flag for a batch.
- **Note for orchestrator (conftest):** not needed for the exit gate (only `test_kb_routes` hits `/kb/chat`, < 20), but if a FUTURE test file fires > `quota_user_rpm` conversational calls as one user in one process-minute, add an autouse `rate_limit_redis.reset()` to `services/tests/conftest.py` (mirrors the existing `_clear_sot_cache` / `_reset_rate_limits` convention). I exposed `rate_limit_redis.reset()` for this.

## Autonomous decisions
1. Applied quota to **all 4 `/ai/*` routes** (not just `/ai/chat`), per handoff "áp cho `/ai/*`" + R-8 "generic for all conversational surfaces". All share ONE global per-user/per-tenant budget (the R-17 key has no endpoint dimension).
2. Tenant key for a tenant-less principal (e.g. some `/ai` callers) = `__default__` (quota is fairness, not the hard data-isolation boundary — so throttle under a shared default rather than 403).
3. Kept plain `EVAL` over `register_script` (justified above).
