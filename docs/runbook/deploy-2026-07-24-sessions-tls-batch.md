# DevOps Deploy Runbook — sessions/trial/TLS batch (2026-07-24)

> **Owner:** DevOps · **Target:** `ci` cluster (fpt-cloud, `fke-ci-finops-agent`, ns `ho-agentops`)
> **`ci` HEAD:** `dd74478c` · **Senior review:** APPROVED (0 P0/P1) · **Security scan:** CLEAN
>
> Deploy the batch of MRs merged this session. **TL;DR — trigger CI deploy for 3 services:
> `agentops-api`, `agentops-ui`, `agentops-worker`. NOT `agentops-browser-worker`.**
> One optional env var (`AGENTOPS_BROWSER_IGNORE_HTTPS_ERRORS`) to unblock recording on CI.

---

## 1. What merged

| MR | Feature | Ledger |
|----|---------|--------|
| !388 | Trial-verdict invariant + intake adapter/provenance close-out | TD-0028/29/30/31/32 |
| !390 | Browser TLS **gated bridge** (`ignore_https_errors` behind a flag) | TD-0055 |
| !391 | Session **death-reason** per-row remediation + de-gate re-login | TD-0031 |
| !381 | AppShell account dropdown + sticky sidebar + a11y | — |
| !392 | Session **liveness probe** (success_pattern verdict + on-demand /probe) | TD-0052/0056 |
| !393 | Decision doc: Option A (trust FPT CA) for the durable TLS fix | TD-0054 |

(!389 was dropped — hardcoded `ignore_https_errors`, replaced by !390.)

---

## 2. Services to deploy — `agentops-api`, `agentops-ui`, `agentops-worker`

Derived from the file → runtime-pod mapping of the 44 changed files:

| Changed area | Runs in pod | Deploy |
|--------------|-------------|--------|
| `services/api/**` (routes_runs, routes_sessions, routes_teams_specs, teams_session_store, errors, error_handlers, config, config_infra, _intake_activate_bridge) | API | ✅ **agentops-api** |
| `services/ui/**` (AppShell, Sessions, TeamCreation, RunNew, DeadSessionsBanner, agentOpAdapter*, trial-errors, api.ts, i18n) | UI (static bundle) | ✅ **agentops-ui** |
| `services/runtime/browser_worker.py` (replay activities), `session_probe.py`, `session_reconcile.py` (called from Temporal replay) | Temporal worker | ✅ **agentops-worker** |
| `services/runtime/browser_session.py` (in-process live recording), `session_preflight.py`, `browser_context_opts.py`, `session_vault.py` | API **and** Worker (shared runtime import) | covered by api + worker |

### Why NOT `agentops-browser-worker`
The browser pool pod runs `playwright run-server` (its Dockerfile `CMD`) — a pure Chromium-over-WS server. **It does not import any of the changed Python.** `ignore_https_errors` is a **context-level** option sent by the CLIENT (api/worker) over the pool connection, so the pool needs no code change. → **browser-worker is NOT part of this deploy.**
(It will need a rebuild later ONLY for the durable CA-trust — Option A / TD-0054, §7.)

---

## 3. Config change (env.ci) — optional, to unblock recording NOW

The TLS **bridge** (TD-0055) is a **new env var, default OFF (fail-safe)**. Deploying the code alone does NOT change behavior — recording on CI keeps failing `ERR_CERT_AUTHORITY_INVALID` until the bridge is turned on (or the durable CA-trust lands).

To unblock CI recording immediately, set on the **api + worker** services (NOT browser-worker — it doesn't read the flag), via the DevOps GitOps source (`deploy.md §12` — **do NOT `kubectl set env` live-only, it reverts on redeploy**):

```
# ci-configuration/bo/ho-agentops-api.git  : env.ci
# ci-configuration/bo/ho-agentops-worker.git : env.ci
AGENTOPS_BROWSER_IGNORE_HTTPS_ERRORS=true
```

- This is a **NEW env var** → the deploy must refresh config (Helm values / ConfigMap), not just `rollout restart` (`deploy.md §8`).
- Prod / local: leave unset (default `false`). **Never enable in prod** (security posture — see §7).
- If you prefer to wait for the durable CA-trust (Option A, §7), skip this and recording stays blocked until then.

Verify the flag reaches the pod (direct-env can beat ConfigMap — `deploy.md §12.1`):
```bash
kubectl exec -n ho-agentops deploy/agentops-api -- sh -c 'echo $AGENTOPS_BROWSER_IGNORE_HTTPS_ERRORS'   # → true
```

No other new env vars in this batch (probe rate-limit uses the existing `check_tenant_limit`; cooldowns are code constants).

---

## 4. Deploy procedure

### 4.1 CI cluster (GitOps — normal path)
Merging to `ci` triggers the CI pipeline. Ensure it (re)deploys **api, ui, worker** from `ci@dd74478c`. If env.ci changed (§3), confirm the pipeline applies the new config (Helm), not just a pod restart.

### 4.2 Jenkins deploy jobs to trigger
Trigger the per-service CI deploy job for **exactly these three** (job names per your CI config — standard per-service deploy jobs):

| Service | Trigger | Note |
|---------|---------|------|
| `agentops-api` | deploy job for **api** | code + (if §3) new env var → use the config-refresh/Helm path |
| `agentops-ui` | deploy job for **ui** | static bundle rebuild |
| `agentops-worker` | deploy job for **worker** | code + (if §3) new env var |
| ~~`agentops-browser-worker`~~ | **skip** | no changed code runs here (§2) |

### 4.3 Local kind (if validating locally)
```bash
./scripts/deploy-fast.sh --helm api ui worker   # --helm because a new env var may be set (§3)
```

---

## 5. Post-deploy verification (per feature, on the cluster)

```bash
# 0. pods healthy
kubectl get pods -n ho-agentops --no-headers | grep -v Terminating
curl -sk -o /dev/null -w "%{http_code}\n" https://agentops.test/api/healthz   # or CI ingress host

# 1. Trial-verdict invariant (TD-0030) — edit a spec → both trial halves clear
#    (functional: open a team, edit an agent spec, confirm no stale red trial banner)

# 2. Session death-reason (TD-0031) — start a run with a dead session →
#    banner lists per-row reason + "Đăng nhập lại"/"Gắn phiên" CTA (not blanket "hết hạn")

# 3. Session liveness probe (TD-0056) — /sessions → per tile "Kiểm tra trạng thái cổng"
#    → toast alive/dead; new endpoint reachable (401/403 = route ok, 404 = route missing):
curl -sk -o /dev/null -w "%{http_code}\n" -X POST https://agentops.test/api/sessions/x/probe

# 4. TLS bridge (only if §3 enabled) — record a portal session → no ERR_CERT_AUTHORITY_INVALID:
kubectl logs -n ho-agentops deploy/agentops-worker --tail=200 | grep -i ERR_CERT   # expect empty
kubectl logs -n ho-agentops deploy/agentops-api    --tail=200 | grep -i ERR_CERT   # expect empty

# 5. AppShell (!381) — top-right avatar opens account menu; Sign out works; sidebar stays pinned on scroll

# 6. error logs clean
kubectl logs -n ho-agentops deploy/agentops-api --tail=200 | grep -iE "error|traceback|exception" | grep -v InsecureKeyLength
```

---

## 6. Rollback

Per service (independent):
```bash
kubectl rollout undo deployment/agentops-api    -n ho-agentops
kubectl rollout undo deployment/agentops-ui     -n ho-agentops
kubectl rollout undo deployment/agentops-worker -n ho-agentops
```
Config-only revert (bridge flag): set `AGENTOPS_BROWSER_IGNORE_HTTPS_ERRORS=false` (or remove) in the two `env.ci` sources + redeploy. All changes are additive/backward-compatible (new error `extensions`, new route, gated flag) — no schema migration, no data change.

---

## 7. Pending (separate, DevOps-owned) — durable TLS fix, Option A (TD-0054)

The bridge (§3) is interim. The **decided** durable fix is **Option A — trust the FPT proxy CA in the browser images** (see `docs/runbook/browser-tls-corporate-ca.md` §0 Decision; Option C egress-bypass was **rejected** — must keep DLP/egress-inspection for regulated finance/tax).

DevOps steps (that runbook §3–4/§6):
1. Obtain the FPT TLS-inspecting proxy CA cert → `infra/certs/fpt-proxy-ca.crt`.
2. Bake into **3 images** — `agentops-api`, `agentops-worker`, **and `agentops-browser-worker`** (NSS db + `update-ca-certificates` + `NODE_EXTRA_CA_CERTS`). *(This is the one time browser-worker IS rebuilt.)*
3. Verify on CI with the bridge flag **OFF** (recording succeeds on CA trust alone).
4. Flip `AGENTOPS_BROWSER_IGNORE_HTTPS_ERRORS=false` → close TD-0054 + TD-0055.

---

## 8. Summary card

- **Deploy now:** `agentops-api`, `agentops-ui`, `agentops-worker`.
- **Skip:** `agentops-browser-worker` (this batch).
- **Optional config:** `AGENTOPS_BROWSER_IGNORE_HTTPS_ERRORS=true` on api+worker `env.ci` to unblock recording.
- **Later (DevOps):** Option A CA-trust into 3 images (incl. browser-worker) → retire the bridge.
