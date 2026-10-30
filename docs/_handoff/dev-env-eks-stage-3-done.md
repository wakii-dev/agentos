# dev-env-eks — stage 3 done (T-5: E2E lanes run INSIDE the EKS cluster)

> Spec: `docs/specs/dev-env-eks.html` (Changelog 2026-10-30 "T-5 stage 3", §Design Autonomous
> Decisions "E2E trong cluster", T-5) · branch `feat/dev-env-eks` (draft MR !98) · NOT committed ·
> Owner: KhoiPD@fpt.com · 2026-10-30. Reads: `dev-env-eks-stage-2-done.md`.

Why: Mac→EKS through `kubectl port-forward` = 0.5–0.8 s/request and the tunnel dropped mid-lane;
the same call from a pod is 2–5 ms. B: stop using kind, AWS must run end to end.

## Files

| New | Purpose |
|---|---|
| `infra/docker/e2e.Dockerfile` (+ `e2e.Dockerfile.dockerignore`, allowlist context) | runner image: `mcr.microsoft.com/playwright:v1.60.0-noble` (= `@playwright/test` 1.60.0), venv `/opt/e2e-venv` from the matching lines of `services/requirements.txt` + websockets 16.1.1, python-playwright browsers (`PLAYWRIGHT_SKIP_BROWSER_GC=1`, else the base 1.60 builds get deleted), kubectl v1.35.10 (sha256 checked), socat, xvfb + openbox, `npm ci` ui-v2 + cowork-extension, uid 10001 |
| `scripts/lib/e2e-incluster.sh` | Mac launcher: RBAC apply, Secret from files, Job JSON, log stream + poll, copy-back, delete |
| `scripts/e2e/incluster-entrypoint.sh` | pod PID 1: kubeconfig from the SA token, accounts 0600, socat 127.0.0.1:9443/9080 → ingress ClusterIP :443/:80, `xvfb-run` + openbox → `e2e-local.sh --target eks "$@"`, `run.tgz` + `rc`, waits ≤900 s for collect |
| `services/tests/test_e2e_incluster.py` | 4 tests: least-privilege RBAC, Job (backoffLimit 0, non-root, hostAliases, no secret in env/argv, Secret volume 0400), image ref fails loud, `bash -n` |

Edited: `scripts/e2e-local.sh` (`--in-cluster` dispatch before the lane loop + help), `scripts/deploy-fast.sh`
(`--target eks e2e`; `build_push_eks <svc> [<ref>]` is the one buildx path; push denied ⇒ explicit
message naming `DEV_EKS_E2E_IMAGE_REPO`), spec, ledger. **Not touched:** `install-all.sh`, `dev-eks.sh`,
the 3 resolvers, any lane.

## How to run

```bash
DEV_EKS_E2E_IMAGE_REPO=frt/agentos/agentos-worker ./scripts/deploy-fast.sh --target eks e2e  # build+push, ref → tmp/dev-eks/e2e-image.ref
bash scripts/e2e-local.sh --target eks --in-cluster [--quick | --only a,b | --skip c]           # same exit codes + summary
# E2E_INCLUSTER_IMAGE=<ref> overrides the image; E2E_INCLUSTER_DEADLINE (s, default 10800)
```
**Image repo switch:** `DEV_EKS_E2E_IMAGE_REPO` default `frt/agentos/agentos-e2e` (requested from
DevOps; our role lacks `ecr:CreateRepository`). Until it exists, export the override above (tags are
`e2e-dev-<sha>…`, so they never collide with worker tags). When DevOps creates the repo, drop the
override and rebuild — nothing else changes.

**RBAC** (SA `agentos-e2e-runner`, derived from every kubectl call of the lanes): ns `agentos` +
`agentos-infra`: get/list/watch pods, deployments, replicasets; create `pods/exec`; get `pods/log`;
patch **only** `deployments/agentos-api` (device1 restart); ClusterRole get on the 2 namespaces. No
secrets, no wildcards (verified `kubectl auth can-i`: exec yes both ns, patch api yes, patch worker no,
get secrets no). Secret `agentos-e2e-runner` = the 2 account files (via `create --dry-run | apply`).
Pod: nodepool `eks-agentos` + toleration `dedicated=agentos` (like the app), 1 CPU/3Gi req, 6Gi limit.

## Run — `tmp/e2e-local/20261030-112704-31` (job `agentos-e2e-20261030-112645`, 2982 s, collected + job deleted)

Kind = most recent kind lane log found under `tmp/e2e-local` + `tmp/wt-*/tmp/e2e-local` (dirs without
`ingress-forward.log`; duration = log birth→mtime). Cause: (a) also red on kind · (b) fresh DB/env data ·
(c) CI-realm account/config · (d) real bug · (r) runner image gap — fixed in source, NOT yet rebuilt/re-run.

| Lane | EKS in-cluster | kind (run) | Cause |
|---|---|---|---|
| golden2 | 17/49 · 594 s | 17/49 · 587 s (wt-kb-scope-intent-consent 10-28) | (a) + TD-2319 tenant |
| device1 | 42/43 · 147 s | 48/48 · 125 s (wt-kb-learn 10-29) | (r) O-8s reads `apps/cowork/src-tauri/src/edge.rs` — added to the allowlist |
| device2 | 83/84 · 19 s | 84/84 · 15 s (wt-kb-learn) | (r) "job window minimized" needs a WM under Xvfb — openbox added |
| device_recon | 22/23 · 86 s | 25/25 · 29 s (wt-kb-learn) | edge-gateway WS close 4408 `auth_timeout` — untriaged (TD-2324) |
| parity | 17/20 · 159 s (retried) | 20/20 · 17 s (wt-debt-intent 10-28) | (d) /admin/users,/rbac: N+1 admin calls (200 users × 2 × ~85 ms ≈ 80 s, no 503 any more) (TD-2321); worker list (b) |
| teach | 11/12 · 48 s | 10/11 · 306 s (wt-teach 10-22) | (a) first model answer not shown in 20 s |
| kb | 8/15 · 161 s | 11/15 · 111 s (wt-kb-learn) | (a) 4 + (b) scope options/corpus missing on fresh DB |
| kb_admin | 31/32 · 113 s | 32/35 · 135 s (wt-kb-learn) | (c) one login stays on `/login` ("kiểm seed user + mật khẩu demo") — persona not identified yet |
| kb_uat | **14/14 · 21 s** | 14/14 · 15 s | — |
| kb_lifecycle | 25/27 · 150 s | 25/26 · 137 s (wt-kb-learn) | (a) 1 + (b) `scope_id không hợp lệ: None` (no KB scope seeded) |
| intent_chat | **PASS · 437 s** | – · 405 s (wt-debt-intent) | — |
| mcp_admin | 5/6 · 96 s (retried) | 6/6 · 5 s | api stall (below) + catalog refresh (stage 2) |
| mcp_onboarding | 15/17 · 19 s | 51/51 · 94 s | (b) activation 409: skill not tested on fresh DB |
| teach_recorded(_generic) | – · 0–1 s | 55/55 · ~355 s (wt-golden 10-23) | (r) `services.runtime.ai` import needs `prometheus_client` + rest of its import chain (TD-2322) |
| factory | 2/4 · 19 s | 14/14 · 38 s | (b) jira-confluence MCP server not configured (409) |
| mcp_credentials | 3/4 · 19 s | 6/6 · 14 s | (b) same 409 |
| capability_review | 3/6 · 116 s (heal failed) | 6/6 · 4 s | api stall: liveness killed agentos-api mid-lane (TD-2323) |
| intent_settings | **4/4 · 44 s** (retried) | 4/4 · 3 s | — |
| reference_tables | 3/4 · 7 s | 4/4 · 2 s | (b) no seeded pack table (422) |
| factory_admin | 3/6 · 51 s | 7/7 · 3 s | (b) factory packs not seeded + api stall |
| sheet_row_enrich | 49/50 · 674 s | no kind log | (b) sample `tmp/uc01-spike/user-machine/List - Social post.xlsx` is a local untracked file |

Not on EKS by design (re-checked): `sso` (simulated IdP + admin on a LOCAL Keycloak), `teach_byot`
(kind DB DSN + realm `agentos` users), `external` (zone not deployable on eks — deploy-fast refuses).
Mechanism verified: Job scheduled/pulled (38 s), lanes reach the ingress through socat, kubectl exec into
api/worker/PG from the pod, Playwright + Python lanes, run dir copied back, Job deleted, exit 1 propagated.
Lane durations in-cluster are dominated by product/model time, not transport; 4 heals were the api
stall, not the network. Gates: pytest 39 passed (`test_e2e_incluster` + `test_e2e_target` + `test_sandbox_targets`, PG 5434 mutex);
ruff clean; `bash -n` + shellcheck (only SC2012 info) on new .sh.

## Open / for the orchestrator

1. Rebuild + re-run device1, device2, teach_recorded* after the (r) fixes (`deploy-fast.sh --target eks e2e`).
2. ain-dev (realm): the kb_admin login that stays on /login; `e2e-api-peer` (TD-2317); kb group for `e2e.finance.lead`.
3. Fresh-DB seed for EKS: KB scopes/corpus, factory packs + reference table, jira-confluence MCP server
   config, tested skill for onboarding (stage-4 data handoff may cover this).
4. api: N+1 admin listing (TD-2321) + single replica stalls/liveness restarts under E2E load (TD-2323).
5. DevOps: ECR repo `frt/agentos/agentos-e2e`. Ledger: TD-2321…TD-2325.
