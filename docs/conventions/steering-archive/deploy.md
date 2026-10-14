---
inclusion: always
---

# Deploy Rules — Local kind redeploy + E2E (frt-aix-bo)

> **Hard rule** — Loaded mỗi session. Runbook thao tác cho local kind; mục §0 là anti-pattern BLOCK.
> **TL;DR:** Default `./scripts/deploy-fast.sh` cho local kind redeploy. Build < 5s, full redeploy API+UI+worker < 60s khi image cache ấm.
>
> **Ngăn lỗi:** E2E bằng `uvicorn`/`pytest` đơn lẻ → false-pass (bypass ingress/SSE/Temporal/MinIO/auth); ship `node_modules` 500MB; route đăng ký kèm `/api/` → unreachable sau ingress-strip; quên revert `AGENTOPS_DEV_AUTH=1`.

## 0. Anti-pattern CẤM (BLOCK)

- ❌ **E2E bằng `uvicorn services.api.app:app` / `kubectl port-forward` / chỉ `pytest`** — bypass ingress + SSE bus + Temporal + MinIO + auth → false-pass (đúng cách route `/api/ai/*` mismatch lọt qua Stage-5 test). E2E **luôn** qua kind cluster (§11).
- ❌ **Test trước khi `deploy-fast.sh`** — pod vẫn chạy image cũ tới khi restart.
- ❌ **Đăng ký route kèm prefix `/api/`** — ingress strip `/api(/|$)` → unreachable. Đăng ký KHÔNG prefix; FE gọi với BASE=`/api` (§4).
- ❌ **Thiếu `.dockerignore` ở repo root** — `services/ui/node_modules` (~500MB) lọt vào image API/Worker (§3).
- ❌ **Để `AGENTOPS_DEV_AUTH=1` qua merge** — dev auth trong môi trường prod-like = **P0 security finding**. Revert ngay sau debug (§11.3).
- ❌ **`helm upgrade --wait`** khi chỉ đổi code (không đổi values/template) — block tới timeout, trông như hang. Dùng `kubectl rollout restart` (§5).
- ❌ **Live-patch config trên cluster CI (fpt-cloud) mà KHÔNG mirror vào DevOps `env.ci` source** — `env.ci` (repo `ci-configuration/bo/*.git`) là source of truth; mọi `kubectl patch`/`set env` bị **revert khi redeploy** → lỗi tái diễn (đã lặp lại 2 lần với browser-pool `:80`→`:9333`). Sửa live PHẢI đẩy cùng lúc vào `env.ci` (§12).

## 1. Local k8s = kind cluster `ho-agentops`

- Cluster bootstrap once via `kind create cluster --config infra/kind/cluster.yaml`.
- Infra (Postgres, Keycloak, Temporal, MinIO, OTel, Ingress) installed via `infra/helm/bootstrap/install-all.sh` once. Don't reinstall unless infra changed.
- App services (`agentops-api`, `agentops-ui`, `agentops-worker`, `agentops-worker-browser`) are Deployments managed by Helm releases of the same name.

## 2. Fast redeploy (DEFAULT)

```bash
./scripts/deploy-fast.sh                 # all 3 services in parallel
./scripts/deploy-fast.sh api             # just API
./scripts/deploy-fast.sh api ui          # API + UI
./scripts/deploy-fast.sh --helm api      # use helm upgrade (only if values.yaml/chart changed)
FAST_NO_BUILD=1 ./scripts/deploy-fast.sh # skip docker build, just rollout-restart pods
```

What it does:
1. **BuildKit on** (`DOCKER_BUILDKIT=1`) — layer cache reused; only changed layers rebuild.
2. **Build + load + rollout in parallel** across services — single-service `--helm` path falls back to `helm upgrade --wait`.
3. Default `kubectl rollout restart` (skips Helm template re-render). Use `--helm` only when values.yaml or chart template changed.
4. Progress shown (no `-q` suppression). Each phase timed so regressions are visible.

## 3. Required: `.dockerignore` at repo root

**Without it, `services/ui/node_modules` (~500 MB) gets copied into API/Worker images** — every rebuild ships dead weight, and `kind load` of a 4 GB image takes minutes.

Keep these patterns excluded:
- `services/ui/node_modules`, `services/ui/dist`, `services/ui/test-results`
- `**/__pycache__`, `**/.pytest_cache`, `**/.ruff_cache`, `**/.hypothesis`
- `**/.venv`, `services/tests/`, `services/tmp/`, `tmp/`
- `.git/`, `docs/`, `*.md`, `.kiro/`, `.claude/`

Add new exclusions when introducing new dev artifacts. Verify size after edits: `docker images | grep agentops`.

## 4. Routing convention (Ingress strips `/api/`)

The nginx ingress rewrites `/api(/|$)(.*)` → `/$2`. So:
- ✅ Backend route `@app.post("/ai/draft-workflow")` ← FE calls `/api/ai/draft-workflow` (with BASE=`/api`)
- ❌ Backend route `@app.post("/api/ai/draft-workflow")` ← unreachable through ingress (becomes `/ai/...` after rewrite, but registered as `/api/ai/...`)

When adding endpoints reachable via UI:
- **Always register without `/api/` prefix in the route decorator.**
- FE always calls with leading `/` (BASE prepends `/api`).
- Test through ingress: `curl -sk https://agentops.test/api/<your-path>` and verify backend log shows the stripped path.

The `/healthz` route is registered without prefix and has its own ingress path — special case.

## 5. Helm `--wait` is a footgun

`helm upgrade --wait --timeout 3m` blocks until rollout fully completes. If the image is still loading into kind containerd OR a probe is slow, you wait the full 3 minutes (looks like a hang).

Use `helm upgrade` only when:
- `values.yaml` changed (env vars, resources, replicas, ingress)
- A template file changed (manifest shape changed)

Otherwise: `kubectl rollout restart deployment/<name>` is faster (skips re-templating, surfaces rollout progress immediately).

## 6. Dockerfile speed rules

**API + Worker images are ~3.5 GB** because they bundle Playwright Chromium (~1.3 GB layer). This is unavoidable — the API serves a live browser-streaming WebSocket endpoint for portal capture.

To keep rebuilds fast despite the size:
1. **Layer order matters.** Heavy layers (apt deps, pip install, playwright install) MUST come BEFORE `COPY services /app/services`. Code changes only invalidate the small COPY layer (~30 MB), not the chromium layer.
2. **Pin `services/requirements.txt` first** — the COPY for requirements goes BEFORE pip install. Editing other files doesn't bust the pip layer.
3. **Don't add new heavy deps casually.** Each new system package or pip dep that requires a binary download adds time to first-build. If you add presidio/spacy/etc., expect first build to take 5+ minutes (cached after).

## 7. When deploy genuinely hangs

Diagnosis order:
1. `docker ps` — is build actually running? (`docker build -q` hides progress; `deploy-fast.sh` doesn't quiet)
2. `kind get nodes` — is the kind node up?
3. `kubectl get pods -n ho-agentops` — any Pending/CrashLoopBackOff?
4. `kubectl describe pod <name> -n ho-agentops` — Events tail shows ImagePullBackOff or readiness probe failure
5. `kubectl logs <pod> -n ho-agentops --previous` — last crash output
6. `kubectl logs deployment/agentops-api -n ho-agentops --tail=50` — request log; 404 vs 500 vs 401 distinguishes ingress / route / auth issues

## 8. Pre-flight checklist before deploy

- [ ] `.dockerignore` exists at repo root
- [ ] Docker Desktop is running (`docker info` works)
- [ ] kind cluster up (`kind get clusters` lists `ho-agentops`)
- [ ] Namespace exists (`kubectl get ns ho-agentops`)
- [ ] Helm releases installed (`helm list -n ho-agentops` shows `agentops-{api,ui,worker}`)
- [ ] If new env vars added → use `--helm` flag (rollout-restart won't pick them up)
- [ ] If new ingress path added → use `--helm` flag

## 9. Rollback

If a fast redeploy ships a broken image:
```bash
kubectl rollout undo deployment/agentops-api -n ho-agentops
# Or roll back to a specific revision:
kubectl rollout history deployment/agentops-api -n ho-agentops
kubectl rollout undo deployment/agentops-api -n ho-agentops --to-revision=<N>
```

For helm-managed config changes: `helm rollback agentops-api <REVISION> -n ho-agentops`.

## 10. CI/Production deploy (out of scope here)

Production uses GitOps via `scripts/deploy/deploy-prod.sh` + `scripts/deploy/preflight.sh`. Don't run those locally — they target real clusters with ExternalSecrets, real Keycloak realm, real S3 buckets.

This file is **local dev only**. For prod runbooks see `docs/devops-deployment/production-deployment-runbook.md`.

## 11. End-to-end testing on local k8s

**E2E testing always goes through the local kind cluster.** Don't try to E2E-test by running `uvicorn` standalone — the SSE bus, Temporal worker, MinIO and Keycloak are all in-cluster, and bypassing them gives a false-pass.

### 11.1 Before any E2E run — redeploy first

Code changes don't show up in pods automatically. Always deploy before testing:

```bash
./scripts/deploy-fast.sh                  # all 3 services in parallel (~30s warm)
./scripts/deploy-fast.sh api              # only API changed
./scripts/deploy-fast.sh api ui           # API + FE
./scripts/deploy-fast.sh --helm api       # values.yaml or chart template changed
FAST_NO_BUILD=1 ./scripts/deploy-fast.sh  # already-loaded image, just restart pods
```

`./scripts/deploy.sh` (older script) is fine but slower because it serialises and uses `helm upgrade --wait`. Prefer `deploy-fast.sh`.

### 11.2 E2E checklist

After redeploy, verify each layer top-down before declaring "running":

```bash
# 1. Pods all Running, no recent restarts
kubectl get pods -n ho-agentops --no-headers | grep -v Terminating

# 2. Routing health (UI + API + ingress)
curl -sk -o /dev/null -w "%{http_code}\n" https://agentops.test/api/healthz
curl -sk -o /dev/null -w "%{http_code}\n" https://agentops.test/

# 3. New endpoints reachable through ingress (route exists if NOT 404)
curl -sk -o /dev/null -w "%{http_code}\n" -X POST https://agentops.test/api/<your-path> \
  -H "Content-Type: application/json" -d '{}'
# 401/403 → route exists, RBAC working ✓
# 404         → route mismatch (check ingress strips `/api/`, see §4)
# 5xx         → backend bug; check `kubectl logs deployment/agentops-api`

# 4. DB connection + new tables exist
kubectl exec -n ho-agentops deployment/agentops-api -- python -c "
import os, psycopg
conn = psycopg.connect(os.environ['AGENTOPS_DB_URL'])
cur = conn.cursor()
cur.execute('SELECT count(*) FROM <your_new_table>')
print(cur.fetchone()[0])"

# 5. Modules importable from running pod (catches packaging bugs)
kubectl exec -n ho-agentops deployment/agentops-api -- python -c "from services.runtime.<your_module> import *; print('OK')"

# 6. Error logs sạch
kubectl logs -n ho-agentops deployment/agentops-api --tail=100 \
  | grep -iE "error|critical|traceback|exception" | grep -v "InsecureKeyLength"
```

### 11.3 Authenticated E2E (full UI flow)

Production helm values set `AGENTOPS_DEV_AUTH=0` — dev tokens are rejected by JWT signing-key check. To exercise the full auth path:

- **Browser flow:** open `https://agentops.test/login`, log in via Keycloak with realm users (see `infra/keycloak/realm-export.json` for seeded test users), then navigate to Builder/RunDetail/Approvals to manually validate AI features.
- **API flow with real JWT:** obtain a token via Keycloak password-grant (or use `kubectl port-forward svc/keycloak ...` and POST to `/realms/ho-agentops/protocol/openid-connect/token`), then call AI endpoints with `Authorization: Bearer <jwt>`.
- **Bypass-auth flow (debug only):** patch the deployment to set `AGENTOPS_DEV_AUTH=1`, then dev tokens work. **Revert before any merge** — dev auth in prod-like env is a P0 security finding.

```bash
# Temporarily enable dev auth (debug only)
kubectl set env deployment/agentops-api -n ho-agentops AGENTOPS_DEV_AUTH=1
kubectl rollout status deployment/agentops-api -n ho-agentops

# … run E2E tests …

# REVERT immediately
kubectl set env deployment/agentops-api -n ho-agentops AGENTOPS_DEV_AUTH-
kubectl rollout status deployment/agentops-api -n ho-agentops
```

### 11.4 Synthetic-data E2E for AI features

For AI features (M1 demo path), `AGENTOPS_AI_SYNTHETIC_ONLY=true` enforces the dataset gate. To exercise R4/R5 narratives without real customer data:

- Use templates loaded from `templates/finance.tax_reconciliation.v2.json` with the synthetic sample under `sample_data/`.
- Call submission with `metadata={"dataset_kind": "synthetic", ...}` (the dataset gate rejects `production` while flag is true).
- Verify narrative emitted: `kubectl exec deployment/agentops-api -- psql ... -c "SELECT event_type, payload_json->>'feature' FROM audit_events WHERE event_type LIKE 'ai.narrative.%' ORDER BY created_at DESC LIMIT 5"`

### 11.5 What NOT to do

- ❌ Don't `uvicorn services.api.app:app` locally to test — bypasses ingress, SSE bus, real Temporal, real MinIO.
- ❌ Don't trust `pytest` alone for E2E — TestClient + mocked LLM is insufficient to catch ingress/auth/networking bugs (which is exactly how the `/api/ai/*` route mismatch slipped past Stage 5 tests).
- ❌ Don't skip `./scripts/deploy-fast.sh` after a code change — pod still runs the old image until restarted.
- ❌ Don't test against `localhost:8000` via `kubectl port-forward` for full E2E — the FE talks to ingress; auth headers and CORS behave differently.


## 12. CI config (fpt-cloud) — DevOps `env.ci` is the SINGLE SOURCE OF TRUTH

> **Hard rule** — sinh ra từ sự cố lặp lại: browser-pool WS endpoint `:80`→`:9333`
> đã fix LIVE 1 lần (chỉ trên `agentops-api` configmap) nhưng KHÔNG đẩy vào source →
> redeploy revert → record chết lại. Bài học: **live patch = ephemeral trên CI.**

### 12.1 Bối cảnh
- Cluster CI = `fke-ci-finops-agent` (fpt-cloud), ns `ho-agentops`. Kubeconfig ở `env-ci/` (gitignored).
- App config KHÔNG nằm trong helm values của repo này — nó ở **DevOps GitOps repos**:
  `https://git2.fptshop.com.vn/devops-common/ci-configuration/bo/ho-agentops-{api,ui,worker,browser-worker}.git`, mỗi repo 1 file **`env.ci`** (map ConfigMap `.data`).
- Pipeline render `env.ci` ra **cả ConfigMap lẫn một số direct-env** trên Deployment. **Direct-env thắng `envFrom` ConfigMap** — nên khi sửa 1 key mà thấy pod không đổi, kiểm tra `kubectl get deploy … -o json` xem có `env:` literal override không (đã gặp với `AGENTOPS_KEYCLOAK_INTERNAL_URL`, `AGENTOPS_BROWSER_POOL_WS_ENDPOINT`).

### 12.2 Quy tắc BẮT BUỘC khi sửa CI config
1. **Mọi `kubectl patch configmap` / `kubectl set env` trên cluster CI PHẢI đi kèm** một commit sửa cùng key trong `ci-configuration/bo/<service>.git:env.ci` (push `main`). Live patch một mình = nợ, sẽ revert.
2. Sửa ĐÚNG service tiêu thụ key, không chỉ 1 service. Ví dụ: browser-pool WS endpoint được dùng bởi **worker** (recording replay) — sửa api thôi là vô nghĩa cho record.
3. Sau khi sửa: verify cả (a) ConfigMap `.data`, (b) direct-env trên Deployment (`kubectl set env` nếu có override), (c) pod env thật (`kubectl exec … -- sh -c 'echo $KEY'`).

### 12.3 Key hay bị drift (kiểm tra khi có sự cố)
- `AGENTOPS_BROWSER_POOL_WS_ENDPOINT` → PHẢI `ws://agentops-browser-worker.ho-agentops.svc.cluster.local:9333/` (service chỉ expose 9333; `:80` = timeout → in-process fallback → record lỗi).
- `AGENTOPS_KEYCLOAK_{ISSUER,JWKS_URL,INTERNAL_URL}` → realm shared `ain-dev` (không phải `ho-agentops` — realm đó đã decommission).

### 12.4 Anti-pattern (BLOCK)
- ❌ Fix live rồi coi như xong — không đẩy `env.ci` → tái diễn ở lần redeploy kế.
- ❌ Chỉ sửa configmap khi Deployment có direct-env override cùng key (override thắng → không có tác dụng).
- ❌ Sửa nhầm/thiếu service (api vs worker) — xác định component tiêu thụ key trước.
