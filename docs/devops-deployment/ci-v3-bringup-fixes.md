# AgentOS v3 on CI — why the pods crashed, what we patched, what DevOps must persist

> **Status 2026-10-20 (after the AgentOS team's interim patches): 6/6 pods Running.**
> In-cluster `healthz` returns 200 for api, bff, edge-gateway and ui-v2 (`/` and `/api/healthz`).
> The patches below are **live and temporary**. Jenkins/Helm redeploys and Vault syncs will undo them
> unless the "DevOps must persist" items are done. Tracked as TD-0611.

## Done by the AgentOS team

| What | Where | Persisted? |
|---|---|---|
| `env.ci` fixes: integer typo, every LLM tier on the H100, duplicate keys removed, core URL on Service port 80, bff port 3000, edge bind 8000, edge Keycloak issuer/JWKS | MRs into `main`: [api !1](https://git2.fptshop.com.vn/devops-common/ci-configuration/bo/agentos-api/-/merge_requests/1) · [worker !1](https://git2.fptshop.com.vn/devops-common/ci-configuration/bo/agentos-worker/-/merge_requests/1) · [bff !1](https://git2.fptshop.com.vn/devops-common/ci-configuration/bo/agentos-bff/-/merge_requests/1) · [edge-gateway !1](https://git2.fptshop.com.vn/devops-common/ci-configuration/bo/agentos-edge-gateway/-/merge_requests/1) | **DevOps: merge** (main is Maintainer-only) |
| Same keys applied to the 4 ConfigMaps | `kubectl patch configmap` | yes, once the MRs are merged |
| Missing secret keys in **interim** Secrets, values generated fresh and never printed: `agentos-runtime-interim` (`AGENTOPS_VAULT_KEY`, `AGENTOS_EDGE_SIGNING_KEY`, `BROWSER_WORKER_INTERNAL_TOKEN` = the gateway's internal token), `agentos-edge-gateway-interim` (`AGENTOS_EDGE_SIGNING_PUBKEY`, the public half of the new signing key; it overrides the Vault value), `agentos-bff-interim` (`AGENTOS_BFF_COOKIE_SECRET`) | added as extra `envFrom` on the Deployments | **no**: move these into Vault (C4) and delete the interim Secrets |
| bff: dropped the PM2 `command`, `workingDir` `/usr/src/app` → `/app` (the image's WORKDIR), probes `/docs` → `/healthz` | `kubectl patch deploy` | **no**: fix in the Jenkins/Helm values (C1) |
| edge-gateway: dropped the `uvicorn` `command`, probes `/docs` → `/healthz` | `kubectl patch deploy` | **no**: fix in the Jenkins/Helm values (C1) |


Checked 2026-10-20 on the CI cluster (namespace `agentos`). The checks:

- read `kubectl logs --previous` for every crashing pod;
- read the Deployment specs;
- read the Secret **key names only**;
- ran TCP tests from inside a running pod;
- replayed the CI ConfigMap against `Settings` locally.

No secret value is written in this file.

## Current state

| Deployment | Image | State | Root cause |
|---|---|---|---|
| `agentos-api` | `ci-36385` | CrashLoopBackOff | `AGENTOS_EXTRACT_MAX_OUTPUT_TOKENS: "4096'"` (stray quote). `Settings` rejects it, the app falls back to `_Fallback` and dies with `'_Fallback' object has no attribute 'max_concurrent_test_runs'` (§A1). |
| `agentos-worker` | `ci-36355` | CrashLoopBackOff | `AGENTOPS_VAULT_KEY must be set in production`. Same quote typo as api, which would fail next. |
| `agentos-bff` | `ci-36356` | CrashLoopBackOff | Jenkins starts it with the **PM2 template** (`/usr/local/bin/pm2-runtime: not found`, `pm2-config.yml` missing) on port 3000. The image runs `node dist/main.js` on **8081**. |
| `agentos-edge-gateway` | `ci-36353` | CrashLoopBackOff | Jenkins starts it with the **Python template** (`uvicorn app.main:app`, port 8000). It is a Rust binary: `CMD ["edge-gateway"]`, port **8080**. |
| `agentos-ui-v2` | `ci-36354` | Running | — (no Ingress, so nothing reaches it from outside) |
| `agentos-browser-worker` | `ci-36376` | Running | No ConfigMap. |

There is **no Ingress** for `agentos` in the cluster.

**Network from a pod** (`kubectl exec deploy/agentos-browser-worker`):

| Target | Result |
|---|---|
| Temporal `temporal-frontend.temporal:7233` | OK |
| PG `10.203.120.9:5432` | OK |
| Redis `10.203.120.196:6379` | OK |
| S3 `s3-sgn10.fptcloud.com:443` | OK |
| `mkp-api.fptcloud.com:443` | OK |
| **H100 `10.206.137.95:8090`** | **TIMEOUT** |
| **`ci-keycloak.frt.vn:443`** | **TIMEOUT** |

## A. Changes in our repository (owner: AgentOS team)

1. **Fail loud on bad config.**
   - Today `services/api/config.py:516` catches *every* exception while building `Settings` and silently uses `_Fallback`. That hid the real error (one bad integer) behind an unrelated `AttributeError`.
   - Change: fall back only when `pydantic-settings` cannot be imported. A `ValidationError` must crash at boot and name the field.
   - Tracked as TD-0609.

## B. `env.ci` changes (repos `devops-common/ci-configuration/bo/agentos-*`)

### B1. `agentos-api` and `agentos-worker`

```yaml
# fix the typo (stray quote)
AGENTOS_EXTRACT_MAX_OUTPUT_TOKENS: '4096'

# LLM — every tier on the company H100 (vLLM, OpenAI-compatible, no auth: key "EMPTY")
LLM_PROVIDER_LIGHT: 'openai_compat'
LLM_BASE_URL_LIGHT: 'http://10.206.137.95:8090/v1'
LLM_MODEL_LIGHT: 'google/gemma-4-26B-A4B-it'
LLM_EXTRA_BODY_LIGHT: '{"reasoning_effort":"none"}'
LLM_PROVIDER_STANDARD: 'openai_compat'
LLM_BASE_URL_STANDARD: 'http://10.206.137.95:8090/v1'
LLM_MODEL_STANDARD: 'google/gemma-4-26B-A4B-it'
LLM_EXTRA_BODY_STANDARD: '{"reasoning_effort":"none"}'
LLM_PROVIDER_VISION: 'openai_compat'
LLM_BASE_URL_VISION: 'http://10.206.137.95:8090/v1'
LLM_MODEL_VISION: 'google/gemma-4-26B-A4B-it'
LLM_EXTRA_BODY_VISION: '{"reasoning_effort":"none"}'
LLM_PROVIDER_DECISION: 'openai_compat'
LLM_BASE_URL_DECISION: 'http://10.206.137.95:8090/v1'
LLM_MODEL_DECISION: 'google/gemma-4-26B-A4B-it'
LLM_DECISION_ENABLED: 'true'
LLM_DECISION_TOP_LOGPROBS: '20'
LLM_EXTRA_BODY_DECISION: '{"reasoning_effort":"none"}'
LLM_PROVIDER_HEAVY: 'openai_compat'          # was anthropic / claude-opus-4-7 with no key on CI
LLM_BASE_URL_HEAVY: 'http://10.206.137.95:8090/v1'
LLM_MODEL_HEAVY: 'google/gemma-4-26B-A4B-it'
LLM_EXTRA_BODY_HEAVY: '{"reasoning_effort":"none"}'
LLM_PROVIDER_GUARD: 'openai_compat'
LLM_BASE_URL_GUARD: 'http://10.206.137.95:8090/v1'
LLM_MODEL_GUARD: 'google/gemma-4-E4B-it'
LLM_EXTRA_BODY_GUARD: '{"reasoning_effort":"none"}'

# the browser / Cowork must reach these — replace with the real CI host once the Ingress exists (C3)
AGENTOS_CORS_ALLOWED_ORIGINS: 'https://<ci-host>'
AGENTOS_EDGE_GATEWAY_URL: 'wss://<ci-host>/edge/connect'
```

Notes:

- **Models.** Both models answer at `/v1/models` (`google/gemma-4-26B-A4B-it` 131072 ctx, `google/gemma-4-E4B-it` 65536 ctx). A 1-word Vietnamese answer works on both, checked from the VPN. The cluster cannot reach them yet (C2).
- **Duplicate keys.** `AGENTOS_SSE_BUS_MODE`, `OMP_NUM_THREADS`, `MKL_NUM_THREADS` and `AGENTOS_FPTCHAT_RATE_LIMIT_RPM` appear twice. They are harmless (same values) but should be removed.
- **Personal email.** `AGENTOS_FPTCHAT_ESCALATION_EMAIL` is a personal mailbox. Use a team mailbox if that was not deliberate.

### B2. `agentos-bff`

```yaml
AGENTOS_BFF_CORE_BASE_URL: 'http://agentos-api.agentos.svc.cluster.local'   # Service port is 80, not 8000
AGENTOS_BFF_ALLOWED_ORIGINS: 'https://<ci-host>'
AGENTOS_BFF_OIDC_ISSUER: 'https://ci-keycloak.frt.vn/realms/ain-dev'
AGENTOS_BFF_OIDC_CLIENT_ID: '<confidential client in ain-dev, see C4>'
AGENTOS_BFF_OIDC_REDIRECT_URI: 'https://<ci-host>/bff/auth/callback'
AGENTOS_BFF_OIDC_POST_LOGOUT_URI: 'https://<ci-host>/'
```

### B3. `agentos-edge-gateway`

```yaml
AGENTOS_EDGE_BIND_ADDR: '0.0.0.0:8080'
AGENTOS_EDGE_CORE_API_URL: 'http://agentos-api.agentos.svc.cluster.local'   # Service port is 80, not 8000
AGENTOS_EDGE_KEYCLOAK_ISSUER: 'https://ci-keycloak.frt.vn/realms/ain-dev'
AGENTOS_EDGE_KEYCLOAK_JWKS_URL: 'https://ci-keycloak.frt.vn/realms/ain-dev/protocol/openid-connect/certs'
AGENTOS_EDGE_KEYCLOAK_AUDIENCE: '<audience of the Cowork client, see C4>'
```

### B4. `agentos-browser-worker`

`env.ci` is empty. Copy the worker's `AGENTOS_DB_URL` / S3 / Temporal block as needed (no secrets in `env.ci`).

## C. Jenkins, Secrets, network (owner: DevOps / IT Network)

1. **Jenkins templates** (`node-19.1.7` chart for bff, Python template for edge-gateway).
   - No `command` override for `agentos-bff` or `agentos-edge-gateway`. Use the image's `CMD`.
   - bff: `workingDir: /app` (or unset).
   - Probes: `/healthz` for both. `/docs` does not exist in either service.
   - Ports: the template's 3000 (bff) and 8000 (edge) are kept. `env.ci` now binds to them.
   - The api works with the uvicorn override, but its image defaults to `granian` on 8000. Dropping the override is preferred.
2. **Network.** Open egress from the CI cluster nodes/pods to **`10.206.137.95:8090`** (H100) and **`ci-keycloak.frt.vn:443`**. Without Keycloak, every token check fails.
3. **Ingress.** None exists. One host is needed (e.g. `https://<ci-host>`) with the same path table as `docs/devops-deployment/agentos-v3-environment.md` §8.1:
   - `/` → ui-v2;
   - `/api` → api, rewrite `/api(/|$)(.*)` → `/$2`;
   - `/bff` → bff;
   - `/edge/connect` → edge-gateway (WebSocket, long read timeout).
4. **Secrets.** Key names only. Generate each value fresh and never put it in `env.ci`.

   | Secret | Missing key | What it is |
   |---|---|---|
   | `agentos-worker-secret`, `agentos-api-secret` | `AGENTOPS_VAULT_KEY` | Fernet key. The same value must go in both. |
   | `agentos-worker-secret`, `agentos-api-secret` | `AGENTOS_EDGE_SIGNING_KEY` | Ed25519 private seed. Its public half is the existing `AGENTOS_EDGE_SIGNING_PUBKEY` in `agentos-edge-gateway-secret`. |
   | `agentos-bff-secret` | `AGENTOS_BFF_COOKIE_SECRET` | ≥ 32 random bytes. |
   | `agentos-bff-secret` | `AGENTOS_BFF_OIDC_CLIENT_SECRET` | Secret of the confidential client in C4. |
   | `agentos-worker-secret`, `agentos-api-secret` (if used) | `AGENTOS_EDGE_INTERNAL_TOKEN` | Same value as the gateway's. |

5. **Keycloak (shared company realm `ain-dev`).**
   - The realm stays as it is on CI.
   - Our side needs:
     - a **confidential** client for the BFF (Standard Flow, redirect `https://<ci-host>/bff/auth/callback`);
     - a **public PKCE** client for Cowork (redirect `http://127.0.0.1/*`);
     - an audience mapper so API tokens carry the audience the api checks (`AGENTOS_KEYCLOAK_AUDIENCE`, default `agentos-api`).
   - Our provisioning script `infra/keycloak/` targets realm `agentos`. Running it against `ain-dev` needs a realm parameter (AgentOS team, see A).

## Verify after the fixes

```bash
kubectl -n agentos get pods                     # all 1/1 Running, no restarts
kubectl -n agentos exec deploy/agentos-api -- python -c "import urllib.request;print(urllib.request.urlopen('http://10.206.137.95:8090/v1/models',timeout=5).status)"
curl -sk https://<ci-host>/api/healthz           # 200
```

## Round 2 — status 2026-10-21 08:45 (after DevOps fixes)

**OK, verified on the cluster:**
- 6/6 pods Running on new images.
- Jenkins templates fixed: bff runs `node dist/main.js` in `/app`; edge-gateway uses its image command; probes hit `/healthz`.
- Keys are now in Vault. The interim Secrets are no longer attached.
- Egress to the H100 (`10.206.137.95:8090`) and to `ci-keycloak.frt.vn:443` works.
- Round-1 `env.ci` MRs are merged.
- Ingress `ci-agentos.frt.vn`: `/api/healthz` 200 and `/` 200.

**Still open (DevOps):**

| # | Problem | Evidence | Fix |
|---|---|---|---|
| R2-1 | `https://ci-agentos.frt.vn/bff/*` and `/edge/connect` return **503** | Ingress `agentos-bff` / `agentos-edge-gateway` point at service port **80**, but Service `agentos-bff` exposes **3000** and `agentos-edge-gateway` exposes **8000**. In-cluster `bff:3000/healthz` and `edge-gateway:8000/healthz` both return 200. | Set the Ingress backend port to the Service port (3000 / 8000), or expose port 80 on both Services with `targetPort` 3000 / 8000. Without this, Portal login and Cowork connections fail. |
| R2-2 | Browser origin and Cowork gateway URL still point at the dev host `agentos.test` | `AGENTOS_CORS_ALLOWED_ORIGINS`, `AGENTOS_EDGE_GATEWAY_URL`, `AGENTOS_BFF_ALLOWED_ORIGINS` | Merge [api !2](https://git2.fptshop.com.vn/devops-common/ci-configuration/bo/agentos-api/-/merge_requests/2), [worker !2](https://git2.fptshop.com.vn/devops-common/ci-configuration/bo/agentos-worker/-/merge_requests/2), [bff !2](https://git2.fptshop.com.vn/devops-common/ci-configuration/bo/agentos-bff/-/merge_requests/2), then redeploy. |
| R2-3 | BFF has no OIDC config, so Portal login cannot work | `agentos-bff-secret` holds `AGENTOS_BFF_OIDC_CLIENT_SECRET`, but `env.ci` has no `AGENTOS_BFF_OIDC_ISSUER`, `AGENTOS_BFF_OIDC_CLIENT_ID` or `AGENTOS_BFF_OIDC_REDIRECT_URI`. Declaring only part of the group stops the BFF at boot. | Add all three together in `agentos-bff/env.ci`: issuer `https://ci-keycloak.frt.vn/realms/ain-dev`, client id = the confidential client you created on `ain-dev`, redirect `https://ci-agentos.frt.vn/bff/auth/callback`. Optional: `AGENTOS_BFF_OIDC_POST_LOGOUT_URI=https://ci-agentos.frt.vn/`. The client must allow that redirect URI. |
| R2-4 | Needed before deploying AgentOS MR !8 | After MR !8 the api accepts device-internal calls only with `AGENTOS_EDGE_INTERNAL_TOKEN` (TD-0521, TD-0622). `agentos-api-secret` does not have it, so device routes would return 401. | Add `AGENTOS_EDGE_INTERNAL_TOKEN` to `agentos-api-secret` (Vault), with the same value as in `agentos-edge-gateway-secret`. |
| R2-5 | Cleanup | The interim Secrets `agentos-runtime-interim`, `agentos-edge-gateway-interim` and `agentos-bff-interim` are still in ns `agentos` but no pod uses them. | Delete them once the Vault values are confirmed in use: `kubectl -n agentos delete secret -l agentos.frt/interim=true`. |

**After the fixes, verify with:**
```bash
for p in /api/healthz / /bff/healthz; do curl -s -o /dev/null -w "$p %{http_code}\n" https://ci-agentos.frt.vn$p; done   # all 200
curl -s -o /dev/null -w "%{http_code}\n" -H "Upgrade: websocket" -H "Connection: Upgrade" https://ci-agentos.frt.vn/edge/connect   # not 503
```

## Round 3: prepare CI for the next two features (2026-10-21)

These go in alongside specs `v3-sso-login` (Portal + Cowork login with company SSO) and `mcp-enablement` (agentgateway in front of company systems).

### For SSO (needed before deploying the SSO MR)

**Already ready, no action:** v3 uses the same Keycloak realm as v2, where company SSO already works. That covers:
- the IdP brokers `frt-identity` / `frt-identity-lc`;
- the `tenantid` → `/chains/*` mapper;
- first-broker-login;
- Store tokens.

On the v3 side, a human's tenant now comes only from the `/chains/*` group (TD-0628 is fixed in the code), so the realm does not need to change for that.

v3 needs only these:

| # | Owner | Item |
|---|---|---|
| S-1 | DevOps/IT | Confirm that client `agentos-bff` (already created) has redirect `https://ci-agentos.frt.vn/bff/auth/callback`, post-logout `https://ci-agentos.frt.vn/`, and the **same mappers as the v2 client** (groups full path, departments, audience for the api). |
| S-2 | DevOps | `agentos-api/env.ci` (after the SSO MR merges): `AGENTOS_KEYCLOAK_IDP_ALIASES='[{"alias":"frt-identity","label":"FPTShop"},{"alias":"frt-identity-lc","label":"Long Châu"}]'`. This only seeds the first run; after that it is edited in the Portal (`/admin/settings`). |
| S-1b | IT | On client `agentos-bff` enable **Direct access grants** (Resource Owner Password). The Portal password form now runs the password grant through `agentos-bff` itself (one client for SSO and password, fix/v3-login-single-client). **No `agentos-web` client is needed on `ain-dev`.** Symptom while missing: login shows "Cấu hình đăng nhập chưa đúng — liên hệ quản trị hệ thống" and the BFF logs `login_misconfigured` (`unauthorized_client`). |
| S-1c | IT | On realm `ain-dev` confirm **Brute Force Detection** (Realm settings → Security defenses) and **login events** are on. Since S-1b the Portal password form calls Keycloak directly from the BFF, so the core per-username throttle and login audit row do not run on that path (TD-0801). Also note: password sessions open before this deploy were issued to `agentos-web`; their first refresh fails once and the user logs in again. |
| S-3 | IT | One **password** test account in `/chains/fptshop` with the roles the E2E lanes need, so the lanes run on CI automatically (CI keeps the password form). |
| S-4 | IT | (When Cowork is tested on CI) a public PKCE client for Cowork, redirect `http://127.0.0.1/*`, same mappers as S-1. |

### For MCP / agentgateway (needed before deploying the MCP MR)

| # | Owner | Item |
|---|---|---|
| M-1 | DevOps | Deploy **agentgateway v1.6.0**: chart `agentgateway-standalone`, image `cr.agentgateway.dev/agentgateway:v1.6.0`. Mirror the image into `harbor.frt.vn` if the cluster cannot pull from outside. Add a Jenkins pipeline and an `env.ci` / config repo following the current pattern. Internal Service only, **no public Ingress**. |
| M-2 | DevOps | NetworkPolicy: only `agentos-api` and `agentos-worker` may call the gateway. Gateway egress: to the target systems (M-4), the `ci-keycloak` JWKS and the OTel collector. |
| M-3 | DevOps | Gateway config (ConfigMap, provided by AgentOS in the MR): listener, targets, JWT `strict` against `https://ci-keycloak.frt.vn/realms/ain-dev`, per-tool CEL rules. Confirm whether the gateway reloads config without a restart (not verified yet). |
| M-4 | IT + Inside/SSC owners | Endpoints for Inside and SSC on a test environment, with OpenAPI 3.0 if available. Confirm which token they accept: the `ain-dev` token as-is (passthrough) or one obtained by token exchange (RFC 8693). For token exchange, a dedicated client on `ain-dev` and its secret in Vault. |
| M-5 | DevOps | Repo `agentos-mcps` (MCP servers for systems without standard OpenAPI): a Jenkins pipeline that builds one image per server folder (only changed ones), plus one config repo per server like the current `agentos-*` repos. |

### Optional
- Postgres CI pgvector 0.8.5 → 0.8.7 (kind already runs 0.8.7; the code does not require it).
- Cowork update bucket on CI (`cowork-releases`) if users on CI should install and update Cowork from this environment.
