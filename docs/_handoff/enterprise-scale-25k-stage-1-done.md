# enterprise-scale-25k — Stage 1 done (2026-10-11)
Per-agent detail: `enterprise-scale-25k-stage-1-E1-*.md`.

- E1-bus (T-1): `sse_bus_redis.py` Redis pub/sub `sse:v1:<tenant>:<stream>` + PSUBSCRIBE, modes auto|redis|memory; chart replicas 2 + HPA (local overlay pins 1). Follow-ups for Stage 2: app.py re-raise in redis mode; deployment `hostNetwork:true` + `Recreate` block N replicas; worker env for SSE; overlays/render-helm pin replica=1.
- E1-quota (T-2): `rate_limit_redis.py` (atomic Lua, keys `quota:v1:…`, per-pod fallback), applied to /kb/chat + /ai/*; 429 + Retry-After + `message_vi`. FE shows raw "429" — needs message_vi parse.
- E1-stream (T-14): progressive verified streaming — `progress` frames (found/composing/checking), opener delta, one delta per verified+guarded batch (3 sentences), closer; failure mid-stream ⇒ refusal done. Cache-hit path unchanged.
- E1-redis (T-15/R-17): `redis_keys.py`, per-purpose + Sentinel-aware clients in `cache.py`, bounded reverse indexes, TTL on every write, key versions bumped; audit table in spec §Verification. Ledger: llm_breaker + _teams_rate_limit own clients.
- E1-data (T-3/4/5): PgBouncer, PG streaming replica, Redis HA (3 sentinels) manifests + `install-data-ha.sh` (not applied); `db_scaling.read_connection`, PgBouncer-safe `prepare_threshold`, hybrid read legs on replica when `db_read_url` set.
- E1-bp (T-7): `api/admission.py` two-layer bound (turns 64 / LLM calls 8), FIFO wait 8 s ⇒ busy frame; metrics.
- E1-ops (T-8/9/10): SLO metrics + `KbTurnTimer`; kube-prometheus-stack install + 25 rules + dashboard; JWKS cache explicit; topologySpread/anti-affinity/PDB maxUnavailable for api/worker/vllm.
- E1-perf: `tools/llm_sim` (verifier-valid answers), `infra/kind/llm-sim.yaml`, `values-perf.yaml`, k6 S1–S5 + F5, runbook.
- Gate: 2,097 passed / 5 skipped + 206 (ai/sse/sim/sot) — only pre-existing red `test_sot_closeout_a1::test_kinds_from_validator` (stash-proven); FE check + 111 vitest; helm lint 3 charts.
