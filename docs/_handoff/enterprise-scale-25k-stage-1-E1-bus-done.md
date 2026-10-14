# enterprise-scale-25k — Stage 1 — E1-bus (T-1) DONE

> SSE event bus works across N API replicas via Redis pub/sub (R-7, R-17). Replica pin lifted, HPA on. Done 2026-10-11.

## Files changed (my row only)
| File | Change |
|---|---|
| `services/api/sse_bus_redis.py` | **NEW** — Redis pub/sub transport: per-stream channels, modes, reconnect, metrics, test seams (393 LOC). |
| `services/api/sse_bus.py` | Refactor: delegate cross-pod fan-out to the transport; public API preserved verbatim; `_deliver` counts delivered (278 LOC, down from ~330). |
| `services/tests/test_sse_bus_redis_fanout.py` | **REWRITE** — unit seams for the new per-stream contract (9 tests). |
| `services/tests/test_sse_bus_multipod.py` | **NEW** — two pods / shared fake broker: in-order cross-instance delivery, no double-delivery, memory fallback, reconnect (4 tests). |
| `infra/helm/agentops-api/values.yaml` | `replicaCount 1→2`; HPA `enabled true` (min 2, max 10, CPU 70 + mem 80 + opt-in Pods custom-metric knob); `AGENTOPS_SSE_BUS_MODE: "auto"`; stale SSE pin comment rewritten. |
| `infra/helm/agentops-api/values-local.yaml` | Pin `replicaCount: 1` + `hpa.enabled: false` (single-node kind constraint, NOT an SSE limit). |
| `infra/helm/agentops-api/templates/hpa.yaml` | Opt-in Pods custom-metric block (nil-safe), default off. |
| `docs/_handoff/enterprise-scale-25k-stage-1-E1-bus-design.md` | §13.1 pre-code design note. |

**NOT changed** (verified unnecessary): `sse_drain.py`, `routes_streams.py` (cross-pod is transparent — remote envelopes re-deliver through the SAME local subscribe + drain-time tenant filter), `app.py` (already wires `start_redis_bridge`/`stop_redis_bridge`), `worker.py` (worker publishes via a lazy sync client — no edit needed).

## Public API (unchanged — boundary contract preserved)
`services.api.sse_bus`: `sse_bus` singleton · `publish(topic,event,data,*,run_id,trace_id,tenant)->int` · `publish_sync(...)->int` · `subscribe(topic,*,last_event_id)` (async CM) · `start_redis_bridge()->bool` · `stop_redis_bridge()` · `_reset_for_tests()` · `TOPIC_RUNS_GLOBAL` · `TOPIC_APPROVALS_GLOBAL` · `topic_run_events(run_id)->str`. Envelope shape unchanged (`event`/`data`/`ts`/`run_id?`/`trace_id?`/`tenant?`).

New (`services.api.sse_bus_redis`): `RedisSSETransport(deliver_local,*,sync_client,async_client,origin)` · `channel_for(tenant,stream_id)->str` (`sse:v1:<tenant>:<stream_id>`, untagged→`_all`) · `subscribe_pattern()->"sse:v1:*"` · `resolve_mode()` · `resolve_url()` · `SSEBusRedisUnavailable` · counters.

## Channel contract (R-17)
- Publish channel: `sse:v1:<tenant>:<stream_id>` (stream_id = bus topic: `runs:global`, `runs:<id>`, `approvals:global`, `teams:<sid>`).
- Subscribe: STANDING `PSUBSCRIBE sse:v1:*` per pod (no per-subscriber loss window). Tenant isolation stays at drain time (`sse_drain.py`, unchanged).
- Pub/sub Redis URL: `AGENTOPS_REDIS_PUBSUB_URL` (R-17 logical split) → fallback `REDIS_URL`.

## Metrics (default REGISTRY → `/metrics`)
`agentops_sse_bus_published_total{transport=redis|memory}` · `agentops_sse_bus_delivered_total` · `agentops_sse_bus_reconnect_total` · `agentops_sse_bus_fallback_total{mode}`.

## Modes (`settings.sse_bus_mode`)
`auto` (default — Redis if reachable else in-process + fallback metric) · `redis` (required — raises `SSEBusRedisUnavailable` at bridge start if down) · `memory` (in-process only, single replica).

## Tests + verification (evidence)
- Exit-gate cmd `bash tmp/pgtest.sh services/tests/test_sse_bus_redis_fanout.py services/tests/test_sse_bus_multipod.py services/tests/test_sse_streams.py -q -p no:cacheprovider` → **23 passed** (serial, 76s). Includes the full existing `test_sse_streams.py` route suite (unchanged, green under the refactor).
- `test_teams_sse_stream.py` + `test_gating_sse_approvals_tenant.py` (sse_bus public API consumers) → **24 passed**.
- Publisher-boundary guard `test_multi_tenant_isolation.py` + `test_eu_ai_act_post_market.py` → **24 passed serially** (`-n0`). ⚠️ Under xdist (15 workers) these show flaky fixture ERRORs = parallel DB-clone contention + pre-existing `CREATEROLE` infra limit (TD-0215-style) + concurrent E1-data load on the same kind PG — NOT caused by E1-bus (each passes in isolation + serially).
- `helm lint` PASS; `helm template` → base `replicas: 2` + HPA (min2/max10) + `AGENTOPS_SSE_BUS_MODE`, local overlay `replicas: 1` (no HPA), custom-metric toggle renders a Pods metric.
- app + bus + transport import clean; secret-scan CLEAN; guardrails PASS for my files (no os.getenv, no bare-except, LOC within budget).

## Context7 (2026-10-11)
redis-py `/redis/redis-py` v6.4.0 (also v5.2.0): `redis.asyncio.from_url` + `await pubsub.psubscribe(pattern)` → `pmessage` frames; PubSub re-subscribes to prior patterns on reconnect; `health_check_interval` for dead-connection detection. Matches the repo's existing async client style.

## In-process state audit for multi-replica (requested)
| State | Blocks multi-replica? | Owner / status |
|---|---|---|
| SSE bus (`sse_bus.py`) | **WAS the blocker** | **FIXED (T-1)** — Redis pub/sub. |
| In-memory rate limiter (`routes_ai.py` `_AI_RATE_LIMIT`) | Yes — per-process, multiplies ×replicas | **E1-quota (T-2)** → Redis token bucket. |
| Recording registry / live browser context | No — owner-pod WS routing already reverse-proxies via `AGENTOPS_POD_IP` (`self_pod_addr`); pool isolation uses the shared browser pool. | existing. |
| Per-pod LLM semaphore (`llm_concurrency.py`) | No — intentionally per-pod (protects each pod); total throughput = per-pod × replicas. | existing / E1-bp admission (T-7). |
| DB pool (`db_pool.py`) | No — per-pod pool; PgBouncer in front is E1-data (T-3). | E1-data. |
| Teams session store, answer/guard/singleflight caches | No — already Redis/PG-backed (shared). | E1-redis (T-15) hardens keys. |

## Blockers / follow-ups (NOT my files — for orchestrator / E1-ops / deploy)
1. **`app.py`** swallows `start_redis_bridge()` exceptions (logs warning) → `redis` mode can't HARD-crash at startup. 1-line: re-raise `SSEBusRedisUnavailable` when `settings.sse_bus_mode=="redis"`. (Default `auto` is fully handled.)
2. **`templates/deployment.yaml`**: `hostNetwork:true` + `strategy:Recreate` are single-pod oriented → set `hostNetwork:false` + `RollingUpdate` for real N-replica scheduling (couples NetworkPolicy TD-0230 + E1-ops anti-affinity/PDB T-9). Also guard `replicas` under `{{- if not .Values.hpa.enabled }}` so HPA owns the count.
3. **Region/cloud overlays** (`infra/helm/values-*.yaml`, `infra/helm/regions/values-*.yaml`), `scripts/deploy/render-helm.sh` (`API_REPLICAS=1`), `docs/devops-deployment/production-deployment-runbook.md`, `docs/conventions/backend-architecture.md §9.5` still pin replica=1 / HPA-off with the OLD SSE invariant → lift for prod multi-replica.
4. **Worker chart** (`infra/helm/agentops-worker/values.yaml`): set `AGENTOPS_SSE_BUS_MODE` + ensure `REDIS_URL`/`AGENTOPS_REDIS_PUBSUB_URL` so worker-origin lifecycle events (`run.running/succeeded/failed`, `step.*`) fan out to API SSE subscribers. (Code already publishes lazily when the worker has a reachable Redis; else degrades no-op = today's behavior.)
5. Real-Redis cross-pod E2E (2 pods, trace one event A→B) + `prometheus-adapter` for the HPA custom metric → **Stage 2 (E2-int)**. `redis` is not installed in the local venv, so Stage-1 evidence is the fake-broker two-pod test.

## Settings consumed (added by Stage 0, no config file edited by me)
`settings.sse_bus_mode`, `settings.redis_pubsub_url` (+ `config.get_redis_url()` fallback). No new settings needed.
