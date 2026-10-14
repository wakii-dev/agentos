# DevOps Handoff — Multi-user Browser Record/Replay Isolation (browser-server pool)

> **Owner:** Backend (feature) → DevOps/SRE (deploy + enable)
> **Audience:** DevOps engineers deploying to CI/staging/prod, SRE on-call, Security reviewers
> **Feature spec:** [`docs/specs/browser-record-multiuser-isolation.html`](../specs/browser-record-multiuser-isolation.html)
> **Companion:** [`production-deployment-runbook.md`](./production-deployment-runbook.md) (§2.7 browser-worker is now SUPERSEDED — see §1 below), [`network-and-egress.md`](./network-and-egress.md), [`env-and-secrets-matrix.md`](./env-and-secrets-matrix.md)
> **Version:** 1.0 · **Created:** 2026-06-15 · merged via MR !218–!223
> **Status of feature:** SHIPPED, **flag OFF by default** (zero behaviour change). This doc is the enablement + ops runbook.

---

## §0 TL;DR

- The code is merged and **safe to deploy as-is** — the feature flag `recording_isolation_enabled` defaults **OFF**, so record/replay still run in-process exactly as before. **Deploying does NOT change behaviour or risk.**
- To actually **enable** multi-user concurrent record/replay you must: (1) ensure the cluster CNI **enforces NetworkPolicy**, (2) flip the flag, (3) scale the pool — and close the **pre-prod-enable gates** in §6.
- **The single most important DevOps prerequisite:** the pool runs an **unauthenticated** Playwright server; its only access control is a NetworkPolicy. **kind's `kindnet` CNI does NOT enforce NetworkPolicy** — so in kind the control is declarative-only. **Prod/staging MUST run a policy-enforcing CNI (Calico / Cilium).** See §3.1.

---

## §1 What changed (read this if you know the old runbook)

The `agentops-worker-browser` Deployment was, per the v2.1 runbook §2.7, a "queue consumer making HTTP callbacks, no probes/Service/PDB → SPOF". In reality it was **vestigial/dead** (no Service, no bound port, an in-process `asyncio.Queue` no remote caller could feed). This feature **repurposes it** into a **Playwright `run-server` browser pool**:

| Aspect | Before (vestigial) | After (this feature) |
|---|---|---|
| Entrypoint | `python -m services.runtime.browser_worker` (idle queue) | `playwright run-server --host 0.0.0.0 --port 9333` |
| Service | none | **ClusterIP `agentops-worker-browser:9333`** |
| Probes | `pgrep python` (always-true) | **`tcpSocket:9333`** (real) |
| Image | stale `agentops-browser-worker:dev` (playwright 1.49.1) | **`agentops-worker:dev`** (1.59.0, correct chromium) |
| Secrets mounted | shared `-secret` (vault key + token) | **none** (least privilege — it decrypts nothing) |
| NetworkPolicy | none (not even selected) | **dedicated, ingress = API only** |
| Runs as | UID 1000 | **root** (browsers live in root's `/root/.cache`; see §3.3) |
| What it does | nothing | API `chromium.connect(ws://…:9333/)` per session → isolated context |

**The API and Temporal worker images are unchanged in topology** — they gain a flag-gated code path. The record/replay Chromium moves OFF the API event loop onto the pool **only when the flag is ON**.

---

## §2 Architecture (1 paragraph)

When `recording_isolation_enabled=true` and a pool endpoint is configured, the API/worker `chromium.connect("ws://agentops-worker-browser:9333/")` per record/replay session and run it in an **isolated browser context on the pool**, instead of launching Chromium in-process. Concurrency becomes **per-tenant** (counted atomically in the Postgres `recording_sessions_live` registry via a per-tenant advisory lock) instead of the legacy global cap of 1. The decrypted login `storage_state` (cookies) is pushed from the API to the pool over the in-cluster ws (the pool itself **never** decrypts — it has no vault key). Flag OFF → the legacy in-process path is used unchanged.

---

## §3 Infra prerequisites (MUST be true before enabling)

### §3.1 ⚠️ CNI + NetworkPolicy — HARD GATE (verified live 2026-06-15)
The pool runs stock `playwright run-server` which is **UNAUTHENTICATED**. The only thing stopping any pod from connecting (and driving a credential-bearing browser → SSRF) is the NetworkPolicy `agentops-worker-browser` (ingress restricted to `app=agentops-api` in namespace `ho-agentops`) + the API's egress allow to the pool.

**The CNI must support the FULL NetworkPolicy spec (podSelector in ingress/egress).** Verified empirically on the live cluster:
- **kind's `kindnet` ENFORCES NetworkPolicy but only COARSELY.** It correctly blocks cross-namespace traffic, but it **fails to honour the same-namespace `podSelector` allow** — it blocked the legitimate `app=agentops-api → pool:9333` connection in every form tested (podSelector-only, namespaceSelector+podSelector, even namespaceSelector-only). Net effect on kind: **with the pool NetworkPolicy present, the API cannot reach the pool → the feature falls back to in-process.**
  - **On kind this is harmless** because the **flag is OFF by default** → the API never connects to the pool.
  - **To actually run the feature on a kindnet cluster:** disable the pool policy — `helm upgrade agentops-worker … --set browserWorker.networkPolicy.enabled=false` — then the API reaches the pool (DEMONSTRATED: `BrowserSession.start()` from the api pod returned `_pooled=True` over the in-cluster network). The dev cluster is single-tenant/trusted, so this is acceptable for dev.
- **staging/prod:** install **Calico or Cilium** (full-spec policy CNI) **before** enabling the flag, and keep `browserWorker.networkPolicy.enabled=true`. There the api-only `podSelector` policy is enforced correctly. Confirm: from a non-API pod, `nc -zv agentops-worker-browser 9333` must **fail**; from the API pod it must **succeed**.

```bash
kubectl get pods -n kube-system -o name | grep -Ei 'calico|cilium'   # required non-empty in staging/prod
kubectl get pods -n kube-system -o name | grep -i kindnet            # kind → coarse policy; see above
```

### §3.2 Image build + version parity — HARD GATE
The pool uses the **`agentops-worker` image** (built from `infra/docker/worker.Dockerfile`, which runs `playwright install chromium` at the pinned version). The client (API) and the server (pool) **must run the same Playwright major.minor** (1.59.0 today) — `chromium.connect()` refuses a version mismatch.
- CI must build `agentops-api` and `agentops-worker` from the **same `services/requirements.txt`** (same `playwright==` pin) so versions match.
- Do **not** reintroduce a separate `agentops-browser-worker` image (the old one was playwright 1.49.1 → broke against the 1.59.0 driver).
- Add a CI guard: assert the Playwright version in the api image == worker image.

### §3.3 (Pre-prod gate) Pool runs as root
The pool currently runs `run-server` as **root** (the worker image installs browsers under root's `/root/.cache`; UID 1000 would look in `/.cache` and find nothing). It is otherwise hardened (drop ALL caps, seccomp RuntimeDefault, writable rootfs only). To run non-root, set `PLAYWRIGHT_BROWSERS_PATH` to a UID-1000-readable path in `worker.Dockerfile` (affects the Temporal worker's replay too → test). **Tracked as a pre-prod-enable gate (§6).**

### §3.4 No new stateful deps
- **Postgres:** the additive `recording_sessions_live` table is created idempotently on api+worker boot (under the existing migration advisory lock `0x41474F50`). No manual DDL.
- **Redis:** NOT used by this feature.
- **Vault key:** unchanged — api+worker still need `AGENTOPS_VAULT_KEY`; the **pool does not** (removed).

---

## §4 Deploy procedure (CI/CD)

The feature is in the `agentops-api` and `agentops-worker` Helm charts. **Deploying with the flag OFF is a no-op behaviour change.**

```bash
# 1. Build + push images (use IMMUTABLE tags in CI — see the gotcha below)
docker build -t <registry>/agentops-api:<git-sha>     -f infra/docker/api.Dockerfile .
docker build -t <registry>/agentops-worker:<git-sha>  -f infra/docker/worker.Dockerfile .
docker push <registry>/agentops-api:<git-sha>
docker push <registry>/agentops-worker:<git-sha>

# 2. Helm upgrade (per env overlay). The new chart objects render automatically:
#    - agentops-worker: browser Deployment (run-server) + browser Service + browser NetworkPolicy
#    - agentops-api:    configmap entries AGENTOPS_RECORDING_ISOLATION_ENABLED + AGENTOPS_BROWSER_POOL_WS_ENDPOINT
helm upgrade --install agentops-worker infra/helm/agentops-worker \
  -f infra/helm/values-<env>.yaml --set browserWorker.image.tag=<git-sha> --wait
helm upgrade --install agentops-api    infra/helm/agentops-api \
  -f infra/helm/values-<env>.yaml --set image.tag=<git-sha> --wait

# 3. Migrations apply automatically on api+worker boot (advisory-lock serialized).
#    Verify the new table exists:
kubectl exec -n <infra-ns> <postgres-pod> -- \
  psql -U <user> -d agentops -tAc "\dt recording_sessions_live" | grep -q recording_sessions_live && echo OK
```

### ⚠️ Deploy gotchas (hit twice during build — do not skip)
1. **Mutable image tags don't roll pods on code-only changes.** With `tag: dev`/`latest` (kind uses `:dev`, prod uses `:latest`), `helm upgrade` sees no spec change when only the image *content* changed → **pods keep the old code**. Either (a) use **immutable git-sha tags** (recommended — `helm upgrade --set image.tag=<sha>` forces a roll), or (b) `kubectl rollout restart deploy/agentops-api deploy/agentops-worker -n <ns>` after the upgrade.
2. **A migration change needs BOTH api and worker rebuilt + rolled** — both run the migration chain on boot. Restart both, or the worker boots on stale schema.
3. **A config-only change (configmap) DOES roll the api** (checksum annotation), but a worker code change does not auto-roll the browser pool unless its template changed.

---

## §5 Enabling the feature (the flag flip)

Default is OFF. To turn it ON for an environment, override in that env's values overlay (`infra/helm/values-<env>.yaml`) — **do NOT** change the chart defaults:

```yaml
# infra/helm/values-<env>.yaml  (agentops-api overlay)
recording:
  isolationEnabled: "true"                              # the flip (string, quoted)
  poolWsEndpoint: "ws://agentops-worker-browser:9333/"  # already the chart default; override only if cross-namespace

# agentops-worker overlay — size the pool for expected concurrency
browserWorker:
  replicaCount: 3        # N pool pods (each runs one run-server)
  maxClients: 16         # concurrent connect()s per pod (admission control)
  resources:
    requests: { cpu: 250m, memory: 512Mi }
    limits:   { cpu: 1,    memory: 2Gi }   # ~per-Chromium headroom
  networkPolicy:
    allowFromApp: agentops-api   # who may connect (default already agentops-api)
```

Per-tenant caps live in the api config (env-tunable `AGENTOPS_MAX_RECORDINGS_PER_TENANT` / `AGENTOPS_MAX_TEST_RUNS_PER_TENANT`, defaults 3 / 5).

Apply: `helm upgrade … -f values-<env>.yaml --wait` then (mutable tag) `kubectl rollout restart deploy/agentops-api`.

**Rollback is instant:** set `isolationEnabled: "false"` + roll the api → record/replay revert to the in-process path. No data migration, no pool teardown required.

---

## §6 Pre-prod-enable gates (close BEFORE enabling in a shared/prod namespace)

These are documented in the spec §8 (Reviewer Log Pass 2). They are **harmless while the flag is OFF**; they are required before the feature is trusted ON in a multi-tenant/prod cluster:

| Gate | Why | Owner |
|---|---|---|
| **CNI enforces NetworkPolicy** (§3.1) | the pool is unauthenticated; ingress policy is the only access control | DevOps |
| **Non-root pool** (§3.3) | defence in depth for credential-bearing browsers | Backend (Dockerfile) |
| **R-2 test-run per-tenant cap** | test-run/login-capture still use the global cap=2 | Backend |
| **R-6 sticky WS across API replicas** | live WS keys off in-RAM state → correct only at api `replicaCount=1` (the SSE-bus pin) | Backend |
| **R-9 Prometheus metrics** | active-sessions / connect-latency / GC-reap before scale load-test | Backend |
| **Closing-row GC sweep** | rows can stick at `status='closing'` if the reaper dies mid-pass | Backend |

---

## §7 Verification / smoke test

After deploy (flag OFF) — confirm nothing broke:
```bash
kubectl get pods -n <ns> -l app=agentops-api -l app=agentops-worker-browser   # all 1/1
kubectl exec -n <ns> deploy/agentops-api -c api -- \
  python -c "import urllib.request;print(urllib.request.urlopen('http://localhost:8000/health',timeout=5).read())"
kubectl get netpol agentops-worker-browser -n <ns>                            # policy present
```

After enabling (flag ON) — prove the pool path works:
```bash
# 1. Pool reachable + a connect works (from a debug pod in the API's identity, or port-forward in dev):
kubectl port-forward -n <ns> svc/agentops-worker-browser 19333:9333 &
python - <<'PY'
import asyncio
from playwright.async_api import async_playwright
async def m():
    async with async_playwright() as p:
        b = await p.chromium.connect("ws://localhost:19333/", timeout=30000)
        ctx = await b.new_context(); pg = await ctx.new_page()
        await pg.set_content("<h1 id=t>ok</h1>"); print("POOL OK:", await pg.text_content("#t"))
        await b.close()
asyncio.run(m())
PY

# 2. Concurrent record proof (the real value) — 3 users record at once, registry shows 3 active,
#    4th hits the per-tenant 429. (See the spec §5 Verification + the BE load-test for the script.)
#    Quick DB check during a real concurrent session:
kubectl exec -n <infra-ns> <postgres-pod> -- psql -U <user> -d agentops -c \
  "SELECT tenant_id, kind, count(*) FROM recording_sessions_live WHERE status='active' GROUP BY 1,2;"
```

After enabling — confirm the NetworkPolicy actually blocks (only meaningful with an enforcing CNI):
```bash
# from a NON-api pod → must FAIL:
kubectl run np-test --rm -it --image=busybox -n <ns> -- nc -zv agentops-worker-browser 9333   # expect: failed/timeout
```

---

## §8 Monitoring / what to watch

- **Pod health:** `agentops-worker-browser` pods 1/1 (tcpSocket:9333). A crash → restart; watch restart count.
- **Registry leak:** `SELECT count(*) FROM recording_sessions_live WHERE status='active'` should track real live sessions and return to ~0 when idle. A growing count with no active users = a GC/teardown bug (the reaper runs every 60s; idle timeout `AGENTOPS_RECORDING_IDLE_TIMEOUT_SECONDS` default 600s).
- **`status='closing'` rows** that never disappear = the reaper died mid-pass (pre-prod gate).
- **Per-tenant 429s** (`RECORDING_BUSY`) = the per-tenant cap is being hit → raise `max_recordings_per_tenant` or pool size.
- **Pool saturation:** connect timeouts / `maxClients` rejections → add pool replicas.
- (Pre-prod gate R-9) once metrics land: active-sessions gauge, connect-latency histogram, GC-reap counter on `/metrics`.

---

## §9 Security notes

- **Credential transit:** decrypted `storage_state` (login cookies) transits the API→pool ws and lives in a browser context on a **shared** pool process. The ws is **ClusterIP-only** (never exposed outside the cluster). Two tenants' contexts on one pool process are isolated at the Playwright-context level (separate cookie jars), NOT OS-level — accept this in the threat model, or use the pod-per-session Phase-2 variant for OS isolation.
- **Pool is unauthenticated** → NetworkPolicy is the access control (§3.1). The pool holds **no vault key / no internal token** (least privilege).
- **Tenant isolation** is unchanged from the in-process path: it comes only from the verified Keycloak `chain` claim (fail-closed); the registry is used for routing/cap-counting, never for an auth decision; `recording.manage` is still enforced at every HTTP + WS edge.
- The dev `secret.yaml` (vault key + KC client secrets) stays **gitignored**; prod uses the secrets pipeline (`secrets-architecture.md`).

---

*Questions → Backend owner of the feature. This handoff supersedes the browser-worker description in `production-deployment-runbook.md` §2.7 for any environment where this feature is deployed.*
