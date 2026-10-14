# kb-pre-server — Stage 1 / Agent B (helm overlays) done — TD-0338

> Scope: the 5 per-env API overlays only. **No commit, no deploy, `docs/techdebt/TECHDEBT.md` NOT touched**
> (the status line to write is in §8). Date of every "verified" claim below: **2026-10-13**.

## 0. Outcome in one line

The retired *"HARD CONSTRAINT: API replicaCount MUST be 1 — sse_bus.py is in-process"* banner is gone from
all 5 overlays. The single-pod pin **stays**, but now for the **real, dated reason** (the STEP 5.4 safe-scale
gate is still open — conditions 2 and 3 fail, proved below), with min/max **pre-staged at 2/10** so closing
the gate is a one-flag flip, and with the SSE transport + Redis endpoint made explicit per env.

**Three deliberate deviations from the stage DESIGN — each is evidence-driven, please read §2, §3, §4.**

## 1. Files changed

| File | Change |
|---|---|
| `infra/helm/values-on-prem.yaml` | banner → dated gate comment · **added** `hpa:` block (it had none) · env: `AGENTOPS_SSE_BUS_MODE`, `REDIS_URL`, `AGENTOPS_REDIS_PUBSUB_URL` · labelled inert `autoscaling:` |
| `infra/helm/values-fpt-cloud.yaml` | same, `hpa.min/max 1/1 → 2/10` (still `enabled:false`) |
| `infra/helm/values-fpt-ai-factory.yaml` | same |
| `infra/helm/values-hyperscaler-aws.yaml` | same, Redis URL `rediss://` (overlay declares `redis.tls: true`) |
| `infra/helm/values-hyperscaler-gcp.yaml` | same, Redis URL `rediss://` |

`git diff --stat -- infra/helm` → `5 files changed, 282 insertions(+), 68 deletions(-)`.
No `replicaCount` value changed, no `secrets:` block touched, **no LLM key added** (§4.1) — verified:
`grep -n "LLM_" <the 5 files>` → no match; `git diff -U0 | grep -E '^[+-].*(secrets:|_TOKEN|_KEY)'` → none.

## 2. The gate, and why NO overlay could honestly flip to HPA-on

Authoritative conditions — `kb-selfhost-deploy-runbook.md` **STEP 5.4** (= `production-deployment-runbook.md`
§2.4): *"an toàn >1 replica CHỈ khi: Redis HA live + TD-0320 deployed + TD-0315 committed"* + `SSE_BUS_MODE=redis`.
*"Any one missing ⇒ hpa.enabled=false + replicaCount=1."*

| Condition | State (verified) | Source of truth |
|---|---|---|
| 1 · `AGENTOPS_SSE_BUS_MODE=redis` | expressible in the overlay — staged in the flip recipe | `kb_serving_settings.py:sse_bus_mode`, `sse_bus_redis.start()` |
| 2 · Redis HA live (api **and** worker) | **NOT MET in any of the 5** — per-overlay evidence in §3; plus **TD-0344 (Open)**: the SSE pub/sub client bypasses `cache.get_pubsub_client` and is **not Sentinel-aware**, so even Sentinel HA would not keep fan-out alive across a failover | each overlay's own `redis:` block; `TECHDEBT.md` TD-0344 |
| 3 · TD-0320 deployed + TD-0315 committed | **NOT MET, globally** — ledger: TD-0320 `Open — 2026-10-12 (code-fix deferred to Stage 3)`, TD-0315 `In-progress … **CHƯA commit** (Stage-2 review+commit)` | `docs/techdebt/TECHDEBT.md` |

TD-0320 is itself the multi-replica failure mode (parking-conn `ValueError: generator already executing` →
psycopg conn BAD → **SIGSEGV / exit 139**, 2.27% 5xx at 24 rps), and TD-0321 (Open) shows ingress keepalive
pins traffic so added pods idle. Flipping HPA on today would ship exactly the half-flip TD-0338's own
proposed fix forbids (*"CÙNG một thay đổi với Redis HA + TD-0320 + TD-0315 … Không flip một nửa"*).

**Deviation 1 — no overlay got `hpa.enabled: true`.** Instead each got `enabled:false` + `minReplicas: 2` /
`maxReplicas: 10` pre-staged, so the flip is `--set hpa.enabled=true` with no other edit (§6 proves it
renders the intended HPA). The old `1/1` shape was a trap: flipping only `enabled` would have produced a
**non-scaling** HPA (min 1 / max 1).

## 3. Per-overlay before → after, with the condition-2 evidence

| Overlay | BEFORE (rendered) | AFTER (rendered) | Condition-2 evidence (what the overlay/docs actually say) |
|---|---|---|---|
| `values-on-prem.yaml` | **`replicas` absent + HPA min2/max10** — it declared **no `hpa:` block**, so it silently inherited the base chart's `hpa.enabled=true`; its banner, `replicaCount: 1` and `autoscaling.enabled:false` were all **inert** | `replicas: 1`, no HPA | one in-cluster endpoint `redis.agentops.svc.cluster.local`, `tls: false`, **no Sentinel/replica**; env is `network.egress: air-gapped` (no managed fallback) |
| `values-fpt-cloud.yaml` | `replicas: 1`, no HPA | `replicas: 1`, no HPA | one in-cluster endpoint `redis.agentops.svc.cluster.local`, no Sentinel/HA; `docs/architecture/deployment-options.html` documents **no** Redis HA tier for this env (grep for `[Rr]edis` in that file: 0 hits in the env cards) |
| `values-fpt-ai-factory.yaml` | `replicas: 1`, no HPA | `replicas: 1`, no HPA | one endpoint `redis.agentops-infra.svc.cluster.local`, no Sentinel/HA. Note the env's naming habit: `infra/helm/postgres/README.md` states even its `postgres-ha` service **"is a convention; the overlay deploys standalone"** — so an `-ha` name proves nothing here |
| `values-hyperscaler-aws.yaml` | `replicas: 1`, no HPA | `replicas: 1`, no HPA | one ElastiCache endpoint (placeholder host `…abc123…`), `tls: true`; **no multi-AZ replication group / failover documented anywhere in the repo** for this env |
| `values-hyperscaler-gcp.yaml` | `replicas: 1`, no HPA | `replicas: 1`, no HPA | one **bare IP** `10.0.0.3`, `tls: true`; no Memorystore Standard/HA tier or failover documented — and a failover changing the primary IP would silently cut fan-out |

Also verified (so nobody re-derives it): **`.Values.redis`, `.Values.autoscaling`, `.Values.model`,
`.Values.storage`, `.Values.multitenant`, `.Values.network` are read by NO template in `infra/helm`**
(grep `\.Values\.(redis|autoscaling|model|storage|multitenant|network)` → only the unrelated `vllm` chart's
`.Values.model`). Those blocks are ADR-0037 env descriptors; the operative keys are `hpa.*` + `env.*`.
The overlays are consumed by hand (`helm upgrade … -f infra/helm/values-<env>.yaml`, per each file's header
and `DEVOPS-HANDOFF.md` §0) — **not** by `scripts/deploy/render-helm.sh` / `deploy-prod.sh`, which set
`--set replicaCount=$API_REPLICAS` and never reference these files (grep: 0 hits in `scripts/`).

## 4. Deviation 2 — SSE mode is `auto`, NOT `memory` (this one matters)

The DESIGN said an unsafe env should get `AGENTOPS_SSE_BUS_MODE=memory`. **That would be a silent-wrong
regression**, because the Redis bus is not only cross-*replica*, it is cross-*process*:

- `services/runtime/store.py:828-849` — the **worker** calls `sse_bus.publish_sync(...)` for run/step events.
- `infra/helm/agentops-worker/values.yaml` (verbatim): *"The worker **PUBLISHES** run/step lifecycle events
  (run.running/succeeded/failed, step.*); the **LISTENER runs on the api**. mode=auto mirrors them to Redis
  pub/sub when reachable"* — and that chart ships `AGENTOPS_SSE_BUS_MODE: "auto"`.
- `services/api/sse_bus_redis.py::start()` — `if mode == "memory": … self._active = False; return False`
  ⇒ **no listener at all**.

So `memory` on the api would drop every worker-published run/step event from the UI **even at one replica**.
`redis` is equally wrong *today*: it raises `SSEBusRedisUnavailable` at startup (by design) and would
CrashLoop these envs that have no reachable Redis. ⇒ `auto` is the only correct value until condition 2
closes, and each overlay now says so inline, so the next reader does not "fix" it to `memory`.

## 5. Deviation 3 — `REDIS_URL` + `AGENTOPS_REDIS_PUBSUB_URL` added (made the mode statement true)

`env` **deep-merges**, so all 5 overlays were inheriting the base chart's
`REDIS_URL: redis://redis.ho-agentops-infra.svc.cluster.local:6379/0` — the **local kind** namespace, which
exists in none of these environments (proved in the BEFORE render, §6). With mode `auto` that means a
**silent degrade** (`agentops_sse_bus_fallback_total`) and lost worker→api events. The two keys now mirror
**each overlay's own declared `redis:` block** — no new facts invented. `tls: true` ⇒ `rediss://`, verified
as a current `from_url` scheme against Context7 `/redis/redis-py` (`docs/connections.rst`: *"Three URL
schemes are supported: redis://, rediss://, unix://"*). In `auto` mode this change is weakly dominant: a
wrong endpoint behaves exactly as today (degrade), a right one restores cross-process fan-out. No credential
added — ElastiCache AUTH / Memorystore AUTH belong in the Secret, and the comments say so.

## 6. Verification — `helm template` (api chart + each overlay)

```
helm version → v4.1.4+g05fa379
helm template x infra/helm/agentops-api -f infra/helm/agentops-api/values.yaml -f infra/helm/values-<env>.yaml
```

**BEFORE** (captured before editing):

| Overlay | deploy.replicas | HPA | SSE | REDIS_URL |
|---|---|---|---|---|
| on-prem | *none (HPA owns)* | **min2/max10** | `auto` | `redis://redis.ho-agentops-infra…` ❌ |
| fpt-cloud | `1` | none | `auto` | `redis://redis.ho-agentops-infra…` ❌ |
| fpt-ai-factory | `1` | none | `auto` | `redis://redis.ho-agentops-infra…` ❌ |
| hyperscaler-aws | `1` | none | `auto` | `redis://redis.ho-agentops-infra…` ❌ |
| hyperscaler-gcp | `1` | none | `auto` | `redis://redis.ho-agentops-infra…` ❌ |

**AFTER**:

| Overlay | deploy.replicas | HPA obj | SSE | REDIS_URL = PUBSUB_URL |
|---|---|---|---|---|
| on-prem | `replicas: 1` | none | `"auto"` | `redis://redis.agentops.svc.cluster.local:6379/0` |
| fpt-cloud | `replicas: 1` | none | `"auto"` | `redis://redis.agentops.svc.cluster.local:6379/0` |
| fpt-ai-factory | `replicas: 1` | none | `"auto"` | `redis://redis.agentops-infra.svc.cluster.local:6379/0` |
| hyperscaler-aws | `replicas: 1` | none | `"auto"` | `rediss://agentops-redis.abc123.apse1.cache.amazonaws.com:6379/0` |
| hyperscaler-gcp | `replicas: 1` | none | `"auto"` | `rediss://10.0.0.3:6379/0` |

**FLIP SIMULATION** — `--set hpa.enabled=true --set-string env.AGENTOPS_SSE_BUS_MODE=redis` (what the day the
gate closes looks like); all 5 identical:

| Overlay | deploy.replicas | HPA | SSE |
|---|---|---|---|
| all 5 | **no `replicas` field (HPA owns)** | `minReplicas: 2, maxReplicas: 10` | `"redis"` |

**api ↔ worker boundary** — the same overlay applied to the worker chart
(`helm template w infra/helm/agentops-worker -f …/values.yaml -f <overlay>`) renders the **matching**
`AGENTOPS_SSE_BUS_MODE: "auto"` and the **same** `REDIS_URL`, for all 5 — i.e. condition 2's *"on api **and**
worker"* requirement is satisfiable with one overlay, no divergence.

Other checks: `yaml.safe_load` parses all 5 (`replicaCount=1`, `hpa={enabled:False, min:2, max:10}`,
`sse=auto`) · retired banner `grep` → **gone from all 5**.

## 7. Tests + scan

| Gate | Command | Result |
|---|---|---|
| Overlay-specific test | `grep -rn "values-fpt-cloud\|infra/helm" services/tests scripts/**/*.py` | **no test validates these overlays** (only `test_helm_secret_placeholder_guard.py` touches helm at all) |
| Helm guard test | `AGENTOPS_TEST_PG_URL=… pytest services/tests/test_helm_secret_placeholder_guard.py -q` | **9 passed** in 9.75s |
| SSE bus suite | `AGENTOPS_TEST_PG_URL=… pytest services/tests -q -k sse_bus` | **12 passed, 1 skipped** in 19.81s |
| Secret scan | `bash scripts/secret-scan.sh <the 5 files>` | **CLEAN — BLOCK=0 WARN=0 INFO=5** (the 5 INFO are the pre-existing documentary `postgresql://agentops:INJECT-VIA-SECRET@…` lines, untouched by this change) |

Not run (and why): no deploy / no cluster change was permitted this stage, so nothing was E2E-verified on a
live cluster — these overlays target environments that do not exist locally. `helm template` + the flip
simulation are the strongest available evidence.

## 8. TD-0338 — status line for the orchestrator to write

`docs/techdebt/TECHDEBT.md` was **not** edited. Replace TD-0338's `Status` cell with:

> **Partially done (kb-pre-server stage-1-B, 2026-10-13 — CHƯA commit).** Banner "HARD CONSTRAINT …
> in-process SSE" đã GỠ khỏi cả 5 overlay, thay bằng comment có ngày + trỏ `kb-selfhost-deploy-runbook.md`
> STEP 5.4 kèm 3 điều kiện và recipe flip một-lần. **Pin 1 pod VẪN giữ, nhưng vì lý do đúng**: điều kiện 2
> (Redis HA) không môi trường nào có tài liệu chứng minh (+ TD-0344: SSE client không Sentinel-aware) và điều
> kiện 3 **chưa đạt toàn cục** (TD-0320 `Open`, TD-0315 `In-progress — chưa commit`) ⇒ theo đúng gate
> "thiếu một điều kiện ⇒ hpa.enabled=false + replicaCount=1". `hpa.min/max` đã **pre-stage 2/10** (trước là
> 1/1 — bẫy: flip `enabled` một mình sẽ ra HPA không scale) nên khi gate đóng chỉ cần `hpa.enabled=true` +
> `AGENTOPS_SSE_BUS_MODE=redis` + trỏ REDIS_URL/_PUBSUB_URL tới endpoint HA. **Phát hiện kèm theo (nghiêm
> trọng hơn chính TD):** `values-on-prem.yaml` KHÔNG có block `hpa:` ⇒ đang thừa hưởng `hpa.enabled=true` của
> chart gốc, tức on-prem **đã** render HPA min2 + không có `replicas` trong khi banner tuyên bố 1 replica, với
> `SSE=auto` và `REDIS_URL` trỏ namespace kind ⇒ >1 pod sẽ **mất event âm thầm**. Đã pin tường minh. Và cả 5
> overlay đều thừa hưởng `REDIS_URL` của kind (`redis.ho-agentops-infra…`) ⇒ đã trỏ về đúng endpoint mà
> chính overlay khai báo (+ `AGENTOPS_REDIS_PUBSUB_URL`, `rediss://` cho aws/gcp vì `redis.tls:true`).
> SSE mode đặt **`auto`, KHÔNG phải `memory`**: worker PUBLISH run/step event và **api là LISTENER**
> (`store.py:828` + `agentops-worker/values.yaml`), `memory` ⇒ `sse_bus_redis.start()` không chạy listener ⇒
> mất event worker→api **ngay ở 1 replica**. Verify: `helm template` 5 overlay (api + worker chart) + flip
> simulation; `pytest` helm-guard 9 passed, sse_bus 12 passed/1 skipped; secret-scan CLEAN. Chi tiết:
> `docs/_handoff/kb-pre-server-B-done.md`. **Còn mở:** điều kiện 2+3 (không thuộc helm) + 4 overlay region.

## 9. Follow-ups found but NOT fixed (out of this stage's file scope — ledger candidates)

| # | Finding | Evidence | Suggested |
|---|---|---|---|
| F-1 | **The 4 region overlays carry the identical retired banner** and are missing from TD-0338's file list — `infra/helm/regions/values-{us,eu,vn,jp}.yaml` (banner at lines 19–21/20–21) + the same inert `autoscaling` / `hpa 1/1` shape. `DEVOPS-HANDOFF.md` §0 offers them as first-class choices ("9 overlay") | `grep "HARD CONSTRAINT: API replicaCount" infra/helm` → 4 region files | extend TD-0338's scope or open a sibling row; same treatment as §1 |
| F-2 | **`DEVOPS-HANDOFF.md` is now the stale side** — "5 việc BẮT BUỘC" #3: *"API `replicaCount` = 1 … Đã pin trong mọi overlay + HPA tắt"*, §A/C: *"nếu bản 26/05 đặt 2–3 thì HẠ về 1"*, and the `# 4) APP` snippet *"api PHẢI replicaCount=1"* | lines 24, 60, 93 of that file | reconcile with §2.4 wording (doc-only change) |
| F-3 | **`agentops-worker/values.yaml` still defaults `REDIS_URL` + `AGENTOPS_REDIS_PUBSUB_URL` to the kind namespace**; a deployer who applies the env overlay to the **api only** leaves the worker publishing to a non-existent Redis | `infra/helm/agentops-worker/values.yaml:51,57` | document "apply the overlay to api AND worker" in the runbook, or move the kind defaults into `values-local.yaml` |
| F-4 | **Connection budget blocks `maxReplicas: 10`** regardless of the SSE gate: `10 × AGENTOPS_DB_POOL_MAX_SIZE(20) = 200` vs live Postgres `max_connections = 100` (§2.5 says to re-size *before* scale-up). Noted in every overlay's flip recipe | `production-deployment-runbook.md` §2.4/§2.5 | treat as a 4th scale precondition (PgBouncer — TD-0318 — or a lower `maxReplicas`) |
| F-5 | `production-deployment-runbook.md` §2.4's "OPEN GAP" table and the `# --- Replicas ---` banner ("the per-env overlays still pin replicaCount=1 with HPA off (§2.4 open gap)") now describe a **half-stale** state: the banner is gone and min/max are staged, but the pin remains | lines 94–98, 228–235 of that file | one-line update when F-1 lands, so the doc and the 9 overlays move together |
