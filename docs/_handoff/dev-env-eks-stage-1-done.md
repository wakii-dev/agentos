# dev-env-eks — stage 1 done (T-3 + T-4)

> Spec: `docs/specs/dev-env-eks.html` (APPROVED 2026-10-29) · branch `feat/dev-env-eks` · not committed.
> Owner: KhoiPD@fpt.com · 2026-10-29

## What is up on the dev EKS cluster (context `eks-agentos-dev`)

| Namespace | What | How it got there |
|---|---|---|
| `agentos-infra` | PostgreSQL 16.4 + pgvector 0.8.7 (SAME image as kind, pushed to `frt/agentos/postgresql-pgvector`), Keycloak (realm `agentos`, 10 demo users, KB groups, rai-cowork, agentos-admin, agentos-bff clients), Temporal, MinIO, Redis, OTel | `install-all.sh --target eks` |
| `agentos` | api, worker + worker-browser, bff, ui-v2, edge-gateway (×2), mcp-gateway (agentgateway), 6 MCP mocks, cowork-updates feed | same run; images `frt/agentos/agentos-<svc>:dev-<sha12>[-dirty-<epoch>]` |
| `ingress-nginx` | ingress-nginx 4.15.1, **Service ClusterIP** (`DEV_EKS_LB_SCHEME=none`) — no NLB, see blocker 1 | same run |

Not on EKS yet: external MCP zone (`agentos-external`, 10e/10f — TD-2310); LLM tiers (H100 not reachable, OQ-2 —
tiers render empty ⇒ code default anthropic with no key ⇒ every model call fails loud; verified 0 non-empty
`LLM_BASE_URL_*` and 0 env values pointing at the kind H100 host in api/worker).

## How to reach it (no public entry point yet)

```bash
export KUBECONFIG=$HOME/.kube/agentos-eks-dev.yaml
kubectl --context eks-agentos-dev port-forward -n ingress-nginx svc/ingress-nginx-controller 18443:443 &
curl -sk --connect-to agentos.test:443:127.0.0.1:18443 https://agentos.test/api/healthz
```
This is the real ingress-nginx (rewrite `/api`, BFF, Keycloak `/auth` allowlist), only the cloud LB hop is missing.
Demo users: per-env random passwords in `tmp/dev-eks/secrets/demo-users.json` (0600, `{username: password}`) —
tooling reads it from there (`seed-local-users.py --password-file`, `SEED_PASSWORD_FILE` for
`provision-bff-client.py`); `demo` is refused (401).

## Verification (2026-10-29)

| Check | Result |
|---|---|
| `kubectl get pods -n agentos-infra` / `-n agentos` | all Running, 0 restarts (12 infra pods, 15 app pods) |
| `GET /api/healthz` via ingress | **200** |
| `GET /` (Portal) | **200** |
| `GET /auth/realms/agentos/.well-known/openid-configuration` | **200**, issuer `https://agentos.test/auth/realms/agentos` |
| `GET /auth/admin/` | 200 from the **Portal SPA fallback** (title AgentOS) — Keycloak admin is NOT routed |
| `POST /bff/auth/login` finance.lead + per-env password → `GET /bff/auth/session` → `GET /bff/api/auth/me` | **200 / 200 (finance.lead) / 200** |
| Same login with `demo` | **401** |
| PG from a temp pod (`pg_isready`, pod removed by `--rm`) | `accepting connections`; `vector 0.8.7` |
| `provision-bff-client.py` live password grant | `verify OK … password grant works` |
| `install-all.sh --target eks` re-runs on a populated env | run 10 (after a `deploy-fast` in between) exit 0 / 508 s; run 11 back-to-back exit 0 / 468 s, 0 error lines (run 8 hit a transient API-server read timeout; run 9 found the SSA conflict below — fixed) |
| `deploy-fast.sh --target eks api` | build+push 106 s, rollout 42 s, **total 148 s** (R-2 ≤ 10 min) |
| `deploy-fast.sh --target eks --helm bff` | exit 0, 20 s |
| Guards | `KUBE_CONTEXT=kind-ho-agentops` → refused; `--target bogus` → exit 1; `--target eks mcp-external-gateway` → exit 1; missing kubeconfig → exit 1 |
| kind path | `bash -n` on install-all / deploy-fast / local-ca; app charts: `helm template` with values-local identical before/after (template comments only); kind NOT run |
| Tests | `test_sandbox_targets.py` (17), `test_seed_password_file.py` (3), `test_seed_template_version_label.py` (4), + related suites 293 passed (PG-only suites not run here: `pg_conn` fixture needs `AGENTOPS_TEST_PG_URL`) |
| `scripts/secret-scan.sh <changed files>` | **CLEAN** (BLOCK=0; 2 INFO = pre-existing kind dev-cred lines) |

## Blockers / decisions for B + DevOps

1. **No NLB in the Local Zone `ap-southeast-1-han-1a`** (all nodes are there). Exact AWS/controller errors:
   - with NLB security group: `InvalidConfigurationRequest: Security groups are not supported for Local Zone Network Load Balancers.`
   - with `aws-load-balancer-disable-nlb-sg: "true"`: `ValidationError: The following Availability Zones ap-southeast-1-han-1a cannot be associated with a load balancer.`
   - scheme `internal`: `Failed build model due to subnets in multiple locales: [availability-zone local-zone]`
   The cluster's own pattern is an internal ALB (class `alb`) → `istio-internal-gateway` (`*.ict.frt.local`).
   Proposed (fits B's "public only via Cloudflare"): **Cloudflare Tunnel** (`cloudflared` in-cluster →
   `ingress-nginx` ClusterIP) — no LB at all; needs a tunnel token + DNS `dev-agentos.frt.vn` from DevOps.
   `install-all.sh` now fails loud (with the controller's reason) when an NLB does not provision. (OQ-10, TD-2309)
2. **Before the domain goes live:** keep `DEV_EKS_LB_SCHEME=none` (or `internal`); never `internet-facing`
   without an allowlist — the script refuses it. Switching host = `DEV_EKS_HOST=dev-agentos.frt.vn` + re-run
   (drives ingress hosts, issuer/frontendUrl, redirect URIs, BFF origin, app URLs). Origin cert SAN is still
   `agentos.test` (TD-2311).
3. **App bug found + fixed (fresh DB only):** `templates/cross_domain.fptshop_overview.v1.json` has `"version": 2`
   → `workflow_versions` seed bound a smallint against a TEXT column → api crash-loop at boot. Fixed at the
   producer: `services/runtime/workflow_versions/seed.py::version_label` (+ test). Kind never hit it because its DB
   was seeded before that template existed.
4. **First-install ordering gap:** api starts before bff/edge-gateway create the Secrets it reads (optional
   secretKeyRef) ⇒ BFF login 503. EKS: step 10a restarts api once when the tokens are missing. Kind has the same gap
   (TD-2308, not changed — kind path kept identical).
5. **Helm 4 server-side apply vs `kubectl set image`:** the deploy-fast fast path takes field ownership of
   `.image`, so the next `helm upgrade` failed with 4 SSA conflicts. Helm is the declared owner ⇒ EKS app upgrades
   (install-all + deploy-fast `--helm`) pass `--force-conflicts`. Kind unaffected (rollout restart only).
6. A dirty tree builds a new tag per run (`dev-<sha>-dirty-<epoch>`), so every re-run re-rolls the app pods; a
   clean commit reuses its tag (already-pushed images are skipped).
7. One-off on this env: the abandoned public-pgvector init-container attempt left `postgres-postgresql-0` in
   `Init:CrashLoopBackOff`; a StatefulSet does not replace a broken pod on template change, so it was deleted once by
   hand. A fresh cluster does not hit this.

## Files changed (all uncommitted)

- `infra/helm/bootstrap/install-all.sh` — `--target kind|eks` (default kind); eks: own kubeconfig, generated
  secrets (Secret `agentos-infra/agentos-dev-eks-bootstrap` is the source of truth; 0600 files under
  `tmp/dev-eks/secrets/`), overlays, amd64 build+push, apps with values-local + values-dev-eks + host values,
  10a restart, MCP mocks with the pushed image, NLB fail-loud wait. `pg_super` helper (psql password read in-pod;
  same on kind).
- `infra/helm/bootstrap/values/{ingress,postgres,keycloak,temporal,minio,otel}.values.eks.yaml` (new).
- `infra/helm/agentos-{api,worker,bff,ui-v2,edge-gateway,mcp-gateway}/values-dev-eks.yaml` (new);
  app pod templates (7) get optional `nodeSelector`/`tolerations` (empty ⇒ kind render unchanged).
- `scripts/deploy-fast.sh` — `--target eks`: ECR login, `buildx --platform linux/amd64 --push`, `kubectl set image`,
  `--helm` with the same layering; secret file `tmp/dev-eks/secrets/agentos-<svc>.secret.yaml` on EKS.
- `scripts/lib/sandbox-targets.sh` + `infra/keycloak/_sandbox_targets.py` (new, one allowlist, twins);
  `scripts/local-ca.sh`, `infra/keycloak/{seed-local-users,provision-realm-settings,provision-rai-cowork}.py` use it.
- `scripts/lib/dev-eks.sh` (new) — registry (`DEV_EKS_ECR_PREFIX`, default `frt/agentos`), tag, `DEV_EKS_HOST` values.
- `infra/keycloak/seed-local-users.py` `--password-file`; `provision-bff-client.py` reads `SEED_PASSWORD_FILE`.
- `services/runtime/workflow_versions/seed.py` (version label fix).
- Tests: `services/tests/test_sandbox_targets.py`, `test_seed_password_file.py`, `test_seed_template_version_label.py`.
- Docs: spec §Changelog/§Design (Autonomous Decisions, tech verification)/§Tasks/OQ-10; `docs/techdebt/TECHDEBT.md`
  TD-2308…2274. CLAUDE.md / rules.md untouched (T-7). Tracker not updated (orchestrator, T-7).

## Tear down

```bash
export KUBECONFIG=$HOME/.kube/agentos-eks-dev.yaml K="--kube-context eks-agentos-dev"
for r in agentos-api agentos-worker agentos-bff agentos-ui-v2 agentos-edge-gateway agentos-mcp-gateway; do helm $K uninstall $r -n agentos; done
for r in otel minio temporal keycloak postgres; do helm $K uninstall $r -n agentos-infra; done
helm $K uninstall ingress-nginx -n ingress-nginx
kubectl --context eks-agentos-dev delete ns agentos agentos-infra ingress-nginx   # PVCs (gp2) go with the namespaces
rm -rf tmp/dev-eks/secrets   # only after the namespaces are gone: the cluster Secret is the source of truth
```
Images stay in ECR (`frt/agentos/*`).

## Next (stage 2)

T-5 (`e2e-local.sh` host/target + read `demo-users.json`), T-6 (`dev-eks.sh up|down`), Cloudflare Tunnel once DevOps
provides the token, external MCP zone overlay (TD-2310), T-7 docs.
