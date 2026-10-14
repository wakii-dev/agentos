# E1-bus (T-1) — §13.1 pre-code design note

> Agent E1-bus, Stage 1. Harness component: **Orchestration** (cross-replica event fan-out) + **AgentOps** (metrics). Reliability from the transport (deterministic Redis pub/sub + origin-skip + standing subscription), NOT from the model.

## Location + files to write (my row only)
- `services/api/sse_bus_redis.py` (NEW) — Redis pub/sub transport + metrics + channel naming + mode resolution.
- `services/api/sse_bus.py` (EDIT) — refactor to delegate cross-pod fan-out to the transport; keep the PUBLIC API verbatim (`sse_bus` singleton, `publish`/`publish_sync`/`subscribe`, `_reset_for_tests`, `TOPIC_RUNS_GLOBAL`, `TOPIC_APPROVALS_GLOBAL`, `topic_run_events`, `start_redis_bridge`/`stop_redis_bridge`, envelope shape). Add delivered/published metric hooks.
- `infra/helm/agentops-api/values.yaml` (EDIT) — `replicaCount 1→2`, `hpa.enabled true` (min 2, max 10), add `AGENTOPS_SSE_BUS_MODE` env, rewrite the SSE/HPA pin comments. (scope = replicas/HPA/env only)
- `infra/helm/agentops-api/values-local.yaml` (EDIT) — re-pin `replicaCount: 1` + `hpa.enabled: false` for single-node kind (NOT an SSE limit — port/hostNetwork constraint).
- `infra/helm/agentops-api/templates/hpa.yaml` (EDIT) — add OPT-IN custom (Pods) metric block for in-flight concurrency (default off).
- `services/tests/test_sse_bus_redis_fanout.py` (REWRITE) — new per-stream contract unit seams.
- `services/tests/test_sse_bus_multipod.py` (NEW) — two bus instances sharing a fake broker deliver cross-instance in order; memory fallback; reconnect.

## Canonical path reused
- Redis URL: `services/api/config.get_redis_url()` + Stage-0 `settings.redis_pubsub_url` (R-17 logical-DB split). No second Redis client factory invented.
- Settings read: `from services.api.config import settings` + `getattr(settings, "sse_bus_mode", "auto")` (same pattern as `llm_concurrency.py`).
- Metrics: `prometheus_client.Counter` on the default REGISTRY (same pattern as `intake_source_metrics.py`, `answer_cache.py`), scraped by the existing `/metrics`.
- redis-py asyncio pub/sub (Context7 `/redis/redis-py`, v6.4.0/v5.2.0): `redis.asyncio.from_url` + `await pubsub.psubscribe(pattern)` → `pmessage`; PubSub auto-resubscribes on reconnect; outer backoff loop + `health_check_interval`.

## Design (per-stream channels, standing subscription)
- **Publish channel (R-17):** `sse:v1:<tenant>:<stream_id>` where `<stream_id>` = bus topic (`runs:global`, `runs:<id>`, `approvals:global`, `teams:<sid>`); untagged tenant → `_all`.
- **Subscribe:** STANDING `PSUBSCRIBE sse:v1:*` per pod (no per-subscriber window → no cross-pod loss for connected subscribers). Tenant isolation stays at drain time (sse_drain.py, UNCHANGED).
- **Origin skip:** per-process `ORIGIN`; a pod drops its own echo (already delivered locally).
- **Modes:** `memory` (no Redis), `redis` (required, loud on failure), `auto` (Redis if reachable else in-process + `agentops_sse_bus_fallback_total`).
- **Metrics:** `agentops_sse_bus_published_total{transport}`, `_delivered_total`, `_reconnect_total`, `_fallback_total{mode}`.

## Boundary contracts (both sides read)
- `app.py::_lifespan` calls `sse_bus.start_redis_bridge()`/`stop_redis_bridge()` → KEEP method names + async signatures. app.py swallows exceptions (so `redis`-mode hard-crash needs a 1-line app.py re-raise — OUT OF MY SCOPE → report).
- Publishers (unchanged): `store.py::audit` (api+worker), `_run_lifecycle_service`, `routes_internal`, `_teams_session.emit_sse`, `routes_teams_chat` — all call `publish_sync`/`publish` with the same kwargs.
- Subscribers (unchanged): `sse_drain.drain_subscription` → `sse_bus.subscribe(topic)` + tenant filter; `routes_streams.py` routes.

## Autonomous decisions
1. **Standing `PSUBSCRIBE sse:v1:*`** (not dynamic per-topic): avoids a cross-pod loss window on subscribe; SSE volume is low + pod fanout small. Per-stream PUBLISH channels still give R-17 naming + observability.
2. **Worker publish → Redis via lazy sync client** (no `worker.py` edit needed): first `store.audit` in the worker lazily creates a publish-only Redis client per `settings.sse_bus_mode`. API & worker publish DISJOINT events (worker: `run.running/succeeded/failed`, `step.*`; api: `run.created`, `agent.transitioned`, teams, approvals-via-routes) → NO double-delivery. Closes the pre-existing "worker SSE dropped" gap.
3. **Replay stays in-process** (per-pod ring buffer); cross-pod reconnect relies on the FE safety-net re-fetch (documented ADR-0005) — unchanged.
4. **values-local re-pins replica=1** (single-node kind) — base chart carries the multi-replica config.

## Reported blockers (NOT my files — for orchestrator / E1-ops / deploy)
- `app.py` swallows `start_redis_bridge` errors → `redis` mode can't hard-crash. 1-line re-raise when `settings.sse_bus_mode=="redis"`.
- Region/cloud overlays (`infra/helm/values-*.yaml`, `infra/helm/regions/values-*.yaml`) + `scripts/deploy/render-helm.sh` (`API_REPLICAS=1`) + `docs/devops-deployment/production-deployment-runbook.md` + `docs/conventions/backend-architecture.md §9.5` still pin replica=1 / HPA-off with the OLD SSE invariant → must lift for prod multi-replica.
- `infra/helm/agentops-api/templates/deployment.yaml`: `hostNetwork:true` + `strategy:Recreate` are single-pod oriented → need `hostNetwork:false` + `RollingUpdate` for N-replica scheduling (couples with NetworkPolicy TD-0230 + E1-ops anti-affinity/PDB T-9). Also `replicas` should be guarded under `{{- if not .Values.hpa.enabled }}` so HPA owns the count.
- Worker chart (`infra/helm/agentops-worker/values.yaml`) should set `AGENTOPS_SSE_BUS_MODE` + ensure `REDIS_URL`/`AGENTOPS_REDIS_PUBSUB_URL` for worker→API SSE fan-out.
- Other in-process state that still blocks/【needs care for】multi-replica (full list in final report): in-memory rate limiter (`routes_ai.py` — E1-quota owns T-2), recording registry (owner-pod WS routing already handles cross-pod via `AGENTOPS_POD_IP`), per-pod LLM semaphore (intended per-pod).
