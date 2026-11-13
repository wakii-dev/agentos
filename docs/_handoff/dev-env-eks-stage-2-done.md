# dev-env-eks — stage 2 done (R-9 auth via the CI realm + T-5 E2E target)

> Spec: `docs/specs/dev-env-eks.html` (Changelog 2026-10-30, R-9, §Design, T-5, OQ-11) · branch
> `feat/dev-env-eks` (draft MR !98) · NOT committed · Owner: KhoiPD@fpt.com · 2026-10-30
> B decision (chat): *"AWS này không dựng keycloak, mà mapping qua keycloak của ci"*.

## ⚠ Security — needs a human (rules §9, stop condition)

During diagnosis a read-only probe printed the **MinIO root password of the dev EKS env**
(`agentos-infra`, key `minio_root` of Secret `agentos-dev-eks-bootstrap`) into the session
transcript (a `cat` fallback inside a hash pipeline). Dev env, synthetic data only, never in
git — but treat it as leaked: **rotate** (new `minio_root` in the bootstrap Secret + MinIO root
creds + worker/api secret files, then restart MinIO/api/worker). Not done by M (rotating MinIO
root on a live PVC is a decision for B/orchestrator). No other secret was printed.

## What changed (all uncommitted)

| Area | Files |
|---|---|
| Realm = CI, ONE setting | `scripts/lib/dev-eks.sh`: `DEV_EKS_OIDC_ISSUER` (default `https://ci-keycloak.frt.vn/realms/ain-dev`), `DEV_EKS_OIDC_CLIENT_FILE`, `DEV_EKS_IDP_ALIASES`, `dev_eks_oidc_client` (validate 0600 JSON, write bff secret values file→python→file), host values for api/worker (issuer+JWKS+INTERNAL_URL, IdP seed), bff (issuer, internal issuer, client id, redirect/logout, `ALLOW_INSECURE=false`), mcp-gateway (issuer+JWKS + RBAC rules **derived** from `values-local.yaml` with `jwt.realm_access.roles` → `jwt.resource_access["agentos-api"].roles` — the CI realm carries AgentOS roles as client roles); `DEV_EKS_HOST` default `dev-agentos.frt.vn`; `dev_eks_tls_secret` (self-signed leaf for a non-.test host — the local CA stays name-constrained); `dev_eks_remove_local_keycloak` |
| Bootstrap | `infra/helm/bootstrap/install-all.sh`: `--target eks` checks the client file first; realm ConfigMap, Keycloak chart + `/auth` ingress, steps 7–7e, 10c/10d now kind-only; cert step per host; `--remove-local-keycloak` (refuses unless the api already verifies the CI issuer); api secret now gets the MinIO pair (`AGENTOS_S3_ACCESS_KEY/SECRET_KEY`) — found by E2E (api presigned with code defaults ⇒ 403) |
| Deploy | `scripts/deploy-fast.sh`: `--target eks --helm` checks the client file before building; host values generated before the secret file is picked |
| Charts | bff: `networkPolicy.extraEgress` knob (empty ⇒ kind render identical); `values-dev-eks.yaml` bff egress 443 public; api/worker comment only (+ my earlier LLM/H100 edit kept) |
| E2E resolvers | shell `scripts/lib/e2e-target.sh` (new), Python `scripts/e2e/e2e_target.py` (new), Playwright `services/ui-v2/e2e/helpers/target.ts` (new): target, host mapping, kube context, accounts, in-pod PG password |
| Runner + lanes | `scripts/e2e-local.sh` (`--target eks`, port-forward 9443/9080, eks heal = reopen forward, unsupported lanes, worktree venv fallback); `scripts/golden2-leave.sh`; `scripts/e2e/{device_e2e_lib,device_e2e,device_recon_e2e,external_e2e,external_e2e_lib,factory_e2e,intent_chat_e2e,mcp_onboarding_confirm,mcp_onboarding_e2e,sheet_row_enrich_e2e,teach_byot_e2e,teach_recorded_e2e,teach_recorded_run,teach_recorded_api}.py`; `services/ui-v2/{playwright.config.ts, e2e/helpers/{kb,guideRun,kbLifecycle}.ts, e2e/{teach-recorded,mcp-write-confirm,teach-lesson,mcp-onboarding}.spec.ts}` |
| Tests | `services/tests/test_e2e_target.py` (new, 20 tests) |
| Docs | spec (Changelog, R-9, §Design/Autonomous Decisions, T-5, OQ-11); `docs/techdebt/TECHDEBT.md` TD-2311 (updated), TD-2313…TD-2320 |

Local, gitignored: `apps/cowork-extension/node_modules` symlink → main checkout (device2 in a worktree).

## Gates (run)

- `helm template` EKS (values-local + values-dev-eks + generated host values): api 3 / bff 2 / worker 3 / mcp-gateway 2 `ain-dev` hits, **0** local-realm URLs; mcp-gateway 0 `realm_access`.
- kind render vs HEAD (`git archive HEAD`): api, worker, edge-gateway, ui-v2, mcp-gateway **identical**; bff identical except the chart's per-render random cookie/internal token.
- `bash scripts/e2e-local.sh --list` identical to HEAD; `--target eks --list` works offline (3 lanes marked `[not on eks]`); bogus target ⇒ exit 1.
- pytest (5434 mutex): `test_e2e_target` 20 + `test_sandbox_targets` 17 + `test_seed_password_file` 3 = **38 passed** (re-run after the final resolver edits); ruff clean on touched .py; `tsc` app + e2e + eslint clean; `bash -n` all touched .sh.
- `scripts/secret-scan.sh` on changed+new files: BLOCK 0, WARN 1 (kind dev password `demo` fallback in `target.ts`, same literal as before), INFO 2 (pre-existing kind dev creds).

## Flip — DONE on the live env (2026-10-30 08:25–08:35)

```bash
# files (0600) in tmp/dev-eks/secrets/: oidc-bff-client.json {"client_id","client_secret"}, e2e-users.json
DEV_EKS_LB_SCHEME=none bash infra/helm/bootstrap/install-all.sh --target eks   # exit 0 (tmp/dev-eks/install-run12-flip.log)
# afterwards, once you are happy (NOT run — held because of the security item above):
bash infra/helm/bootstrap/install-all.sh --target eks --remove-local-keycloak
```
Then (applied by hand, same layering as install-all) mcp-gateway re-rendered with the derived RBAC rules +
rollout restart. **Not yet applied:** the api MinIO-pair fix (next install-all run applies it).
Verified live: api ConfigMap issuer = ain-dev; `/api/healthz` `/bff/healthz` `/` 200; BFF password login
`e2e.finance.lead` 200 → session → `/bff/api/auth/me` = `e2e.finance.lead`, tenant fptshop, 59 capabilities;
CI-realm tokens: aud has `agentos-api`, roles under `resource_access.agentos-api`.

## `E2E_PASSWORD_FILE` shape (eks default `tmp/dev-eks/secrets/e2e-users.json`, 0600)

```json
{"users": {"finance.lead": {"username": "e2e.finance.lead", "password": "…"}}}
```
or flat `{"<login>": "<password>"}`. Lanes name the demo persona; the resolver maps it and accepts the
mapped login name too (reverse lookup); lanes assert on the resolved name. Unknown persona ⇒ fail loud.
Kind with no file: persona = login, password `E2E_PASS` || `demo` (unchanged).

## E2E on EKS — run 2 (`tmp/e2e-local/20261030-085055-8574`; golden2 from run 1 `…083805-994`)

Kind column = last kind log found (not re-run this session; durations not recorded there).

| Lane | EKS checks · time | kind (last) | Cause on EKS |
|---|---|---|---|
| golden2 | 16/49 · 620 s | 17/49 (10-28) | pre-existing red on kind too; on a fresh DB the leave pack seeds `long_chau` but lane expects `fptshop` (TD-2319) |
| device1 | 21/29 · 169 s | 48/48 | runner bugs since fixed (hard-coded `kind-agentos`, in-pod PG password) + api missing MinIO pair ⇒ presigned 403 (fixed in install-all, not applied) + tunnel drop |
| device2 | **84/84 · 15 s** | 84/84 | — |
| device_recon | 0 · 1 s | 25/25 | persona `e2e-api-peer` not on CI realm (TD-2317) |
| parity | 18/20 · 66 s | 20/20 | `/admin/users` 503: no `agentos-admin` client on ain-dev (OQ-11/TD-2316); worker-by-department list empty (fresh DB, untriaged) |
| mcp_admin | 5/6 · 42 s | — | catalog refresh row not shown (fresh DB / gateway rules just changed; untriaged) |
| mcp_onboarding | 5/5 driver, lane red · 17 s | — | `e2e-api-peer` (TD-2317) |
| factory | 2/4 · 26 s | — | Jira server not configured on fresh DB (409 configuration-required) |
| mcp_credentials | 3/4 · 25 s | — | depends on factory seed (untriaged) |
| capability_review | **6/6 · 13 s** | — | — |
| intent_settings | **4/4 · 10 s** | — | — |
| kb | 9/15 · 152 s | 11/15 (10-29) | port-forward dropped mid-lane (ERR_CONNECTION_REFUSED) — tunnel |
| kb_admin | 18/24 · 368 s | — | timeouts + missing elements; tunnel latency (~0.5–0.8 s/req) + ingest (untriaged) |
| kb_lifecycle | 9/11 · 90 s | — | `e2e.finance.lead` has no `kb/finance-accounting/lead` group on ain-dev (kind preset grants it) |

Not on EKS by design: `sso`, `teach_byot`, `external`. The run-2 summary table is missing from the
log: `e2e-local.sh` was edited (venv fallback) while it ran and bash read the shifted bytes at the end.

## Still blocked / next

1. Rotate the MinIO root password (above). 2. On ain-dev (B lets us self-provision): persona
`e2e-api-peer`, group `kb/finance-accounting/lead` for `e2e.finance.lead`, `agentos-admin` +
runtime clients, a public ROPC client, Cowork PKCE redirect (OQ-11, TD-2316/2317). 3. Re-run
`install-all.sh --target eks` (applies the api MinIO pair), then E2E from inside the cluster
(orchestrator) — no timeouts raised for the tunnel. 4. `--remove-local-keycloak`. 5. Public DNS +
Cloudflare Tunnel (OQ-10). Ledger: TD-2311 (updated), TD-2313…TD-2320.
