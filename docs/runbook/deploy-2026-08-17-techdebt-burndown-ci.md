# DevOps Deploy Runbook — Tech-Debt Burndown → CI (2026-08-17)

> **Owner:** DevOps · **Target:** `ci` cluster (fpt-cloud, `fke-ci-finops-agent`, ns `ho-agentops`)
> **`ci` HEAD:** `575829f0` (merge of `chore/khoipd-techdebt-burndown`, 30 commits) · **Approved by:** KhoiPD (A)
> **Senior review:** APPROVED (0 P0/P1) · **Security scan:** CLEAN (0 BLOCK/WARN)
>
> **TL;DR** — Deploy 3 services: `agentops-api`, `agentops-ui`, `agentops-worker` (NOT `agentops-browser-worker` — it runs `playwright run-server`, imports none of the changed Python). Then work the numbered open items below. **§2 (TD-0142) is a hard blocker for the prod-style deploy pipeline — do it first.** Ledger = source of truth: `docs/techdebt/TECHDEBT.md`.

---

## 0. What merged + verification already done

Tech-debt burndown branch (187 files, +17.5k/-13.2k). Highlights by area:
- **api/runtime**: probe liveness + record-confirm gate (TD-0163), fail-loud replay (TD-0162), signed WS ticket (TD-0148), tenant isolation + session-store PG-only (TD-0083/0084/0085/0140), migration DDL hardening (TD-0122/0161/0081), log redaction (TD-0149), invocation-FK decouple + resilient roster (TD-0154/0160), config split (TD-0114/0112), /runs + routes_workflows splits (TD-0058/0041).
- **ui**: TeamCreation phase extraction 3449→1948 (TD-0092), api.ts domain split (TD-0082), query-key/accessor SoT (TD-0067/0071), trial-contract typing (TD-0044/0100/0101/0102).
- **CI-blocker fixes (this session):** probe batch `PROBE_UNAVAILABLE` regression (`session_outcome.py`), `test_sot_guard` allowlist, browser-ws characterization.

**Verified before merge (local):** FE `tsc` + **1827 vitest**; Playwright **smoke 26 + contracts 19**; backend **8520 passed** on real PG+pgvector — **0 net-new failures vs `ci`** (the 11 remaining reds all reproduce at clean `ci` HEAD — see §7); **local-kind E2E** of TD-0148 (mint+WS ticket auth) and TD-0163 (probe + record-confirm 409); senior-review APPROVED; security-scan CLEAN.

**NOT verifiable off-cluster (this runbook's §6):** owner-proxy multi-replica, live-portal probe, real failing-replay, nginx log-strip.

---

## 1. Deploy the 3 services

CI is **opt-in** (`RUN_CI=true`, never auto-created — `docs/devops-deployment/cicd-pipeline.md §1.1`). Trigger the pipeline / promotion for `ci` HEAD `575829f0`, services **agentops-api, agentops-ui, agentops-worker**.

Post-deploy smoke (top-down, `deploy.md §11.2`):
```bash
ctx="--context <ci-kubeconfig-context>"
kubectl $ctx get pods -n ho-agentops --no-headers | grep -v Terminating          # all Running, low restarts
curl -sk -o /dev/null -w "%{http_code}\n" https://<ci-host>/api/healthz            # 200
# new endpoints exist (401 = route+auth OK, NOT 404):
for p in "/v1/agents/a/recordings/r/stream-ticket" "/sessions/s/browser-ticket" "/sessions/s/probe"; do
  curl -sk -o /dev/null -w "$p %{http_code}\n" -X POST "https://<ci-host>/api$p" -H 'Content-Type: application/json' -d '{}'
done
# worker healthy (migrations applied clean — the old ON CONFLICT crash is fixed by this branch):
kubectl $ctx logs deployment/agentops-worker -n ho-agentops --tail=30 | grep -iE "Worker started|error|conflict"
```

---

## 2. [P1] TD-0142 — unblock `render-helm.sh` gate G4 (DEPLOY-PIPELINE BLOCKER)

**Symptom:** `scripts/deploy/render-helm.sh` (gate G4 of `deploy-prod.sh`) ALWAYS fails: all 3 charts render, then the script's `grep -R "…agentops.test…"` trips on the chart default `AGENTOPS_S3_EXTERNAL_URL: "http://s3.agentops.test"` (+ the S3 ingress annotation host) in `infra/helm/agentops-api/values.yaml`. No script overrides this key → the prod-style pipeline cannot pass G4. **Pre-existing, not introduced by this branch.**

**Fix (DevOps decision — pick one):**
- (a) Override in `render-helm.sh` / `deploy-prod.sh`: set `env.AGENTOPS_S3_EXTERNAL_URL` + the S3 ingress host to the real CI/prod value, OR
- (b) Remove `agentops.test` from chart defaults and require the value be passed (fail-fast in the template if missing).

**Verify:**
```bash
bash scripts/deploy/render-helm.sh          # must exit 0 (G4 passes) with the CI-shaped values
```
**Rollback:** revert the values/script change; G4 returns to its current (blocking) state.

---

## 3. [P1/P2] TD-0055 + TD-0111 + TD-0110/0126 — `env.ci` CI-only config

> **Hard rule (`deploy.md §12`): `env.ci` in the DevOps GitOps repos is the SINGLE SOURCE OF TRUTH.** A live `kubectl set env`/`patch` alone **reverts on redeploy** — every change below MUST be committed to the matching `ci-configuration/bo/*.git:env.ci` and pushed. Repos: `git2.fptshop.com.vn/devops-common/ci-configuration/bo/ho-agentops-{api,worker,browser-worker}.git`.

### 3.1 Environment + dev-auth (SECURITY — TD-0110/0126)
- Confirm `AGENTOPS_ENVIRONMENT` on the CI cluster is a value `config_infra.classify_environment` maps to **`ci`** (NOT a development value). The dev-auth guard is an **allowlist** (`DEVELOPMENT_ENVIRONMENTS`) — dev tokens are accepted ONLY in dev environments; `ci`/`prod`/`staging`/unknown all **refuse**. 
- **Verify `AGENTOPS_DEV_AUTH` is effectively OFF** (dev-auth in a prod-like env = P0):
```bash
kubectl $ctx exec deployment/agentops-api -n ho-agentops -- sh -c 'echo env=$AGENTOPS_ENVIRONMENT dev_auth=$AGENTOPS_DEV_AUTH'
# then confirm a dev token is REJECTED by the API (401), and only a real Keycloak (realm ain-dev) JWT is accepted.
```

### 3.2 TLS bridge flag (TD-0055 — unblock recording on CI until the durable CA-trust lands)
The bridge `AGENTOPS_BROWSER_IGNORE_HTTPS_ERRORS` defaults **OFF (fail-safe, validate cert)**. Recording on CI fails `ERR_CERT_AUTHORITY_INVALID` (FPT TLS-inspecting proxy) until either this flag is ON **or** the CA is trusted (§6). To unblock now, set on **api + worker** (`browser_context_opts` reads it in both; the pool pod does not):
```
# ho-agentops-api.git:env.ci  AND  ho-agentops-worker.git:env.ci
AGENTOPS_BROWSER_IGNORE_HTTPS_ERRORS=true
```
- This is a **NEW env var** → deploy must refresh ConfigMap/values (`--helm`), not just `rollout restart` (`deploy.md §8`). Watch for a **direct-env override** that beats `envFrom` (`deploy.md §12.1`).
- **NEVER set true in prod.** Remove once §6 (CA-trust) is verified.

### 3.3 Known drift keys to re-verify (`deploy.md §12.3`)
```
AGENTOPS_BROWSER_POOL_WS_ENDPOINT = ws://agentops-browser-worker.ho-agentops.svc.cluster.local:9333/   # :80 = timeout
AGENTOPS_KEYCLOAK_{ISSUER,JWKS_URL,INTERNAL_URL} → realm ain-dev (NOT ho-agentops)
```

### 3.4 TD-0111 — bypass-visibility alert
Wire an alert on the honour-bypass signal so an enabled bridge is always visible: metric `agentops_browser_tls_policy_total` is exposed by **api + worker** (`/metrics`); the **browser-worker has no `/metrics`** (TD-0139 — architecture decision pending). Alert if the bypass branch is honoured in prod.

---

## 4. [P1] TD-0054 + TD-0001 — durable TLS CA-trust + secrets to Vault (retire the bridge)

**TD-0054 (Option A, chosen by KhoiPD):** trust the FPT proxy CA **in the image** (keeps DLP/egress-inspection intact — regulated finance/tax). Escalate to get the proxy root CA cert, then bake into all 3 images (`infra/docker/api.Dockerfile`, `worker.Dockerfile`, `infra/browser-worker/Dockerfile`) via NSS db (`certutil -d sql:$HOME/.pki/nssdb`) + `update-ca-certificates` + `NODE_EXTRA_CA_CERTS`. Verify recording works on CI with the bridge flag **OFF**. Runbook detail: `docs/runbook/browser-tls-corporate-ca.md`. **When verified → set TD-0055 `AGENTOPS_BROWSER_IGNORE_HTTPS_ERRORS=false` in `env.ci` + flip ledger TD-0055 Done.**

**TD-0001 (P1 secrets):** `ANTHROPIC_API_KEY` + `AGENTOPS_S3_SECRET_KEY` are **plaintext** in ConfigMap `agentops-api-config` + `ho-agentops-api.git:env.ci`. Move to Vault (`bo-ci/...`) + ExternalSecret (ESO) like the worker; remove from configmap/env.ci; **rotate both keys** after migration (they must be considered exposed). See `docs/devops-deployment/secrets-architecture.md`.

---

## 5. [P2] TD-0089 — rotate local kind PG password (local only, low priority)

The local-kind PG password is a dictionary word matching the project token (noisy for secret scanners). Rotate to a random value in `infra/helm/bootstrap` values + secret; redeploy local; test harness reads it from the cluster secret. **Local dev only — no CI/prod impact.**

---

## 6. Cluster E2E — close the code-landed items (needs multi-replica CI + real portal)

These shipped in the merge but can only be **verified** on the real cluster (single-node kind can't reproduce). After §1–§3:

| Item | What to verify | How |
|------|----------------|-----|
| **TD-0163** | record-confirm probe blocks a dead session | Log into the UI (Keycloak `ain-dev`), pick a **genuinely expired** portal session, start a recording → expect **409 SESSION_NOT_ALIVE**; a live session → proceeds. |
| **TD-0162** | replay fails LOUD (no silent success) | Run a workflow whose fetch step replays a recording against a portal where it will fail (expired session / missing selector) → the run's fetch step must return `{ok:false, code:REPLAY_FAILED}`, NOT a success bundle. Check `agent_invocations` + run detail. |
| **TD-0148** | signed WS ticket across replicas | Scale api ≥3 replicas. Open RecordingStudio → confirm the stream WS authenticates via `?ticket=` **through the owner-proxy hop** (owner pod ≠ request pod), and the legacy `?token=` still works. Then **nginx access-log query-strip**: confirm ingress access logs do NOT contain `?token=`/`?ticket=` values (strip in the nginx ingress config / `env.ci`). |
| **TD-0164** | record-from-UI multi-replica | With ≥3 api replicas, record via UI through Keycloak → preview + step events + stop/discard work with **no 4012 loop** when requests land on a non-owner replica. |

Close each in the ledger with the CI session id as evidence (flip TD-0162/0163 In-progress→Done; TD-0148 In-progress→Done; TD-0164 Open→Done).

---

## 7. Pre-existing test reds (NOT from this branch — do not attribute to the deploy)

The PG-only local lane shows 11 reds that **reproduce identically at clean `ci` HEAD b87ce60c** (verified via worktree). Classify + confirm on the CI runner (pinned deps + full seed may make some green):
- **pandas 3.0.3 shape** (`string/list indices`): `runtime_proof/*` ×3, `test_intake_sampling` ×1 — check the CI-pinned pandas version.
- **seed-data dependent**: `test_diagnosis_goals_api` ×3 (bottlenecks/goals/evidence expect seeded metrics) — confirm CI seed job runs.
- **known reds** (documented in handoff): `test_run_step_io_log::test_step_io_log_persisted_and_handoff_chain`, `test_temporal_ai_generated` ×2.
- **load-flake**: `test_temporal_governance_gate::…escalate_approve_proceeds` — passes serially; ratchet under `-n auto` load (TD-0061/0065 class).

None block this deploy (branch adds 0 net-new). Track separately if the CI runner is also red.

---

## 8. Coordination — parallel branches on the remote

`git fetch` shows in-flight `origin/chore/dieppnn/*` branches touching **overlapping** TDs — notably `fix/dieppnn/team-creation-split` (overlaps TD-0092/0041, now in `ci`) and `chore/dieppnn/td0070-73-97` / `td0059-71-76`. They branched before this merge → **they will conflict when rebased onto the new `ci`**. Notify the owner (dieppnn) to rebase on `ci@575829f0` and reconcile the TeamCreation split before their MRs.

---

## 9. Rollback

```bash
# revert the whole burndown merge on ci (safe — it was a --no-ff merge commit):
git checkout ci && git revert -m 1 575829f0 && git push origin ci
# then redeploy the 3 services; or per-service pod rollback:
kubectl rollout undo deployment/agentops-api    -n ho-agentops --context <ci-ctx>
kubectl rollout undo deployment/agentops-ui     -n ho-agentops --context <ci-ctx>
kubectl rollout undo deployment/agentops-worker -n ho-agentops --context <ci-ctx>
```
For env.ci changes: revert the `env.ci` commit + redeploy (a live-only revert reverts on next redeploy).

---

## 10. Done-checklist

- [ ] §1 3 services deployed at `ci@575829f0`; smoke green (healthz 200, new endpoints 401, worker started clean).
- [ ] §2 TD-0142: `render-helm.sh` G4 passes.
- [ ] §3 TD-0055/0110/0111: `env.ci` has bridge flag (CI-only) + dev-auth confirmed OFF + drift keys correct; pushed to GitOps source.
- [ ] §4 TD-0054 CA-trust verified with bridge OFF → TD-0055 flag set false; TD-0001 secrets in Vault + rotated.
- [ ] §6 cluster E2E: TD-0163/0162/0148/0164 verified → ledger flipped Done.
- [ ] §8 dieppnn branches notified to rebase.
