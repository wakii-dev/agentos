# enterprise-scale-25k — Stage 2 · E2-int (integration + deploy + verify) — DONE

> Agent **E2-int**. Wires Stage-1 components into `/kb/chat`, lands the E1-bus deploy
> follow-ups, surfaces quota 429 in the FE, deploys the full data-HA + observability +
> llm-sim stack on kind, and verifies top-down. **No commit** (Stage 3 = senior review →
> scan → commit). Owner: KhoiPD@fpt.com. Verified live on kind `ho-agentops` 2026-10-11/12.

## §13.1 pre-code note (location · canonical path · boundary contracts)
- **Harness tiers touched:** Orchestration (admission), AgentOps (SLO metrics, SSE bus), plus deploy/infra.
- **Canonical paths reused (no second path):** admission via `services.api.admission` (E1-bp); SLO via `services.runtime.knowledge.metrics.KbTurnTimer` (E1-ops); SSE fail-loud via `services.api.sse_bus_redis.SSEBusRedisUnavailable` (E1-bus); FE 429 via `lib/http.ApiError` + `lib/sse.streamSse` (existing); DB read via `db_scaling.read_connection` + `AGENTOPS_DB_READ_URL` (E1-data); Redis sentinel via `runtime/cache` (E1-redis). No new client/factory/editor minted.
- **Boundary contracts (both sides read + verified):** `busy_event`→`done` frame (DONE_FIELDS); `KbTurnTimer.finish/error`→`agentops_kb_turn_*` series; quota 429 body `{detail:{message_vi,retry_after}}`→FE `friendlyStreamError`; helm values→env→`settings`; `sse_bus_redis` channel `sse:v1:<tenant>:<stream>`→listener.

## Scope delivered

### Code
| T | Item | Status | Evidence |
|---|---|---|---|
| 1 | Admission wired into `/kb/chat` (acquire BEFORE DB conn; `TurnRejected`→busy `done` frame via `kb_persona.GUARD_BUSY_REPLY` filtered through `DONE_FIELDS`; `slot.release()` in stream `finally`) | ✅ | `test_chat_busy_frame_when_admission_rejects` (200 SSE, verdict=abstained, tier=busy, reply=GUARD_BUSY_REPLY, set==DONE_FIELDS) |
| 1 | `KbTurnTimer` wired (mark_first_frame per frame · finish(tier) on done · error(code) on error/STREAM_FAILED; validation 4xx NOT counted) | ✅ | `test_chat_records_the_slo_turn_timer` (+1 `agentops_kb_turn_seconds_count{fptshop,T2}`); live `/metrics` has the family on both pods |
| 2 | `app.py` re-raise `SSEBusRedisUnavailable` when `sse_bus_mode=="redis"` (else degrade) | ✅ | both api pods log `Redis fan-out ACTIVE … mode=redis`; code catches the exact class from `sse_bus_redis._degrade` |
| 2 | api deployment: `hostNetwork` default **false** (TD-0230) + `strategy: RollingUpdate{maxUnavailable:0,maxSurge:1}` + `replicas` guarded under `{{- if not .Values.hpa.enabled }}` | ✅ | `helm template` + server-side dry-run OK; live 2 replicas, RollingUpdate |
| 2 | worker values: `AGENTOPS_SSE_BUS_MODE=auto` + `AGENTOPS_REDIS_PUBSUB_URL` | ✅ | live worker env |
| 3 | FE ui-v2 shows quota 429 `detail.message_vi` (+ Retry-After) instead of raw "429" | ✅ | `useKbChat.quota.test.ts` 6 tests; `friendlyStreamError` exported + used in `send` catch |
| 4 | values-local: Redis HA (Sentinel cache/lock) + pub/sub pinned to HA master · read replica (`AGENTOPS_DB_READ_URL`) · api replicas **2** (anti-affinity soft) | ✅ | live env MODE=redis, sentinels, pubsub=redis-ha-0, read-url set; 2 replicas |
| 4 | values-local: PgBouncer | ⚠️ **installed+proven, app-primary NOT routed** | boot migration uses a **session** `pg_advisory_lock` incompatible with transaction pooling → would CrashLoop 2-replica boot. Root-caused + ledgered **TD-0318**; PgBouncer itself proven (SHOW POOLS) |

### Cluster
- `install-data-ha.sh` → PgBouncer + PG streaming read-replica + Redis Sentinel (3) — all Running. **(2 cross-agent fixes applied, below.)**
- `infra/observability/install-kube-prometheus-stack.sh` → Prometheus + Grafana (ns `ho-agentops-obs`), monitors + 25 SLO rules + dashboard.
- `llm-sim` image built + `kind load` + `infra/kind/llm-sim.yaml` applied — **app NOT pointed at it** (perf-only, Stage E2-perf).
- `deploy-fast.sh --helm api worker ui-v2` (api re-created to clear a stale `kubectl/scale` field-ownership on `.spec.replicas`, then helm upgrade clean).

## Verification (top-down, by command)
1. **Pods:** 2 × `agentops-api` 1/1 **restarts=0**; worker, ui-v2, llm-sim, pgbouncer, postgres-replica, redis-ha-0/1, 3× redis-sentinel — all Running.
2. **Ingress:** `/api/healthz`=200 · `/`=200 · `/api/metrics`=200.
3. **Replication:** primary `pg_stat_replication` → 1 row `state=streaming sync_state=async replay_lag_bytes=0`; replica `pg_is_in_recovery=t replay_lag≈0.19s`.
4. **Sentinel:** `sentinel master mymaster` → `redis-ha-0`, `flags=master`, `num-slaves=1`, `num-other-sentinels=2`, quorum 2.
5. **PgBouncer:** query routed through `:6432`→backend OK; `SHOW POOLS` → pool `agentops/agentops` **pool_mode=transaction** (sv_idle=3). (`stats_users=agentops` added for observability.)
6. **/metrics new series (both pods):** `agentops_admission_{inflight,queue_depth,wait_seconds,rejected_total,max_inflight}` · `agentops_kb_{first_frame,turn}_seconds` · `agentops_kb_turn_errors_total` · `agentops_sse_bus_{published,delivered,fallback,reconnect}_total` · `agentops_redis_errors_total` · `agentops_quota_decisions_total` · `agentops_db_read_replica_degrade_total`.
7. **Prometheus:** `podMonitor/ho-agentops/agentops-api` **2/2 up**, `agentops-worker` 1/1 up; SLO rule groups loaded (`agentops-kb-slo.{ttft,full,p95,availability,error-and-backpressure,sli}`).
8. **Grafana:** dashboard **"AgentOps KB — SLO & Scale (25k)"** (uid `agentops-kb-slo`) imported via sidecar.
9. **Cross-pod SSE:** subscribed `/runs/stream` on pod A (cv8rv), published a marked event from pod B (shsh5) process → **pod A received** `{"event":"crosspod","data":{"marker":"XPOD-…"},"tenant":"fptshop"}`; `agentops_sse_bus_delivered_total=1` on A. Both pods `mode=redis`, distinct origins.
10. **Quota:** 28 rapid `/api/kb/chat` as finance.lead → **20×200 + 8×429**, `Retry-After: 59`, body `message_vi="Bạn đang gửi yêu cầu hơi nhanh…"`. Exactly 20 passed **cluster-wide** ⇒ shared cross-pod Redis counter (Sentinel cache client).
11. **Playwright `npm run e2e:kb` (Node 20, port-forward ui-v2 8088) — TWICE GREEN:** run 1 **15 passed (30.1s)**, run 2 **15 passed (19.8s)**, real model. No assertion changes needed (FE already tolerates progress/delta frames). Covers streaming answers + citations, scope ask-back, guard refusals (18+/politics), upload→FAQ, RBAC, guard admin.
12. **SSE timing probe `tmp/kb_probe.py`:** default (`nghỉ bù`) → `T1_faq` (FAQ fast path, 0.2–1.2s, no stream, by design). `--upload-t2` (fresh prose doc) → **T2 composer, progress `found`→`composing` at 0.26–0.62s (< 1s, R-1/OQ-9b)**. See the model caveat below.

## Cross-agent fixes applied (integration, documented; not my original FILES but Stage-1 is done so no write-conflict)
- **`infra/k8s/local/postgres-replica.yaml`** — added `POSTGRESQL_PASSWORD` (from `postgres-replica-auth.postgres-password`). Bitnami replication **slave** mode REQUIRES it (auth to master for pg_basebackup); without it the pod crash-looped ("POSTGRESQL_PASSWORD empty"). After fix → `postgres-replica-0` Running + streaming.
- **`infra/k8s/local/pgbouncer.yaml`** — added `stats_users = agentops` (read-only) so `SHOW POOLS/STATS` is runnable over TCP (observability + the verify).

## Autonomous decisions (spec §Design / rules §1)
1. **hostNetwork=false everywhere** (base chart default; verified pods reach host-ollama + external egress via pod networking). Enables 2 replicas on the single kind node AND fixes TD-0230 (NetworkPolicy voided by node-IP). A cluster that truly needs it flips it in its own overlay.
2. **PgBouncer app-primary NOT routed (TD-0318)** — the safe option: routing `AGENTOPS_DB_URL` through transaction pooling would strand the session advisory lock the boot migration holds across commits → CrashLoop on 2-replica boot. Degrade-to-resolvable over silent-wrong. PgBouncer installed + proven standalone; perf under load is E2-perf after the migration-lock fix.
3. **Redis topology:** cache/lock Sentinel-aware (R-11); SSE pub/sub (NOT sentinel-aware — plain-URL transport) pinned to HA master pod-0 so cross-pod + worker→api fan-out stays on the HA instance; the old single `redis` pod remains as the `REDIS_URL` fallback.
4. **api `sse_bus_mode=redis` on kind** (not auto) to PROVE the strict multi-replica contract (fail-loud if the bus is down) — deployed only after redis-ha was verified healthy.
5. **DB_READ_URL in secret.yaml** (api+worker, gitignored) because it carries creds (replica host, same creds as primary). Derived without echoing secrets.

## Boundary shapes verified (§8.5)
`busy_event→done` (verdict ties `kb_answer_frames.VERDICT_ABSTAINED`, keys ⊂ DONE_FIELDS) · `KbTurnTimer→metric family` (readback +1) · `429 body→FE friendlyStreamError` (field-by-field: `detail.message_vi` str + `detail.retry_after` int; live body matches) · `helm values→pod env→settings` (live echo) · `sse_bus channel→listener` (live cross-pod trace).

## Files changed (E2-int)
MOD: `services/api/routes_kb_chat.py`, `services/api/app.py`, `services/tests/test_kb_routes.py`,
`services/ui-v2/src/components/kb/useKbChat.ts`,
`infra/helm/agentops-api/templates/deployment.yaml`, `infra/helm/agentops-api/values.yaml`, `infra/helm/agentops-api/values-local.yaml`,
`infra/helm/agentops-worker/values.yaml`, `infra/helm/agentops-worker/values-local.yaml`,
`infra/k8s/local/postgres-replica.yaml`, `infra/k8s/local/pgbouncer.yaml` (cross-agent fixes),
`docs/techdebt/TECHDEBT.md` (TD-0318, TD-0319).
NEW: `services/ui-v2/src/components/kb/useKbChat.quota.test.ts`, `tmp/kb_probe.py`.
SECRET (gitignored, NOT committed): `infra/helm/agentops-{api,worker}/secret.yaml` (+`AGENTOPS_DB_READ_URL`).

## Tests (commands run)
- `tmp/pgtest.sh test_kb_routes test_admission` → **54 passed**; ruff clean.
- impacted `tmp/pgtest.sh test_kb_routes test_admission test_sse_bus_redis_fanout test_sse_bus_multipod test_rate_limit_redis test_sse_streams` → **91 passed**.
- regression sweep (+guard_surfaces, kb_slo_metrics, db_pool, ai_gateway) → **149 passed / 4 skipped / 1 failed** = only `test_db_pool.py::TestSessionTimeoutsLive::test_zero_leaves_server_default` → **PROVEN not E2-int code**: caused by `install-data-ha.sh`'s `ALTER ROLE agentops SET idle_in_transaction_session_timeout=60000` (live `pg_roles.rolconfig` confirmed) which the test assumes is `0`. Ledger **TD-0319**.
- FE (Node 20): `npx vitest run` → **117 passed / 18 files**; eslint + `tsc --noEmit` clean.
- `secret-scan.sh` on the diff → **CLEAN (BLOCK=0)**.
- `helm lint` api+worker → 0 failed; `helm template` + `kubectl apply --dry-run=server` → accepted.

## Notes for Stage 3 (senior review → scan → commit) + E2-perf
- **No agent-spawn tool in this harness** ⇒ the mandatory senior-review sub-agent (§8.2) is deferred to the orchestrator's Stage 3; I ran the §8.6 self-review inline (all items ✅ except the two ledgered findings).
- **TD-0318** (PgBouncer app-primary) must be resolved before E2-perf exercises the pooler under load, OR E2-perf runs with the app on direct PG (replica for reads, pgbouncer standalone).
- **TD-0319** (db_pool live test vs data-HA role config) — fix test to read the actual role default, or gate on data-HA.
- **T2 progressive deltas (OQ-9b) — model caveat:** on the laptop `gemma4:26b-a4b`, groundable facts get FAQ-cached (→T1 fast path, correct) and non-FAQ'd facts reach T2 but the laptop model's grounding is marginal → fail-closed abstain (correct R-5 "no unverified text shown", 0 deltas). **Progress frames < 1s are proven LIVE** (T2 `found`→`composing` at 0.26–0.62s); the full `progress → verified-delta → done` (markers stripped) contract is proven by `test_chat_stream_event_order_and_done_shape` (real route) + E1-stream's real-ollama TTFT (verified sentence at 11.96s). Prod = vLLM/H100 (ADR-0057) where grounding is stronger. The harness behaves correctly; the live verified-delta is a model-tier property, not a wiring gap.
- `AGENTOPS_DEV_AUTH=0` throughout (prod values); no dev-auth patch applied.
- PG port-forward :5433 + host ollama left RUNNING (per task).

## Context7
No new library/framework introduced by E2-int (asyncio/prometheus_client/FastAPI/httpx and redis-py 8.1.0 all pre-existing; `redis.sentinel` import confirmed present in the deployed image). PgBouncer `edoburu/pgbouncer:v1.24.1`, Bitnami postgres replication env, kube-prometheus-stack 92.3.0 — all validated against the live cluster behaviour, not stale memory.
